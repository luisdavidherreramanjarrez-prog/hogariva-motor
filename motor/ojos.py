"""Ojos (15-dic, Luis): encontrar el producto de un video como lo hace él a mano.

"Mirar el video, tomar captura al frame exacto del producto y buscarlo por imagen; si no aparece, el mejor frame
más palabras clave en AliExpress. Puede ser de otro color u otra variación pero el mismo producto."

Antes se buscaba con la PORTADA del video (muchas veces sale una cara o un texto, no el producto) y comparaban IA
gratis que se quedaban sin cupo. Ahora:
  1. se baja el video y se saca 1 foto por segundo;
  2. Claude (con visión) mira la cuadrícula numerada y elige los frames donde el producto se ve mejor, dice qué es,
     sus rasgos y cómo buscarlo en AliExpress (inglés y español);
  3. Claude marca el producto en esos frames y se recorta (sin manos ni fondo);
  4. AliExpress por imagen con cada recorte + por texto con cada búsqueda;
  5. Claude compara los recortes con las fotos de los candidatos: "mismo" aunque cambie el color, el tamaño o el
     paquete; "distinto" si es otro modelo. Gana el "mismo" con más pedidos que llegue a Colombia.
Si Claude no responde (sin saldo o sin cupo del mes), se usa Gemini con las mismas fotos.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ia  # noqa: E402

MODELO = ia.CLAUDE_FINO[0]
MAX_FRAMES = 30
CANDIDATOS = 12
TRIAJE = os.environ.get("OJOS_TRIAJE", "si") != "no"  # 16-dic: Haiku filtra lo obvio, Sonnet decide
MIN_STOCK = 50  # 15-dic: el desmenuzador más barato tenía 5 unidades
ULTIMO = {}  # lo último que pasó (para el diagnóstico y las pruebas)


# ---------- fotos ----------
def _img(datos):
    from PIL import Image
    return Image.open(io.BytesIO(datos)).convert("RGB")


def _jpg(im, lado=None, calidad=88):
    if lado and max(im.size) > lado:
        im = im.copy()
        im.thumbnail((lado, lado))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=calidad)
    return b.getvalue()


def frames(mp4, cada=1.0, maximo=MAX_FRAMES):
    """1 foto por segundo (si el video es largo, se reparten en todo el video). Lista de JPG de 720 px."""
    if not mp4:
        return []
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "v.mp4")
        open(f, "wb").write(mp4)
        try:
            dur = float(json.loads(subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", f],
                                                  capture_output=True, text=True, timeout=60).stdout)["format"]["duration"])
        except Exception:
            dur = 30.0
        paso = max(cada, dur / maximo)
        subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", f, "-vf", f"fps=1/{paso:.3f},scale=720:-2", "-q:v", "4",
                        os.path.join(d, "f%03d.jpg")], timeout=180)
        return [open(os.path.join(d, n), "rb").read() for n in sorted(os.listdir(d)) if n.startswith("f")][:maximo]


def cuadricula(imgs, cols=6, lado=256):
    """Todas las fotos en una sola imagen, cada una con su número grande (Claude elige por número)."""
    from PIL import Image, ImageDraw
    ims = [_img(b) for b in imgs]
    filas = (len(ims) + cols - 1) // cols
    alto = int(lado * 16 / 9)
    hoja = Image.new("RGB", (cols * lado, filas * alto), "white")
    d = ImageDraw.Draw(hoja)
    for i, im in enumerate(ims):
        im.thumbnail((lado - 4, alto - 4))
        x, y = (i % cols) * lado, (i // cols) * alto
        hoja.paste(im, (x + 2, y + 2))
        d.rectangle([x + 2, y + 2, x + 46, y + 34], fill="black")
        d.text((x + 8, y + 6), str(i + 1), fill="yellow", font_size=24) if _pil_tamano() else d.text((x + 8, y + 10), str(i + 1), fill="yellow")
    return _jpg(hoja, 1568)


def _pil_tamano():
    try:
        import PIL
        return tuple(int(x) for x in PIL.__version__.split(".")[:2]) >= (10, 1)
    except Exception:
        return False


def recortar(frame, caja, margen=0.06):
    """caja = {x, y, ancho, alto} de 0 a 1. Devuelve el recorte JPG o None si la caja no sirve."""
    try:
        x, y, w, h = (float(caja[k]) for k in ("x", "y", "ancho", "alto"))
    except Exception:
        return None
    if w < 0.05 or h < 0.05:
        return None
    im = _img(frame)
    W, H = im.size
    x0, y0 = max(0, int((x - margen * w) * W)), max(0, int((y - margen * h) * H))
    x1, y1 = min(W, int((x + w * (1 + margen)) * W)), min(H, int((y + h * (1 + margen)) * H))
    if x1 - x0 < 60 or y1 - y0 < 60:
        return None
    return _jpg(im.crop((x0, y0, x1, y1)), 900, 92)


# ---------- ver: Claude primero, Gemini de respaldo ----------
def ver(prompt, bloques, max_tokens=2000, modelo=None):
    """bloques: textos y fotos (bytes) en orden. Devuelve el JSON que respondió la IA (o None).
    modelo: Sonnet por defecto (comparar detalles); Haiku para lo fácil (15-dic: 20 veces más barato)."""
    modelo = modelo or MODELO
    t = ia._claude(modelo, prompt, json_mode=True, timeout=120, max_tokens=max_tokens, bloques=bloques, diario=False)
    o = ia.limpiar_json(t) if t else None
    if o is not None:
        ia._anotar("ojos", modelo)
        return o
    import base64
    partes = []
    for b in bloques:
        if isinstance(b, bytes):
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}})
        else:
            partes.append({"text": str(b)})
    partes.append({"text": prompt})
    for m in ia.GEMINI_CONFIRMA + ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, partes, timeout=120))
        if o is not None:
            ia._anotar("ojos", m)
            return o
    return None


PROMPT_ELEGIR = """La imagen es una cuadrícula NUMERADA con fotos de un video de TikTok (en orden) que vende un producto.
Texto del video: "{titulo}".
Vendemos en Colombia productos para el HOGAR a señoras de más de 30.
1) ¿Qué producto se vende en el video? (el que se muestra y se usa, no los muebles ni la ropa)
2) Elige hasta 3 números de foto donde ESE producto se ve más claro: completo, grande, enfocado, de frente o de
   lado, sin manos ni objetos tapándolo. El mejor primero.
3) Rasgos físicos que lo distinguen de productos parecidos (forma, piezas, botones, tapa, material, color).
4) Búsquedas para encontrar EXACTAMENTE este modelo en AliExpress: 4 en inglés como títulos de AliExpress (3 a 7
   palabras con material, forma y uso, sin marcas) y 2 en español.
Responde SOLO JSON:
{{"producto": "nombre común en español, 2 a 5 palabras", "es_producto": true, "hogar": true, "marca": false,
  "frames": [n1, n2, n3], "rasgos": "...", "busquedas_en": ["...", "...", "...", "..."], "busquedas_es": ["...", "..."]}}
es_producto=false si el video no muestra un producto físico que se pueda comprar. marca=true si es de una marca
conocida (no genérico de fábrica)."""

PROMPT_CAJAS = """Estas {n} fotos son del mismo video y muestran este producto: {producto} ({rasgos}).
En CADA foto marca el rectángulo que encierra SOLO el producto completo (sin manos, sin fondo de sobra).
Coordenadas de 0 a 1 desde la esquina de arriba a la izquierda.
Responde SOLO JSON: {{"cajas": [{{"foto": 1, "x": 0.1, "y": 0.2, "ancho": 0.5, "alto": 0.4}}, ...]}}
Si en una foto no se ve el producto, no la incluyas."""

PROMPT_COMPARAR = """Las primeras fotos (REFERENCIA) son el producto que sale en un video: {producto}. Rasgos: {rasgos}.
Después vienen fotos de productos de AliExpress, cada una con su número.
Para cada número di si es:
- "mismo": el MISMO modelo de producto (misma forma, mismas piezas y mismo mecanismo). Puede ser de OTRO COLOR, otro
  tamaño, otra cantidad o venir en otro paquete: sigue siendo "mismo".
- "parecido": hace lo mismo pero el diseño es distinto (otra forma, otras piezas).
- "distinto": otro producto.
No adivines: si la foto de AliExpress no deja ver el producto, pon "parecido".
Responde SOLO JSON: {{"veredictos": [{{"n": 1, "es": "mismo|parecido|distinto", "por_que": "máx 12 palabras"}}, ...]}}"""

PROMPT_VIDEOS = """La primera foto (REFERENCIA) es este producto: {producto}. Rasgos: {rasgos}.
Después vienen portadas de videos de TikTok, cada una con su número.
Para cada número di si el video muestra:
- "mismo": el MISMO modelo de producto (el color o el tamaño pueden cambiar);
- "distinto": otro producto, o un modelo diferente aunque haga lo mismo;
- "no_se_ve": la portada no deja ver el producto (una cara, un texto, muy lejos).
Responde SOLO JSON: {{"veredictos": [{{"n": 1, "es": "mismo|distinto|no_se_ve"}}, ...]}}"""


def identificar(mp4, titulo=""):
    """Mira el video completo. Devuelve {producto, rasgos, busquedas_en, busquedas_es, recortes:[jpg], frames:[jpg]}."""
    fs = frames(mp4)
    if not fs:
        return None
    o = ver(PROMPT_ELEGIR.format(titulo=str(titulo or "")[:250]), [cuadricula(fs)])
    if not isinstance(o, dict) or not o.get("producto"):
        return None
    elegidos = []
    for n in o.get("frames") or []:
        try:
            i = int(n) - 1
        except Exception:
            continue
        if 0 <= i < len(fs) and fs[i] not in elegidos:
            elegidos.append(fs[i])
    elegidos = elegidos[:3] or [fs[len(fs) // 2]]
    recortes = []
    c = ver(PROMPT_CAJAS.format(n=len(elegidos), producto=o["producto"], rasgos=str(o.get("rasgos") or "")[:200]),
            [b for i, f in enumerate(elegidos) for b in (f"Foto {i + 1}:", f)], max_tokens=600)
    for caja in (c or {}).get("cajas") or [] if isinstance(c, dict) else []:
        try:
            i = int(caja.get("foto")) - 1
        except Exception:
            continue
        if 0 <= i < len(elegidos):
            r = recortar(elegidos[i], caja)
            if r:
                recortes.append(r)
    o["recortes"] = recortes or [_jpg(_img(f), 900) for f in elegidos[:2]]
    o["frames"] = elegidos
    return o


def _fichas(o):
    """Candidatos de AliExpress: por imagen con cada recorte + por texto con cada búsqueda. Los que salen en varias
    búsquedas suben (es la señal de que es el producto)."""
    import aliexpress
    from trabajador import producto_primero as pp
    cuenta, fichas = {}, {}

    def sumar(lista, peso):
        for f in (pp.ficha(x) for x in lista or []):
            if not f:
                continue
            fichas.setdefault(f["pid"], f)
            cuenta[f["pid"]] = cuenta.get(f["pid"], 0) + peso

    for r in o.get("recortes") or []:
        try:
            sumar(aliexpress.buscar_imagen(None, "CO", 20, imagen_bytes=r)[0], 2)
        except Exception:
            pass
    for q in list(o.get("busquedas_en") or [])[:4] + list(o.get("busquedas_es") or [])[:o.get("max_es", 2)]:
        try:
            sumar(aliexpress.buscar_texto(str(q)[:80], "CO", o.get("por_texto", 10))[0], 1)
        except Exception:
            pass
    orden = sorted(fichas.values(), key=lambda f: (-cuenta[f["pid"]], -(f.get("pedidos") or 0)))
    for f in orden:
        f["apariciones"] = cuenta[f["pid"]]
    return orden


def _comparar(o, vistos, imgs, modelo=None):
    refs = (o.get("recortes") or [])[:2]
    bloques = ["REFERENCIA (producto del video):"] + refs
    for i, b in enumerate(imgs, 1):
        bloques += [f"Producto {i} de AliExpress:", b]
    r = ver(PROMPT_COMPARAR.format(producto=o["producto"], rasgos=str(o.get("rasgos") or "")[:250]), bloques, modelo=modelo)
    out = {}
    for v in (r or {}).get("veredictos") or [] if isinstance(r, dict) else []:
        try:
            i = int(v.get("n")) - 1
        except Exception:
            continue
        if 0 <= i < len(vistos):
            out[i] = (str(v.get("es") or ""), str(v.get("por_que") or "")[:100])
    return out


def comparar(o, fichas):
    """Claude compara la referencia con las fotos de los candidatos. Devuelve [(ficha, veredicto, por_que)].
    16-dic (ahorro sin perder precisión): Haiku (20 veces más barato) descarta primero los que son CLARAMENTE otro
    producto; Sonnet decide el resto. Todo "mismo" lo confirma siempre Sonnet."""
    vistos, imgs = [], []
    for f in fichas:
        b = ia.bajar_imagen(f["img"])
        if not b:
            continue
        vistos.append(f)
        imgs.append(_jpg(_img(b), 512))
        if len(vistos) >= CANDIDATOS:
            break
    if not vistos:
        return []
    filtro = _comparar(o, vistos, imgs, modelo=ia.CLAUDE_BARATO[0]) if TRIAJE else {}
    quedan = [i for i in range(len(vistos)) if (filtro.get(i) or ("?",))[0] != "distinto"] if filtro else list(range(len(vistos)))
    fino = _comparar(o, [vistos[i] for i in quedan], [imgs[i] for i in quedan]) if quedan else {}
    out = []
    for k, i in enumerate(quedan):
        if k in fino:
            out.append((vistos[i], *fino[k]))
    for i, (es, pq) in filtro.items():
        if es == "distinto":
            out.append((vistos[i], es, pq))
    return out


def encontrar(mp4, titulo="", fx=None, cotizar=True, foto_extra=None):
    """Todo el método. Devuelve {"encontrado": bool, ...} con el producto visto y el proveedor (cotizado a Colombia).
    foto_extra: foto limpia del producto (la de TikTok Shop) que se suma a los recortes del video."""
    ULTIMO.clear()
    o = identificar(mp4, titulo)
    if not o:
        return {"encontrado": False, "motivo": "no pude ver el producto en el video"}
    if foto_extra:
        fe = ia.a_jpeg(foto_extra)
        if fe:
            o["recortes"] = [fe] + (o.get("recortes") or [])[:2]
    ULTIMO.update(producto=o["producto"], rasgos=o.get("rasgos"), busquedas=(o.get("busquedas_en") or []) + (o.get("busquedas_es") or []))
    base = {k: o.get(k) for k in ("producto", "rasgos", "busquedas_en", "busquedas_es", "es_producto", "hogar", "marca")}
    base["recorte"] = (o.get("recortes") or [None])[0]
    if o.get("es_producto") is False:
        return {**base, "encontrado": False, "motivo": "el video no vende un producto físico"}
    fichas = _fichas(o)
    ULTIMO["candidatos"] = len(fichas)
    if not fichas:
        return {**base, "encontrado": False, "motivo": "AliExpress no devolvió nada"}
    veredictos = comparar(o, fichas)
    ULTIMO["veredictos"] = [(f["nombre"][:50], es, pq) for f, es, pq in veredictos]
    # 15-dic: entre los del MISMO modelo, el más barato que ya tenga ventas (≥ 30 pedidos); si ninguno, el más vendido
    mismos = sorted([(f, pq) for f, es, pq in veredictos if es == "mismo"],
                    key=lambda x: ((x[0].get("pedidos") or 0) < 30, x[0].get("precio") or 999, -(x[0].get("pedidos") or 0)))
    if not mismos:
        parecidos = sum(1 for _, es, _ in veredictos if es == "parecido")
        return {**base, "encontrado": False,
                "motivo": f"revisé {len(veredictos)} de AliExpress: ninguno es el mismo modelo ({parecidos} parecidos)"}
    if not cotizar:
        f, pq = mismos[0]
        return {**base, "encontrado": True, "link": f["link"], "img": f["img"], "nombre": f["nombre"],
                "pedidos": f.get("pedidos"), "nota": f.get("nota"), "por_que": pq}
    buenos, motivo = _cotizar_mismos(o, mismos, fx)
    if not buenos:
        return {**base, "encontrado": False, "motivo": motivo}
    con_stock = [b for b in buenos if (b["stock"] or 0) >= MIN_STOCK]
    elegido = min(con_stock or buenos, key=lambda b: b["venta"])
    respaldo = [{k: b[k] for k in ("pid", "sku", "link", "costo", "stock", "pedidos")} for b in sorted(buenos, key=lambda b: b["venta"])
                if b is not elegido][:3]
    return {**base, "encontrado": True, **elegido, "respaldo": respaldo}


def _cotizar_mismos(o, mismos, fx, cuantos=6):
    """Cotiza a Colombia hasta `cuantos` del MISMO modelo. ([proveedores con costo, envío, stock...], motivo si ninguno sirve)."""
    import ae_principal
    import aliexpress
    motivo = "el mismo modelo existe pero no llega a Colombia"
    # 15-dic (Luis): "si se gastan las unidades de ese proveedor seguramente haya otros con más stock".
    # Se cotizan hasta 6 del MISMO modelo; gana el más barato con stock ≥ MIN_STOCK y los demás quedan de RESPALDO.
    buenos = []
    for f, pq in mismos[:cuantos]:
        try:
            det = aliexpress.detalle(f["pid"], "CO")
        except Exception:
            det = None
        sku = elegir_variante(o, ae_principal.variantes(det)) if det else None
        p, msg = ae_principal.cotizar(f["pid"], fx or {}, f["img"], f["nombre"], sku_elegido=sku, det=det)
        co = (p or {}).get("paises", {}).get("CO")
        if not co:
            motivo = f"el mismo modelo existe pero {msg or 'no llega a Colombia'}"
            continue
        buenos.append({"pid": f["pid"], "sku": p.get("sku"), "link": f["link"], "img": f["img"], "nombre": f["nombre"], "pedidos": f.get("pedidos"),
                       "nota": f.get("nota"), "por_que": pq, "stock": p.get("stock"), "costo": p["costo"],
                       "envio": co["envio"], "dias": co["dias"], "venta": co["venta"], "gana": co["gana1"],
                       "venta2": co["venta2"], "gana2": co["gana2"]})
    return buenos, motivo


PROMPT_BUSQUEDAS = """Producto de hogar: "{nombre}". Dame cómo se busca ESTE MISMO producto en AliExpress, para encontrar
otros vendedores del mismo modelo. Responde SOLO JSON: {{"es": ["2 a 4 búsquedas cortas en español"],
"en": ["3 o 4 búsquedas cortas en inglés, como lo nombran los vendedores chinos"]}}"""


def busquedas_de(nombre):
    """16-dic: antes era 1 búsqueda en español con el título de la tienda; ahora varias en español y en inglés."""
    try:
        o = ia.limpiar_json(ia._claude(ia.CLAUDE_BARATO[0], PROMPT_BUSQUEDAS.format(nombre=nombre[:120]), max_tokens=400))
    except Exception:
        o = None
    es = [nombre] + [str(x) for x in ((o or {}).get("es") or []) if x][:4]
    en = [str(x) for x in ((o or {}).get("en") or []) if x][:4]
    return list(dict.fromkeys(es)), en


def reemplazo(fotos, nombre, fx, excluir=(), respaldo=(), stock_actual=0):
    """16-dic (Luis): si el proveedor se queda sin stock o con poco, buscar OTRO vendedor del mismo producto para no perder
    ventas. "¿Estás seguro que no hay más proveedores con más stock?" → ahora:
      1) primero los proveedores de RESPALDO que guardó la validación (ya se sabe que son el mismo modelo);
      2) si no, búsqueda amplia: fotos + varias búsquedas en español y en inglés, y se cotizan hasta 12 del mismo modelo;
      3) gana el más barato con MIN_STOCK+ unidades; si nadie llega a MIN_STOCK, el que tenga MÁS stock, siempre que tenga
         más que el actual (mejor 40 que 8).
    Devuelve (proveedor, "") o (None, motivo con lo que revisó)."""
    fuera = {str(x) for x in excluir}
    o = {"producto": nombre, "rasgos": "", "recortes": [], "busquedas_en": [], "busquedas_es": [nombre]}
    revisados = []
    # 1) respaldos de la validación
    resp = [r for r in respaldo or [] if r.get("pid") and str(r["pid"]) not in fuera]
    if resp:
        mismos = [({"pid": str(r["pid"]), "link": r.get("link") or f"https://es.aliexpress.com/item/{r['pid']}.html",
                    "img": "", "nombre": nombre, "pedidos": r.get("pedidos")}, "respaldo guardado en la validación")
                  for r in resp]
        buenos, _ = _cotizar_mismos(o, mismos, fx, cuantos=len(mismos))
        revisados += buenos
        elegido = _elegir(buenos, stock_actual)
        if elegido and (elegido.get("stock") or 0) >= MIN_STOCK:
            return elegido, ""
    # 2) búsqueda amplia
    recortes = [r for r in (ia.a_jpeg(b) for b in fotos if b) if r][:2]
    if not recortes and not revisados:
        return None, "no pude bajar la foto del producto para buscarlo"
    es, en = busquedas_de(nombre)
    o.update(recortes=recortes, busquedas_es=es, busquedas_en=en, max_es=len(es), por_texto=20)
    fichas = [f for f in _fichas(o) if str(f.get("pid")) not in fuera
              and str(f.get("pid")) not in {str(b["pid"]) for b in revisados}]
    if fichas:
        ver_ = comparar(o, fichas)
        mismos = sorted([(f, pq) for f, es_, pq in ver_ if es_ == "mismo"],
                        key=lambda x: ((x[0].get("pedidos") or 0) < 30, x[0].get("precio") or 999, -(x[0].get("pedidos") or 0)))
        if mismos:
            buenos, _ = _cotizar_mismos(o, mismos, fx, cuantos=12)
            revisados += buenos
        resumen = f"revisé {len(ver_)} vendedores ({len(mismos)} del mismo modelo)"
    else:
        resumen = "AliExpress no mostró otros vendedores"
    elegido = _elegir(revisados, stock_actual)
    if elegido:
        return elegido, ""
    mejor = max((b.get("stock") or 0 for b in revisados), default=0)
    return None, (f"{resumen}; {len(revisados)} llegan a Colombia y el que más stock tiene ofrece {mejor} unidades "
                  f"(el actual tiene {stock_actual})" if revisados else f"{resumen}; ninguno llega a Colombia")


def _elegir(buenos, stock_actual=0):
    """El más barato con MIN_STOCK+; si ninguno, el de más stock si supera al actual; si no, None."""
    con = [b for b in buenos if (b.get("stock") or 0) >= MIN_STOCK]
    if con:
        return min(con, key=lambda b: b["venta"])
    mas = [b for b in buenos if (b.get("stock") or 0) > max(stock_actual or 0, 0)]
    if mas:
        b = max(mas, key=lambda b: b.get("stock") or 0)
        return {**b, "nota_stock": f"ninguno tenía {MIN_STOCK}+; elegí el de más stock ({b.get('stock')} vs {stock_actual})"}
    return None


PROMPT_VARIANTE = """En un video se vende este producto: {producto}. Rasgos: {rasgos}.
En AliExpress el mismo producto tiene estas variantes (número · nombre · precio USD):
{lista}
¿Cuál variante es la que vende UNA unidad igual a la del video? (el color da igual; si hay paquetes de varias
unidades, elige el de 1 unidad o el más chico que tenga sentido vender a una señora). Si ninguna sirve, n = 0.
Responde SOLO JSON: {{"n": 1}}"""


def elegir_variante(o, vs):
    """La variante del video (no la más cara: en una cinta era el paquete de 36 rollos). Devuelve sku_id o None."""
    if not vs:
        return None
    if len(vs) == 1:
        return vs[0][0]
    lista = "\n".join(f"{i} · {nom[:90]} · {precio}" for i, (_, precio, nom) in enumerate(vs[:40], 1))
    t = ia._claude(ia.CLAUDE_BARATO[0], PROMPT_VARIANTE.format(producto=o.get("producto"), rasgos=str(o.get("rasgos") or "")[:200],
                                                               lista=lista), max_tokens=100, diario=False)
    r = ia.limpiar_json(t) if t else None
    try:
        n = int((r or {}).get("n"))
    except Exception:
        return None
    return vs[n - 1][0] if 1 <= n <= len(vs[:40]) else None


def _mismos_videos(referencia, producto, rasgos, portadas, modelo=None):
    out = ["no_se_ve"] * len(portadas)
    for ini in range(0, len(portadas), 10):
        grupo = [(ini + k, b) for k, b in enumerate(portadas[ini:ini + 10]) if b]
        if not grupo:
            continue
        bloques = ["REFERENCIA:", referencia]
        for j, (_, b) in enumerate(grupo, 1):
            bloques += [f"Video {j}:", _jpg(_img(b), 400)]
        r = ver(PROMPT_VIDEOS.format(producto=producto, rasgos=str(rasgos or "")[:200]), bloques, max_tokens=800, modelo=modelo)
        for v in (r or {}).get("veredictos") or [] if isinstance(r, dict) else []:
            try:
                j = int(v.get("n")) - 1
            except Exception:
                continue
            if 0 <= j < len(grupo):
                out[grupo[j][0]] = str(v.get("es") or "no_se_ve")
    return out


def mismos_videos(referencia, producto, rasgos, portadas):
    """portadas: lista de JPG (o None). Devuelve lista "mismo|distinto|no_se_ve".
    16-dic: Haiku descarta primero los videos que son CLARAMENTE de otro producto; Sonnet revisa los demás. Un video
    solo queda como "mismo" si Sonnet lo confirma (la precisión no baja)."""
    if not referencia:
        return ["no_se_ve"] * len(portadas)
    if not TRIAJE:
        return _mismos_videos(referencia, producto, rasgos, portadas)
    rapido = _mismos_videos(referencia, producto, rasgos, portadas, modelo=ia.CLAUDE_BARATO[0])
    quedan = [i for i, e in enumerate(rapido) if e != "distinto" and portadas[i]]
    out = ["distinto" if e == "distinto" else "no_se_ve" for e in rapido]
    if quedan:
        for i, e in zip(quedan, _mismos_videos(referencia, producto, rasgos, [portadas[i] for i in quedan])):
            out[i] = e
    return out


if __name__ == "__main__":  # prueba en el servidor: python motor/ojos.py URL_DE_TIKTOK [URL ...]
    import time
    import tiktok
    try:
        import radar
        fx = radar.tasas()
    except Exception:
        fx = {}
    for url in sys.argv[1:]:
        t = time.time()
        print(f"\n== {url}", flush=True)
        mp4 = tiktok.bajar_mp4(url)
        if not mp4:
            print("  no pude bajar el video", flush=True)
            continue
        r = encontrar(mp4, "", fx)
        print(f"  producto visto: {ULTIMO.get('producto')} · rasgos: {str(ULTIMO.get('rasgos'))[:120]}", flush=True)
        print(f"  búsquedas: {ULTIMO.get('busquedas')}", flush=True)
        print(f"  candidatos de AliExpress: {ULTIMO.get('candidatos')}", flush=True)
        for nombre, es, pq in ULTIMO.get("veredictos") or []:
            print(f"   - {es:9} {nombre} · {pq}", flush=True)
        if r.get("encontrado"):
            print(f"  ✅ PROVEEDOR: {r['nombre'][:70]} · {r.get('pedidos')} pedidos · {r['link']}", flush=True)
            if r.get("venta"):
                print(f"     costo {r['costo']} USD · envío {r['envio']} · {r['dias']} días · venta {r['venta']:,} COP · gana {r['gana']:,}", flush=True)
        else:
            print(f"  ❌ {r.get('motivo')}", flush=True)
        print(f"  ({time.time() - t:.0f} s · gasto Claude del mes: {ia.gasto_mes()} USD)", flush=True)
