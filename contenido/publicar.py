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

Variables de entorno:
  META_TOKEN    token de la página (con permisos de publicar en la página y en Instagram)
  IG_USER_ID    id de la cuenta profesional de Instagram
  FB_PAGE_ID    id de la página de Facebook
  MEDIOS_URL    dirección pública donde se sirven las carpetas preparadas (https://...)
  GRAPH_VERSION versión de la API (por defecto v25.0)

Uso:
  python -m contenido.publicar CARPETA [--solo instagram|facebook] [--prueba]
"""
import argparse
import json
import os
import time
from pathlib import Path

import requests

GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com/video-upload"
PASAJEROS = {1, 2, 4, 17, 32, 341, 613, 9004, 2207003, 2207020}  # códigos de Meta que vale la pena reintentar


class ErrorMeta(Exception):
    def __init__(self, msg, codigo=None, pasajero=False):
        super().__init__(msg)
        self.codigo, self.pasajero = codigo, pasajero


def _config():
    c = {k: os.environ.get(k, "").strip() for k in ("META_TOKEN", "IG_USER_ID", "FB_PAGE_ID", "MEDIOS_URL")}
    c["VERSION"] = os.environ.get("GRAPH_VERSION", "v25.0")
    return c


class Meta:
    """Cliente mínimo de la Graph API con reintentos. `sesion` se puede cambiar en las pruebas."""

    def __init__(self, token, version, sesion=None, espera=2.0):
        self.token, self.version = token, version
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
        return self._llamar("GET", f"{GRAPH}/{self.version}/{ruta}", params=params)

    def post(self, ruta, **datos):
        datos["access_token"] = self.token
        return self._llamar("POST", f"{GRAPH}/{self.version}/{ruta}", data=datos)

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


def publicar(carpeta, solo=None, prueba=False, sesion=None, espera=2.0, cada=10):
    carpeta = Path(carpeta)
    m = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    t = json.loads((carpeta / "textos.json").read_text(encoding="utf-8"))
    pubs = m.setdefault("publicaciones", {})
    c = _config()
    base = c["MEDIOS_URL"].rstrip("/") + "/" + carpeta.name if c["MEDIOS_URL"] else ""
    video_url, portada_url = base + "/reel.mp4", base + "/portada.jpg"
    texto, ia = leyenda(t), bool(m.get("tiene_ia"))
    meta = Meta(c["META_TOKEN"], c["VERSION"], sesion, espera)

    tareas = [("instagram", "IG_USER_ID"), ("facebook", "FB_PAGE_ID")]
    for plat, clave in tareas:
        if solo and plat != solo:
            continue
        previo = pubs.get(plat) or {}
        if previo.get("estado") == "publicado":
            continue  # nunca dos veces
        if not (c["META_TOKEN"] and c[clave] and base):
            pubs[plat] = {"estado": "no configurada", "falta": [k for k in ("META_TOKEN", clave, "MEDIOS_URL")
                                                                  if not (c[k] if k != "MEDIOS_URL" else base)]}
            continue
        if prueba:
            pubs[plat] = {"estado": "prueba", "video_url": video_url, "texto": texto, "ia": ia}
            continue
        try:
            if plat == "instagram":
                r = publicar_instagram(meta, c[clave], video_url, portada_url, texto, ia, cada=cada)
            else:
                r = publicar_facebook(meta, c[clave], video_url, texto, cada=cada)
            pubs[plat] = {"estado": "publicado", "fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **r}
        except ErrorMeta as e:
            pubs[plat] = {"estado": "error", "mensaje": str(e), "codigo": e.codigo,
                          "reintentar": e.pasajero, "intentos": previo.get("intentos", 0) + 1}
    (carpeta / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return pubs


def main():
    ap = argparse.ArgumentParser(description="Publica un video preparado en Instagram y Facebook.")
    ap.add_argument("carpeta")
    ap.add_argument("--solo", choices=["instagram", "facebook"])
    ap.add_argument("--prueba", action="store_true", help="no publica; muestra lo que haría")
    a = ap.parse_args()
    print(json.dumps(publicar(a.carpeta, a.solo, a.prueba), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
