"""Direcciones del servidor de n8n.

Las rutas de los webhooks llevan una clave secreta al final. La clave NO está en el código:
llega desde GitHub (Settings → Secrets and variables → Actions → HG_CLAVE).
Sin la clave, nadie puede usar los webhooks aunque lea este archivo.
"""
import os

BASE = os.environ.get("N8N_URL", "https://panel.hogariva.shop").rstrip("/")
CLAVE = os.environ.get("HG_CLAVE", "").strip()


def ruta(nombre):
    if not CLAVE:
        raise SystemExit("Falta la clave HG_CLAVE (en el servidor: /opt/hogariva/.env; en GitHub: Secrets): no puedo hablar con n8n.")
    return f"{nombre}-{CLAVE}"


def url(nombre):
    return f"{BASE}/webhook/{ruta(nombre)}"


def puerta():
    return ruta("motor-hogariva-7q3kx9")


def frame_subir():
    return url("hg-frame-ENGOD9gjuc-up")


def frame_leer():
    f = ruta("hg-frame-ENGOD9gjuc")
    return f"{BASE}/webhook/{f}/{f}/"


def fotos_orden():
    return url("hogariva-fotos-orden-x7k2qp")


def ae_llave():
    return url("ae-llave-ENGOD9_gjuc0oENtwHcN9qPcbDuHDhDd")
