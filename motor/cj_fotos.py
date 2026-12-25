import sys, base64, io, json, collections, requests
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ojos
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
QS = ["kitchen organizer","storage rack","shoe rack","laundry basket","dish rack","shower caddy","mop","bedding","curtains","rug","pet bed","garden","storage box","travel bag","cutting board"]
ps = {}
for q in QS:
    tot = {}
    for flag in (None, 2):
        a = dict(page=1, size=40, keyWord=q, countryCode="US", startWarehouseInventory=100, features="enable_video")
        if flag: a["productFlag"] = flag
        d = (radar.cj_get(tok, "/product/listV2", **a) or {}).get("data") or {}
        xs = [x for g in d.get("content") or [] for x in g.get("productList") or []]
        tot[flag] = (d.get("totalRecords"), len(xs), sum(1 for x in xs if x.get("videoList")))
        for x in xs:
            if x.get("videoList"): ps[x["id"]] = (x.get("nameEn"), x.get("sellPrice"), x.get("listedNum"), len(x["videoList"]), q)
    ex(q, tot)
ex("con video", len(ps))
filas = []; est = collections.Counter(); n = 0
for pid, t in sorted(ps.items(), key=lambda kv: -int(kv[1][2] or 0))[:45]:
    r = requests.post("https://developers.cjdropshipping.com/api2.0/v1/product/queryVideosByProductId", headers={"CJ-Access-Token": tok}, json={"productId": pid}, timeout=40).json()
    vs = r.get("data") or []
    if n == 0: ex("CRUDO", json.dumps(r)[:1500])
    n += 1
    __import__("time").sleep(1.1)
    ex(pid, t, [{k: v for k, v in x.items() if k not in ("id","productId","coverUrl","videoUrl","name","requestId") and v is not None} for x in vs][:2])
    for x in vs[:1]:
        u = next((v for k, v in x.items() if isinstance(v, str) and ".mp4" in v), None)
        if not u or len(filas) >= 18: continue
        try:
            b = requests.get(u, headers={"Referer": "https://developers.cjdropshipping.com/"}, timeout=60).content
            fs = ojos.frames(b)
        except Exception as e:
            ex("falla", str(e)[:100]); continue
        if fs: filas.append((pid, [Image.open(io.BytesIO(fs[round(i * (len(fs) - 1) / 5)])).convert("RGB") for i in range(6)]))
for h in range(0, len(filas), 6):
    parte = filas[h:h + 6]
    hoja = Image.new("RGB", (6 * 170, len(parte) * 230), "white")
    for y, (pid, fila) in enumerate(parte):
        for k, im in enumerate(fila):
            im.thumbnail((166, 226)); hoja.paste(im, (k * 170, y * 230))
    ex("HOJA", h // 6, [p for p, _ in parte])
    o = io.BytesIO(); hoja.save(o, "JPEG", quality=66); b = base64.b64encode(o.getvalue()).decode()
    for i in range(0, len(b), 3000): print("EX", f"IMG{h // 6}", b[i:i + 3000], flush=True)
