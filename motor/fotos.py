"""Ordena las fotos de un producto: primero la más limpia (sin texto, sin diagramas, producto en uso en una casa).

Entrada: FOTOS = JSON [{"productId": "gid://shopify/Product/..", "imgs": ["url1", "url2", ...]}]
(las urls en el mismo orden en que están las fotos del producto en Shopify).
Salida: le manda a n8n el orden nuevo y n8n reordena las fotos en Shopify.
"""
import base64
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import ia  # noqa: E402

N8N = "https://panel.hogariva.shop/webhook/hogariva-fotos-orden-x7k2qp"

PROMPT = (
    "Eres la directora de arte de una tienda de productos para el hogar para mujeres de 30+. "
    "Te doy {n} fotos de un mismo producto, numeradas desde 0 en el orden en que llegan. Para cada una responde: "
    "texto=true si tiene letras, palabras o números sobrepuestos (en cualquier idioma, incluido chino o inglés); "
    "diagrama=true si es un dibujo técnico, medidas, flechas o etiquetas de partes; "
    "uso=true si se ve el producto usado en una casa real o por una persona; "
    "fondo=true si el fondo es limpio y bonito; calidad de 1 a 5 (nitidez, luz, que se entienda el producto). "
    'Responde SOLO este JSON: {{"fotos":[{{"i":0,"texto":false,"diagrama":false,"uso":true,"fondo":true,"calidad":4}}]}}'
)


def puntaje(f):
    return (3 * bool(f.get("uso")) + 1 * bool(f.get("fondo")) + float(f.get("calidad") or 0)
            - 5 * bool(f.get("texto")) - 5 * bool(f.get("diagrama")))


def ordenar(imgs):
    partes, idx = [], []
    for i, u in enumerate(imgs[:10]):
        b = ia.bajar_imagen(u)
        j = ia._a_jpeg(b, 512) if b else None
        if j:
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode()}})
            idx.append(i)
    if len(idx) < 2:
        return None
    if len(idx) > 5:
        return una_por_una(imgs)
    partes.insert(0, {"text": PROMPT.format(n=len(idx))})
    for m in ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, partes, timeout=90))
        fs = (o or {}).get("fotos") if isinstance(o, dict) else None
        if isinstance(fs, list) and fs:
            notas = {int(f.get("i", -1)): f for f in fs if isinstance(f, dict)}
            orden = sorted(range(len(idx)), key=lambda k: -puntaje(notas.get(k, {})))
            final = [idx[k] for k in orden] + [i for i in range(len(imgs)) if i not in idx]
            print("  modelo", m, "| notas:", {idx[k]: round(puntaje(notas.get(k, {})), 1) for k in range(len(idx))})
            return final
    print("  la revisión en grupo no respondió: reviso foto por foto")
    return una_por_una(imgs)


PROMPT_UNA = ("Foto de un producto de una tienda para el hogar. Responde SOLO este JSON: "
              '{"texto":false,"diagrama":false,"uso":true,"fondo":true,"calidad":4}. '
              "texto=true si tiene letras o números sobrepuestos (cualquier idioma); diagrama=true si es dibujo técnico, medidas o flechas; "
              "uso=true si se ve usado en una casa real o por una persona; fondo=true si el fondo es limpio y bonito; calidad 1 a 5.")


def nota_una(j):
    parte = {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode()}}
    for m in ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, [{"text": PROMPT_UNA}, parte], timeout=45))
        if isinstance(o, dict) and "texto" in o:
            return o
    contenido = [{"type": "text", "text": PROMPT_UNA},
                 {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + parte["inline_data"]["data"]}}]
    for m in ia.GROQ_VISION:
        o = ia.limpiar_json(ia._groq(m, contenido))
        if isinstance(o, dict) and "texto" in o:
            return o
    return None


def una_por_una(imgs):
    notas = {}
    for i, u in enumerate(imgs[:10]):
        b = ia.bajar_imagen(u)
        j = ia._a_jpeg(b, 512) if b else None
        o = nota_una(j) if j else None
        if o:
            notas[i] = puntaje(o)
    if len(notas) < 2:
        return None
    print("  notas una por una:", {k: round(v, 1) for k, v in notas.items()})
    orden = sorted(notas, key=lambda k: -notas[k])
    return orden + [i for i in range(len(imgs)) if i not in notas]


def main():
    for p in json.loads(os.environ.get("FOTOS") or "[]"):
        imgs = [u for u in p.get("imgs") or [] if u]
        print(p.get("productId"), "->", len(imgs), "fotos")
        orden = ordenar(imgs)
        if not orden or orden == list(range(len(imgs))):
            print("  sin cambios")
            continue
        print("  orden nuevo:", orden)
        try:
            r = requests.post(N8N, json={"productId": p["productId"], "orden": orden}, timeout=60)
            print("  n8n:", r.status_code, r.text[:200])
        except Exception as e:
            print("  no pude avisar a n8n:", e)


if __name__ == "__main__":
    main()
