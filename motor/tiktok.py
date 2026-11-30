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
                    "autor": ch.get("username") or "", "fuente": "apify"})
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


def _google(funcion, nombre, vistos):
    if not SERPER_KEY:
        return None
    qs = [{"q": funcion + " tiktok", "gl": "mx", "hl": "es", "num": 10, "tbs": "qdr:y"},
          {"q": nombre + " tiktok", "gl": "co", "hl": "es", "num": 10},
          {"q": "site:tiktok.com " + funcion, "gl": "mx", "hl": "es", "num": 10},
          {"q": "site:tiktok.com " + nombre, "gl": "es", "hl": "es", "num": 10}]
    bs = []
    for ruta, cuerpo in (("search", qs), ("videos", [{"q": funcion + " tiktok", "gl": "mx", "hl": "es"}])):
        try:
            r = requests.post("https://google.serper.dev/" + ruta, headers={"X-API-KEY": SERPER_KEY}, timeout=60, json=cuerpo)
            if r.status_code == 200:
                j = r.json()
                bs += j if isinstance(j, list) else [j]
        except Exception:
            pass
    links = []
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
             "autor": (d.get("author") or {}).get("unique_id") or "", "fuente": "google",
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
