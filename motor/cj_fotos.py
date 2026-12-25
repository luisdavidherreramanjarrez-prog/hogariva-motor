import sys, base64, io, json, re, requests, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import radar, ojos
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
ex("LIBRES antes", radar.cj_libres())
QS = ["kitchen","storage organizer","shoe rack","laundry","dish rack","shower","mop cleaning","bedding set","curtain","blanket","pillow","pet","garden","storage box","travel bag","cutting board","vegetable chopper","closet organizer","bathroom shelf","clothes drying rack","car organizer","tablecloth","patio","shelf rack","cookware pan","food container","trash can","cat tree","rug mat","tote bag","knife set","hanger","wall shelf","storage cart"]
MAL = re.compile(r"led|light|lamp|electric|usb|recharg|batter|bluetooth|wireless|charger|heat|vacuum|motor|kid|baby|child|toddler|toy|cosmetic|serum|cream|perfume|massage|therapy|knife|gun|christmas|xmas|valentine|halloween|dress |shirt|hoodie|sweater|jean|legging|pants|shoes for|sneaker|jewel|necklace|ring |phone|camera|drone|smart|sensor|solar|speaker|fan |humidif|diffuser|vape|smok|clothes for|costume|tool set|drill|hair (dryer|curl)", re.I)
ps = {}
for q in QS:
    d = (radar.cj_get(tok, "/product/listV2", page=1, size=60, keyWord=q, countryCode="US", startWarehouseInventory=100, productFlag=2, features="enable_video", startSellPrice=5, endSellPrice=30) or {}).get("data") or {}
    for x in [x for g in d.get("content") or [] for x in g.get("productList") or []]:
        c = float(str(x.get("sellPrice") or "0").split("-")[0].strip() or 0)
        if x.get("videoList") and 5 <= c <= 30 and not MAL.search((x.get("nameEn") or "") + " "): ps[x["id"]] = (c, int(x.get("listedNum") or 0), x.get("warehouseInventoryNum"), (x.get("nameEn") or "")[:80], q)
ex("CANDIDATOS", len(ps), "LIBRES", radar.cj_libres())
celdas = []
for pid, t in sorted(ps.items(), key=lambda kv: -kv[1][1])[:110]:
    try: vs = requests.post("https://developers.cjdropshipping.com/api2.0/v1/product/queryVideosByProductId", headers={"CJ-Access-Token": tok}, json={"productId": pid}, timeout=40).json().get("data") or []
    except Exception as e: ex("falla", str(e)[:80]); continue
    time.sleep(1.05)
    buenos = [v for v in vs if str(v.get("videoUrl") or "").startswith("http") and v.get("isFree") == "1"]
    ex("P", len(celdas), pid, t, len(vs), [(round(v.get("duration") or 0), v.get("width"), v.get("height"), v.get("copyright")) for v in buenos][:5])
    if not buenos: continue
    v = max(buenos, key=lambda v: (v.get("height") or 0) / max(1, v.get("width") or 1))
    try:
        fs = ojos.frames(requests.get(v["videoUrl"], headers={"Referer": "https://developers.cjdropshipping.com/"}, timeout=60).content)
    except Exception as e: ex("falla", str(e)[:80]); continue
    if fs: celdas.append([Image.open(io.BytesIO(fs[round(i * (len(fs) - 1) / 4)])).convert("RGB") for i in range(5)])
ex("LIBRES despues", radar.cj_libres())
from PIL import ImageDraw
for h in range(0, len(celdas), 16):
    parte = celdas[h:h + 16]
    hoja = Image.new("RGB", (2 * 5 * 132, 8 * 176), "white"); dr = ImageDraw.Draw(hoja)
    for n, fila in enumerate(parte):
        x0, y0 = (n % 2) * 660, (n // 2) * 176
        for k, im in enumerate(fila):
            im.thumbnail((130, 172)); hoja.paste(im, (x0 + k * 132, y0))
        dr.rectangle((x0, y0, x0 + 34, y0 + 14), fill="black"); dr.text((x0 + 3, y0 + 1), str(h + n), fill="yellow")
    o = io.BytesIO(); hoja.save(o, "JPEG", quality=62); b = base64.b64encode(o.getvalue()).decode()
    for i in range(0, len(b), 3000): print("EX", f"IMG{h // 16}", b[i:i + 3000], flush=True)
