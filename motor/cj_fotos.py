import sys, base64, io
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ia, ojos, tiktok
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
C = [('Home closet storage cabinet', 'https://www.tiktok.com/@sarah.colussi/video/7678723249613638932'), ('Laundry Basket With Lid, Hand-Woven PP Rattan, With Handle, ', 'https://www.tiktok.com/@elliecct/video/7662832469653081374'), ('Room Divider, 3 Panel Room Divider, Folding Privacy Screen A', 'https://www.tiktok.com/@lollipop8017/video/7666690575977958670'), ('Countertop Dish Rack, 2 Tier Large Dish Drainer with Drain T', 'https://www.tiktok.com/@meibeyafg18/video/7690550204696759583'), ('Dish rack storage rack kitchen shelf', 'https://www.tiktok.com/@meibeyafg18/video/7694183488634752286'), ('Cozy Blanket, Heavyweight Thick Faux Fur Throw Blanket, Ultr', 'https://www.tiktok.com/@6762561453003441158/video/7652487659180264735'), ('Faux Rabbit Fur Bubble Throw, Machine Washable, Sofa Shoulde', 'https://www.tiktok.com/@6762561453003441158/video/7652487659180264735'), ('7-Tier Portable 28 Pair Shoe Rack Organizer 14 Grids Tower S', 'https://www.tiktok.com/@jekojekoofficial/video/7677454560507497741')]
hoja = Image.new("RGB", (8 * 170, len(C) * 250), "white")
for y, (tit, u) in enumerate(C):
    p = None
    for pag in (1, 2):
        d = radar.cj_get(tok, "/product/listV2", page=pag, size=60, keyWord=tit[:45], countryCode="US").get("data") or {}
        p = p or next((x for k in d.get("content") or [] for x in k.get("productList") or [] if str(x.get("nameEn")).startswith(tit[:40])), None)
    ex(y, tit, p and p["id"], p and p.get("sellPrice"))
    ims = []
    if p:
        det = radar.cj_get(tok, "/product/query", pid=p["id"]).get("data") or {}
        ims = [ia.bajar_imagen(x) for x in list(dict.fromkeys([p["bigImage"]] + [v.get("variantImage") for v in det.get("variants") or [] if v.get("variantImage")]))[:3]]
    try: fs = ojos.frames(tiktok.bajar_mp4(u))
    except Exception as e: fs = []; ex(str(e)[:80])
    ims = (ims + [None] * 3)[:3] + ([fs[round(i * (len(fs) - 1) / 4)] for i in range(5)] if fs else [])
    for k, b in enumerate(ims):
        if b:
            im = Image.open(io.BytesIO(b)).convert("RGB"); im.thumbnail((166, 246)); hoja.paste(im, (k * 170, y * 250))
o = io.BytesIO(); hoja.save(o, "JPEG", quality=68); b = base64.b64encode(o.getvalue()).decode()
for i in range(0, len(b), 3000): print("EX", "IMG0", b[i:i + 3000], flush=True)
