"""El comparador de fotos propio (servicio `memoria`, CLIP): gratis, sin cupo. Sirve para ORDENAR y descartar lo que no se parece; nunca
para decir que dos productos son el mismo (eso lo decide la IA que mira la foto o el video)."""
import base64
import io
import os

import requests

PARECE = 0.80     # por debajo de esto dos fotos rara vez son del mismo tipo de producto


def _chica(b, lado=336):
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB")
    im.thumbnail((lado, lado))
    o = io.BytesIO()
    im.save(o, "JPEG", quality=85)
    return base64.b64encode(o.getvalue()).decode()


def chica(b, lado=336):
    """La foto achicada, en JPEG."""
    return base64.b64decode(_chica(b, lado))


def huellas(fotos, url=None):
    """La huella (512 números) de cada foto, None en la que no se pudo; None si el servicio no contesta."""
    try:
        out = []
        for k in range(0, len(fotos), 40):
            r = requests.post((url or os.environ.get("MEMORIA_URL", "http://memoria:8400")) + "/huellas", timeout=300,
                              json={"fotos": ["data:image/jpeg;base64," + _chica(b) for b in fotos[k:k + 40]]})
            if r.status_code != 200:
                print("comparador propio: HTTP", r.status_code, flush=True)
                return None
            out += r.json()["vecs"]
        return out
    except Exception as e:
        print("comparador propio:", str(e)[:100], flush=True)
        return None


def parecido(ref, imgs, url=None):
    """[0 a 1 o None] por foto, o None si el servicio no contesta."""
    try:
        out, r64 = [], _chica(ref)
        for k in range(0, len(imgs), 50):
            r = requests.post((url or os.environ.get("MEMORIA_URL", "http://memoria:8400")) + "/comparar", timeout=180,
                              json={"fotos_video": [r64], "candidatos": ["data:image/jpeg;base64," + _chica(b) for b in imgs[k:k + 50]]})
            ps = r.json().get("parecido") if r.status_code == 200 else None
            if not ps or len(ps) != len(imgs[k:k + 50]):
                return None
            out += ps
        return out if any(p is not None for p in out) else None
    except Exception as e:
        print("comparador propio:", str(e)[:100], flush=True)
        return None


def matriz(a, b, url=None):
    """[[0 a 1 o None]]: cada foto de a contra cada una de b; None si el servicio no contesta."""
    try:
        d = lambda x: "data:image/jpeg;base64," + _chica(x)
        cols, out = [d(x) for x in b[:120]], []
        for k in range(0, len(a), 60):
            r = requests.post((url or os.environ.get("MEMORIA_URL", "http://memoria:8400")) + "/matriz", timeout=600, json={"a": [d(x) for x in a[k:k + 60]], "b": cols})
            if r.status_code != 200:
                print("comparador propio: HTTP", r.status_code, flush=True)
                return None
            out += r.json()["matriz"]
        return out if len(out) == len(a) and any(x is not None for f in out for x in f) else None
    except Exception as e:
        print("comparador propio:", str(e)[:100], flush=True)
        return None
