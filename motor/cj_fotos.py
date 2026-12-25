import sys, base64, io
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ia, ojos, tiktok
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
C = [('KW', 'White 900g Queen', ['https://www.tiktok.com/@dylansdeal/video/7595947003675184406'])]
for n, (pid, var, urls) in enumerate(C):
    if pid == "KW":
        for pag in (1, 2, 3):
            d = radar.cj_get(tok, "/product/listV2", page=pag, size=40, keyWord="Ultra-Soft Quilted Cooling Mattress Topper Pad", countryCode="US").get("data") or {}
            pid = next((x["id"] for k in d.get("content") or [] for x in k.get("productList") or [] if str(x.get("nameEn")).startswith("Ultra-Soft Quilted Cooling Mattress Topper")), pid)
            if pid != "KW": break
    det = radar.cj_get(tok, "/product/query", pid=pid).get("data") or {}
    vs = det.get("variants") or []
    ex(pid, det.get("productNameEn"), [(v.get("variantKey"), v.get("variantSellPrice")) for v in vs][:10])
    v0 = next((v for v in vs if v.get("variantKey") == var), None) or (vs or [{}])[0]
    ims = [ia.bajar_imagen(u) for u in list(dict.fromkeys([v0.get("variantImage"), det.get("bigImage")] + (det.get("productImageSet") or [])))[:6] if u]
    filas = [[Image.open(io.BytesIO(b)).convert("RGB") for b in ims if b]]
    for u in urls:
        try: fs = ojos.frames(tiktok.bajar_mp4(u))
        except Exception as e: ex(u, str(e)[:100]); fs = []
        ex(u, "cuadros", len(fs))
        if fs: filas.append([Image.open(io.BytesIO(fs[round(i * (len(fs) - 1) / 5)])).convert("RGB") for i in range(6)])
    hoja = Image.new("RGB", (6 * 230, len(filas) * 330), "white")
    for y, fila in enumerate(filas):
        for k, im in enumerate(fila[:6]):
            im.thumbnail((226, 326)); hoja.paste(im, (k * 230, y * 330))
    o = io.BytesIO(); hoja.save(o, "JPEG", quality=66); b = base64.b64encode(o.getvalue()).decode()
    for i in range(0, len(b), 3000): print("EX", f"IMG{n}", b[i:i + 3000], flush=True)
