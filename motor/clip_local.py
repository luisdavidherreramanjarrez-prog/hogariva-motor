"""Plan final para las fotos: CLIP (open source) corriendo en la máquina de GitHub.
No usa internet ni créditos: nunca se acaba. Es menos fino que Gemini, por eso es estricto."""
import io

_modelo = None


def _cargar():
    global _modelo
    if _modelo is None:
        try:
            import open_clip
            import torch
        except ImportError:
            # Se instala solo cuando hace falta (antes se instalaba en cada corrida y gastaba ~1 min de GitHub)
            import subprocess
            import sys
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "torch", "--index-url",
                            "https://download.pytorch.org/whl/cpu"], check=True)
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "open_clip_torch", "pillow"], check=True)
            import open_clip
            import torch

        m, _, prep = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        tok = open_clip.get_tokenizer("ViT-B-32")
        m.eval()
        _modelo = (m, prep, tok, torch)
    return _modelo


ETIQUETAS = {
    "hombre": "a photo of a man showing a product",
    "mujer": "a photo of a woman showing a product",
    "manos": "a close up photo of hands using a product",
    "tienda": "a store shelf or advertisement with logos and price tags",
    "casa": "a photo inside a real home",
}


def comparar(img_prov, img_video):
    from PIL import Image

    m, prep, tok, torch = _cargar()
    a = prep(Image.open(io.BytesIO(img_prov)).convert("RGB")).unsqueeze(0)
    b = prep(Image.open(io.BytesIO(img_video)).convert("RGB")).unsqueeze(0)
    textos = tok(list(ETIQUETAS.values()))
    with torch.no_grad():
        fa, fb = m.encode_image(a), m.encode_image(b)
        ft = m.encode_text(textos)
        fa, fb, ft = (x / x.norm(dim=-1, keepdim=True) for x in (fa, fb, ft))
        sim = float((fa @ fb.T).item())
        probs = (100 * fb @ ft.T).softmax(dim=-1)[0].tolist()
    p = dict(zip(ETIQUETAS.keys(), probs))
    quien = max(("hombre", "mujer", "manos"), key=lambda k: p[k])
    return {
        "mismo": "igual" if sim >= 0.86 else "probable" if sim >= 0.78 else "distinto",
        "presenta": quien if p[quien] > 0.3 else "nadie",
        "tienda": p["tienda"] > 0.45,
        "casa": p["casa"] > 0.3,
        "similitud": round(sim, 3),
        "motor": "clip",
    }
