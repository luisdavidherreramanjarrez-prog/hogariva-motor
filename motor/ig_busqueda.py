"""Búsqueda DENTRO de Instagram (como la lupa de la app) para saber si un video ya fue resubido por cualquier cuenta.

Usa una CUENTA DE BÚSQUEDA secundaria de Luis (nunca la de la tienda): si Instagram la limita, la tienda no se
entera. La sesión se guarda en el servidor para no iniciar sesión cada vez (iniciar sesión seguido es lo que
Instagram vigila). Busca:
- Reels por palabras (la pestaña "Reels" de la búsqueda): las palabras del video y el nombre del producto.
- Reels por hashtags del video.
Cada resultado trae su miniatura, que después se compara con la huella digital del video (cálculo, no "parece").
Si no hay cuenta configurada o Instagram pide verificación, devuelve [] con la nota: nunca dice "no está".
"""
import json
import os
import time
from pathlib import Path

USUARIO = os.environ.get("IG_BUSCADOR_USER", "").strip()
CLAVE = os.environ.get("IG_BUSCADOR_CLAVE", "").strip()
SESION = Path(os.environ.get("IG_SESION", "/medios/.ig_busqueda_sesion.json"))
_CLIENTE = [None]
ESTADO = {"nota": ""}


def cliente():
    if _CLIENTE[0] is not None:
        return _CLIENTE[0]
    if not (USUARIO and CLAVE):
        ESTADO["nota"] = "sin cuenta de búsqueda de Instagram configurada"
        return None
    try:
        from instagrapi import Client
        c = Client()
        c.delay_range = [2, 5]  # pausas humanas entre llamadas
        if SESION.exists():
            c.load_settings(SESION)
        c.login(USUARIO, CLAVE)
        try:
            SESION.parent.mkdir(parents=True, exist_ok=True)
            c.dump_settings(SESION)
        except OSError:
            pass
        _CLIENTE[0] = c
        return c
    except Exception as e:
        ESTADO["nota"] = "Instagram no dejó entrar a la cuenta de búsqueda: " + str(e)[:80]
        return None


def _medios(obj, out):
    """Encuentra los reels en la respuesta cruda (la forma cambia según la versión de Instagram)."""
    if isinstance(obj, dict):
        if obj.get("code") and (obj.get("image_versions2") or obj.get("thumbnail_url")):
            cands = ((obj.get("image_versions2") or {}).get("candidates") or [])
            thumb = obj.get("thumbnail_url") or (cands[-1].get("url") if cands else "")
            cap = obj.get("caption") or {}
            out.append({"link": f"https://www.instagram.com/reel/{obj['code']}/", "thumbnailUrl": thumb,
                        "title": (cap.get("text") if isinstance(cap, dict) else str(cap or ""))[:160]})
        for v in obj.values():
            _medios(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _medios(v, out)
    return out


def buscar(consultas, hashtags=(), por_consulta=30):
    """[{"link","thumbnailUrl","title"}] de reels de Instagram para esas palabras y hashtags."""
    c = cliente()
    if c is None:
        return []
    out, vistos = [], set()
    for q in [x for x in consultas if x][:3]:
        try:
            for m in _medios(c.fbsearch_reels_v2(q), [])[:por_consulta]:
                if m["link"] not in vistos:
                    vistos.add(m["link"])
                    out.append(m)
        except Exception as e:
            ESTADO["nota"] = f"la búsqueda '{q}' falló: {str(e)[:60]}"
        time.sleep(2)
    for h in [x.lstrip("#") for x in hashtags if x][:2]:
        try:
            for m in c.hashtag_medias_reels_v1(h, amount=por_consulta):
                link = f"https://www.instagram.com/reel/{m.code}/"
                if link not in vistos:
                    vistos.add(link)
                    out.append({"link": link, "thumbnailUrl": str(m.thumbnail_url or ""), "title": (m.caption_text or "")[:160]})
        except Exception as e:
            ESTADO["nota"] = f"el hashtag #{h} falló: {str(e)[:60]}"
        time.sleep(2)
    ESTADO["nota"] = ESTADO["nota"] or f"{len(out)} reels revisados dentro de Instagram"
    return out


def serpapi_lens(url_imagen):
    """Google Lens 'coincidencias exactas' con SerpApi (plan gratis: 250 al mes). Formato de Serper."""
    import requests
    llave = os.environ.get("SERPAPI_KEY", "").strip()
    if not (llave and url_imagen):
        return []
    try:
        r = requests.get("https://serpapi.com/search.json", timeout=60,
                         params={"engine": "google_lens", "url": url_imagen, "type": "exact_matches", "api_key": llave})
        d = r.json() if r.status_code == 200 else {}
    except Exception:
        return []
    return [{"link": x.get("link", ""), "title": x.get("title", ""), "thumbnailUrl": x.get("thumbnail", "")}
            for x in (d.get("exact_matches") or d.get("visual_matches") or [])]
