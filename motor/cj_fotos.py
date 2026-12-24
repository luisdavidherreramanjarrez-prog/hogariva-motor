import sys, base64, requests, io, re, time, random, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import ia, radar
from trabajador import proveedores as pr
from PIL import Image, ImageDraw
def ex(*a): print("EX", *a, flush=True)
def par(a, b, n, lado=384):
    c = Image.new("RGB", (lado * 2 + 12, lado + 40), "white")
    for k, x in enumerate((a, b)):
        im = Image.open(io.BytesIO(x)).convert("RGB"); im.thumbnail((lado, lado)); c.paste(im, (k * (lado + 12) + (lado - im.width) // 2, 40 + (lado - im.height) // 2))
    ImageDraw.Draw(c).text((6, 4), f"PAIR {n}", fill="red", font_size=30)
    o = io.BytesIO(); c.save(o, "JPEG", quality=88); return o.getvalue()
PROMPT = """Each image is one numbered PAIR. Left: a TikTok shop photo or video frame. Right: a supplier's catalog photo.
For each pair decide if BOTH sides show exactly the same product model: same shape, same design, same parts, same number of tiers/pieces.
Different angle, background, light, or color is fine. A similar product that does the same job but looks different is NOT the same.
Answer ONLY JSON: {"same": [pair numbers], "unsure": [pair numbers]}"""
tok = radar.cj_token(); random.seed(4); casos = []
for q in ("shoe rack", "laundry basket", "shower caddy", "kitchen cart", "pet grooming glove", "spice rack"):
    ps = pr.catalogo([q], tok, cj_get=radar.cj_get, pagina={q: 1}, paises=("US",))[:6]
    main = [ia.bajar_imagen(p["img"]) for p in ps]
    for i, p in enumerate(ps[:4]):
        d = radar.cj_get(tok, "/product/query", pid=p["fijo"]["pid"]).get("data") or {}
        g = [u for u in d.get("productImageSet") or [] if u != p["img"]]
        otra = ia.bajar_imagen(random.choice(g[:6])) if g else None
        j = random.choice([k for k in range(len(ps)) if k != i])
        if otra and main[i]: casos.append((otra, main[i], True, p["titulo"][:40]))
        if otra and main[j]: casos.append((otra, main[j], False, p["titulo"][:30] + " vs " + ps[j]["titulo"][:30]))
random.shuffle(casos); casos = casos[:40]; ex("casos", len(casos), "iguales", sum(c[2] for c in casos))
H = {"x-goog-api-key": ia.GEMINI_KEY}
for m in ("gemini-4-hydrogen", "gemini-helium", "gemini-3.5-flash-lite", "gemini-3.7-flash"):
    bien = fp = fn = n = 0; t = time.time(); err = ""; malos = []
    for k in range(0, len(casos), 8):
        g = casos[k:k + 8]
        parts = [{"text": PROMPT}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(par(a, b, i + 1)).decode()}} for i, (a, b, _, _) in enumerate(g)]
        try: r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers=H, timeout=90, json={"contents": [{"parts": parts}]})
        except Exception as e: err = type(e).__name__; continue
        if r.status_code != 200: err = f"{r.status_code} " + str(re.findall(r'"quotaValue": "(\d+)"', r.text)); continue
        o = ia.limpiar_json(" ".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))) or {}
        s = {int(x) for x in o.get("same") or []}
        for i, c in enumerate(g):
            n += 1; dice = i + 1 in s; bien += dice == c[2]; fp += dice and not c[2]; fn += (not dice) and c[2]
            if dice != c[2]: malos.append(("dijo igual" if dice else "dijo no", c[3]))
    ex(m, "pares", n, "aciertos", bien, "falsos iguales", fp, "se le escaparon", fn, "seg", round(time.time() - t), err)
    for x in malos[:6]: ex("   ", x)
