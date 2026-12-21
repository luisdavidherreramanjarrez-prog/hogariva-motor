"""Publicar por Zernio (Luis, 14-dic): una sola llave publica en Instagram (reel + historia) y TikTok.

Por qué: la app propia de Meta se trabó (la cuenta de Facebook tiene el número del papá de Luis y los códigos no le
llegan). Zernio es socio oficial de Meta y de TikTok: Luis conecta sus cuentas ahí con su usuario y contraseña de
Instagram/TikTok (sin crear app de desarrollador) y el sistema publica con la llave ZERNIO_KEY.
Gratis: las 2 primeras cuentas (Instagram + TikTok), publicaciones ilimitadas, métricas, comentarios y mensajes.

API v2: https://api.zernio.com/v2 · Authorization: Bearer ZERNIO_KEY · POST /posts con Idempotency-Key.
El video va por su dirección pública (MEDIOS_URL): Zernio lo descarga de ahí.
"""
import hashlib
import os
import time

import requests

API = os.environ.get("ZERNIO_API", "https://api.zernio.com/v2")
API_V1 = API.rsplit("/v2", 1)[0] + "/v1"


class ErrorZernio(Exception):
    def __init__(self, msg, pasajero=False):
        super().__init__(msg)
        self.pasajero = pasajero


def llave():
    return os.environ.get("ZERNIO_KEY", "").strip()


def _pedir(metodo, url, sesion=None, intentos=3, **kw):
    s = sesion or requests
    h = {"Authorization": f"Bearer {llave()}", **kw.pop("headers", {})}
    ultimo = None
    for i in range(intentos):
        try:
            r = s.request(metodo, url, headers=h, timeout=60, **kw)
        except requests.RequestException as e:
            ultimo = ErrorZernio(f"Zernio no respondió ({str(e)[:80]})", pasajero=True)
        else:
            if r.status_code in (429, 500, 502, 503, 504):
                ultimo = ErrorZernio(f"Zernio ocupado ({r.status_code})", pasajero=True)
            elif r.status_code >= 400:
                try:
                    msg = (r.json() or {}).get("error") or (r.json() or {}).get("message") or r.text
                except ValueError:
                    msg = r.text
                raise ErrorZernio(f"Zernio rechazó ({r.status_code}): {str(msg)[:200]}")
            else:
                return r.json() if r.content else {}
        time.sleep(2 * (i + 1))
    raise ultimo


def _lista(d):
    if isinstance(d, list):
        return d
    for k in ("data", "accounts", "items", "results"):
        if isinstance((d or {}).get(k), list):
            return d[k]
    return []


def cuentas(sesion=None):
    """{"instagram": id, "tiktok": id} de las cuentas conectadas en Zernio (o las fijadas en el .env)."""
    out = {}
    for x in _lista(_pedir("GET", f"{API}/accounts", sesion)):
        plat = str(x.get("platform") or "").lower()
        aid = x.get("id") or x.get("_id") or x.get("accountId")
        if plat and aid and plat not in out and x.get("isActive", True) is not False:
            out[plat] = str(aid)
    for plat, env in (("instagram", "ZERNIO_IG_ID"), ("tiktok", "ZERNIO_TT_ID")):
        if os.environ.get(env):
            out[plat] = os.environ[env]
    return out


def lista_cuentas(sesion=None):
    """21-dic: todas las cuentas conectadas en Zernio con su usuario: [{"red", "id", "usuario", "nombre"}]."""
    out = []
    for x in _lista(_pedir("GET", f"{API}/accounts", sesion)):
        if x.get("isActive", True) is False:
            continue
        out.append({"red": str(x.get("platform") or "").lower(), "id": str(x.get("id") or x.get("_id") or x.get("accountId") or ""),
                    "usuario": str(x.get("username") or x.get("handle") or "").lstrip("@").lower(),
                    "nombre": str(x.get("displayName") or x.get("name") or "")})
    return out


def _resultado(d, plat):
    """Id del post de Zernio y, si ya salió, el enlace en la red."""
    leg = next((p for p in d.get("platforms") or [] if str(p.get("platform") or "").lower() == plat), {})
    return {"id": str(d.get("id") or d.get("_id") or ""), "estado_zernio": d.get("status"),
            "id_red": leg.get("platformPostId"), "enlace": leg.get("platformPostUrl"), "via": "zernio"}


def audios_tendencia(cuenta, sesion=None):
    """21-dic (Luis): canciones en tendencia del catálogo de Instagram de la cuenta (lo que Meta deja usar a esa
    cuenta). [] si no se puede (p. ej. la cuenta se conectó sin Facebook Login)."""
    try:
        d = _pedir("GET", f"{API_V1}/accounts/{cuenta}/instagram/audio", sesion, intentos=1, params={"audioType": "music"})
    except Exception:
        return []
    return [a for a in (d or {}).get("audio") or [] if a.get("audioId")]


def publicar(plat, cuenta, video_url, texto, ia=False, historia=False, portada_url="", sesion=None, clave="",
             lugar=None, audio=None, tipo="video"):
    """Publica YA un video. plat: 'instagram' o 'tiktok'. historia=True: historia de Instagram.
    21-dic: lugar = id de página de Facebook de una ciudad de EE. UU. (etiqueta de ubicación); audio = audioId de una
    canción en tendencia (suena bajita debajo del sonido del video)."""
    opciones = {}
    if plat == "instagram":
        opciones = {"contentType": "story"} if historia else {"shareToFeed": True}
        if lugar and not historia:
            opciones["locationId"] = str(lugar)
        if audio and not historia and tipo == "video":
            opciones["audioConfiguration"] = {"audioId": str(audio), "audioVolume": 20, "videoVolume": 100}
    elif plat == "facebook" and historia:  # 21-dic: historias también en la página de Facebook
        opciones = {"contentType": "story"}
    elif plat == "tiktok":
        opciones = {"privacyLevel": "PUBLIC_TO_EVERYONE", "allowComment": True, "allowDuet": False, "allowStitch": False}
    if ia and not historia:
        opciones["isAiGenerated"] = True
    media = {"type": tipo, "url": video_url}
    if portada_url and not historia and plat == "instagram":
        media["thumbnail"] = portada_url
    cuerpo = {"content": "" if historia else texto, "mediaItems": [media], "publishNow": True,
              "platforms": [{"platform": plat, "accountId": cuenta, "platformOptions": opciones}]}
    # 21-dic: la cuenta va en la llave. Sin ella, republicar en la cuenta NUEVA un video que ya salió en la vieja daba
    # "idempotency_key_reused" (422) y Zernio lo rechazaba (pasó con el reel de las 2 p. m.).
    idem = hashlib.sha256(f"{clave or video_url}|{plat}|{cuenta}|{historia}|{lugar or ''}|{audio or ''}".encode()).hexdigest()[:40]
    d = _pedir("POST", f"{API}/posts", sesion, json=cuerpo, headers={"Idempotency-Key": idem})
    return _resultado(d.get("post") if isinstance(d.get("post"), dict) else d, plat)


def metricas(post_id, sesion=None):
    """{reach, views, saved, shares, comments, likes} del post (0 si la red no lo reporta)."""
    d = _pedir("GET", f"{API_V1}/analytics", sesion, params={"postId": post_id})
    a = d.get("analytics") if isinstance(d.get("analytics"), dict) else None
    if a is None:
        posts = _lista(d) or d.get("posts") or []
        a = (posts[0].get("analytics") if posts and isinstance(posts[0], dict) else {}) or {}
    return {"reach": a.get("reach") or 0, "views": a.get("views") or a.get("impressions") or 0, "saved": a.get("saves") or 0,
            "shares": a.get("shares") or 0, "comments": a.get("comments") or 0, "likes": a.get("likes") or 0}
