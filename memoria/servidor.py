"""Memoria visual de Hogariva (CLIP de OpenAI, modelo abierto que corre aquí mismo: gratis, sin llaves).

Convierte la foto de un producto en una "huella" de 512 números. Dos productos parecidos tienen huellas parecidas
aunque se llamen distinto ("chancla de baño" y "sandalia de ducha"). Guarda la huella de lo que Luis aprobó y
rechazó, y responde qué tanto se parece un producto nuevo a cada uno. Un % de parecido es una pista, no una prueba.
"""
import io
import json
import os
import sys
import threading
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MODELO = os.environ.get("CLIP_MODELO", "openai/clip-vit-base-patch32")
_m, _p, _lock = None, None, threading.Lock()

SQL = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS bm.memoria_visual (
  id serial PRIMARY KEY, ref text UNIQUE, tipo text NOT NULL, producto text, imagen text, motivo text,
  vec vector(512) NOT NULL, creado timestamptz DEFAULT now());
"""
TIPOS = {"aprobado", "rechazado", "publicado"}


def modelo():
    global _m, _p
    with _lock:
        if _m is None:
            import torch
            from transformers import CLIPModel, CLIPProcessor
            torch.set_num_threads(2)
            _m = CLIPModel.from_pretrained(MODELO).eval()
            _p = CLIPProcessor.from_pretrained(MODELO)
    return _m, _p


def huella_de_bytes(b):
    import torch
    from PIL import Image
    m, p = modelo()
    img = Image.open(io.BytesIO(b)).convert("RGB")
    with torch.no_grad():
        px = p(images=img, return_tensors="pt")["pixel_values"]
        v = m.visual_projection(m.vision_model(pixel_values=px).pooler_output)  # igual en transformers 4 y 5
        v = v / v.norm(dim=-1, keepdim=True)
    return [round(float(x), 6) for x in v[0].tolist()]


def bajar(url):
    if str(url).startswith("data:"):  # 23-dic: la foto puede venir adentro (las portadas de TikTok vencen y a veces no son JPEG)
        import base64
        return base64.b64decode(url.split(",", 1)[1])
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    if r.status_code != 200 or len(r.content) < 500:
        raise HTTPException(422, f"no pude bajar la imagen (HTTP {r.status_code})")
    return r.content


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def vec_txt(v):
    return "[" + ",".join(str(x) for x in v) + "]"


app = FastAPI(title="Memoria visual Hogariva")


class Img(BaseModel):
    url: str
    k: int = 5


class Guardar(BaseModel):
    url: str
    tipo: str
    ref: str
    producto: str = ""
    motivo: str = ""


@app.get("/salud")
def salud():
    return {"ok": True, "modelo": MODELO, "cargado": _m is not None}


@app.post("/huella")
def huella(x: Img):
    return {"vec": huella_de_bytes(bajar(x.url))}


@app.post("/guardar")
def guardar(x: Guardar):
    if x.tipo not in TIPOS:
        raise HTTPException(422, f"tipo debe ser uno de {sorted(TIPOS)}")
    v = huella_de_bytes(bajar(x.url))
    with conectar() as db:
        db.execute("INSERT INTO bm.memoria_visual (ref, tipo, producto, imagen, motivo, vec) VALUES (%s,%s,%s,%s,%s,%s::vector) "
                   "ON CONFLICT (ref) DO UPDATE SET tipo = EXCLUDED.tipo, motivo = EXCLUDED.motivo",
                   (x.ref, x.tipo, x.producto[:200], x.url, x.motivo[:200], vec_txt(v)))
    return {"ok": True}


class Comparar(BaseModel):
    fotos_video: list[str]      # fotogramas del video en base64 (jpeg)
    candidatos: list[str]       # urls de las fotos de proveedores


class Fotos(BaseModel):
    fotos: list[str]


@app.post("/huellas")
def huellas(x: Fotos):
    out = []
    for u in x.fotos[:60]:
        try:
            out.append(huella_de_bytes(bajar(u)))
        except Exception:
            out.append(None)
    return {"vecs": out}


class Matriz(BaseModel):
    a: list[str]
    b: list[str]


@app.post("/matriz")
def matriz(x: Matriz):
    """24-dic: cada foto de `a` contra cada foto de `b` (0 a 1). Una huella por foto: 40 × 60 comparaciones cuestan 100 huellas, no 2.400."""
    def h(u):
        try:
            return huella_de_bytes(bajar(u))
        except Exception:
            return None
    a, b = [h(u) for u in x.a[:60]], [h(u) for u in x.b[:120]]
    return {"matriz": [[round(sum(p * q for p, q in zip(v, w)), 3) if v and w else None for w in b] for v in a]}


@app.post("/comparar")
def comparar(x: Comparar):
    """Qué tanto se parece cada foto de proveedor al producto del video (máximo entre los fotogramas). 0 a 1.
    Sirve para ordenar candidatos antes de pedirle a Gemini la comparación fina (ahorra cupo)."""
    import base64
    vids = [huella_de_bytes(base64.b64decode(b)) for b in x.fotos_video[:4]]
    if not vids:
        raise HTTPException(422, "faltan fotos del video")
    out = []
    for u in x.candidatos[:60]:
        try:
            c = huella_de_bytes(bajar(u))
            out.append(round(max(sum(a * b for a, b in zip(v, c)) for v in vids), 3))
        except Exception:
            out.append(None)
    return {"parecido": out}


@app.post("/parecidos")
def parecidos(x: Img):
    v = huella_de_bytes(bajar(x.url))
    with conectar() as db:
        fs = db.execute("SELECT tipo, producto, motivo, imagen, 1 - (vec <=> %s::vector) AS sim FROM bm.memoria_visual "
                        "ORDER BY vec <=> %s::vector LIMIT %s", (vec_txt(v), vec_txt(v), max(1, min(x.k, 20)))).fetchall()
    return {"parecidos": [{"tipo": t, "producto": p, "motivo": m, "imagen": i, "parecido": round(float(s), 3)}
                          for t, p, m, i, s in fs]}


if __name__ == "__main__":
    import uvicorn
    threading.Thread(target=modelo, daemon=True).start()  # carga el modelo en segundo plano al arrancar
    uvicorn.run(app, host="0.0.0.0", port=8400)
