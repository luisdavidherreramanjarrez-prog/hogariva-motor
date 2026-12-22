"""Módulo de Contenido · publica un video preparado como Reel en Instagram y en la página de Facebook.

Usa solo la API oficial de Meta (Graph API). Lee la carpeta que dejó `preparar.py`
(reel.mp4, portada.jpg, textos.json, manifiesto.json) y anota el resultado en el manifiesto.

Reglas:
- Cada plataforma va por su lado: si una falla, la otra sigue.
- Nunca publica dos veces lo mismo: si el manifiesto ya tiene el id de esa plataforma, la salta.
- Sin credenciales queda "no configurada" y no llama a nadie.
- La etiqueta de IA (is_ai_generated) se pone solo si el manifiesto dice que el video la necesita.
- Errores pasajeros de Meta (servicio caído, límite de llamadas) se reintentan con espera creciente.

El video tiene que estar en una dirección pública (Meta lo descarga de ahí): MEDIOS_URL + nombre de la carpeta.

Variables de entorno (dos formas de conectar Instagram; la nueva no necesita página de Facebook):
  IG_TOKEN      token de "Instagram API con inicio de sesión de Instagram" (graph.instagram.com) — la que usamos
  IG_ID         id de la cuenta profesional de Instagram para ese token
  META_TOKEN    (alternativa) token de la página de Facebook con permisos de Instagram (graph.facebook.com)
  IG_USER_ID    (alternativa) id de la cuenta profesional de Instagram
  FB_PAGE_ID    id de la página de Facebook
  MEDIOS_URL    dirección pública donde se sirven las carpetas preparadas (https://...)
  GRAPH_VERSION versión de la API (por defecto v25.0)
  ZERNIO_KEY    (14-dic, la forma principal) llave de Zernio: publica en Instagram (reel + historia) y TikTok sin app
                propia de Meta. Si está, se usa Zernio; si no, la API de Meta de siempre.

Uso:
  python -m contenido.publicar CARPETA [--solo instagram|facebook] [--prueba]
"""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import requests

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

GRAPH = "https://graph.facebook.com"
GRAPH_IG = "https://graph.instagram.com"
RUPLOAD = "https://rupload.facebook.com/video-upload"
PASAJEROS = {1, 2, 4, 17, 32, 341, 613, 9004, 2207003, 2207020}  # códigos de Meta que vale la pena reintentar


class ErrorMeta(Exception):
    def __init__(self, msg, codigo=None, pasajero=False):
        super().__init__(msg)
        self.codigo, self.pasajero = codigo, pasajero


def _db():
    if not os.environ.get("PG_CLAVE") or os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        db = cola.conectar()
        db.execute("CREATE TABLE IF NOT EXISTS bm.token_ig (id int PRIMARY KEY DEFAULT 1, token text, vence timestamptz, "
                   "renovado timestamptz DEFAULT now())")
        return db
    except Exception:
        return None


def token_ig():
    """16-dic: el token de Instagram dura 60 días. El renovado (bm.token_ig) manda sobre el del .env."""
    db = _db()
    if db is not None:
        try:
            with db:
                r = db.execute("SELECT token FROM bm.token_ig WHERE id=1 AND vence > now()").fetchone()
            if r and r[0]:
                return r[0]
        except Exception:
            pass
    return os.environ.get("IG_TOKEN", "").strip()


def renovar_token_ig(sesion=None):
    """Renueva el token largo de Instagram (válido 60 días) y lo guarda en bm.token_ig. Corre cada semana."""
    tok = token_ig()
    if not tok:
        return {"nota": "sin IG_TOKEN: nada que renovar"}
    s = sesion or requests.Session()
    try:
        r = s.get("https://graph.instagram.com/refresh_access_token",
                  params={"grant_type": "ig_refresh_token", "access_token": tok}, timeout=60)
        d = r.json() if r.content else {}
    except (requests.RequestException, ValueError) as e:
        return {"error": f"Instagram no respondió: {str(e)[:80]}"}
    nuevo = d.get("access_token")
    if r.status_code != 200 or not nuevo:
        return {"error": f"no pude renovar el token de Instagram: {str(d.get('error') or d)[:160]}"}
    db = _db()
    if db is not None:
        with db:
            db.execute("INSERT INTO bm.token_ig (id, token, vence, renovado) VALUES (1, %s, now() + make_interval(secs => %s), now()) "
                       "ON CONFLICT (id) DO UPDATE SET token=EXCLUDED.token, vence=EXCLUDED.vence, renovado=now()",
                       (nuevo, int(d.get("expires_in") or 5184000)))
    return {"nota": f"token de Instagram renovado por {int(d.get('expires_in') or 5184000) // 86400} días"}


def _config():
    c = {k: os.environ.get(k, "").strip() for k in ("META_TOKEN", "IG_USER_ID", "FB_PAGE_ID", "MEDIOS_URL", "IG_TOKEN", "IG_ID")}
    if c["IG_TOKEN"]:
        c["IG_TOKEN"] = token_ig() or c["IG_TOKEN"]
    c["VERSION"] = os.environ.get("GRAPH_VERSION", "v25.0")
    return c


class Meta:
    """Cliente mínimo de la Graph API con reintentos. `sesion` se puede cambiar en las pruebas."""

    def __init__(self, token, version, sesion=None, espera=2.0, host=GRAPH):
        self.token, self.version, self.host = token, version, host
        self.s = sesion or requests.Session()
        self.espera = espera

    def _llamar(self, metodo, url, intentos=4, **kw):
        for i in range(intentos):
            try:
                r = self.s.request(metodo, url, timeout=120, **kw)
                d = r.json() if r.content else {}
            except (requests.ConnectionError, requests.Timeout, ValueError) as e:
                if i == intentos - 1:
                    raise ErrorMeta(f"sin respuesta de Meta: {e}", pasajero=True)
                time.sleep(self.espera * 2 ** i)
                continue
            err = d.get("error") if isinstance(d, dict) else None
            if r.status_code < 400 and not err:
                return d
            err = err or {}
            codigo = err.get("code")
            pasajero = r.status_code >= 500 or codigo in PASAJEROS or err.get("is_transient")
            if pasajero and i < intentos - 1:
                time.sleep(self.espera * 2 ** i)
                continue
            raise ErrorMeta(err.get("error_user_msg") or err.get("message") or f"HTTP {r.status_code}",
                            codigo, bool(pasajero))
        raise ErrorMeta("agoté los intentos", pasajero=True)

    def get(self, ruta, **params):
        params["access_token"] = self.token
        return self._llamar("GET", f"{self.host}/{self.version}/{ruta}", params=params)

    def post(self, ruta, **datos):
        datos["access_token"] = self.token
        return self._llamar("POST", f"{self.host}/{self.version}/{ruta}", data=datos)

    def rupload(self, video_id, file_url):
        return self._llamar("POST", f"{RUPLOAD}/{self.version}/{video_id}",
                            headers={"Authorization": f"OAuth {self.token}", "file_url": file_url})


def leyenda(textos):
    """Texto que acompaña al Reel: descripción + llamada a la acción + hashtags."""
    partes = [textos.get("descripcion", "").strip(), textos.get("cta", "").strip(),
              " ".join(textos.get("hashtags", [])[:5])]
    return "\n\n".join(p for p in partes if p)[:2200]


def publicar_instagram(meta, ig_user, video_url, portada_url, texto, ia=False, esperar_max=600, cada=10):
    datos = {"media_type": "REELS", "video_url": video_url, "caption": texto, "share_to_feed": "true"}
    if portada_url:
        datos["cover_url"] = portada_url
    if ia:
        datos["is_ai_generated"] = "true"
    contenedor = meta.post(f"{ig_user}/media", **datos)["id"]
    inicio = time.time()
    while True:
        st = meta.get(contenedor, fields="status_code,status").get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise ErrorMeta(f"Instagram no pudo procesar el video ({st})")
        if time.time() - inicio > esperar_max:
            raise ErrorMeta("Instagram tardó demasiado procesando el video", pasajero=True)
        time.sleep(cada)
    media = meta.post(f"{ig_user}/media_publish", creation_id=contenedor)["id"]
    enlace = meta.get(media, fields="permalink").get("permalink")
    return {"id": media, "enlace": enlace, "contenedor": contenedor}


def publicar_historia(meta, ig_user, video_url, esperar_max=600, cada=10):
    """La misma pieza como historia (24 h). Las destacadas no se pueden armar por la API: aviso diario a Luis."""
    contenedor = meta.post(f"{ig_user}/media", media_type="STORIES", video_url=video_url)["id"]
    inicio = time.time()
    while True:
        st = meta.get(contenedor, fields="status_code").get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise ErrorMeta(f"Instagram no pudo procesar la historia ({st})")
        if time.time() - inicio > esperar_max:
            raise ErrorMeta("Instagram tardó demasiado procesando la historia", pasajero=True)
        time.sleep(cada)
    return {"id": meta.post(f"{ig_user}/media_publish", creation_id=contenedor)["id"]}


def publicar_facebook(meta, page_id, video_url, texto, esperar_max=600, cada=10):
    inicio_d = meta.post(f"{page_id}/video_reels", upload_phase="start")
    vid = inicio_d["video_id"]
    meta.rupload(vid, video_url)
    meta.post(f"{page_id}/video_reels", upload_phase="finish", video_id=vid,
              video_state="PUBLISHED", description=texto)
    inicio = time.time()
    while True:
        st = (meta.get(vid, fields="status").get("status") or {})
        estado = st.get("video_status")
        fallo = next((st.get(f, {}).get("error") for f in ("uploading_phase", "processing_phase", "publishing_phase")
                      if isinstance(st.get(f), dict) and st[f].get("status") == "error"), None)
        if fallo:
            raise ErrorMeta(f"Facebook rechazó el video: {fallo}")
        if estado in ("ready", "published") or (st.get("publishing_phase") or {}).get("status") == "complete":
            break
        if time.time() - inicio > esperar_max:
            return {"id": vid, "enlace": f"https://www.facebook.com/reel/{vid}", "aviso": "sigue procesando"}
        time.sleep(cada)
    return {"id": vid, "enlace": f"https://www.facebook.com/reel/{vid}"}


def publicar_por_zernio(carpeta, m, pubs, video_url, portada_url, texto, ia, solo=None, prueba=False, sesion=None):
    """Instagram (reel + historia) y TikTok por Zernio. Mismas reglas: nunca dos veces, cada red por su lado."""
    import zernio
    try:
        cuentas = zernio.cuentas(sesion) if not prueba else {"instagram": "prueba", "tiktok": "prueba"}
    except zernio.ErrorZernio as e:
        for plat in ("instagram", "historia", "tiktok"):
            if (pubs.get(plat) or {}).get("estado") not in ("publicado", "omitida"):
                pubs[plat] = {"estado": "error", "mensaje": str(e), "reintentar": e.pasajero, "via": "zernio"}
        return pubs
    for plat in ("instagram", "historia", "tiktok"):
        red = "instagram" if plat == "historia" else plat
        if solo and red != solo:
            continue
        previo = pubs.get(plat) or {}
        if previo.get("estado") in ("publicado", "omitida"):
            continue  # nunca dos veces
        if not cuentas.get(red):
            pubs[plat] = {"estado": "omitida" if red == "tiktok" else "no configurada", "via": "zernio",
                          "motivo": f"no hay cuenta de {red} conectada en Zernio", "falta": [f"cuenta de {red} en Zernio"]}
            continue
        if plat == "historia" and (pubs.get("instagram") or {}).get("estado") != "publicado":
            continue  # la historia sale después del reel
        if prueba:
            pubs[plat] = {"estado": "prueba", "video_url": video_url, "texto": texto, "ia": ia, "via": "zernio"}
            continue
        try:
            r = zernio.publicar(red, cuentas[red], video_url, texto, ia=ia, historia=plat == "historia",
                                portada_url=portada_url, sesion=sesion, clave=carpeta.name)
            pubs[plat] = {"estado": "publicado", "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}
        except zernio.ErrorZernio as e:
            pubs[plat] = {"estado": "error", "mensaje": str(e), "reintentar": e.pasajero,
                          "intentos": previo.get("intentos", 0) + 1, "via": "zernio"}
            if plat in ("historia", "tiktok"):  # extras: si fallan no frenan el reel de Instagram
                pubs[plat]["estado"] = "omitida"
    pubs.setdefault("facebook", {"estado": "omitida", "motivo": "publicación por Zernio (Instagram y TikTok)"})
    return pubs


def publicar(carpeta, solo=None, prueba=False, sesion=None, espera=2.0, cada=10):
    carpeta = Path(carpeta)
    m = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    t = json.loads((carpeta / "textos.json").read_text(encoding="utf-8"))
    pubs = m.setdefault("publicaciones", {})
    c = _config()
    base = c["MEDIOS_URL"].rstrip("/") + "/" + carpeta.name if c["MEDIOS_URL"] else ""
    video_url, portada_url = base + "/reel.mp4", base + "/portada.jpg"
    texto, ia = leyenda(t), bool(m.get("tiene_ia"))
    if os.environ.get("ZERNIO_KEY", "").strip() and base:
        # 14-dic: se publica por Zernio (Instagram + TikTok, sin app propia de Meta)
        publicar_por_zernio(carpeta, m, pubs, video_url, portada_url, texto, ia, solo, prueba, sesion)
        if necesita_repuesto(pubs.get("instagram")) and not prueba and solo in (None, "instagram"):
            # 16-dic (Luis): repuesto AUTOMÁTICO para que la cola siga: 1) API oficial de Meta (gratis), 2) Upload-Post
            ig_zernio = dict(pubs.get("instagram") or {})
            if meta_configurada(c):
                pubs["instagram"] = {**ig_zernio, "estado": "error"}
                _publicar_meta(carpeta, m, pubs, c, base, video_url, portada_url, texto, ia, "instagram", False, sesion, espera,
                               cada)
                if (pubs.get("instagram") or {}).get("estado") == "publicado":
                    pubs["instagram"]["via"] = "meta (repuesto de Zernio)"
            if necesita_repuesto(pubs.get("instagram"), forzar=True):
                r = publicar_upload_post(video_url, texto, carpeta.parent)
                if r.get("estado") == "publicado":
                    pubs["instagram"] = r
                else:
                    pubs["instagram"] = {**(pubs.get("instagram") or ig_zernio), "repuestos": r.get("mensaje")}
        (carpeta / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
        return pubs
    return _publicar_meta(carpeta, m, pubs, c, base, video_url, portada_url, texto, ia, solo, prueba, sesion, espera, cada)


def cuenta_usa(letra, sesion=None):
    """(red, id de Zernio) de la cuenta A o B de Estados Unidos, o None si no está configurada.
    USA_CUENTA_A / USA_CUENTA_B = "instagram:@usuario", "facebook:@usuario" o "instagram:ID".
    21-dic (Luis): ANTES, sin esto, A era "el Instagram conectado en Zernio" y los videos en inglés salieron en la
    cuenta VIEJA. Ahora sin configurar no se publica nada (llega un aviso con las cuentas que ve Zernio)."""
    v = os.environ.get(f"USA_CUENTA_{letra}", "").strip()
    if ":" not in v:
        return None
    red, cid = (x.strip() for x in v.split(":", 1))
    red = red.lower()
    if cid.startswith("@"):
        import zernio
        u = cid.lstrip("@").lower()
        c = next((x for x in zernio.lista_cuentas(sesion) if x["red"] == red and x["usuario"] == u), None)
        return (red, c["id"]) if c else None
    return red, cid


def cuentas_vistas(sesion=None):
    """Texto corto con las cuentas que Zernio tiene conectadas (para el aviso de Telegram)."""
    try:
        import zernio
        cs = zernio.lista_cuentas(sesion)
    except Exception:
        return ""
    return ", ".join(f"{c['red']} @{c['usuario'] or c['nombre']}" for c in cs) or "ninguna"


def lugares_usa():
    """Ciudades de EE. UU. para la etiqueta de ubicación: USA_LUGARES="Houston, TX=1234;Dallas, TX=5678" (id de la
    página de Facebook del lugar). Vacío = sin etiqueta."""
    out = []
    for parte in os.environ.get("USA_LUGARES", "").split(";"):
        nombre, _, pid = parte.rpartition("=")
        if nombre.strip() and pid.strip().isdigit():
            out.append((nombre.strip(), pid.strip()))
    return out


def alcance_usa(red, cuenta, clave, sesion=None):
    """21-dic (Luis): que los reels lleguen a EE. UU.: una ciudad de EE. UU. y una canción en tendencia (bajita).
    Se reparte por video (siempre la misma para el mismo video). Si algo falla, el reel sale igual sin eso."""
    import zernio
    n = int(hashlib.sha1(str(clave).encode()).hexdigest()[:8], 16)
    out = {}
    lugares = lugares_usa()
    if lugares:
        out["lugar"] = lugares[n % len(lugares)][1]
    if os.environ.get("USA_AUDIO", "1") != "0":
        tops = zernio.audios_tendencia(cuenta, sesion)[:10]
        if tops:
            out["audio"] = tops[n % len(tops)]["audioId"]
    return out


def _historia_usa(pubs, carpeta, letra, destino, sesion=None, prueba=False):
    """21-dic (Luis): el video también como historia (Instagram y Facebook) para más vías de tráfico. Solo después de
    que el reel salió; si falla no afecta al reel; nunca dos veces (máximo 3 intentos)."""
    import zernio
    clave, clave_h = f"usa_{letra}", f"usa_{letra}_historia"
    if not destino or prueba or (pubs.get(clave) or {}).get("estado") != "publicado":
        return
    if (pubs.get(clave_h) or {}).get("estado") == "publicado" or int((pubs.get(clave_h) or {}).get("intentos") or 0) >= 3:
        return
    c = _config()
    if not c["MEDIOS_URL"]:
        return
    red, cid = destino
    try:
        r = zernio.publicar(red, cid, c["MEDIOS_URL"].rstrip("/") + "/" + Path(carpeta).name + "/reel.mp4", "",
                            historia=True, sesion=sesion, clave=f"{Path(carpeta).name}:{letra}:h")
        pubs[clave_h] = {"estado": "publicado", "red": red, "cuenta": cid, "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}
    except zernio.ErrorZernio as e:
        prev = pubs.get(clave_h) or {}
        pubs[clave_h] = {"estado": "error", "red": red, "mensaje": str(e), "intentos": int(prev.get("intentos") or 0) + 1}


def publicar_usa(carpeta, letra, sesion=None, prueba=False):
    """Publica un reel de Estados Unidos en la cuenta A o B. Nunca dos veces (queda anotado en el manifiesto)."""
    import zernio
    carpeta = Path(carpeta)
    m = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    t = json.loads((carpeta / "textos.json").read_text(encoding="utf-8"))
    pubs = m.setdefault("publicaciones", {})
    clave = f"usa_{letra}"
    destino = cuenta_usa(letra, sesion)
    previo = pubs.get(clave) or {}
    # 21-dic: "publicado" solo cuenta si fue en la cuenta configurada AHORA. Lo que salió en la cuenta vieja (sin "cuenta"
    # anotada, o con otra) se vuelve a publicar en la nueva.
    if previo.get("estado") == "publicado" and (not destino or previo.get("cuenta") == destino[1]):
        antes = json.dumps(pubs.get(f"usa_{letra}_historia"), sort_keys=True, default=str)
        _historia_usa(pubs, carpeta, letra, destino, sesion, prueba)
        if json.dumps(pubs.get(f"usa_{letra}_historia"), sort_keys=True, default=str) != antes:
            (carpeta / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
        return pubs
    if previo.get("estado") == "publicado":
        pubs.setdefault("historial", []).append({**previo, "clave": clave})
    if not destino:
        pubs[clave] = {"estado": "no configurada", "falta": [f"cuenta {letra} de Estados Unidos en Zernio"]}
    else:
        c = _config()
        base = c["MEDIOS_URL"].rstrip("/") + "/" + carpeta.name if c["MEDIOS_URL"] else ""
        red, cid = destino
        if prueba:
            pubs[clave] = {"estado": "prueba", "red": red, "texto": leyenda(t)}
        else:
            try:
                extra = alcance_usa(red, cid, carpeta.name, sesion) if red == "instagram" else {}
                if m.get("propio"):  # 22-dic: nuestro video trae su voz y su remate: sin canción encima
                    extra.pop("audio", None)
                try:
                    r = zernio.publicar(red, cid, base + "/reel.mp4", leyenda(t), ia=bool(m.get("tiene_ia")),
                                        portada_url=base + "/portada.jpg", sesion=sesion, clave=f"{carpeta.name}:{letra}", **extra)
                except zernio.ErrorZernio as e:
                    if not extra or e.pasajero:
                        raise
                    extra = {}  # si la ciudad o la canción dan problema, sale igual sin ellas
                    r = zernio.publicar(red, cid, base + "/reel.mp4", leyenda(t), ia=bool(m.get("tiene_ia")),
                                        portada_url=base + "/portada.jpg", sesion=sesion, clave=f"{carpeta.name}:{letra}")
                r = {**r, **{k: v for k, v in extra.items() if v}}
                pubs[clave] = {"estado": "publicado", "red": red, "cuenta": cid, "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}
            except zernio.ErrorZernio as e:
                prev = pubs.get(clave) or {}
                pubs[clave] = {"estado": "error", "red": red, "mensaje": str(e), "reintentar": e.pasajero,
                               "intentos": int(prev.get("intentos") or 0) + 1}
    _historia_usa(pubs, carpeta, letra, destino, sesion, prueba)
    (carpeta / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return pubs


def necesita_repuesto(ig, forzar=False):
    """16-dic: Instagram falló por Zernio. Se pasa al repuesto si el error no es pasajero o si ya falló 2 veces (así un
    corte de un minuto no publica por dos lados)."""
    ig = ig or {}
    if ig.get("estado") != "error":
        return False
    return forzar or not ig.get("reintentar") or int(ig.get("intentos") or 0) >= 2


def meta_configurada(c):
    return bool((c["IG_TOKEN"] and c["IG_ID"]) or (c["META_TOKEN"] and c["IG_USER_ID"])) and bool(c["MEDIOS_URL"])


UPLOAD_POST_MES = int(os.environ.get("UPLOADPOST_MES", "10"))  # plan gratis: 10 subidas al mes (sin TikTok)


def publicar_upload_post(video_url, texto, medios, sesion=None):
    """Último repuesto de Instagram: Upload-Post (plan gratis, 10 al mes). El video va por link público."""
    llave, usuario = os.environ.get("UPLOADPOST_KEY", "").strip(), os.environ.get("UPLOADPOST_USUARIO", "").strip()
    if not (llave and usuario and video_url):
        return {"estado": "error", "mensaje": "Upload-Post sin configurar (UPLOADPOST_KEY y UPLOADPOST_USUARIO)"}
    marca = Path(medios) / f".uploadpost_{time.strftime('%Y-%m')}"
    try:
        usados = int(marca.read_text() or 0) if marca.exists() else 0
    except (OSError, ValueError):
        usados = 0
    if usados >= UPLOAD_POST_MES:
        return {"estado": "error", "mensaje": f"Upload-Post: ya se usaron las {UPLOAD_POST_MES} subidas gratis del mes"}
    s = sesion or requests.Session()
    try:
        r = s.post("https://api.upload-post.com/api/upload", headers={"Authorization": "Apikey " + llave},
                   data={"user": usuario, "platform[]": "instagram", "video": video_url, "title": texto[:2200],
                         "media_type": "REELS"}, timeout=300)
        d = r.json() if r.content else {}
    except (requests.RequestException, ValueError) as e:
        return {"estado": "error", "mensaje": f"Upload-Post no respondió: {str(e)[:80]}"}
    ok = r.status_code == 200 and d.get("success") is not False and \
        ((d.get("results") or {}).get("instagram") or {}).get("success", d.get("success", False)) is not False
    if not ok:
        return {"estado": "error", "mensaje": f"Upload-Post {r.status_code}: {str(d)[:160]}"}
    try:
        marca.write_text(str(usados + 1))
    except OSError:
        pass
    url = ((d.get("results") or {}).get("instagram") or {}).get("url") or ""
    return {"estado": "publicado", "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "via": "upload-post (repuesto)",
            "url": url, "request_id": d.get("request_id")}


def _publicar_meta(carpeta, m, pubs, c, base, video_url, portada_url, texto, ia, solo, prueba, sesion, espera, cada):
    # Instagram con inicio de sesión de Instagram (IG_TOKEN + IG_ID) si está; si no, la forma vieja con la página
    if c["IG_TOKEN"] and c["IG_ID"]:
        meta_ig, ig_id, falta_ig = Meta(c["IG_TOKEN"], c["VERSION"], sesion, espera, host=GRAPH_IG), c["IG_ID"], []
    else:
        meta_ig, ig_id = Meta(c["META_TOKEN"], c["VERSION"], sesion, espera), c["IG_USER_ID"]
        falta_ig = [k for k in ("IG_TOKEN", "IG_ID") if not c[k]] if not (c["META_TOKEN"] and c["IG_USER_ID"]) else []
    meta_fb = Meta(c["META_TOKEN"], c["VERSION"], sesion, espera)
    if not base:
        falta_ig = falta_ig + ["MEDIOS_URL"]
    for plat in ("instagram", "historia", "facebook"):
        if solo and plat != solo and not (solo == "instagram" and plat == "historia"):
            continue
        previo = pubs.get(plat) or {}
        if previo.get("estado") in ("publicado", "omitida"):
            continue  # nunca dos veces
        if plat == "facebook" and not (c["META_TOKEN"] and c["FB_PAGE_ID"]):
            # Facebook es opcional: sin página conectada no frena la publicación en Instagram
            pubs[plat] = {"estado": "omitida", "motivo": "sin página de Facebook conectada"} if not falta_ig else \
                {"estado": "no configurada", "falta": ["META_TOKEN", "FB_PAGE_ID"]}
            continue
        if plat in ("instagram", "historia") and falta_ig:
            pubs[plat] = {"estado": "no configurada", "falta": falta_ig}
            continue
        if plat == "historia" and (pubs.get("instagram") or {}).get("estado") != "publicado":
            continue  # la historia sale después del reel
        if prueba:
            pubs[plat] = {"estado": "prueba", "video_url": video_url, "texto": texto, "ia": ia}
            continue
        try:
            if plat == "instagram":
                r = publicar_instagram(meta_ig, ig_id, video_url, portada_url, texto, ia, cada=cada)
            elif plat == "historia":
                r = publicar_historia(meta_ig, ig_id, video_url, cada=cada)
            else:
                r = publicar_facebook(meta_fb, c["FB_PAGE_ID"], video_url, texto, cada=cada)
            pubs[plat] = {"estado": "publicado", "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}
        except ErrorMeta as e:
            pubs[plat] = {"estado": "error", "mensaje": str(e), "codigo": e.codigo,
                          "reintentar": e.pasajero, "intentos": previo.get("intentos", 0) + 1}
            if plat == "historia":  # la historia es un extra: si falla no se reintenta ni frena nada
                pubs[plat]["estado"] = "omitida"
    (carpeta / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return pubs


def main():
    if os.environ.get("TIPO_TAREA") == "renovar_token_ig":  # tarea semanal de la cola
        r = renovar_token_ig()
        json.dump(r, open("resultado.json", "w"), ensure_ascii=False)
        sys.exit(1 if r.get("error") else 0)
    ap = argparse.ArgumentParser(description="Publica un video preparado en Instagram y Facebook.")
    ap.add_argument("carpeta")
    ap.add_argument("--solo", choices=["instagram", "facebook"])
    ap.add_argument("--prueba", action="store_true", help="no publica; muestra lo que haría")
    a = ap.parse_args()
    print(json.dumps(publicar(a.carpeta, a.solo, a.prueba), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
