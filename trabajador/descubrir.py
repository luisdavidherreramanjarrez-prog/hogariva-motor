"""Búsqueda nueva (9-dic): encontrar productos ANTES de que exploten, por VELOCIDAD y no por tamaño.

Por qué: el radar viejo empezaba por una lista fija del catálogo de CJ y buscaba videos que YA eran virales
(llegaba tarde y casi no encontraba nada). Este parte de la señal real de demanda (Blueprint 3.1, fase 1):
videos de TikTok en español de las últimas semanas que crecen rápido y que la gente comparte.

Cómo:
 1. Busca en TikTok (tikwm) frases de compra del hogar ("cosas para la casa", "me hizo comprarlo"...).
 2. Se queda con videos en español de 1 a 30 días, con al menos 20 mil vistas y gente que los comparte.
 3. Ordena por velocidad: vistas por día × frescura (llegar antes) × qué tanto lo comparten.
 4. Quita lo que ya se revisó antes.
 5. Los mejores pasan por la MISMA validación estricta de los links de Luis (gestor: Instagram, mismo
    producto con 2 IA, proveedor CJ, Colombia con AliExpress, precios) y aparecen en "Revisar".
"""
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

CONSULTAS = [
    "cosas para la casa", "productos virales hogar", "tiktok me hizo comprarlo casa", "gadgets de cocina",
    "organizador de cocina", "organización del hogar", "limpieza del hogar trucos", "productos de limpieza virales",
    "cosas de amazon para la casa", "temu hogar", "lámpara recargable", "accesorios para el baño",
    "ideas para la cocina", "inventos para la casa", "mamá organizada", "hogar práctico",
    # 10-dic: más fuentes para llegar a 4 al día
    "cosas útiles para el hogar", "hallazgos de cocina", "organizador de closet", "decoración del hogar barata",
    "lavandería trucos", "dormitorio ideas", "productos que facilitan la vida", "ama de casa tips",
    "cocina práctica", "orden y limpieza", "compras para la casa", "electrodomésticos pequeños",
]
# 12-dic: el estanque era chico (las mismas búsquedas devolvían los mismos videos ya revisados). Cada vuelta suma
# 8 tipos de producto del nicho, rotando, y 8 búsquedas de productos parecidos a los que ya pasaron.
SEMILLAS = [
    "organizador de nevera", "dispensador de jabón", "escurridor de platos", "organizador de especias", "cortador de verduras",
    "picador eléctrico", "organizador de zapatos", "colgador de ropa", "bolsas al vacío ropa", "cepillo de limpieza eléctrico",
    "mopa giratoria", "quitapelusas", "lámpara sensor de movimiento", "luces led para cocina", "tapete absorbente",
    "organizador de cables", "toallero", "estante para baño sin taladrar", "repisa adhesiva", "protector de estufa",
    "molde de silicona cocina", "termo para comida", "lonchera eléctrica", "sellador de bolsas", "dispensador de cereal",
    "organizador de tapas", "porta cuchillos", "tabla de picar", "rallador multifunción", "exprimidor eléctrico",
    "humidificador", "ventilador portátil", "lámpara solar", "cortina blackout", "burlete para puerta",
    "cubre sofá", "funda de colchón", "almohada ortopédica", "organizador de cajones", "caja organizadora plegable",
    "perchero de pared", "gancho adhesivo", "zapatera plegable", "cesto de ropa plegable", "tendedero plegable",
    "plancha de vapor portátil", "quita manchas", "limpiador de vidrios", "desatascador", "trapeador con atomizador",
    "dispensador de pasta dental", "organizador de maquillaje", "espejo con luz", "cepillo para mascotas", "bebedero mascotas",
]


def consultas_del_dia(n_semillas=8, n_parecidos=8, hoy=None):
    """Las búsquedas fijas + 8 tipos de producto (rotan cada día) + 8 de productos que ya pasaron (buscan su familia)."""
    import random
    hoy = hoy if hoy is not None else int(time.time() // 86400)
    rnd = random.Random(hoy * 7 + int(time.time() // 14400))  # cambia en cada vuelta del día
    out = list(CONSULTAS) + rnd.sample(SEMILLAS, min(n_semillas, len(SEMILLAS)))
    try:
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            fs = n8n_tablas.filas(db, "Candidatos supervisor", "upper(estado) IN ('PENDIENTE', 'APROBADO', 'PUBLICADO') "
                                  "AND \"createdAt\" > now() - interval '21 days'", (), limite=200)
        nombres = []
        for f in fs:
            w = re.findall(r"[a-záéíóúñ]+", str(f.get("producto") or "").lower())
            q = " ".join(x for x in w if len(x) > 2)[:40].rsplit(" ", 1)[0] if len(w) > 3 else " ".join(w)
            if q and q not in nombres and q not in out:
                nombres.append(q)
        out += rnd.sample(nombres, min(n_parecidos, len(nombres)))
    except Exception as e:
        print("no pude leer los productos que pasaron:", str(e)[:80])
    try:  # aprendizaje propio: la familia de lo que DE VERDAD vendió siempre se busca (lo que funciona se replica)
        from trabajador import cola, aprendizaje
        with cola.conectar() as db:
            out += [q for q in aprendizaje.consultas_ganadoras(db) if q not in out]
    except Exception as e:
        print("no pude leer lo que vendió:", str(e)[:80])
    return out


MAX_DIAS, MIN_VISTAS, MIN_COMPARTE, CUANTOS = 30, 20000, 0.0015, 6
_ES = re.compile(r"\b(para|casa|cocina|que|con|los|las|una|esto|mira|compra|hogar|limpieza|mamá|necesitas|el|la)\b")
_EN = re.compile(r"\b(the|and|this|for|with|you|your|home|kitchen|must|have|my)\b")


def buscar_tikwm(consulta, cuantos=30):
    """Buscador de tikwm. Hoy está detrás de Cloudflare ("Just a moment..."): devuelve [] y se usa Google."""
    try:
        r = requests.post("https://www.tikwm.com/api/feed/search",
                          data={"keywords": consulta, "count": cuantos, "cursor": 0, "HD": 1}, timeout=40)
        return ((r.json() or {}).get("data") or {}).get("videos") or []
    except Exception:
        return []


def links_google(consulta, maximo=10):
    """Videos de TikTok del ÚLTIMO MES que Google encuentra para la búsqueda (Serper: 2 créditos por búsqueda)."""
    llave = os.environ.get("SERPER_KEY")
    if not llave:
        return []
    links = []
    for ruta, cuerpo in (("videos", {"q": consulta + " tiktok", "gl": "mx", "hl": "es", "tbs": "qdr:y", "num": 20}),
                         ("search", {"q": "site:tiktok.com " + consulta, "gl": "mx", "hl": "es", "tbs": "qdr:y", "num": 20})):
        try:
            r = requests.post("https://google.serper.dev/" + ruta, headers={"X-API-KEY": llave}, json=cuerpo, timeout=45)
            for o in (r.json() or {}).get(ruta if ruta == "videos" else "organic") or []:
                m = re.search(r"https?://(?:www\.)?tiktok\.com/@[\w.\-]+/video/\d+", str(o.get("link") or ""))
                if m and m.group(0) not in links:
                    links.append(m.group(0))
        except Exception:
            pass
    return links[:maximo]


_LINK = re.compile(r"https?://(?:www\.)?tiktok\.com/@[\w.\-]+/video/\d+")
FUENTES = {}  # cuántos links trajo cada fuente en esta vuelta (para el diagnóstico)


def _anota(fuente, n):
    FUENTES[fuente] = FUENTES.get(fuente, 0) + n


def buscar_apify(consulta, cuantos=40):
    """14-dic: buscador directo de TikTok por Apify (xmolodtsov/tiktok-search-scraper, ~0,15 USD por 1.000 videos; la
    cuenta gratis trae 5 USD al mes). Trae vistas, fecha y texto de cada video sin tener que leerlos uno por uno.
    Tope de gasto por búsqueda: 0,02 USD. Sin APIFY_TOKEN no hace nada."""
    tok = os.environ.get("APIFY_TOKEN", "").strip()
    if not tok:
        return []
    try:
        r = requests.post("https://api.apify.com/v2/acts/xmolodtsov~tiktok-search-scraper/run-sync-get-dataset-items",
                          params={"maxItems": cuantos, "maxTotalChargeUsd": 0.02}, headers={"Authorization": "Bearer " + tok},
                          json={"keywords": [consulta], "maxItemsPerKeyword": cuantos, "maxItems": cuantos, "location": "MX",
                                "sortType": "RELEVANCE", "dateRange": "LAST_6_MONTHS", "includeSearchKeywords": False},
                          timeout=300)
        datos = r.json() if r.status_code in (200, 201) else []
    except Exception:
        return []
    out = []
    for d in datos if isinstance(datos, list) else []:
        ch = d.get("channel") or {}
        vid = str(d.get("id") or "")
        if not vid or not ch.get("username"):
            continue
        t = d.get("uploadedAt") or 0
        try:
            t = int(t)
        except (TypeError, ValueError):
            t = 0
        v = d.get("video") or {}
        out.append({"id": vid, "video_id": vid, "title": str(d.get("title") or ""), "create_time": t,
                    "play_count": int(d.get("views") or 0), "share_count": int(d.get("shares") or 0),
                    "digg_count": int(d.get("likes") or 0), "comment_count": int(d.get("comments") or 0),
                    "cover": v.get("cover") or v.get("thumbnail") or "", "region": "MX",
                    "author": {"unique_id": ch.get("username"), "nickname": ch.get("name") or ""}, "fuente": "apify"})
    return out


def _aweme(d):
    """Un video en el formato interno de TikTok (aweme) → el formato de tikwm que usa el sistema."""
    d = d.get("aweme_info") or d.get("item") or d
    if not isinstance(d, dict):
        return None
    vid = str(d.get("aweme_id") or d.get("id") or "")
    au = d.get("author") or {}
    st = d.get("statistics") or d.get("stats") or {}
    usuario = au.get("unique_id") or au.get("uniqueId") or ""
    if not vid or not usuario:
        return None
    cov = ((d.get("video") or {}).get("cover") or {})
    cov = (cov.get("url_list") or [""])[0] if isinstance(cov, dict) else str(cov or "")
    return {"id": vid, "video_id": vid, "title": str(d.get("desc") or d.get("title") or ""),
            "create_time": int(d.get("create_time") or d.get("createTime") or 0),
            "play_count": int(st.get("play_count") or st.get("playCount") or 0),
            "share_count": int(st.get("share_count") or st.get("shareCount") or 0),
            "digg_count": int(st.get("digg_count") or st.get("diggCount") or 0),
            "comment_count": int(st.get("comment_count") or st.get("commentCount") or 0),
            "cover": cov, "region": str(d.get("region") or ""),
            "author": {"unique_id": usuario, "nickname": au.get("nickname") or ""}, "fuente": "scrapecreators"}


def buscar_scrapecreators(consulta):
    """14-dic: búsqueda directa de TikTok por ScrapeCreators (pago por uso, los créditos no vencen; 1 crédito por
    búsqueda). Sin SCRAPECREATORS_KEY no hace nada."""
    llave = os.environ.get("SCRAPECREATORS_KEY", "").strip()
    if not llave:
        return []
    out = []
    # 14-dic: 7 de cada 12 videos llegaban con más de 90 días: se piden solo los de los últimos 3 meses (si la API no
    # acepta el filtro, se repite sin él)
    intentos = [("/v1/tiktok/search/keyword", {"date_posted": "last-3-months"}), ("/v1/tiktok/search/keyword", {}),
                ("/v1/tiktok/search/top", {"publish_time": "last-3-months"}), ("/v1/tiktok/search/top", {})]
    for ruta, filtro in intentos:
        try:
            r = requests.get("https://api.scrapecreators.com" + ruta, headers={"x-api-key": llave}, timeout=60,
                             params={"query": consulta, "region": "MX", "trim": "true", **filtro})
            d = r.json() if r.status_code == 200 else {}
        except Exception:
            d = {}
        try:
            from trabajador import video_del_producto
            video_del_producto.vigilar_creditos(d)
        except Exception:
            pass
        lista = d.get("search_item_list") or d.get("aweme_list") or d.get("items") or d.get("data") or []
        for x in lista if isinstance(lista, list) else []:
            v = _aweme(x) if isinstance(x, dict) else None
            if v and v["video_id"] not in {o["video_id"] for o in out}:
                out.append(v)
        if out:
            break
    return out


def links_ddg(consulta, maximo=40):
    """14-dic: buscador gratis (DuckDuckGo, sin llave) de videos de TikTok. Varias formas de buscar el mismo producto
    (en el servidor fue la única fuente que respondió: 5 links con una sola búsqueda)."""
    try:
        from ddgs import DDGS
    except Exception:
        return []
    out = []
    busquedas = [("videos", f"{consulta} tiktok"), ("videos", f"{consulta} tiktok shop"),
                 ("text", f"site:tiktok.com {consulta}"), ("videos", f"{consulta} tiktok casa"),
                 ("text", f"site:tiktok.com {consulta} tiktok shop"), ("text", f"tiktok {consulta} reseña")]
    for tipo, q in busquedas:  # 14-dic: la búsqueda de VIDEOS de DuckDuckGo trae muchos más de TikTok que la de texto
        try:
            with DDGS() as d:
                rs = list(d.videos(q, region="es-es", max_results=60) if tipo == "videos" else
                          d.text(q, region="es-es", max_results=50))
        except Exception:
            continue
        for r in rs:
            m = _LINK.search(" ".join(str(r.get(k) or "") for k in ("content", "href", "url", "embed_url")))
            if m and m.group(0) not in out:
                out.append(m.group(0))
        if len(out) >= maximo:
            break
        time.sleep(1)
    return out[:maximo]


def links_searchapi(consulta, maximo=20):
    """Google por SearchAPI o SerpAPI (si hay llave): otro respaldo con resultados de videos."""
    out = []
    for url, llave, motor in (("https://www.searchapi.io/api/v1/search", os.environ.get("SEARCHAPI_KEY"), "google_videos"),
                              ("https://serpapi.com/search.json", os.environ.get("SERPAPI_KEY"), "google_videos")):
        if not llave or len(out) >= maximo:
            continue
        try:
            for params in ({"engine": motor, "q": consulta + " tiktok"}, {"engine": "google", "q": "site:tiktok.com " + consulta}):
                r = requests.get(url, params={**params, "hl": "es", "gl": "mx", "api_key": llave}, timeout=45)
                d = r.json() or {}
                for o in (d.get("videos") or d.get("video_results") or d.get("organic_results") or []):
                    m = _LINK.search(str(o.get("link") or ""))
                    if m and m.group(0) not in out:
                        out.append(m.group(0))
        except Exception:
            continue
    return out[:maximo]


def hashtags(consulta, n=2, minimo_usuarios=2000):
    """Los hashtags más usados para la búsqueda (tikwm). Son la fuente con más volumen del nicho."""
    try:
        r = requests.get("https://www.tikwm.com/api/challenge/search", params={"keywords": consulta, "count": 10}, timeout=40)
        hs = ((r.json() or {}).get("data") or {}).get("challenge_list") or []
    except Exception:
        return []
    hs = [h for h in hs if int(h.get("user_count") or 0) >= minimo_usuarios and h.get("id")]
    return sorted(hs, key=lambda h: -int(h.get("user_count") or 0))[:n]


def videos_hashtag(hid, paginas=5):
    """Hasta ~150 videos de un hashtag (30 por página)."""
    out, cursor = [], 0
    for _ in range(paginas):
        try:
            r = requests.get("https://www.tikwm.com/api/challenge/posts",
                             params={"challenge_id": hid, "count": 30, "cursor": cursor}, timeout=40)
            d = (r.json() or {}).get("data") or {}
        except Exception:
            break
        out += d.get("videos") or []
        if not d.get("hasMore"):
            break
        cursor = d.get("cursor") or cursor + 30
        time.sleep(1.2)
    return out


def buscar(consulta, cuantos=30):
    """Videos recientes de TikTok con sus números. Primero tikwm; si no responde, Google + lectura de cada video."""
    vs = []
    for h in hashtags(consulta):
        vs += videos_hashtag(h["id"])
        time.sleep(1.2)
    _anota("tikwm hashtags", len(vs))
    t = buscar_tikwm(consulta, cuantos)
    _anota("tikwm búsqueda", len(t))
    vs += t
    a = buscar_apify(consulta)  # las fuentes buenas (si hay llave)
    _anota("Apify (TikTok directo)", len(a))
    vs += a
    sc = buscar_scrapecreators(consulta)
    _anota("ScrapeCreators (TikTok directo)", len(sc))
    vs += sc
    if len(vs) >= 40:
        return vs
    os.environ.setdefault("HG_CLAVE", "x")
    import tiktok
    # 14-dic: tikwm está bloqueado (Cloudflare) y Google a veces no trae nada: se juntan links de varias fuentes
    links = []
    for nombre, f in (("Google (Serper)", links_google), ("DuckDuckGo", links_ddg), ("Google (SearchAPI/SerpAPI)", links_searchapi)):
        try:
            nuevos = [l for l in f(consulta) if l not in links]
        except Exception:
            nuevos = []
        _anota(nombre, len(nuevos))
        links += nuevos
        if len(links) >= 30:
            break
    out = []
    for link in links[:25]:
        d = tiktok.tikwm_video(link)  # si tikwm está bloqueado, lo lee con yt-dlp o de la página de TikTok
        if d and d.get("play_count") is not None:
            out.append({**d, "video_id": str(d.get("id") or link.rsplit("/", 1)[-1]), "url": link})
    _anota("videos leídos", len(out))
    return vs + out


def en_espanol(v):
    t = " " + str(v.get("title") or "").lower() + " "
    es, en = len(_ES.findall(t)), len(_EN.findall(t))
    if es == en == 0:  # 16-dic: solo hashtags/emojis ("#organizacion ✨"): salió de una búsqueda en español de México
        return True
    return es > en or (es == en and str(v.get("region") or "").upper() in {"MX", "CO", "AR", "CL", "PE", "EC", "VE", "ES", "US", "GT", "DO", "BO", "UY", "PY", "CR", "PA", "HN", "SV", "NI", "PR"})


def puntaje(v, ahora=None):
    """Velocidad: vistas por día × frescura × (1 + 40 × tasa de compartidos). None si no califica."""
    ahora = ahora or time.time()
    vistas, comp, t = int(v.get("play_count") or 0), int(v.get("share_count") or 0), int(v.get("create_time") or 0)
    if not t or vistas < MIN_VISTAS:
        return None
    dias = max(1.0, (ahora - t) / 86400)
    if dias > MAX_DIAS:
        return None
    tasa = comp / vistas if vistas else 0
    if tasa < MIN_COMPARTE:
        return None
    frescura = (MAX_DIAS - dias + 5) / MAX_DIAS  # llegar antes: lo de esta semana pesa más que lo de hace un mes
    return round(vistas / dias * frescura * (1 + 40 * tasa))


def url_de(v):
    autor = ((v.get("author") or {}).get("unique_id") or "").strip()
    vid = str(v.get("video_id") or v.get("id") or "")
    return f"https://www.tiktok.com/@{autor}/video/{vid}" if autor and vid else ""


def ya_vistos():
    """Videos que el sistema ya revisó o que Luis ya decidió (para no repetir)."""
    try:
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            fs = []
            for t in ("Candidatos supervisor", "Registro de videos", "Productos publicados"):
                fs += n8n_tablas.filas(db, t, limite=3000)
        return {m.group(1) for f in fs for m in [re.search(r"/video/(\d+)", str(f.get("video") or ""))] if m}
    except Exception as e:
        print("no pude leer lo ya revisado:", e)
        return set()


def elegir(videos, vistos, cuantos=CUANTOS, ahora=None):
    mejores, ids = [], set()
    for v in videos:
        vid = str(v.get("video_id") or v.get("id") or "")
        if not vid or vid in vistos or vid in ids or not en_espanol(v):
            continue
        p = puntaje(v, ahora)
        if p is None:
            continue
        ids.add(vid)
        mejores.append((p, v))
    mejores.sort(key=lambda x: -x[0])
    return mejores[:cuantos]


def validados_hoy(carril=None):
    """Productos de la BÚSQUEDA AUTOMÁTICA que llegaron hoy (hora de Colombia) a Revisar o ya se aprobaron
    (de un carril si se pide: "estricto" o "flexible")."""
    import datetime as dt
    try:
        from trabajador import n8n_tablas
        hoy = (dt.datetime.utcnow() - dt.timedelta(hours=5)).strftime("%Y-%m-%d")
        with n8n_tablas.conectar() as db:
            fs = n8n_tablas.filas(db, "Candidatos supervisor", "fecha = %s", (hoy,), limite=100)
        def automatico(f):  # la meta es de la búsqueda: lo que manda Luis y las revalidaciones no la llenan (11-dic)
            try:
                d = json.loads(f.get("detalle") or "{}")
                return d.get("origen") == "automatico" and (carril is None or d.get("carril", "estricto") == carril)
            except Exception:
                return False
        return sum(1 for f in fs if str(f.get("estado") or "").upper() in ("PENDIENTE", "APROBADO", "PUBLICADO") and automatico(f))
    except Exception as e:
        print("no pude contar los validados de hoy:", str(e)[:100])
        return 0


def main():
    """Motor v2: videos recientes → producto en tendencia (E1) → mejor video con predicción (E3) → validación estricta."""
    sys.path.insert(0, str(RAIZ / "motor"))
    import ia  # noqa: E402
    from trabajador import cola, tendencias
    datos = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    hoy = int(time.time() // 86400)
    meta = tendencias.P.get("productos_dia") or 4
    ya_hoy = validados_hoy()
    if ya_hoy >= meta and not datos.get("pedido_por"):  # las vueltas automáticas paran al llegar a la meta; si Luis pide, busca igual
        json.dump({"nota": f"meta del día cumplida: {ya_hoy} de {meta} productos validados hoy"}, open("resultado.json", "w"))
        return
    consultas = datos.get("consultas") or consultas_del_dia()
    todos, ids = [], set()
    for q in consultas:
        vs = buscar(q)
        print(f"· {q}: {len(vs)} videos", flush=True)
        for v in vs:
            vid = str(v.get("video_id") or v.get("id") or "")
            if vid and vid not in ids and en_espanol(v):
                ids.add(vid)
                todos.append({**v, "video_id": vid})
        time.sleep(1.2)
    if not todos:
        json.dump({"nota": "TikTok no respondió"}, open("resultado.json", "w"))
        sys.exit(1)
    # Para no gastar la IA en miles de videos: todos los del último mes + los 80 viejos más vistos (miden saturación)
    ahora = time.time()
    recientes = [v for v in todos if tendencias.horas(v, ahora) <= 30 * 24]
    viejos = sorted([v for v in todos if v not in recientes], key=lambda v: -int(v.get("play_count") or 0))[:80]
    revisados = len(todos)
    todos = sorted(recientes, key=lambda v: -int(v.get("play_count") or 0))[:320] + viejos
    print(f"· {revisados} videos en español · {len(recientes)} del último mes → {len(todos)} a la IA", flush=True)
    fresco = False
    try:  # Modo fresco: si casi todos los videos buenos ya están en Instagram, solo videos recién publicados
        with cola.conectar() as db:
            rs = [r[0] for r in db.execute("SELECT resultado FROM bm.tareas WHERE tipo = 'validar_links' AND resultado IS NOT NULL "
                                           "AND actualizado > now() - interval '7 days'").fetchall()]
        tendencias.cargar_pesos(db)  # predicción de viralidad con lo aprendido
        tasa, total = tendencias.tasa_instagram(rs)
        fresco = tendencias.modo_fresco(tasa, total)
        print(f"· {tasa:.0%} de {total} validaciones recientes ya estaban en Instagram → "
              + ("MODO FRESCO: solo videos de los últimos 7 días que ya crecen rápido" if fresco else "modo normal"), flush=True)
    except Exception as e:
        print("no pude medir cuántos ya estaban en Instagram:", str(e)[:100])
    nombres = tendencias.unificar_nombres(tendencias.nombrar_productos(todos, ia))
    elegidos, descartes = tendencias.elegir(todos, nombres, ya_vistos(), cuantos=30)  # 30: el filtro de clientas descarta varios
    try:  # Mejora 4: ¿ya se vende en AliExpress? (el proveedor principal)
        import aliexpress
        if aliexpress.APP_KEY and aliexpress.APP_SECRET:
            tendencias.con_aliexpress(elegidos, aliexpress.buscar_texto)
    except Exception as e:
        print("AliExpress no respondió para la señal de ventas:", str(e)[:100])
    try:  # Mejora 7: memoria de lo que Luis ya aprobó o rechazó
        from trabajador import n8n_tablas, aprender
        with n8n_tablas.conectar() as n8n:
            mem = tendencias.memoria(n8n_tablas.filas(n8n, "Candidatos supervisor", limite=3000),
                                     aprender.APROBADOS, aprender.RECHAZADOS)
        try:  # lecciones que Luis le enseñó a Hermes: "no busques X porque Y"
            with cola.conectar() as db:
                mem["rechazados"] += [(p, "lección de Luis: " + m) for p, m in db.execute(
                    "SELECT producto, motivo FROM bm.lecciones_busqueda WHERE activa").fetchall()]
        except Exception as e:
            print("no pude leer las lecciones:", str(e)[:100])
        elegidos, fuera = tendencias.aplicar_memoria(elegidos, mem)
        descartes = fuera + descartes
    except Exception as e:
        print("no pude usar la memoria de decisiones:", str(e)[:100])
    try:  # Mejora 7 por imagen: memoria visual CLIP (servicio "memoria" en el servidor)
        url_mem = os.environ.get("MEMORIA_URL", "http://memoria:8400")
        def parecidos(url):
            r = requests.post(url_mem + "/parecidos", json={"url": url, "k": 5}, timeout=60)
            return r.json().get("parecidos", []) if r.status_code == 200 else []
        elegidos, fuera = tendencias.memoria_visual(elegidos, parecidos)
        descartes = fuera + descartes
    except Exception as e:
        print("no pude usar la memoria visual:", str(e)[:100])
    try:  # ¿se consigue en AliExpress algo parecido de verdad? Primero lo que sí tiene proveedor (no descarta, ordena)
        import base64
        import ae_colombia
        import aliexpress
        if aliexpress.APP_KEY and aliexpress.APP_SECRET:
            url_mem = os.environ.get("MEMORIA_URL", "http://memoria:8400")
            def comparar(fotos, imgs):
                r = requests.post(url_mem + "/comparar", timeout=120,
                                  json={"fotos_video": [base64.b64encode(f).decode() for f in fotos], "candidatos": imgs})
                return r.json().get("parecido") if r.status_code == 200 else None
            tendencias.con_proveedor(elegidos, aliexpress.buscar_texto, comparar, ae_colombia._normal, ia.bajar_imagen)
            print("· proveedor parecido en AliExpress: " + ", ".join(
                f"{x['producto'][:25]} {x['parecido_proveedor']:.0%}" if x.get("parecido_proveedor") is not None
                else f"{x['producto'][:25]} ?" for x in elegidos[:12]), flush=True)
    except Exception as e:
        print("no pude medir el proveedor antes de validar:", str(e)[:100])
    # Meta 4 al día: van 12 a validación porque la mayoría cae (proveedor, Instagram, clientas). La vuelta se detiene sola
    # al llegar a la meta del día (validados_hoy).
    objetivo = (tendencias.P.get("productos_dia") or 4) * 3
    try:  # E5 en la búsqueda: solo pasan videos con gente queriendo comprar (comentarios, gratis, sin IA)
        import escucha
        for x in elegidos:
            x["url_video"] = url_de(x["video"])
        elegidos, fuera = tendencias.filtro_clientas(elegidos, lambda u: escucha.comentarios(u, paginas=2),
                                                     escucha.contar, objetivo)
        descartes = fuera + descartes
    except Exception as e:
        print("no pude leer los comentarios en la búsqueda:", str(e)[:100])
    elegidos = elegidos[:objetivo]
    for x in elegidos:
        print(f"  ✓ {x['producto']}: E1 {x['e1']} · E3 {x['e3']} · {x['detalle']} · {url_de(x['video'])}")
    with cola.conectar() as db:
        tendencias.guardar_fotos(db, elegidos, url_de)
    links = [url_de(x["video"]) for x in elegidos if url_de(x["video"])]
    cupo_flex = max(0, ((tendencias.P.get("flexible") or {}).get("cupo_dia") or 0) - validados_hoy("flexible"))
    r = {"nota": ("⚡ modo fresco (los videos buenos viejos ya están en Instagram) · " if fresco else "") + f"{revisados} videos revisados · {len(recientes)} del último mes · {len(set(nombres.values()) - {''})} productos · "
                 f"{len(elegidos)} en tendencia con video nuevo → validación",
         "elegidos": [{"producto": x["producto"], "e1": x["e1"], "e3": x["e3"], "url": url_de(x["video"]),
                       "pedidos_ae": (x.get("aliexpress") or {}).get("pedidos"), "relleno": x.get("relleno"),
                       "intencion": (x.get("clientas") or {}).get("intencion"), "comentarios": (x.get("clientas") or {}).get("total"),
                       "parecido_proveedor": x.get("parecido_proveedor"),
                       **x["detalle"]} for x in elegidos],
         "descartes": descartes[:30], "motivos": dict(__import__("collections").Counter(
             re.sub(r"\s*\(.*", "", str(d.get("motivo") or "")) for d in descartes if d.get("motivo"))), "fase": tendencias.P.get("fase"), "parametros": tendencias.P}
    if links:
        r["siguientes"] = [{"tipo": "validar_links", "clave": f"descubrir:{hoy}:{','.join(sorted(l[-6:] for l in links))}",
                            "datos": {"links": " ".join(links), "publicar": "no", "origen": "descubrir",
                                      "busqueda_info": json.dumps({str(x["video"]["video_id"]): {"e1": x["e1"], "e3": x["e3"],
                                                                                                 "carril": x.get("carril", "estricto"),
                                                                                                 "cupo_flexible": cupo_flex}
                                                                   for x in elegidos})}}]
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
