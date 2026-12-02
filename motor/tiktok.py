"""Búsqueda de videos de TikTok en cadena: Apify -> Google (Serper) + TikWM.
Cada camino devuelve la misma forma de video, así el resto del radar no cambia."""
import os
import re
import time

import requests

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
SERPER_KEY = os.environ.get("SERPER_KEY", "")
REGISTRO = {}
_apify_muerto = False

HISP = {"MX", "CO", "CL", "EC", "VE", "PE", "AR", "ES", "BO", "PY", "UY", "GT", "HN", "SV", "NI", "CR", "PA", "DO", "PR", "CU"}
_ES = re.compile(r"[áéíóúñ¿¡]|\s(de|para|con|que|tu|el|la|los|las|sin|muy|ya|más|mas|casa|esto|mi|por|una|un|y|es|se|lo|te)\s")
_EN = re.compile(r"\s(the|and|your|with|this|you|for|it|is|my|of|to)\s")


def _anotar(q):
    REGISTRO[q] = REGISTRO.get(q, 0) + 1


def es_espanol(texto, region=""):
    t = " " + str(texto or "").lower() + " "
    es, en = len(_ES.findall(t)), len(_EN.findall(t))
    if es > en:
        return True
    if en > es:
        return False
    return str(region or "").upper() in HISP if region else True


def _apify(busqueda):
    global _apify_muerto
    if not APIFY_TOKEN or _apify_muerto:
        return None
    try:
        r = requests.post(
            "https://api.apify.com/v2/acts/xmolodtsov~tiktok-search-scraper/run-sync-get-dataset-items",
            params={"maxItems": 30, "maxTotalChargeUsd": 0.02},
            headers={"Authorization": "Bearer " + APIFY_TOKEN},
            json={"keywords": [busqueda], "maxItemsPerKeyword": 30, "maxItems": 30, "location": "MX",
                  "sortType": "RELEVANCE", "dateRange": "LAST_6_MONTHS", "includeSearchKeywords": False},
            timeout=300,
        )
    except Exception:
        return None
    if r.status_code in (401, 402, 403):
        _apify_muerto = True  # sin saldo o sin permiso: no insistir hoy
        return None
    if r.status_code not in (200, 201):
        return None
    out = []
    for d in r.json() if isinstance(r.json(), list) else []:
        ch = d.get("channel") or {}
        url = str(d.get("postPage") or "")
        if "/video/" not in url and ch.get("username") and d.get("id"):
            url = f"https://www.tiktok.com/@{ch['username']}/video/{d['id']}"
        if not url or not es_espanol(d.get("title")):
            continue
        v = d.get("video") or {}
        out.append({"espanol": True, "covers": [v.get("cover")] if v.get("cover") else [], "url": url.split("?")[0], "views": int(d.get("views") or 0), "shares": int(d.get("shares") or 0),
                    "likes": int(d.get("likes") or 0), "coments": int(d.get("comments") or 0),
                    "t": int(d.get("uploadedAt") or 0), "cover": v.get("cover") or v.get("thumbnail") or "",
                    "autor": ch.get("username") or "", "fuente": "apify", "titulo": str(d.get("title") or "")[:200]})
    return out


def tikwm_video(url):
    for intento in range(2):
        try:
            r = requests.get("https://www.tikwm.com/api/", params={"url": url}, timeout=45)
            d = (r.json() or {}).get("data") or {}
            if d:
                return d
        except Exception:
            pass
        time.sleep(2)
    return {}


def tikwm_comentarios(url):
    try:
        r = requests.get("https://www.tikwm.com/api/comment/list", params={"url": url, "count": 50, "cursor": 0}, timeout=45)
        return [str(c.get("text") or "") for c in (((r.json() or {}).get("data") or {}).get("comments") or [])]
    except Exception:
        return []
    finally:
        time.sleep(1.6)


def _ddg(consultas, recientes=False):
    """Buscador gratis (DuckDuckGo, sin créditos). Devuelve links de TikTok."""
    links = []
    try:
        from ddgs import DDGS
        d = DDGS()
        for q, reg in consultas:
            try:
                for o in d.text(q, region=reg, max_results=20, timelimit="y" if recientes else None) or []:
                    links.append(str(o.get("href") or ""))
            except Exception:
                pass
            time.sleep(1.5)
            try:
                for o in d.videos(q, region=reg, max_results=20) or []:
                    links.append(str(o.get("content") or o.get("url") or ""))
            except Exception:
                pass
            time.sleep(1.5)
    except Exception:
        pass
    return links


def _google(funcion, nombre, vistos):
    gratis = _ddg([("site:tiktok.com " + funcion, "mx-es"), (nombre + " tiktok", "co-es")], recientes=True) + \
        _ddg([("site:tiktok.com " + funcion, "mx-es"), (funcion + " tiktok", "es-es")])
    gratis = [l.split("?")[0] for l in gratis if re.search(r"tiktok\.com/@[^/]+/video/\d+", l)]
    REGISTRO["ddg_links"] = REGISTRO.get("ddg_links", 0) + len(set(gratis))
    if not SERPER_KEY and not gratis:
        return None
    qs = [{"q": funcion + " tiktok", "gl": "mx", "hl": "es", "num": 10, "tbs": "qdr:y"},
          {"q": nombre + " tiktok", "gl": "co", "hl": "es", "num": 10},
          {"q": "site:tiktok.com " + funcion, "gl": "mx", "hl": "es", "num": 10, "tbs": "qdr:m6"},
          {"q": "site:tiktok.com " + nombre, "gl": "es", "hl": "es", "num": 10}]
    bs = []
    usar_serper = SERPER_KEY and len(set(gratis)) < 6  # Serper solo si el buscador gratis trajo poco
    if usar_serper:
        REGISTRO["serper"] = REGISTRO.get("serper", 0) + 1
    for ruta, cuerpo in ((("search", qs), ("videos", [{"q": funcion + " tiktok", "gl": "mx", "hl": "es"}])) if usar_serper else ()):
        try:
            r = requests.post("https://google.serper.dev/" + ruta, headers={"X-API-KEY": SERPER_KEY}, timeout=60, json=cuerpo)
            if r.status_code == 200:
                j = r.json()
                bs += j if isinstance(j, list) else [j]
        except Exception:
            pass
    links = list(dict.fromkeys(l for l in gratis if l.split("/video/")[-1] not in vistos))
    for b in bs:
        for o in (b.get("organic") or []) + (b.get("videos") or []):
            l = str(o.get("link") or "").split("?")[0]
            if re.search(r"tiktok\.com/@[^/]+/video/\d+", l) and l not in links and l.split("/video/")[-1] not in vistos:
                links.append(l)
    out = []
    for url in links[:15]:
        d = tikwm_video(url)
        time.sleep(1.6)
        if not d:
            continue
        v = {"url": url, "views": int(d.get("play_count") or 0), "shares": int(d.get("share_count") or 0),
             "likes": int(d.get("digg_count") or 0), "coments": int(d.get("comment_count") or 0),
             "t": int(d.get("create_time") or 0), "cover": d.get("cover") or d.get("origin_cover") or "",
             "covers": [c for c in (d.get("cover"), d.get("origin_cover"), d.get("ai_dynamic_cover")) if c],
             "autor": (d.get("author") or {}).get("unique_id") or "", "fuente": "google", "titulo": str(d.get("title") or "")[:200],
             "espanol": es_espanol(f"{d.get('title', '')} {d.get('content_desc', '')}", d.get("region"))}
        out.append(v)
    return out


def buscar_videos(funcion, nombre, vistos):
    """Devuelve (videos, camino usado). Prueba cada camino hasta que uno traiga videos."""
    vs = _apify(funcion)
    if vs:
        _anotar("apify")
        return [v for v in vs if v["url"].split("/video/")[-1] not in vistos], "apify"
    vs = _google(funcion, nombre, vistos)
    if vs:
        _anotar("google")
        return vs, "google"
    _anotar("ninguno")
    return [], "ninguno"


FRAME_UP = "https://panel.hogariva.shop/webhook/hg-frame-ENGOD9gjuc-up"
FRAME_GET = "https://panel.hogariva.shop/webhook/hg-frame-ENGOD9gjuc/hg-frame-ENGOD9gjuc/"
ULTIMA_REVISION_IG = {}


def fotogramas(mp4, n=4):
    """Saca n capturas del video (al 15%, 35%, 55% y 80%) en JPG pequeño."""
    import subprocess, tempfile, json as _j
    if not mp4:
        return []
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "v.mp4")
        open(f, "wb").write(mp4)
        try:
            dur = float(_j.loads(subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", f],
                                                capture_output=True, text=True, timeout=60).stdout)["format"]["duration"])
        except Exception:
            dur = 20.0
        out = []
        for k, pct in enumerate([0.15, 0.35, 0.55, 0.80][:n]):
            o = os.path.join(d, f"{k}.jpg")
            subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-ss", str(round(dur * pct, 2)), "-i", f, "-frames:v", "1",
                            "-vf", "scale=480:-2", "-q:v", "6", o], timeout=60)
            if os.path.exists(o) and os.path.getsize(o) > 3000:
                out.append(open(o, "rb").read())
        return out


def _subir_fotograma(b, nombre):
    import base64
    try:
        r = requests.post(FRAME_UP, json={"id": nombre, "b64": base64.b64encode(b).decode()}, timeout=90).json()
        return FRAME_GET + nombre + ".jpg" if r.get("ok") else None
    except Exception:
        return None


def _serper(ruta, body):
    try:
        r = requests.post("https://google.serper.dev/" + ruta, headers={"X-API-KEY": SERPER_KEY}, json=body, timeout=60)
        REGISTRO[ruta] = REGISTRO.get(ruta, 0) + 1
        return r.json() or {}
    except Exception:
        return {}


def _es_post_ig(l):
    return bool(re.search(r"instagram\.com/(?:[^/]+/)?(p|reel|reels)/", l))


def video_en_instagram(v, mp4=None):
    """Verificación fuerte: ¿este video ya está en Instagram? Devuelve la lista de pruebas (vacía = no se encontró).
    1) Cuenta: ¿el creador tiene Instagram con el mismo nombre? (si sí, lo más probable es que lo subió allá)
    2) Texto: busca la descripción del video en Instagram.
    3) Imagen: Google Lens con la portada + 4 capturas del video; un post de Instagram cuenta si sale en 2+ capturas
       o si coincide con el autor o con el texto."""
    global ULTIMA_REVISION_IG
    rev = {"cuenta": None, "texto": [], "lens": {}, "capturas": 0}
    ULTIMA_REVISION_IG = rev
    if not SERPER_KEY:
        return []
    autor = (v.get("autor") or "").lower().strip()
    titulo = re.sub(r"[#@]\S+", " ", v.get("titulo") or "")
    palabras = {w for w in re.findall(r"[a-záéíóúñ]{5,}", titulo.lower())}
    pruebas, cands = [], {}  # cands: link de IG -> {"img": url de su miniatura, "por": [razones]}

    def _cand(o, por):
        l = str(o.get("link") or "").split("?")[0]
        if not _es_post_ig(l):
            return
        c = cands.setdefault(l, {"img": "", "imgs": [], "por": []})
        for k in ("thumbnailUrl", "imageUrl", "thumbnail", "image"):  # primero la miniatura de Google (no la bloquea Instagram)
            if o.get(k) and o[k] not in c["imgs"]:
                c["imgs"].append(o[k])
        c["img"] = c["imgs"][0] if c["imgs"] else ""
        c["por"].append(por)
    # 1) Cuenta del creador (si tiene Instagram con el mismo nombre, lo más probable es que lo subió allá)
    if autor and not re.fullmatch(r"user\d+", autor):
        for o in _serper("search", {"q": f'site:instagram.com "{autor}"', "gl": "co", "hl": "es", "num": 10}).get("organic") or []:
            l = str(o.get("link") or "").lower().split("?")[0]
            if re.fullmatch(rf"https?://(www\.)?instagram\.com/{re.escape(autor)}/?", l):
                rev["cuenta"] = l
                pruebas.append(f"el creador @{autor} tiene Instagram con el mismo nombre: {l}")
            elif autor in (l + " " + str(o.get("title") or "") + " " + str(o.get("snippet") or "")).lower():
                _cand(o, "autor")
    # 2) Texto del video
    frase = " ".join(re.findall(r"[\wáéíóúñÁÉÍÓÚÑ]+", titulo)[:8])
    if len(frase.split()) >= 4:
        for o in _serper("search", {"q": f'site:instagram.com "{frase}"', "gl": "co", "hl": "es", "num": 10}).get("organic") or []:
            _cand(o, "texto")
            if _es_post_ig(str(o.get("link") or "")):
                rev["texto"].append(str(o.get("link")).split("?")[0])
    # 3) Google Lens: portada + capturas del video
    caps = fotogramas(mp4)
    urls = [c for c in (v.get("covers") or [v.get("cover")]) if c][:1]
    vid = re.sub(r"\D", "", v.get("url") or "")[-12:] or str(int(time.time()))
    for k, b in enumerate(caps):
        u = _subir_fotograma(b, f"{vid}_{k}")
        if u:
            urls.append(u)
            rev["capturas"] += 1
    for u in urls:
        for o in _serper("lens", {"url": u, "gl": "co", "hl": "es"}).get("organic") or []:
            _cand(o, "lens")
    rev["lens"] = {l: c["por"].count("lens") for l, c in cands.items() if "lens" in c["por"]}
    # 4) La IA mira cada candidato: ¿es el MISMO video (misma escena) o solo el mismo producto?
    import ia
    if not caps:
        b = ia.bajar_imagen(urls[0]) if urls else None
        caps = [b] if b else []
    orden = sorted(cands.items(), key=lambda kv: (-("texto" in kv[1]["por"]) - ("autor" in kv[1]["por"]), -len(kv[1]["por"])))
    rev["revisados"], rev["dudosos"] = [], []
    for l, c in orden[:8]:
        img = None
        for u in c.get("imgs") or []:
            img = ia.bajar_imagen(u)
            if img and ia._a_jpeg(img):
                break
            img = None
        si, por_que = ia.mismo_video(caps, img) if img else (None, "sin miniatura")
        rev["revisados"].append(f"{l} → {'MISMO VIDEO' if si else 'otro' if si is False else 'sin confirmar'} ({por_que[:80]})")
        if si:
            pruebas.append(l)
        elif si is None and "texto" in c["por"] and re.search(r"/(reel|reels)/", l):
            # Un reel con la MISMA descripción exacta (8 palabras seguidas) casi siempre es el mismo video resubido.
            # Ante la duda, se rechaza: perder un producto cuesta menos que una penalización de Instagram.
            pruebas.append(l + " (mismo texto exacto)")
        elif si is None and ("texto" in c["por"] or "autor" in c["por"]):
            # No se pudo confirmar con imagen, pero el texto o el creador coinciden: señal fuerte, se descarta
            pruebas.append(l + " (no se pudo descartar)")
        elif si is None and "lens" in c["por"]:
            # Solo Google Lens (imagen parecida) y ninguna IA confirmó: suele ser el MISMO PRODUCTO en otro video.
            # No se rechaza (error de Luis 2-dic: mismo producto, video muy distinto); se avisa para que él lo mire.
            rev["dudosos"].append(l)
    return list(dict.fromkeys(pruebas))[:5]
