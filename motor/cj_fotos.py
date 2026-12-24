import sys, base64, io, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ia, ojos, tiktok, aliexpress, requests
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
r = requests.get(radar.CJ + "/setting/get", headers={"CJ-Access-Token": tok}, timeout=30).json()
ex("ajustes", json.dumps({k: v for k, v in (r.get("data") or {}).get("setting", {}).items()}, default=str)[:800], r.get("message"))
def por_foto(u):
    j = requests.post(radar.CJ + "/product/queryProductsByImage", headers={"CJ-Access-Token": tok}, json={"imageUrl": u}, timeout=60)
    try: return j.status_code, j.json()
    except Exception: return j.status_code, j.text[:200]
c, j = por_foto("https://cf.cjdropshipping.com/quick/product/2ff5a5ab-7de2-4f5d-8a4a-4f1b0b4a6a0c.jpg")
d = radar.cj_get(tok, "/product/listV2", page=1, size=3, keyWord="cutting board", countryCode="US").get("data") or {}
x = [x for k in d.get("content") or [] for x in k.get("productList") or []][0]
c, j = por_foto(x["bigImage"])
ex("PRUEBA CJ FOTO", c, json.dumps(j, ensure_ascii=False)[:900])
V = ["@dannikafaith/video/7640517472990285069", "@bignick8888/video/7686074629491821838", "@oooc709/video/7586700563681660215", "@amazonfindsian/video/7591127944089586957", "@lauri__b/video/7680555027739446541", "@kayla__tayla/video/7708942654830103815"]
for n, v in enumerate(V):
    u = "https://www.tiktok.com/" + v
    try:
        mp4 = tiktok.bajar_mp4(u); fs = ojos.frames(mp4)
        f = fs[len(fs) // 2]
        cand = aliexpress.buscar_imagen(None, "US", 10, imagen_bytes=f)
        cand = cand[0] if isinstance(cand, tuple) else cand
        ex(v, "cuadros", len(fs), "AE", len(cand or []))
        ims = [f, fs[len(fs) // 4]] + [ia.bajar_imagen(str(aliexpress._primero(c, "product_main_image_url", "itemMainPic", "image") or "")) for c in (cand or [])[:8]]
        ex("  titulos", [str(aliexpress._primero(c, "product_title", "title"))[:60] for c in (cand or [])[:5]])
        h = Image.new("RGB", (10 * 180, 240), "white")
        for k, b in enumerate(ims):
            if b:
                im = Image.open(io.BytesIO(b)).convert("RGB"); im.thumbnail((176, 236)); h.paste(im, (k * 180, 0))
        o = io.BytesIO(); h.save(o, "JPEG", quality=60); b = base64.b64encode(o.getvalue()).decode()
        for i in range(0, len(b), 3000): print("EX", f"IMG{n}", b[i:i + 3000], flush=True)
    except Exception as e: ex(v, type(e).__name__, str(e)[:200])
