"""Encontrar el video del MISMO producto de AliExpress (Luis, 14-dic).

"Mejora al cien el cómo se busca para que sea el mismo. Busca en TikTok Shop porque probablemente ya haya un video
de ese producto, cualquier formato, pero si es UGC mucho mejor."

Antes se buscaba en TikTok con la palabra del tipo de producto ("zapatero") y llegaban videos de productos parecidos
(7 de 8 no eran el mismo). Ahora, por cada producto de AliExpress:

 1. La IA MIRA la foto del producto y escribe cómo lo buscaría alguien: en inglés (TikTok Shop) y en español (TikTok).
 2. TIKTOK SHOP: busca el producto en la tienda de TikTok (México y EE.UU.), compara las fotos de los productos de la
    tienda con la foto de AliExpress y, si es el mismo (casi siempre es la misma fábrica), trae los videos de las
    creadoras que lo venden con el carrito (UGC de afiliadas). Esos son del mismo producto casi seguro.
    Los de EE.UU. suelen estar en inglés: solo se usan si no hablan (música y texto) o si hablan en español.
 3. TIKTOK normal: busca con las frases en español y solo deja los videos cuya PORTADA muestra el mismo producto
    (la IA compara la portada con la foto de AliExpress antes de mandarlo a validar).
 4. Ordena: primero UGC de TikTok Shop confirmado, después portadas iguales; dentro, más vistas por día.

Todo con ScrapeCreators (1 crédito por consulta). Sin SCRAPECREATORS_KEY solo hace el paso 3 con las fuentes gratis.
"""
import base64
import os
import re
import sys
import time
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

API = "https://api.scrapecreators.com"
REGIONES_SHOP = ("MX", "US")
MAX_TIENDA = 8           # productos de TikTok Shop que se comparan por búsqueda
MAX_IGUALES = 2          # productos de TikTok Shop iguales de los que se traen videos
MAX_TRANSCRIPCIONES = 4  # videos en EE.UU. a los que se les revisa el idioma (1 crédito cada uno)
# Un video del MISMO producto vale oro: se aceptan más viejos y con menos vistas que en la búsqueda general
MAX_DIAS_MISMO = 180
MIN_VISTAS_MISMO = 1000

DETALLE = {}  # qué pasó en la última búsqueda (para el diagnóstico)


def _anota(k, n=1):
    DETALLE[k] = DETALLE.get(k, 0) + n


def llave():
    return os.environ.get("SCRAPECREATORS_KEY", "").strip()


AVISO_CREDITOS = 300   # avisar a Luis por Telegram cuando queden menos créditos (una vez al día)


def vigilar_creditos(d):
    """ScrapeCreators devuelve credits_remaining en cada respuesta: si quedan pocos, aviso a Luis (1 vez al día)."""
    try:
        quedan = int((d or {}).get("credits_remaining"))
    except (TypeError, ValueError):
        return
    DETALLE["créditos que quedan"] = quedan
    import presupuesto
    presupuesto.queda("scrapecreators", quedan)
    if quedan >= AVISO_CREDITOS:
        return
    marca = Path(os.environ.get("MEDIOS_DIR", "/tmp")) / ".aviso_creditos_sc"
    try:
        if marca.exists() and time.time() - marca.stat().st_mtime < 86400:
            return
        marca.write_text(str(quedan))
        from trabajador import avisar
        avisar.enviar(f"⚠️ ScrapeCreators: quedan {quedan} créditos (cada búsqueda gasta unos 100). Recarga en "
                      "ScrapeCreators → Billing para que la búsqueda de videos no se quede sin la fuente principal.")
    except Exception:
        pass


FALLA = {"ultima": ""}  # 16-dic: por qué falló la última llamada (para pasar al repuesto de Apify)


def _pedir(ruta, **params):
    """16-dic (Luis, "que sea fuerte"): hasta 3 intentos con espera. Sin créditos o llave inválida no se reintenta.
    Devuelve {} si no se pudo: quien llama pasa al repuesto (motor/apify_tiktok.py)."""
    FALLA["ultima"] = ""
    if not llave():
        FALLA["ultima"] = "sin SCRAPECREATORS_KEY"
        return {}
    for intento in range(3):
        try:
            r = requests.get(API + ruta, headers={"x-api-key": llave()}, params=params, timeout=60)
            _anota("créditos usados")
            if r.status_code == 200:
                d = r.json()
                vigilar_creditos(d)
                return d if isinstance(d, dict) else {}
            FALLA["ultima"] = f"ScrapeCreators respondió {r.status_code}"
            if r.status_code in (401, 402, 403):  # sin créditos o llave: reintentar no sirve
                return {}
        except Exception as e:
            FALLA["ultima"] = f"ScrapeCreators no respondió: {str(e)[:60]}"
        if intento < 2:
            time.sleep(5 * (intento + 1))
    return {}


def _url_img(o):
    if isinstance(o, dict):
        return (o.get("url_list") or [None])[0] or o.get("url")
    if isinstance(o, list) and o:
        return _url_img(o[0])
    return o if isinstance(o, str) else None


# ---------- 1. Cómo buscarlo ----------
PROMPT_CONSULTAS = """Esta foto es de un producto de AliExpress ({nombre}).
Escribe cómo lo buscaría una persona para encontrar videos de ESTE MISMO producto:
- "en": 2 búsquedas en inglés como el título de TikTok Shop (3 a 6 palabras, rasgos visibles, sin marcas).
- "es": 3 búsquedas en español como lo diría una señora latina en TikTok (2 a 5 palabras, el nombre común del
  producto + su rasgo más llamativo; ej. "zapatero colgante debajo del estante").
Responde SOLO JSON {{"en": ["...", "..."], "es": ["...", "...", "..."]}}."""


def consultas(img, nombre):
    import ia
    if img:
        partes = [{"text": PROMPT_CONSULTAS.format(nombre=str(nombre)[:100])},
                  {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]
        for m in ia.turno(ia.GEMINI_VISION):
            o = ia.limpiar_json(ia._gemini(m, partes))
            if isinstance(o, dict) and o.get("es"):
                return {"en": [str(x)[:70] for x in o.get("en") or []][:2], "es": [str(x)[:60] for x in o["es"]][:3]}
    o = ia.texto(PROMPT_CONSULTAS.replace("Esta foto es de", "Este es").format(nombre=str(nombre)[:100]))
    if isinstance(o, dict) and o.get("es"):
        return {"en": [str(x)[:70] for x in o.get("en") or []][:2], "es": [str(x)[:60] for x in o["es"]][:3]}
    corto = " ".join(re.findall(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]{3,}", str(nombre))[:5])
    return {"en": [], "es": [corto] if corto else []}


# ---------- 2. ¿Es el mismo producto? (varias fotos en una sola pregunta) ----------
PROMPT_MISMOS = """La imagen 1 es la foto de un producto del proveedor. Las imágenes 2 a {n} son {que}.
¿En cuáles se ve EXACTAMENTE el mismo producto (misma forma, mismo diseño, mismos detalles; puede verse en uso, de
otro ángulo, con otra luz o en otro color)? Un producto que solo hace lo mismo pero se ve distinto NO cuenta.
Responde SOLO JSON {{"iguales": [números de imagen], "probables": [números de imagen]}}."""


def mismos(img_prov, imgs, que="portadas de videos de TikTok", prompt=None):
    """Índices (0..) de imgs que muestran el mismo producto → {i: 'igual'|'probable'}. Si la IA no responde, {}."""
    import ia
    validas = [(i, b) for i, b in enumerate(imgs) if b]
    if not img_prov or not validas:
        return {}
    out = {}
    if len(validas) > 8:  # la IA gratis tiene cupo: el comparador propio deja las 8 que más se parecen
        import clip_memoria
        ps = clip_memoria.parecido(img_prov, [b for _, b in validas])
        if ps:
            validas = [v for _, v in sorted(zip(ps, validas), key=lambda x: -(x[0] or 0))][:8]
    for k in range(0, len(validas), 8):
        grupo = validas[k:k + 8]
        partes = [{"text": (prompt or PROMPT_MISMOS).format(n=len(grupo) + 1, que=que)},
                  {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img_prov).decode()}}]
        partes += [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}} for _, b in grupo]
        o = None
        for m in ia.turno(ia.GEMINI_VISION):
            o = ia.limpiar_json(ia._gemini(m, partes))
            if isinstance(o, dict) and ("iguales" in o or "probables" in o):
                break
            o = None
        if o is None:
            o = ia.ver_pagando((prompt or PROMPT_MISMOS).format(n=len(grupo) + 1, que=que), [img_prov] + [b for _, b in grupo])
            o = o if isinstance(o, dict) and ("iguales" in o or "probables" in o) else None
        if o is None:  # sin IA de visión: el comparador propio, que solo dice "se parece". Una por una con la IA tardaba minutos y se caía
            import clip_memoria
            DETALLE["fotos sin IA"] = DETALLE.get("fotos sin IA", 0) + 1
            for (i, _), s in zip(grupo, clip_memoria.parecido(img_prov, [b for _, b in grupo]) or []):
                if (s or 0) >= clip_memoria.PARECE:
                    out[i] = "probable"
            continue
        for tipo, lista in (("probable", o.get("probables")), ("igual", o.get("iguales"))):
            for x in lista or []:
                try:
                    j = int(x) - 2
                except (TypeError, ValueError):
                    continue
                if 0 <= j < len(grupo):
                    out[grupo[j][0]] = tipo
    return out


# ---------- 3. TikTok Shop ----------
def _precio(p):
    """Precio de venta en TikTok Shop (moneda de la región); 0 si no viene."""
    info = p.get("product_price_info") or p.get("price_info") or {}
    for x in (info.get("sale_price_decimal"), info.get("sale_price_format"), info.get("min_price"), p.get("price"),
              p.get("sale_price"), p.get("min_price")):
        m = re.search(r"\d+(?:[.,]\d+)?", str(x or ""))
        if m:
            try:
                return float(m.group(0).replace(",", "."))
            except ValueError:
                pass
    return 0.0


def shop_buscar(q, region):
    d = _pedir("/v1/tiktok/shop/search", query=q, region=region)
    out = []
    for p in d.get("products") or []:
        url = ((p.get("seo_url") or {}).get("canonical_url") or p.get("url") or "")
        if not url and p.get("product_id"):
            url = f"https://www.tiktok.com/shop/pdp/{p['product_id']}"
        img = _url_img(p.get("image") or p.get("cover") or p.get("images"))
        if url and img:
            out.append({"id": str(p.get("product_id") or url), "titulo": str(p.get("title") or ""), "url": url, "img": img,
                        "precio": _precio(p),
                        "vendidos": int(re.sub(r"\D", "", str((p.get("sold_info") or {}).get("sold_count") or 0)) or 0),
                        "region": region})
    return out


def _video_shop(x, region):
    vid = str(x.get("item_id") or x.get("id") or "")
    url = str(x.get("url") or "")
    autor = (re.search(r"@([^/]+)/", url) or [None, x.get("author_id") or ""])[1]
    if not vid or not autor:
        return None
    return {"id": vid, "video_id": vid, "title": str(x.get("title") or ""), "url": url or f"https://www.tiktok.com/@{autor}/video/{vid}",
            "create_time": int(float(x.get("upload_time") or 0)), "play_count": int(float(x.get("play_count") or 0)),
            "digg_count": int(float(x.get("like_count") or 0)), "share_count": 0, "comment_count": 0,
            "cover": x.get("cover_image_url") or "", "region": region,
            "author": {"unique_id": str(autor), "nickname": str(x.get("author_name") or "")},
            "fuente": "tiktok shop", "ugc_shop": True, "mismo": "igual"}


def shop_videos(url, region):
    # 18-dic: sin get_related_videos=true la API NO trae los videos de afiliadas (el ensayo de México dio 0 por esto).
    # Ojo: ese endpoint solo soporta productos de TikTok Shop de EE. UU.
    d = _pedir("/v1/tiktok/product", url=url, region=region, get_related_videos="true")
    if not d and region != "US":
        d = _pedir("/v1/tiktok/product", url=url, region="US", get_related_videos="true")
    return [v for v in (_video_shop(x, region) for x in d.get("related_videos") or []) if v]


def idioma_ok(v):
    """True si el video no habla (música y texto) o habla en español. Solo para los de EE.UU. (1 crédito)."""
    from trabajador import descubrir
    d = _pedir("/v1/tiktok/video/transcript", url=v["url"], language="es")
    t = " " + str(d.get("transcript") or d.get("text") or "").lower() + " "
    t = re.sub(r"webvtt|\d\d:\d\d[:.\d]*\s*-->\s*[\d:.]+", " ", t)
    if len(re.findall(r"[a-záéíóúñ]{2,}", t)) < 8:
        return True  # no habla: sirve con nuestros textos en español
    return len(descubrir._ES.findall(t)) >= len(descubrir._EN.findall(t))


def de_tiktok_shop(img_ae, qs_en, qs_es, vistos):
    if not llave():
        return []
    import ia
    tienda = []
    for region in REGIONES_SHOP:
        for q in (qs_es[:1] if region == "MX" else []) + qs_en[:2]:
            for p in shop_buscar(q, region)[:MAX_TIENDA]:
                if p["id"] not in {t["id"] for t in tienda}:
                    tienda.append(p)
        if len(tienda) >= MAX_TIENDA:
            break
    _anota("productos en TikTok Shop", len(tienda))
    if not tienda:
        return []
    iguales = mismos(img_ae, [ia.bajar_imagen(p["img"]) for p in tienda], "fotos de productos de TikTok Shop")
    elegidos = sorted([(0 if t == "igual" else 1, -tienda[i]["vendidos"], i) for i, t in iguales.items()])[:MAX_IGUALES]
    _anota("iguales en TikTok Shop", len(elegidos))
    videos, revisados = [], 0
    for _, _, i in elegidos:
        p = tienda[i]
        for v in shop_videos(p["url"], p["region"]):
            if v["video_id"] in vistos or v["video_id"] in {x["video_id"] for x in videos}:
                continue
            v["shop_producto"] = p["url"]
            videos.append(v)
    videos.sort(key=lambda v: -v["play_count"])
    out = []
    for v in videos:
        if v["region"] == "US":
            if revisados >= MAX_TRANSCRIPCIONES:
                continue
            revisados += 1
            if not idioma_ok(v):
                _anota("TikTok Shop: habla en inglés")
                continue
        out.append(v)
    _anota("videos de TikTok Shop", len(out))
    return out


# ---------- 4. TikTok normal, filtrado por portada ----------
def de_tiktok(img_ae, qs_es, vistos):
    from trabajador import descubrir
    import ia
    cands, ids = [], set()
    for q in qs_es[:3]:
        for v in descubrir.buscar(q):
            vid = str(v.get("video_id") or v.get("id") or "")
            if vid and vid not in ids and vid not in vistos:
                ids.add(vid)
                cands.append(v)
    _anota("videos de TikTok por frase", len(cands))
    pre = [v for v in cands if _basico(v)]
    pre.sort(key=lambda v: -int(v.get("play_count") or 0))
    pre = pre[:16]
    veredicto = mismos(img_ae, [ia.bajar_imagen(v.get("cover")) if v.get("cover") else None for v in pre])
    out = [{**v, "mismo": veredicto[i]} for i, v in enumerate(pre) if i in veredicto]
    _anota("portada del mismo producto", len(out))
    _anota("portada de otro producto", len(pre) - len(out))
    return out


def _basico(v, ahora=None):
    from trabajador import descubrir, producto_primero as pp
    ahora = ahora or time.time()
    t, vistas = int(v.get("create_time") or 0), int(v.get("play_count") or 0)
    if not t or vistas < MIN_VISTAS_MISMO or (ahora - t) / 86400 > MAX_DIAS_MISMO:
        _anota("viejo o pocas vistas")
        return False
    if v.get("region") != "US" and not descubrir.en_espanol(v):
        _anota("no está en español")
        return False
    if pp.es_negocio(v):
        _anota("negocio o artesanía")
        return False
    return True


def ordenar(videos, ahora=None):
    from trabajador import producto_primero as pp
    ahora = ahora or time.time()

    def clave(v):
        dias = max(1.0, (ahora - int(v.get("create_time") or ahora)) / 86400)
        ugc = bool(v.get("ugc_shop")) or pp.es_ugc_shop(v)
        return (v.get("mismo") == "igual", ugc, int(v.get("play_count") or 0) / dias)
    return sorted(videos, key=clave, reverse=True)


def videos_del_producto(prod, vistos, n=3):
    """Los n mejores videos que muestran ESTE producto de AliExpress (puede ser lista vacía)."""
    import ia
    img = ia.bajar_imagen(prod["img"])
    qs = consultas(img, prod["nombre"])
    print(f"    buscar como: {qs}", flush=True)
    vs = de_tiktok_shop(img, qs.get("en") or [], qs.get("es") or [], vistos)
    vs = [v for v in vs if _basico(v)] if vs else []
    if len(vs) < n:
        vs += [v for v in de_tiktok(img, qs.get("es") or [], vistos) if v["video_id"] not in {x["video_id"] for x in vs}]
    return ordenar(vs)[:n], qs


# ---------- Por GRUPO (Luis, 14-dic): muchos productos novedosos de un tipo, un solo montón de videos ----------
# "Agrupa muchos que traigan una mejora, que solucionen un problema, que traigan algo nuevo al mercado: esos son a los
# que más videos les hacen. Les buscas videos, mínimo uno; si tiene más, mucho mejor. Validas que no esté en Instagram
# y listo: 4 o 5 al día con gran facilidad."
# Se busca UNA vez por tipo de producto (TikTok + TikTok Shop) y la IA reparte los videos entre los productos de
# AliExpress del grupo comparando fotos. Así se prueban muchos productos sin gastar créditos por cada uno.
PROMPT_PARES = """Las imágenes P1 a P{k} son fotos de productos de un proveedor. Las imágenes V1 a V{m} son {que}.
Para cada V que muestre EXACTAMENTE uno de los productos P (misma forma, mismo diseño, mismos detalles; puede verse en
uso, de otro ángulo, con otra luz o en otro color), di cuál. Un producto que solo hace lo mismo pero se ve distinto NO
cuenta. Las imágenes van en orden: primero P1..P{k}, después V1..V{m}.
Responde SOLO JSON {{"pares": [{{"v": número de V, "p": número de P, "seguro": true o false}}]}}."""


def emparejar(provs, objetivos, que="portadas de videos de TikTok"):
    """provs: fotos de AliExpress; objetivos: portadas o fotos de TikTok Shop. → {j_objetivo: (i_prov, 'igual'|'probable')}"""
    import ia
    P = [(i, b) for i, b in enumerate(provs) if b]
    O = [(j, b) for j, b in enumerate(objetivos) if b]
    out = {}
    if not P or not O:
        return out
    b64 = lambda b: {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}}
    for a in range(0, len(P), 4):
        ps = P[a:a + 4]
        for c in range(0, len(O), 8):
            os_ = [x for x in O[c:c + 8] if x[0] not in out]
            if not os_:
                continue
            partes = [{"text": PROMPT_PARES.format(k=len(ps), m=len(os_), que=que)}] + [b64(b) for _, b in ps] + [b64(b) for _, b in os_]
            o = None
            for mdl in ia.GEMINI_VISION:
                o = ia.limpiar_json(ia._gemini(mdl, partes))
                if isinstance(o, dict) and isinstance(o.get("pares"), list):
                    break
                o = None
            if o is None:
                continue
            for x in o["pares"]:
                try:
                    v, p = int(x.get("v")) - 1, int(x.get("p")) - 1
                except (TypeError, ValueError, AttributeError):
                    continue
                if 0 <= v < len(os_) and 0 <= p < len(ps):
                    out[os_[v][0]] = (ps[p][0], "igual" if x.get("seguro") else "probable")
    return out


MAX_CONFIRMAR = 24  # pares que se confirman uno a uno por tipo de producto


def confirmar(img_prov, img_obj):
    """14-dic: la comparación en grupo (muchas fotos en una pregunta) se equivocaba: emparejó videos de tacones, camisas
    y papel tapiz con un protector de estufa. Cada par propuesto se confirma 1 a 1 (foto del proveedor vs portada) y
    solo pasa si la IA dice "igual"."""
    import ia
    if not img_prov or not img_obj:
        return False
    try:
        r = ia.comparar_fotos(img_prov, img_obj) or {}
    except Exception:
        return False
    return r.get("mismo") == "igual" and not r.get("tienda")


PROMPT_INGLES = """Traduce este tipo de producto del hogar a 2 búsquedas cortas en inglés como se buscaría en TikTok Shop
(2 a 5 palabras): "{s}". Responde SOLO JSON {{"en": ["...", "..."]}}."""


def videos_por_grupo(cands, semilla, vistos, n=3):
    """cands: productos de AliExpress del mismo tipo. → {pid: [videos del mismo producto]} (mejores primero)."""
    from trabajador import descubrir
    import ia
    fotos = [ia.bajar_imagen(c["img"]) for c in cands]
    res = {c["pid"]: [] for c in cands}

    def poner(i, v):
        lista = res[cands[i]["pid"]]
        if v["video_id"] not in {x["video_id"] for x in lista}:
            lista.append(v)

    # 1) TikTok Shop: productos de la tienda iguales a los nuestros → videos UGC de sus afiliadas
    if llave():
        o = ia.texto(PROMPT_INGLES.format(s=semilla)) or {}
        en = [str(x)[:60] for x in (o.get("en") if isinstance(o, dict) else None) or []][:2]
        tienda = []
        for region, qs in (("MX", [semilla]), ("US", en)):
            for q in qs:
                for p in shop_buscar(q, region)[:12]:
                    if p["id"] not in {t["id"] for t in tienda}:
                        tienda.append(p)
        _anota("productos en TikTok Shop", len(tienda))
        fotos_t = [ia.bajar_imagen(p["img"]) for p in tienda]
        pares = emparejar(fotos, fotos_t, "fotos de productos de TikTok Shop")
        pares = {j: (i, "igual") for j, (i, t) in list(pares.items())[:MAX_CONFIRMAR // 2] if confirmar(fotos[i], fotos_t[j])}
        _anota("iguales en TikTok Shop", len(pares))
        revisados = 0
        for j, (i, tipo) in sorted(pares.items(), key=lambda x: (x[1][1] != "igual", -tienda[x[0]]["vendidos"]))[:5]:
            for v in sorted(shop_videos(tienda[j]["url"], tienda[j]["region"]), key=lambda v: -v["play_count"])[:4]:
                if v["video_id"] in vistos or not _basico(v):
                    continue
                if v["region"] == "US":
                    if revisados >= MAX_TRANSCRIPCIONES * 2:
                        continue
                    revisados += 1
                    if not idioma_ok(v):
                        _anota("TikTok Shop: habla en inglés")
                        continue
                poner(i, {**v, "mismo": tipo, "shop_producto": tienda[j]["url"]})
    # 2) TikTok: un solo montón de videos del tipo de producto; la IA dice de cuál producto es cada portada
    vs, ids = [], set()
    for q in (semilla, semilla + " tiktok shop"):
        if q != semilla and len(vs) >= 15:
            break  # 14-dic: la búsqueda pasó de 60 min; la 2.ª consulta solo si la 1.ª trajo poco
        for v in descubrir.buscar(q):
            vid = str(v.get("video_id") or v.get("id") or "")
            if vid and vid not in ids and vid not in vistos:
                ids.add(vid)
                vs.append(v)
    _anota("videos de TikTok del tipo", len(vs))
    vs = sorted([v for v in vs if _basico(v) and v.get("cover")], key=lambda v: -int(v.get("play_count") or 0))[:32]
    portadas = [ia.bajar_imagen(v["cover"]) for v in vs]
    propuestos = emparejar(fotos, portadas)
    pares = {j: (i, "igual") for j, (i, t) in list(propuestos.items())[:MAX_CONFIRMAR] if confirmar(fotos[i], portadas[j])}
    _anota("portadas propuestas por la IA", len(propuestos))
    _anota("portadas confirmadas 1 a 1", len(pares))
    for j, (i, tipo) in pares.items():
        poner(i, {**vs[j], "mismo": tipo})
    return {pid: ordenar(l)[:n] for pid, l in res.items() if l}
