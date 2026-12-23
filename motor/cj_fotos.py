import json, sys, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import aliexpress as ae, ae_colombia
from trabajador import proveedores as pr
def ex(*a): print("EX", *a, flush=True)
CH = ["lint roller reusable","drawer organizer","magnetic spice rack","vegetable chopper","microfiber duster","over the sink rack","shower caddy","closet hanger organizer","pet hair remover","jewelry organizer","under sink organizer","cable organizer box"]
GR = ["laundry hamper","shoe rack","storage cabinet","rolling cart","trash can","folding table"]
def uno(q, us):
    l, _ = ae.buscar_texto(q, "US", 20, desde="US" if us else None)
    out = []
    for x in l[:7]:
        c = ae_colombia._normal(x)
        if not c: continue
        d = ae.detalle(c["pid"], "US")
        for o, vs in pr.variantes_ae(d).items():
            if (o == "US") != us and o != "?": continue
            vs = [v for v in vs if v["stock"] is None or v["stock"] >= 50]
            if not vs: out.append(("sinstock",)); continue
            v = min(vs, key=lambda v: v["variantSellPrice"])
            e, sale = pr._envio_ae(c["pid"], v["vid"], "CN" if o == "?" else o)
            if e: out.append((("US" if sale == "US" else "CN"), v["variantSellPrice"], e["envio"], e["dias_max"], e["servicio"]))
    return q, out
for nom, qs, us in (("EEUU chicos", CH, True), ("EEUU grandes", GR, True), ("China chicos", CH, False)):
    t = []
    with ThreadPoolExecutor(2) as h:
        for q, o in h.map(lambda q: uno(q, us), qs):
            o2 = [z for z in o if len(z) > 1 and z[0] == ("US" if us else "CN")]
            t += o2
            ex(nom, q, "sinstock", len(o) - len(o2), [(round(z[1], 1), round(z[2], 1), z[3]) for z in o2])
    if t:
        s = sorted(z[2] for z in t); d = sorted(z[3] for z in t); c = sorted(z[1] + z[2] for z in t)
        ex("RESUMEN", nom, "n", len(t), "envio mediana", s[len(s)//2], "puesto mediana", round(c[len(c)//2], 1), "puesto<=20:", sum(x <= 20 for x in c), "dias mediana", d[len(d)//2], "<=7:", sum(x <= 7 for x in d), "<=10:", sum(x <= 10 for x in d), "<=12:", sum(x <= 12 for x in d), "servicios", {k: sum(z[4] == k for z in t) for k in {z[4] for z in t}})
