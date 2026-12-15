"""AliExpress para Colombia (regla de Luis, 9-dic: los productos de CJ no se venden en Colombia; Colombia va con AliExpress).

Cuando el motor valida un video, busca el MISMO producto en AliExpress con envío a Colombia y lo verifica igual que a CJ:
la IA elige mirando el video completo y dos modelos confirman detalle por detalle. Nunca se acepta un "parecido".
"""
import aliexpress

PAIS = "CO"
MAX_DIAS = 30          # más de un mes no se vende
GANANCIA_COP = 50000   # misma ganancia mínima que usa el precio de la tienda
COMISION = 0.96        # pasarela


def _num(x):
    try:
        return float(str(x).replace(",", "").split()[0])
    except Exception:
        return None


def _normal(p):
    pid = aliexpress._primero(p, "itemId", "product_id", "productId", "item_id")
    img = aliexpress._primero(p, "itemMainPic", "product_main_image_url", "image_url", "imageUrl", "main_image")
    if not pid or not img:
        return None
    img = ("https:" + img) if str(img).startswith("//") else str(img)
    return {"pid": str(pid), "img": img, "nombre": str(aliexpress._primero(p, "title", "product_title", "subject") or "")[:120],
            "precio": _num(aliexpress._primero(p, "targetSalePrice", "target_sale_price", "salePrice", "sale_price")),
            "link": f"https://es.aliexpress.com/item/{pid}.html"}


def candidatos(url_portada, palabras, n=6):
    """Productos de AliExpress que envían a Colombia: primero por la imagen del video, luego por palabras clave."""
    out, vistos = [], set()
    listas = []
    if url_portada:
        listas.append(aliexpress.buscar_imagen(url_portada, PAIS, 10)[0])
    for q in (palabras or [])[:2]:
        if q:
            listas.append(aliexpress.buscar_texto(q, PAIS, 10)[0])
    for lista in listas:
        for p in lista or []:
            c = _normal(p)
            if c and c["pid"] not in vistos:
                vistos.add(c["pid"])
                out.append(c)
            if len(out) >= n * 2:
                return out
    return out


def _sku_mas_barato(det):
    skus = aliexpress._primero(det, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    mejor = None
    for s in skus if isinstance(skus, list) else []:
        # Precio REAL de compra: el normal (sku_price), no el de promoción ni el "descuento de bienvenida" de nuevo
        # comprador, que se acaban (ej. 3.888 COP con descuento vs 69.238 COP normal). Se usa el MAYOR de los dos.
        precio = precio_real(s)
        stock = s.get("sku_available_stock")
        if precio is None or (stock is not None and int(_num(stock) or 0) <= 0):
            continue
        if mejor is None or precio < mejor[1]:
            mejor = (str(s.get("sku_id")), precio)
    return mejor


def precio_real(s):
    """Lo que de verdad se paga por una variante (15-dic).
    AliExpress muestra un precio "normal" inflado (tachado) y el de hoy con descuento, casi siempre la mitad
    (desmenuzador: hoy 16,21 · normal 32,43). Antes se usaba SIEMPRE el normal y los productos salían al doble.
    Se usa el de hoy, salvo cuando es tan bajo (< 35 % del normal) que es el descuento de bienvenida de comprador
    nuevo o una oferta relámpago que se acaba (0,96 vs 17,10): ahí se usa el normal."""
    hoy, normal = _num(s.get("offer_sale_price")), _num(s.get("sku_price"))
    if hoy and normal:
        return hoy if hoy >= 0.35 * normal else normal
    return hoy or normal or None


def precio_cop(costo_usd, envio_usd, cop):
    """Precio en Colombia que deja la ganancia mínima, redondeado a miles terminado en 900 (igual que la tienda)."""
    return int(-(-((float(costo_usd) + float(envio_usd)) * cop + GANANCIA_COP) / COMISION // 1000) * 1000 - 100)


def cotizar(pid, cop):
    """Costo, envío y precio para Colombia. (dict, None) o (None, motivo)."""
    det = aliexpress.detalle(pid, PAIS)
    sku = _sku_mas_barato(det)
    if not sku:
        return None, "AliExpress no muestra una variante con precio y existencias"
    env, raw = aliexpress.envio(pid, sku[0], PAIS)
    if not env:
        motivo = "no envía a Colombia" if "NOT_AVAILABLE" in str(raw) else "no respondió el cálculo de envío"
        return None, motivo
    usd, dias, servicio = env
    if dias > MAX_DIAS:
        return None, f"tarda {dias} días en llegar a Colombia (máximo {MAX_DIAS})"
    return {"pid": str(pid), "sku": sku[0], "costo": sku[1], "envio": usd, "dias": dias, "servicio": servicio,
            "precio_cop": precio_cop(sku[1], usd, cop), "link": f"https://es.aliexpress.com/item/{pid}.html"}, None


def buscar(mp4, caps, url_portada, info, cop, ia, log=print):
    """El mismo producto del video en AliExpress con envío a Colombia. (resultado, explicación)."""
    if not (aliexpress.APP_KEY and aliexpress.APP_SECRET):
        return None, "AliExpress no está conectado en este equipo (faltan las llaves)"
    cands = candidatos(url_portada, info.get("en") or [])
    log(f"  AliExpress (Colombia): {len(cands)} candidatos")
    if not cands:
        return None, "AliExpress no tiene productos parecidos con envío a Colombia"
    sin_ia = False
    for i in range(0, min(len(cands), 12), 6):
        grupo, imgs = [], []
        for c in cands[i:i + 6]:
            b = ia.bajar_imagen(c["img"])
            if b:
                grupo.append(c)
                imgs.append(b)
        if not imgs:
            continue
        k, por_que = ia.elegir_igual_al_video(mp4, imgs, info.get("rasgos", "")) if mp4 else (None, "sin video")
        if k is None:
            sin_ia = sin_ia or por_que == "la IA no respondió"
            continue
        ok, prueba = ia.mismo_producto(caps, imgs[k])
        log(f"  AliExpress '{grupo[k]['nombre'][:50]}': {'IGUAL' if ok else 'DISTINTO' if ok is False else 'sin confirmar'} · {prueba}")
        if not ok:
            continue
        cot, motivo = cotizar(grupo[k]["pid"], cop)
        if not cot:
            return None, f"Es el mismo producto en AliExpress, pero {motivo}: {grupo[k]['link']}"
        return {**cot, "nombre": grupo[k]["nombre"], "img": grupo[k]["img"], "prueba": prueba}, "mismo producto confirmado por 2 IA"
    if sin_ia:
        return None, "las IA no respondieron para comparar con AliExpress (no significa que no exista)"
    return None, "ningún producto de AliExpress con envío a Colombia es exactamente el del video"
