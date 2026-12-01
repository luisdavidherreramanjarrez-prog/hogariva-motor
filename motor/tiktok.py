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


def video_en_instagram(v):
    """¿Este mismo video ya está subido en Instagram? 1) búsqueda gratis por el texto del video y el autor;
    2) si hay Serper, búsqueda por imagen (Lens) de la portada, solo resultados de Instagram."""
    pistas = []
    palabras = " ".join(re.sub(r"#\S+|@\S+", "", v.get("titulo", "")).split()[:8])
    consultas = []
    if len(palabras) > 15:
        consultas.append(('site:instagram.com "' + palabras + '"', "co-es"))
    if v.get("autor"):
        consultas.append(("site:instagram.com " + v["autor"], "mx-es"))
    for l in _ddg(consultas):
        if re.search(r"instagram\.com/(p|reel|reels)/", l):
            pistas.append(l.split("?")[0])
    if not pistas and SERPER_KEY and v.get("cover"):
        try:
            r = requests.post("https://google.serper.dev/lens", headers={"X-API-KEY": SERPER_KEY}, timeout=60,
                              json={"url": v["cover"], "gl": "co", "hl": "es"})
            REGISTRO["lens"] = REGISTRO.get("lens", 0) + 1
            for o in (r.json() or {}).get("organic") or []:
                l = str(o.get("link") or "")
                if re.search(r"instagram\.com/(p|reel|reels)/", l):
                    pistas.append(l.split("?")[0])
        except Exception:
            pass
    return list(dict.fromkeys(pistas))[:3]
