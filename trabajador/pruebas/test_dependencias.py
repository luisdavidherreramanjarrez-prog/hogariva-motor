"""Que ninguna librería que usa el trabajador falte en su imagen (así falló la portada del reel: faltaba OpenCV)."""
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
# módulo que se importa → paquete que lo instala
PAQUETE = {"cv2": "opencv-python-headless", "numpy": "opencv-python-headless", "faster_whisper": "faster-whisper",
           "requests": "requests", "ddgs": "ddgs", "PicImageSearch": "PicImageSearch", "instagrapi": "instagrapi", "psycopg": "psycopg", "fastapi": "fastapi", "uvicorn": "uvicorn",
           "PIL": "pillow", "pillow_heif": "pillow-heif", "yt_dlp": "yt-dlp", "pydantic": "fastapi"}
OPCIONALES = {"open_clip", "torch", "mcp", "transformers", "playwright"}  # try/except, otro contenedor o módulo sin uso (tiktok_web)


def test_el_trabajador_tiene_todas_sus_librerias():
    reqs = ((RAIZ / "requirements.txt").read_text() + (RAIZ / "trabajador/requisitos.txt").read_text()).lower()
    locales = {p.stem for d in ("contenido", "motor", "trabajador") for p in (RAIZ / d).glob("*.py")} | {"trabajador", "contenido", "motor", "herramientas"}
    usados = set()
    for d in ("contenido", "motor", "trabajador"):
        for p in (RAIZ / d).glob("*.py"):
            usados |= set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", p.read_text(), re.M))
    externos = {m for m in usados if m not in locales and m not in sys.stdlib_module_names and m not in OPCIONALES}
    faltan = sorted(m for m in externos if PAQUETE.get(m, m).lower() not in reqs)
    assert not faltan, f"faltan en la imagen del trabajador: {faltan}"
