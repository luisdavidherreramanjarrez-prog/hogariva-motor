import json, sys, time, collections, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import static_ffmpeg; static_ffmpeg.add_paths()
import aliexpress as ae, ia, radar, ojos
ia.AGUANTE[0] = 70
from trabajador import proveedores as pr, busqueda_exacta as be, ensayo_usa as eu
def ex(*a): print("EX", *a, flush=True)
ae.token()
def q1(q):
    l, d = ae.buscar_texto(q, "US", 20, desde="US")
    ds = [ae.detalle(ae._primero(x, "itemId"), "US") for x in l[:10]]
    return q, len(l), sum(1 for d in ds if ae.fallo(d))
t = time.time()
with ThreadPoolExecutor(4) as p:
    for r in p.map(q1, ["shoe rack", "shower caddy", "laundry hamper", "under sink organizer", "bath mat", "coat rack"]): ex("insistir", *r)
ex(f"{time.time()-t:.0f}s")
tok = radar.cj_token()
xs = pr.catalogo(["shoe rack", "storage bench", "drying rack", "shower caddy"], tok, cj_get=radar.cj_get)
c = collections.Counter(x["fijo"]["fuente"] for x in xs)
ys = eu._filtrar(ojos, xs)
ex("catálogo", dict(c), "pasan filtro", len(ys))
def uno(p):
    try:
        ops, m = pr.opciones(p, tok, be.en_cj, radar.cj_get, radar.cj_post)
        if not ops: return p, None, m
        pv, m = pr.cuentas({**{k: v for k, v in ops[0].items() if k not in ("vs", "nota")}, "costo": min(float(str(v["variantSellPrice"]).split("-")[0]) for v in ops[0]["vs"]), "stock": 99}, p)
        return p, (ops[0]["fuente"], ops[0]["origen"], len(ops[0]["vs"]), pv["costo"], pv["envio"], pv["dias"], pv["venta"]), m
    except Exception: return p, None, traceback.format_exc()[-200:].replace("\n", "/")
with ThreadPoolExecutor(3) as p:
    rs = list(p.map(uno, ys))
for p, o, m in rs: ex(p["fijo"]["fuente"], p["titulo"][:50], "|", o or m)
ex("con proveedor:", collections.Counter(p["fijo"]["fuente"] for p, o, m in rs if o), "de", collections.Counter(p["fijo"]["fuente"] for p, o, m in rs), "venta<=60:", sum(1 for p, o, m in rs if o and o[-1] <= 60))
