"""AliExpress como PROVEEDOR PRINCIPAL (Blueprint 2.1/3.1 y decisión de Luis, 9-dic). CJ queda de respaldo.

Busca el MISMO producto del video en AliExpress (por la imagen y por palabras), lo verifica igual que siempre
(la IA elige mirando el video completo y 2 modelos confirman detalle por detalle) y lo cotiza en los 9 países
con la misma fórmula de precios que CJ, para que el panel, la tienda y la calificación no cambien.
"""
import time

import aliexpress
import ae_colombia
import radar

MAX_DIAS = 35          # igual que CJ
MAX_ENVIO = 12         # USD, igual que CJ
MIN_PAISES = radar.MIN_PAISES  # 14-dic: solo Colombia (radar.PAISES); antes 3 de 9
COSTO_MAX = 60         # USD: más caro ya es ticket alto (otra línea)


def _skus(det):
    skus = aliexpress._primero(det, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    out = []
    for s in skus if isinstance(skus, list) else []:
        # Precio REAL de compra (15-dic): el de hoy, salvo descuento de bienvenida u oferta relámpago (ae_colombia.precio_real)
        precio = ae_colombia.precio_real(s)
        stock = s.get("sku_available_stock")
        if precio and not (stock is not None and int(ae_colombia._num(stock) or 0) <= 0):
            out.append((str(s.get("sku_id")), precio))
    return out


def stock_de(det, sku):
    """Unidades disponibles de la variante (None si AliExpress no lo dice)."""
    skus = aliexpress._primero(det, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    for s in skus if isinstance(skus, list) else []:
        if str(s.get("sku_id")) == str(sku):
            n = ae_colombia._num(s.get("sku_available_stock"))
            return int(n) if n is not None else None
    return None


def variantes(det):
    """[(sku_id, precio, "nombre de la variante")] para que la IA elija la que corresponde al video."""
    skus = aliexpress._primero(det, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    precios = dict(_skus(det))
    out = []
    for s in skus if isinstance(skus, list) else []:
        sid = str(s.get("sku_id"))
        if sid not in precios:
            continue
        props = (s.get("ae_sku_property_dtos") or {}).get("ae_sku_property_d_t_o") or []
        nom = " · ".join(f"{a.get('sku_property_name') or ''}: {a.get('property_value_definition_name') or a.get('sku_property_value') or ''}"
                         for a in props if isinstance(a, dict))
        out.append((sid, precios[sid], nom.strip() or "única"))
    return out


def _fotos(det, img, n=4):
    base = aliexpress._primero(det, "ae_multimedia_info_dto", "multimedia_info") or {}
    urls = str(aliexpress._primero(base, "image_urls") or "").split(";")
    return [u for u in [img] + urls if u and u.startswith("http")][:n]


def _ventas(det):
    v = aliexpress._primero(det, "order_count", "orders", "sale_count", "lastest_volume")
    return int(ae_colombia._num(v) or 0)


def cotizar(pid, fx, img="", nombre="", sku_elegido=None, det=None):
    """Mismo formato que radar.cotizar. (p, None) o (None, motivo en palabras simples).
    sku_elegido (15-dic): la variante que corresponde al video (la elige la IA); si no, la más cara."""
    det = det or aliexpress.detalle(pid, "CO")
    skus = _skus(det)
    if not skus:
        return None, "AliExpress no muestra una variante con precio y existencias"
    precios = sorted({round(x[1], 2) for x in skus})
    sku, costo = max(skus, key=lambda x: x[1])  # costo conservador: la variante más cara (como en CJ)
    elegida = next((x for x in skus if x[0] == str(sku_elegido)), None) if sku_elegido else None
    if elegida:
        # 15-dic: la "más cara" de una cinta era el paquete de 36 rollos (43 USD → venta 296.900 COP)
        sku, costo = elegida
    if costo > COSTO_MAX:
        return None, f"cuesta {costo} USD (más de {COSTO_MAX}: es ticket alto)"
    p = {"pid": str(pid), "sku": sku, "costo": costo, "precio": precios[0], "nombre": nombre, "img": img,
         "imgs": _fotos(det, img), "tiendas": _ventas(det), "paises": {}, "sin_envio": [], "proveedor": "AliExpress",
         "link": f"https://es.aliexpress.com/item/{pid}.html", "stock": stock_de(det, sku)}
    promos = [ae_colombia._num(x.get("offer_sale_price")) for x in (aliexpress._primero(det, "ae_item_sku_info_d_t_o") or [])
              if isinstance(x, dict)] if isinstance(aliexpress._primero(det, "ae_item_sku_info_d_t_o"), list) else []
    promos = [x for x in promos if x]
    if promos and min(promos) < costo * 0.8:
        p["aviso_promo"] = (f"AliExpress muestra hoy una promoción desde {min(promos)} USD, pero se calculó con el precio normal "
                            f"({costo} USD) porque las promociones y el descuento de nuevo comprador se acaban")
    if len(precios) > 1:
        p["rango_costo"] = (f"{precios[0]}-{precios[-1]} USD ({len(skus)} variantes; "
                            + ("se usa la del video)" if elegida else "se usa la más cara)"))
        if precios[-1] >= 3 * precios[0] and not elegida:
            p["alerta_costo"] = (f"Las variantes cuestan entre {precios[0]} y {precios[-1]} USD: revisa en AliExpress cuál "
                                 "es la del video antes de publicar")
    for cc, (nom, cur) in radar.PAISES.items():
        env, raw = aliexpress.envio(pid, sku, cc)
        time.sleep(0.8)
        if not env or env[0] > MAX_ENVIO or env[1] > MAX_DIAS:
            p["sin_envio"].append(cc)  # México ya no es obligatorio (Luis, 10-dic): cuenta cuántos países sirven
            continue
        tasa = 1 if cur == "USD" else fx.get(cur)
        if not tasa:
            continue
        envio, dias = env[0], env[1]
        c1, c2 = costo + envio, 2 * (costo + envio)
        gan = max(14, c1 * 0.8)
        v1 = radar.redondear((c1 + gan) / 0.96 * tasa, cur)
        v2 = radar.redondear(max((c1 + gan) / 0.96 * 1.5, (c2 + gan) / 0.96) * tasa, cur)
        p["paises"][cc] = {"nom": nom, "cur": cur, "envio": envio, "dias": f"{max(1, dias - 5)}-{dias}", "venta": v1, "venta2": v2,
                           "gana1": round(v1 - c1 * tasa), "gana2": round(v2 - c2 * tasa), "servicio": env[2]}
    if len(p["paises"]) < MIN_PAISES:
        return None, (f"solo se puede vender en {len(p['paises'])} país(es) "
                      f"({', '.join(x['nom'] for x in p['paises'].values()) or 'ninguno'}); el mínimo es {MIN_PAISES} "
                      f"con envío ≤{MAX_ENVIO} USD y ≤{MAX_DIAS} días")
    return p, None


def consultas_texto(info):
    """Varias formas de buscar el mismo producto: las palabras en inglés, el nombre en español y una versión corta."""
    en = [q for q in (info.get("en") or []) if q][:2]
    qs = en + [info.get("es") or ""] + ([" ".join(en[0].split()[:3])] if en else [])
    out = []
    for q in qs:
        q = " ".join(str(q).split())
        if q and q.lower() not in [x.lower() for x in out]:
            out.append(q)
    return out[:4]


def recortes(caps, info, ia_mod=None):
    """El producto recortado de 2 fotogramas (se guarda en info para reutilizarlo en la comparación)."""
    if "recortes" in info:
        return info["recortes"]
    if ia_mod is None:
        try:
            import ia as ia_mod
        except Exception:
            info["recortes"] = []
            return []
    nombre = info.get("es") or info.get("en") or info.get("rasgos") or ""
    out = []
    for img in (caps or [])[1:3]:
        try:
            r = ia_mod.recortar_producto(img, nombre)
        except Exception:
            r = None
        if r:
            out.append(r)
    info["recortes"] = out
    return out


def por_imagen_web(img):
    """Búsqueda inversa por imagen GRATIS (Yandex, vía PicImageSearch) con el producto recortado. De lo que encuentra
    se quedan solo las páginas de producto de AliExpress (y de CJ): Yandex indexa millones de fichas de AliExpress con
    su foto, y encuentra el mismo producto aunque la búsqueda por imagen de la API de AliExpress no lo devuelva."""
    import asyncio
    import re

    async def _todo():
        from PicImageSearch import Network, Yandex
        async with Network(timeout=40) as c:
            r = await Yandex(client=c).search(file=img)
        return list(getattr(r, "raw", []) or [])
    try:
        items = asyncio.run(_todo())
    except Exception:
        return []
    out, vistos = [], set()
    for it in items:
        url = str(getattr(it, "url", "") or "")
        m = re.search(r"aliexpress\.[a-z.]+/item/(?:[^/]*?)(\d{10,})", url)
        if not m or m.group(1) in vistos:
            continue
        vistos.add(m.group(1))
        img_u = str(getattr(it, "thumbnail", "") or "")
        img_u = ("https:" + img_u) if img_u.startswith("//") else img_u
        if img_u.startswith("http"):
            out.append({"itemId": m.group(1), "itemMainPic": img_u, "title": str(getattr(it, "title", "") or "")})
    return out[:15]


def candidatos(caps, url_portada, info, n=60):
    """Hasta 40 productos de AliExpress: por los fotogramas del video donde se ve el producto (no la portada, que
    trae personas y textos) y por varias búsquedas de texto. Cada uno anota de dónde salió."""
    out, vistos = [], set()
    listas = []
    rec = recortes(caps, info)
    for k, img in enumerate(rec):  # primero el producto SOLO, sin manos ni fondo: es lo que más encuentra
        listas.append((f"producto recortado {k + 1}", aliexpress.buscar_imagen(None, "MX", 20, imagen_bytes=img)[0]))
    if rec:  # Yandex (gratis) con el recorte: fichas de AliExpress que la API no devolvió
        listas.append(("Yandex por imagen", por_imagen_web(rec[0])))
        if "busquedas_foto" not in info:
            try:
                import ia as _ia
                info["busquedas_foto"] = _ia.busquedas_desde_foto(rec[0], info.get("es") or "")
            except Exception:
                info["busquedas_foto"] = []
        for q in info.get("busquedas_foto") or []:  # títulos al estilo AliExpress escritos mirando el producto
            listas.append((f"texto (foto) '{q}'", aliexpress.buscar_texto(q, "MX", 20)[0]))
    for k, img in enumerate((caps or [])[1:3]):  # fotogramas del 35% y 55%: suele verse el producto en uso
        listas.append((f"fotograma {k + 1}", aliexpress.buscar_imagen(None, "MX", 20, imagen_bytes=img)[0]))
    if not caps and url_portada:
        listas.append(("portada", aliexpress.buscar_imagen(url_portada, "MX", 20)[0]))
    for q in consultas_texto(info):
        listas.append((f"texto '{q}'", aliexpress.buscar_texto(q, "MX", 20)[0]))
    for origen, lista in listas:
        for x in lista or []:
            c = ae_colombia._normal(x)
            if c and c["pid"] not in vistos:
                vistos.add(c["pid"])
                out.append({**c, "origen": origen})
    return out[:n]


def ordenar_por_parecido(caps, cands, url=None):
    """CLIP (memoria visual, gratis, en el servidor) ordena los candidatos por parecido con el video.
    Si no responde, quedan en el orden de AliExpress."""
    import base64
    import os
    import requests
    if not caps or not cands:
        return cands
    try:
        r = requests.post((url or os.environ.get("MEMORIA_URL", "http://memoria:8400")) + "/comparar", timeout=240,
                          json={"fotos_video": [base64.b64encode(c).decode() for c in caps[:4]], "candidatos": [c["img"] for c in cands]})
        ps = r.json().get("parecido") if r.status_code == 200 else None
    except Exception:
        ps = None
    if not ps or len(ps) != len(cands):
        return cands
    for c, p in zip(cands, ps):
        c["clip"] = p
    return sorted(cands, key=lambda c: -(c.get("clip") or 0))


def resumen(cands, k=3):
    return " · ".join(f"{c['nombre'][:40]} ({c['clip']:.0%})" if c.get("clip") is not None else c["nombre"][:40] for c in cands[:k])


ULTIMOS = []  # candidatos de la última búsqueda, ya ordenados por parecido (los usa el plan B de videos con IA)


def buscar(mp4, caps, url_portada, info, fx, ia, log=print):
    """(p, prueba) con el mismo producto del video cotizado en 9 países, o (None, por qué no)."""
    global ULTIMOS
    if not (aliexpress.APP_KEY and aliexpress.APP_SECRET):
        return None, "AliExpress no está conectado en este equipo"
    cands = candidatos(caps, url_portada, info)
    cands = ordenar_por_parecido((info.get("recortes") or []) + list(caps or []), cands)  # recortes primero: CLIP compara el producto, no el fondo
    ULTIMOS = cands
    log(f"  AliExpress (proveedor principal): {len(cands)} candidatos · más parecidos: {resumen(cands)}")
    if not cands:
        return None, f"AliExpress no devolvió productos para {', '.join(consultas_texto(info))} ni para los fotogramas del video"
    sin_ia, motivo = False, ""
    for i in range(0, min(len(cands), 18), 6):  # Gemini compara los 18 más parecidos (gratis; antes 12)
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
        p, motivo = cotizar(grupo[k]["pid"], fx, grupo[k]["img"], grupo[k]["nombre"])
        if p:
            return {**p, "prueba": prueba}, prueba
        motivo = f"es el mismo producto, pero {motivo}: {grupo[k]['link']}"
    if motivo:
        return None, motivo
    if sin_ia:
        return None, "las IA no respondieron para comparar (no significa que no exista)"
    return None, (f"revisé {len(cands)} productos de AliExpress y ninguno es exactamente el del video. "
                  f"Los más parecidos: {resumen(cands)}")
