"""Verifica si un producto PUBLICADO es exactamente el del video (6 detalles físicos, 2 modelos) y si el video es IA.
Entrada: PRODUCTOS = JSON [{"nombre":"...","video":"link tiktok","img":"url foto proveedor"}]"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import ia, tiktok  # noqa: E402

for p in json.loads(os.environ.get("PRODUCTOS") or "[]"):
    mp4 = tiktok.bajar_mp4(p["video"])
    caps = tiktok.fotogramas(mp4) if mp4 else []
    img = ia.bajar_imagen(p["img"])
    ok, prueba = ia.mismo_producto(caps, img) if caps and img else (None, "no pude bajar video o foto")
    print(f"{p['nombre']}: {'IGUAL' if ok else 'DISTINTO' if ok is False else 'SIN CONFIRMAR'} · {prueba}")
    print(f"   video IA (etiqueta TikTok): {tiktok.es_video_ia(p['video'])}")
