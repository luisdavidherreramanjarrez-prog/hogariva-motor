import sys, base64, io
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ia, ojos, tiktok
from PIL import Image, ImageDraw
from trabajador import proveedores as pr, video_igual as vi
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
C = [("shoe rack", "Room-saving 10-Layers 9 Lattices", ["https://www.tiktok.com/@bignick8888/video/7686074629491821838", "https://www.tiktok.com/@coconn094/video/7686456400553184526"]),
     ("duvet cover set", "White & Pink Extra Large Duvet", ["https://www.tiktok.com/@lauri__b/video/7680555027739446541", "https://www.tiktok.com/@hannahbentley/video/7709674025278082334"]),
     ("mattress topper", "450g Filled Cotton Mattress", ["https://www.tiktok.com/@amazonfindsian/video/7591127944089586957", "https://www.tiktok.com/@homevibeswithmia/video/7615214285068848415"])]
for n, (q, tit, urls) in enumerate(C):
    p = None
    for kw in (tit, q):
        for pag in (1, 2, 3):
            d = radar.cj_get(tok, "/product/listV2", page=pag, size=40, keyWord=kw, countryCode="US").get("data") or {}
            for x in [x for k in d.get("content") or [] for x in k.get("productList") or []]:
                if str(x.get("nameEn") or "").startswith(tit) and not p: p = x
            if p: break
        if p: break
    if not p: ex("no hallado", tit); continue
    det = radar.cj_get(tok, "/product/query", pid=p["id"]).get("data") or {}
    vs = det.get("variants") or []; ex(tit, p["id"], len(vs), [v.get("variantKey") for v in vs][:12])
    ims = [ia.bajar_imagen(u) for u in list(dict.fromkeys([p["bigImage"]] + [v["variantImage"] for v in vs if v.get("variantImage")] + (det.get("productImageSet") or [])))[:6]]
    filas = [[Image.open(io.BytesIO(b)).convert("RGB") for b in ims if b]]
    for u in urls:
        try:
            mp4 = tiktok.bajar_mp4(u); fs = ojos.frames(mp4) if mp4 else []
        except Exception as e: ex(u, type(e).__name__, str(e)[:100]); fs = []
        ex(u, "cuadros", len(fs))
        if fs: filas.append([Image.open(io.BytesIO(fs[round(i * (len(fs) - 1) / 5)])).convert("RGB") for i in range(6)])
    W, H = 6 * 210, len(filas) * 300; hoja = Image.new("RGB", (W, H), "white")
    for y, fila in enumerate(filas):
        for k, im in enumerate(fila[:6]):
            im.thumbnail((206, 296)); hoja.paste(im, (k * 210, y * 300))
    o = io.BytesIO(); hoja.save(o, "JPEG", quality=62); b = base64.b64encode(o.getvalue()).decode()
    for i in range(0, len(b), 3000): print("EX", f"IMG{n}", b[i:i + 3000], flush=True)
