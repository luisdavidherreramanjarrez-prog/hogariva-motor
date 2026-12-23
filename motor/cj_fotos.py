import json, sys, requests, time, io
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import aliexpress as ae, ia, ae_colombia
from trabajador import proveedores as pr, video_del_producto as vdp
from PIL import Image, ImageOps
ia._SIN_SALDO.append("x"); ia.AGUANTE[0] = 70
def ex(*a): print("EX", *a, flush=True)
F = json.load(open(R / "motor/ae_fotos.json"))
def pid(x): return str(ae._primero(x, "product_id", "productId", "itemId") or "")
def j(im):
    o = io.BytesIO(); im.convert("RGB").save(o, "JPEG", quality=85); return o.getvalue()
C = {}
def det_us(p):
    if p not in C:
        d = ae.detalle(p, "US"); C[p] = None if ae.fallo(d) else "US" in pr.variantes_ae(d); time.sleep(.15)
    return C[p]
for k, u in enumerate(F[:6]):
    b = requests.get(u, timeout=30).content
    im = Image.open(io.BytesIO(b)).convert("RGB"); w, h = im.size
    todo = {}
    def mas(nom, img):
        l, d = ae.buscar_imagen(None, "US", 20, imagen_bytes=img)
        n0 = len(todo)
        for x in l:
            c = ae_colombia._normal(x)
            if c: todo.setdefault(c["pid"], c)
        return f"{nom}:{len(l)}/+{len(todo)-n0}"
    r = [mas("foto", b), mas("espejo", j(ImageOps.mirror(im))), mas("centro", j(im.crop((w*.12, h*.12, w*.88, h*.88))))]
    m1 = vdp.mismos(b, [ia.bajar_imagen(c["img"]) for c in todo.values()], "fotos de vendedores de AliExpress")
    cs = list(todo.values())
    ig = [cs[i] for i, t in m1.items() if t == "igual"]
    base = len(todo)
    for c in ig[:3]: r.append(mas("vecino", ia.bajar_imagen(c["img"])))
    cs = list(todo.values())
    m = vdp.mismos(b, [ia.bajar_imagen(c["img"]) for c in cs], "fotos de vendedores de AliExpress")
    ids = [cs[i]["pid"] for i, t in m.items()]
    ig2 = [cs[i]["pid"] for i, t in m.items() if t == "igual"]
    ten = [c["pid"] for c in cs[:10]]
    ex(k, r, "| total", len(todo), "| mismos", len(ids), "iguales", len(ig2), "(en los 10 primeros:", len(set(ids) & set(ten)), ") | con bodega US:", sum(bool(det_us(p)) for p in ids), "de ellos en los 10:", sum(bool(det_us(p)) for p in ids if p in ten))
