import io
import json
"""Búsqueda de videos de TikTok en cadena: Apify -> Google (Serper) + TikWM.
Cada camino devuelve la misma forma de video, así el resto del radar no cambia."""
import os
import re
import time

import requests
import turnos  # noqa: E402

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
# 16-dic (Luis pagó Apify Starter): Apify se usa SOLO en la revisión de Instagram por hashtag (ig_busqueda, con tope
# mensual). La búsqueda de TikTok y la consulta de perfiles por Apify quedan apagadas salvo APIFY_EXTRA=si.
APIFY_EXTRA = os.environ.get("APIFY_EXTRA", "").strip().lower() in ("si", "sí", "1", "true")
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
    if not APIFY_TOKEN or _apify_muerto or not APIFY_EXTRA:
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


TIKWM_ERROR = [""]  # último motivo por el que tikwm no devolvió el video (para explicarlo bien, no decir "privado" sin saber)


def tikwm_video(url):
    """Lee el video con tikwm (servicio gratis). Si tikwm falla o bloquea, lo lee de la página pública de TikTok."""
    TIKWM_ERROR[0] = ""
    for espera in (3, 6, 0):
        turnos.esperar("tikwm", 1.15)
        try:
            r = requests.get("https://www.tikwm.com/api/", params={"url": url, "hd": "1"}, timeout=45)  # 21-dic: con HD
            try:
                j = r.json() or {}
            except ValueError:  # tikwm devolvió una página (bloqueo) en vez de datos
                j = {"msg": "tikwm no devolvió datos (posible bloqueo)"}
            d = j.get("data") or {}
            if d:
                return d
            TIKWM_ERROR[0] = f"HTTP {r.status_code}: {str(j.get('msg') or '')[:120]}"
        except Exception as e:
            TIKWM_ERROR[0] = str(e)[:120]
        time.sleep(espera)
    d = ytdlp_video(url)
    if d:
        print(f"  (tikwm falló: {TIKWM_ERROR[0]} → leído con yt-dlp)", flush=True)
        TIKWM_ERROR[0] = ""
        return d
    d = tiktok_pagina(url)
    if d:
        print(f"  (tikwm falló: {TIKWM_ERROR[0]} → leído directo de la página de TikTok)", flush=True)
        TIKWM_ERROR[0] = ""
        return d
    return {}


def ytdlp_video(url):
    """Lee los números del video con yt-dlp (gratis, código abierto, se actualiza seguido). Mismo formato que tikwm."""
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 30}) as y:
            i = y.extract_info(url, download=False) or {}
    except Exception as e:
        TIKWM_ERROR[0] += f" · yt-dlp: {str(e)[:80]}"
        return {}
    if not i.get("id"):
        return {}
    # 21-dic: nunca la versión con marca de agua ("download"/"watermarked"); de las limpias, la de más resolución
    fmt = [f for f in i.get("formats") or [] if f.get("vcodec") not in (None, "none") and f.get("url")
           and "watermark" not in f"{f.get('format_note') or ''} {f.get('format_id') or ''}".lower()
           and not str(f.get("format_id") or "").startswith("download")]
    fmt.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0))
    return {"id": str(i["id"]), "video_id": str(i["id"]), "title": i.get("title") or i.get("description") or "",
            "create_time": int(i.get("timestamp") or 0), "duration": i.get("duration"),
            "play_count": i.get("view_count"), "digg_count": i.get("like_count"), "comment_count": i.get("comment_count"),
            "share_count": i.get("repost_count"), "collect_count": i.get("save_count"),
            "cover": i.get("thumbnail"), "play": fmt[-1]["url"] if fmt else None,
            "author": {"unique_id": i.get("uploader") or "", "nickname": i.get("channel") or ""}, "fuente": "yt-dlp"}


_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def tiktok_pagina(url):
    """Plan B: datos públicos de la página del video en tiktok.com, con los mismos nombres que usa tikwm.
    Si TikTok no muestra el video (privado, borrado o bloqueo) devuelve {}."""
    try:
        s = requests.Session()
        s.headers.update({"User-Agent": _UA, "Accept-Language": "es-MX,es;q=0.9"})
        r = s.get(url, timeout=45)
        m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', r.text, re.S)
        if not m:
            return {}
        vd = (json.loads(m.group(1)).get("__DEFAULT_SCOPE__") or {}).get("webapp.video-detail") or {}
        it = (vd.get("itemInfo") or {}).get("itemStruct") or {}
        if not it.get("id"):
            TIKWM_ERROR[0] += f" · TikTok: statusCode {vd.get('statusCode')}"
            return {}
        st, vi, au = it.get("stats") or {}, it.get("video") or {}, it.get("author") or {}
        d = {"id": it["id"], "title": it.get("desc") or "", "play_count": int(st.get("playCount") or 0),
             "share_count": int(st.get("shareCount") or 0), "digg_count": int(st.get("diggCount") or 0),
             "comment_count": int(st.get("commentCount") or 0), "create_time": int(it.get("createTime") or 0),
             "origin_cover": vi.get("originCover") or vi.get("cover") or "", "cover": vi.get("cover") or "",
             "author": {"unique_id": au.get("uniqueId") or ""}, "region": it.get("locationCreated") or "", "fuente_lectura": "tiktok.com"}
        play = vi.get("playAddr") or vi.get("downloadAddr")
        if play:  # el mp4 solo baja con las cookies de esta misma visita
            try:
                v = s.get(play, timeout=60, headers={"Referer": "https://www.tiktok.com/"})
                if v.status_code == 200 and 50000 < len(v.content) <= 18 * 1024 * 1024:
                    d["_mp4"] = v.content
            except Exception:
                pass
        return d
    except Exception as e:
        TIKWM_ERROR[0] += f" · TikTok: {str(e)[:80]}"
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


import rutas  # noqa: E402
FRAME_UP = rutas.frame_subir()
FRAME_GET = rutas.frame_leer()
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
    """Google (Serper). Si falla (sin créditos, clave mala, caído) lo anota: un 'no encontré nada' por falla NO es
    lo mismo que 'no está en Instagram'."""
    try:
        r = requests.post("https://google.serper.dev/" + ruta, headers={"X-API-KEY": SERPER_KEY}, json=body, timeout=60)
        REGISTRO[ruta] = REGISTRO.get(ruta, 0) + 1
        d = r.json() or {}
        if r.status_code != 200 or (d.get("message") and not d.get("organic")):
            raise RuntimeError(f"{r.status_code} {str(d.get('message') or '')[:60]}")
        return d
    except Exception as e:
        ULTIMA_REVISION_IG["fallos_serper"] = ULTIMA_REVISION_IG.get("fallos_serper", 0) + 1
        ULTIMA_REVISION_IG["error_serper"] = str(e)[:80]
        return {}


IG_APP = "936619743392459"


def perfil_ig(usuario):
    """Perfil de Instagram con ese mismo nombre y sus últimas publicaciones.
    1.º directo a Instagram (gratis); si Instagram bloquea al servidor, 2.º Apify (scraper de perfiles, ya conectado;
    el crédito gratis mensual alcanza para ~1.900 perfiles).
    (existe: True/False/None, [{"link","imgs","texto"}], nota). None = no se pudo saber (nunca se dice "no está")."""
    existe, posts, nota = _perfil_directo(usuario)
    if existe is None:  # Instagram bloqueó la consulta de afuera (429): se mira desde ADENTRO con la cuenta de búsqueda
        try:
            import ig_busqueda
            e3, p3, n3 = ig_busqueda.perfil(usuario)
            if e3 is not None:
                return e3, p3, n3 + " (cuenta de búsqueda)"
            nota += f"; cuenta de búsqueda: {n3}"
        except Exception as e:
            nota += f"; cuenta de búsqueda: {str(e)[:40]}"
    if existe is None and APIFY_TOKEN and APIFY_EXTRA:
        e2, p2, n2 = _perfil_apify(usuario)
        if e2 is not None:
            return e2, p2, n2 + " (vía Apify)"
        nota += f"; Apify: {n2}"
    return existe, posts, nota


def _perfil_apify(usuario):
    try:
        r = requests.post("https://api.apify.com/v2/acts/apify~instagram-profile-scraper/run-sync-get-dataset-items",
                          params={"timeout": 120}, headers={"Authorization": "Bearer " + APIFY_TOKEN},
                          json={"usernames": [usuario]}, timeout=150)
    except Exception as e:
        return None, [], f"no respondió ({str(e)[:40]})"
    if r.status_code not in (200, 201):
        return None, [], f"respondió {r.status_code}"
    try:
        items = r.json() or []
    except ValueError:
        return None, [], "respuesta rara"
    u = next((x for x in items if isinstance(x, dict) and str(x.get("username", "")).lower() == usuario.lower()), None)
    if not u:
        err = next((x.get("error") for x in items if isinstance(x, dict) and x.get("error")), "")
        return (False, [], "no existe esa cuenta en Instagram") if "not" in str(err).lower() else (None, [], err or "sin datos")
    posts = [{"link": x.get("url") or f"https://www.instagram.com/p/{x.get('shortCode')}/",
              "imgs": [y for y in (x.get("displayUrl"),) + tuple(x.get("images") or [])[:1] if y],
              "texto": str(x.get("caption") or "")[:200]} for x in (u.get("latestPosts") or [])[:12]]
    return True, posts, ("cuenta privada: no se ven sus publicaciones" if u.get("private") else f"{len(posts)} publicaciones recientes")


def _perfil_directo(usuario):
    try:
        r = requests.get("https://i.instagram.com/api/v1/users/web_profile_info/", params={"username": usuario}, timeout=30,
                         headers={"x-ig-app-id": IG_APP, "User-Agent": "Mozilla/5.0 (Linux; Android 13) Instagram 300.0.0.0"})
    except Exception as e:
        return None, [], f"Instagram no respondió ({str(e)[:50]})"
    if r.status_code == 404:
        return False, [], "no existe esa cuenta en Instagram"
    if r.status_code != 200:
        return None, [], f"Instagram respondió {r.status_code}"
    try:
        u = ((r.json() or {}).get("data") or {}).get("user")
    except ValueError:
        return None, [], "Instagram respondió algo raro"
    if not u:
        return False, [], "no existe esa cuenta en Instagram"
    posts = []
    for e in ((u.get("edge_owner_to_timeline_media") or {}).get("edges") or [])[:12]:
        n = e.get("node") or {}
        cap = ((((n.get("edge_media_to_caption") or {}).get("edges") or [{}])[0]).get("node") or {}).get("text", "")
        posts.append({"link": f"https://www.instagram.com/p/{n.get('shortcode')}/",
                      "imgs": [x for x in (n.get("thumbnail_src"), n.get("display_url")) if x], "texto": cap[:200]})
    privada = u.get("is_private")
    return True, posts, ("cuenta privada: no se ven sus publicaciones" if privada else f"{len(posts)} publicaciones recientes")


def ia_bajar(url):
    try:
        import ia
        return ia.bajar_imagen(url)
    except Exception:
        return None


def lens_gratis(imagen):
    """Búsqueda por IMAGEN gratis (librería abierta PicImageSearch, MIT): Google Lens (coincidencias exactas), Bing y
    Yandex. Sirve para encontrar el video resubido por OTRA cuenta de Instagram. Devuelve resultados con el formato
    de Serper (link, title, thumbnailUrl). Cada buscador que responde suma a ULTIMA_REVISION_IG["ok"]."""
    import asyncio

    async def _todo():
        from PicImageSearch import Bing, GoogleLens, Network, Yandex
        out = []
        async with Network(timeout=40) as c:
            for nombre, eng in (("lens", GoogleLens(client=c, search_type="exact_matches", hl="es", country="CO")),
                                ("bing", Bing(client=c)), ("yandex", Yandex(client=c))):
                try:
                    r = await eng.search(file=imagen)
                except Exception as e:
                    ULTIMA_REVISION_IG.setdefault("motores_imagen", {})[nombre] = "falló: " + str(e)[:40]
                    continue
                items = list(getattr(r, "raw", []) or []) + list(getattr(r, "pages_including", []) or []) + \
                    list(getattr(r, "visual_search", []) or [])
                ULTIMA_REVISION_IG.setdefault("motores_imagen", {})[nombre] = f"{len(items)} resultados"
                ULTIMA_REVISION_IG["ok"] = ULTIMA_REVISION_IG.get("ok", 0) + 1
                for it in items:
                    out.append({"link": getattr(it, "url", ""), "title": getattr(it, "title", "") or getattr(it, "name", ""),
                                "thumbnailUrl": getattr(it, "thumbnail", "") or getattr(it, "image_url", "")})
        return out
    try:
        return asyncio.run(_todo())
    except Exception as e:
        ULTIMA_REVISION_IG["error_imagen"] = str(e)[:60]
        return []


def _buscar_ig(q):
    """Buscar en Instagram GRATIS (DuckDuckGo: textos e imágenes, con miniatura para la huella digital).
    Serper solo si DuckDuckGo no trajo nada y hay créditos. Devuelve resultados con el formato de Serper."""
    out = []
    try:
        from ddgs import DDGS
        d = DDGS()

        def _pedir(f, **k):  # "No results found" = buscó y no hay nada (respuesta válida), no una falla
            ultimo = None
            for motor in ("bing, brave, yahoo, mojeek", "auto"):  # DuckDuckGo bloquea algunos servidores: se usan otros
                try:
                    return f(q, region="co-es", backend=motor, **k) or []
                except Exception as e:
                    if "no results" in str(e).lower():
                        return []
                    ultimo = e
            raise ultimo
        for o in _pedir(d.text, max_results=10):
            out.append({"link": o.get("href", ""), "title": o.get("title", ""), "snippet": o.get("body", "")})
        time.sleep(1.2)
        for o in _pedir(d.images, max_results=15):
            out.append({"link": o.get("url", ""), "title": o.get("title", ""), "imageUrl": o.get("image", ""),
                        "thumbnailUrl": o.get("thumbnail", "")})
        ULTIMA_REVISION_IG["ok"] = ULTIMA_REVISION_IG.get("ok", 0) + 1
    except Exception as e:
        ULTIMA_REVISION_IG["fallos"] = ULTIMA_REVISION_IG.get("fallos", 0) + 1
        ULTIMA_REVISION_IG["error"] = "DuckDuckGo: " + str(e)[:60]
    if not out and SERPER_KEY:
        res = _serper("search", {"q": q, "gl": "co", "hl": "es", "num": 10}).get("organic") or []
        if res:
            ULTIMA_REVISION_IG["ok"] = ULTIMA_REVISION_IG.get("ok", 0) + 1
        out += res
    return out


def _es_post_ig(l):
    return bool(re.search(r"instagram\.com/(?:[^/]+/)?(p|reel|reels)/", l))


# ---------- Huella digital de imágenes (matemática, sin IA, gratis) ----------
# Compara la miniatura de Instagram contra MUCHOS cuadros del video de TikTok (1 por segundo).
# Si es el mismo video, alguna captura coincide casi exacta (distancia baja). Si es otro video, ninguna coincide.
HUELLA_MISMO = 0.18   # <= esto: MISMO video (confirmado por cálculo)
HUELLA_OTRO = 0.36    # >= esto: OTRO video (videos distintos dieron 0.39-0.46 en pruebas reales)


def _huella(im, lado=16):
    """dHash de 16x16 = 256 bits. Resiste cambios de tamaño, compresión y brillo; no resiste otra escena."""
    from PIL import ImageOps
    g = ImageOps.grayscale(im).resize((lado + 1, lado))
    px = list(g.getdata())
    bits = 0
    for y in range(lado):
        for x in range(lado):
            bits = (bits << 1) | (1 if px[y * (lado + 1) + x] > px[y * (lado + 1) + x + 1] else 0)
    return bits


def _recortes(im):
    """La miniatura de Instagram puede venir completa (9:16), cuadrada (1:1) o 4:5: se prueba cada recorte del cuadro."""
    w, h = im.size
    out = [im]
    for r in (1.0, 0.8):  # ancho/alto
        ch = min(h, int(w / r))
        top = (h - ch) // 2
        out.append(im.crop((0, top, w, top + ch)))
    return out


def cuadros_densos(mp4, por_seg=3, maximo=240):
    """3 cuadros por segundo del video (máx 240), pequeños, para comparar huellas."""
    import subprocess, tempfile, glob
    if not mp4:
        return []
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "v.mp4")
        open(f, "wb").write(mp4)
        subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", f, "-vf", f"fps={por_seg},scale=240:-2", "-frames:v", str(maximo),
                        "-q:v", "5", os.path.join(d, "c%03d.jpg")], timeout=180)
        return [open(x, "rb").read() for x in sorted(glob.glob(os.path.join(d, "c*.jpg")))]


def _informativa(h):
    """Una huella casi toda 0 o toda 1 sale de un cuadro plano (negro, borroso, fondo liso o texto sobre color):
    se parece a cualquier otro cuadro plano. Esas huellas no sirven para acusar (falso 'ya está en Instagram' del 9-dic)."""
    n = bin(h).count("1")
    return 48 <= n <= 208


def huellas_cuadros(imagenes):
    """[(huella, imagen)] solo de cuadros con información; la imagen se guarda para que la IA mire el cuadro que coincidió."""
    from PIL import Image
    out = []
    for b in imagenes:
        try:
            im = Image.open(io.BytesIO(b)).convert("RGB")
        except Exception:
            continue
        for x in _recortes(im):
            h = _huella(x)
            if _informativa(h):
                out.append((h, b))
    return out


def huellas_video(imagenes):
    return [h for h, _ in huellas_cuadros(imagenes)]


def coincidencia(img_ig, cuadros):
    """(distancia, cuadro más parecido). 0.0 = idéntica, 0.5 = sin relación. (None, None) si no se puede medir."""
    from PIL import Image
    if not img_ig or not cuadros:
        return None, None
    try:
        h = _huella(Image.open(io.BytesIO(img_ig)).convert("RGB"))
    except Exception:
        return None, None
    if not _informativa(h):
        return None, None
    hs = [c if isinstance(c, int) else c[0] for c in cuadros]
    i = min(range(len(hs)), key=lambda k: bin(h ^ hs[k]).count("1"))
    return bin(h ^ hs[i]).count("1") / 256.0, (None if isinstance(cuadros[i], int) else cuadros[i][1])


def distancia_huella(img_ig, hs_video):
    return coincidencia(img_ig, hs_video)[0]


MAX_MP4 = 60 * 1024 * 1024


def bajar_mp4(url):
    """Baja el mp4 de un TikTok SIN marca de agua, en la mejor calidad que haya.
    21-dic (Luis): primero la versión HD sin marca (hdplay), después la normal sin marca (play). Ya NO se usa la que
    trae marca de agua (wmplay): si no hay versión limpia, devuelve None y el video no se publica.
    Hasta 60 MB (antes 18: los HD pesados se perdían). None si no se puede."""
    if "cjdropshipping.com/product/v-p-" in str(url):   # 25-dic: video del proveedor
        import sys
        from pathlib import Path
        sys.path[:0] = [r for r in [str(Path(__file__).resolve().parent.parent)] if r not in sys.path]
        from trabajador import videos_cj
        return videos_cj.bajar(url) if videos_cj.es(url) else None
    d = tikwm_video(url) or {}
    for u in (d.get("hdplay"), d.get("play")):
        if not u:
            continue
        if u.startswith("/"):
            u = "https://www.tikwm.com" + u
        try:
            r = requests.get(u, timeout=120, headers={"User-Agent": "Mozilla/5.0"})
            if 50000 < len(r.content) < MAX_MP4:
                return r.content
        except Exception:
            pass
    return None


def es_video_ia(url):
    """¿El video tiene la etiqueta de TikTok "contenido generado por IA"? Lee los datos oficiales del video
    (moderationAigcLabelType / IsAigc / ShowAIGC / AIGCDescription). True / False / None (no se pudo leer)."""
    import json as _j
    try:
        h = requests.get(url.split("?")[0], timeout=30, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/126 Safari/537.36", "Accept-Language": "es-CO,es;q=0.9"}).text
        m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', h, re.S)
        it = (((_j.loads(m.group(1)).get("__DEFAULT_SCOPE__") or {}).get("webapp.video-detail") or {}).get("itemInfo") or {}).get("itemStruct") or {}
    except Exception:
        return None
    if not it:
        return None
    return bool(it.get("IsAigc") or it.get("ShowAIGC") or str(it.get("moderationAigcLabelType") or "0") not in ("0", "")
                or str(it.get("AIGCDescription") or "").strip())


def video_en_instagram(v, mp4=None):
    """Verificación fuerte: ¿este video ya está en Instagram? Devuelve la lista de pruebas (vacía = no se encontró).
    1) Cuenta: ¿el creador tiene Instagram con el mismo nombre? (si sí, lo más probable es que lo subió allá)
    2) Texto: busca la descripción del video en Instagram.
    3) Imagen: Google Lens con la portada + 4 capturas del video; un post de Instagram cuenta si sale en 2+ capturas
       o si coincide con el autor o con el texto."""
    global ULTIMA_REVISION_IG
    rev = {"cuenta": None, "texto": [], "lens": {}, "capturas": 0, "fallos": 0, "ok": 0}
    ULTIMA_REVISION_IG = rev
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
    # 1) Cuenta del creador: directo a Instagram (gratis). Si existe, sus últimas publicaciones se comparan con la huella.
    if autor and not re.fullmatch(r"user\d+", autor):
        existe, posts, nota = perfil_ig(autor)
        rev["perfil"] = nota
        rev["autor"], rev["perfil_existe"] = autor, existe
        if existe is not None:
            rev["ok"] += 1
        if existe:
            rev["cuenta"] = f"https://www.instagram.com/{autor}/"
            for po in posts:
                _cand({"link": po["link"], "thumbnailUrl": (po["imgs"] or [""])[0], "imageUrl": (po["imgs"] or ["", ""])[-1]}, "autor")
            if not posts:  # no se pueden ver sus videos: queda la sospecha de siempre (misma cuenta = probablemente lo subió)
                pruebas.append(f"el creador @{autor} tiene Instagram con el mismo nombre ({nota}): {rev['cuenta']}")
    if autor and not re.fullmatch(r"user\d+", autor) and rev.get("cuenta") is None and not rev.get("perfil", "").startswith("no existe"):
        for o in _buscar_ig(f'site:instagram.com "{autor}"'):
            l = str(o.get("link") or "").lower().split("?")[0]
            if re.fullmatch(rf"https?://(www\.)?instagram\.com/{re.escape(autor)}/?", l):
                rev["cuenta"] = l
                pruebas.append(f"el creador @{autor} tiene Instagram con el mismo nombre: {l}")
            elif autor in (l + " " + str(o.get("title") or "") + " " + str(o.get("snippet") or "")).lower():
                _cand(o, "autor")
    # 2) Texto del video
    frase = " ".join(re.findall(r"[\wáéíóúñÁÉÍÓÚÑ]+", titulo)[:8])
    if len(frase.split()) >= 4:
        for o in _buscar_ig(f'site:instagram.com "{frase}"'):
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
    # Sin autor ni texto, buscar al menos por palabras del título
    if not (autor or len(frase.split()) >= 4):  # sin autor ni texto, la búsqueda por imagen es lo único que queda
        for o in _buscar_ig(f'site:instagram.com {" ".join(re.findall(r"[a-záéíóúñ]{4,}", titulo.lower())[:5])}'):
            _cand(o, "texto")
    # 2b) DENTRO de Instagram (cuenta de búsqueda): reels por las palabras y los hashtags del video
    try:
        import ig_busqueda
        tags = re.findall(r"#(\w+)", v.get("titulo") or "")
        clave = " ".join(re.findall(r"[a-záéíóúñ]{4,}", titulo.lower())[:4])
        for o in ig_busqueda.buscar([clave, v.get("producto") or ""], tags, producto=v.get("producto") or ""):
            _cand(o, "instagram")
        rev["dentro_ig"] = ig_busqueda.ESTADO["nota"]
        if re.match(r"[1-9]\d* reels revisados dentro de Instagram", ig_busqueda.ESTADO["nota"]):  # 16-dic: también con respaldo Apify
            rev["ok"] += 1
    except Exception as e:
        rev["dentro_ig"] = "falló: " + str(e)[:60]
    # 3a) Búsqueda por imagen GRATIS (Google Lens, Bing, Yandex) con la portada y 2 capturas del video
    portada_b = ia_bajar(urls[0]) if urls else None
    for b in ([portada_b] if portada_b else []) + list(caps[1:3]):
        for o in lens_gratis(b):
            _cand(o, "lens")
    # 3b) Google Lens exacto: SerpApi → SearchApi (planes gratis), uno de respaldo del otro
    try:
        import ig_busqueda
        lens2 = [o for u in urls[:2] for o in ig_busqueda.lens_exacto(u)]  # portada y 1.ª captura
        if lens2:
            rev["ok"] += 1
        for o in lens2:
            _cand(o, "lens")
    except Exception:
        pass
    # 3c) Serper (Google Lens pagado) solo si quedan créditos
    for u in urls if SERPER_KEY else []:
        lens = _serper("lens", {"url": u, "gl": "co", "hl": "es"}).get("organic") or []
        if lens:
            rev["ok"] += 1
        for o in lens:
            _cand(o, "lens")
    rev["lens"] = {l: c["por"].count("lens") for l, c in cands.items() if "lens" in c["por"]}
    # 4) Huella digital (cálculo, sin IA): miniatura de IG contra 1 cuadro por segundo del video.
    #    Solo si el cálculo queda en la zona gris, la IA mira; si tampoco confirma, se avisa (nunca se rechaza por "posible").
    import ia
    if not mp4 and v.get("url"):
        mp4 = bajar_mp4(v["url"])  # la búsqueda automática también se verifica con el video completo
    dens = cuadros_densos(mp4)
    if not caps and mp4:
        caps = fotogramas(mp4)
    portadas = [b for b in (ia.bajar_imagen(u) for u in (v.get("covers") or [v.get("cover")]) if u) if b]
    cuadros = huellas_cuadros(dens + portadas)
    rev["cuadros"] = len(dens)
    # Control: la portada del propio video debe dar distancia baja (prueba de que el cálculo funciona)
    if portadas and dens:
        dc = distancia_huella(portadas[0], huellas_video(dens))
        rev["control"] = None if dc is None else round(dc, 3)
    if not caps:
        b = ia.bajar_imagen(urls[0]) if urls else None
        caps = [b] if b else []
    orden = sorted(cands.items(), key=lambda kv: (-("texto" in kv[1]["por"]) - ("autor" in kv[1]["por"]), -len(kv[1]["por"])))
    rev["revisados"], rev["dudosos"] = [], []
    for l, c in orden[:40]:  # la huella es un cálculo rápido; la IA solo mira los de zona gris
        img = None
        for u in c.get("imgs") or []:
            img = ia.bajar_imagen(u)
            if img and ia._a_jpeg(img):
                break
            img = None
        dist, cuadro = coincidencia(img, cuadros) if img else (None, None)
        if dist is not None and dist <= HUELLA_MISMO:
            # El cálculo solo no basta para acusar: la IA (dos modelos) tiene que ver el mismo video, mirando
            # justo el cuadro que coincidió. Si la IA dice que no, es otro video; si no puede, se avisa sin rechazar.
            si, por_ia = ia.mismo_video(([cuadro] if cuadro else []) + caps, img)
            por_que = f"huella {round((1 - dist) * 100)}% igual a un cuadro · IA: " + por_ia
        elif dist is not None and dist >= HUELLA_OTRO:
            si, por_que = False, f"huella solo {round((1 - dist) * 100)}% parecida: ninguna escena coincide (cálculo)"
        else:
            si, por_que = ia.mismo_video(caps, img) if img else (None, "sin miniatura")
            if dist is not None:
                por_que = f"huella {round((1 - dist) * 100)}% (zona gris) · IA: " + por_que
        rev["revisados"].append(f"{l} → {'MISMO VIDEO' if si else 'otro' if si is False else 'sin confirmar'} ({por_que[:110]})")
        if si:
            pruebas.append(l)
        elif si is None:
            # Ninguna IA pudo confirmar que sea el MISMO video. Misma descripción o imagen parecida casi siempre es
            # el MISMO PRODUCTO en otro video (error de Luis 2-dic, dos veces). No se rechaza: se avisa para que él lo mire.
            rev["dudosos"].append(l)
    return list(dict.fromkeys(pruebas))[:5]
