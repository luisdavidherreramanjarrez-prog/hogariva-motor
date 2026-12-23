import json, sys, requests, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import aliexpress as ae, ia, ae_colombia
from trabajador import proveedores as pr
def ex(*a): print("EX", *a, flush=True)
F = json.load(open(R / "motor/ae_fotos.json"))
def pid(x): return str(ae._primero(x, "product_id", "productId", "itemId") or "")
for k, u in enumerate(F[:6]):
    b = requests.get(u.replace("900", "800"), timeout=30).content
    s = {}
    for n in (20, 50, 100):
        l, d = ae.buscar_imagen(None, "US", n, imagen_bytes=b)
        s[n] = [pid(x) for x in l]
        if not l: ex("vacio", n, json.dumps(d)[:150])
    ex(k, {n: len(set(v)) for n, v in s.items()}, "nuevos con 100:", len(set(s[100]) - set(s[20])))
    us = {}
    for i, p in enumerate(list(dict.fromkeys(s[100] + s[50] + s[20]))[:40]):
        det = ae.detalle(p, "US")
        if ae.fallo(det): us[i] = "falla"; continue
        o = pr.variantes_ae(det)
        if "US" in o: us[i] = "US"
        time.sleep(.2)
    ex(k, "posiciones con bodega US:", us)
