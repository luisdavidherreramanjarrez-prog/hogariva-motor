import sys, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar
from trabajador import costos_usa, proveedores as pr
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
T = {"US": [], "CN": []}
for pais in ("US", "CN"):
    for q in ("bathroom organizer", "kitchen storage", "cleaning brush", "laundry basket", "shelf rack", "pet hair"):
        d = radar.cj_get(tok, "/product/listV2", page=1, size=40, keyWord=q, countryCode=pais, startWarehouseInventory=100, orderBy=1, sort="desc").get("data") or {}
        xs = [x for k in d.get("content") or [] for x in k.get("productList") or []]
        ps = [costos_usa._n(x.get("sellPrice")) for x in xs]
        n = 0
        for x in xs:
            c = costos_usa._n(x.get("sellPrice"))
            if not c or not 5 <= c <= 45 or n >= 4: continue
            n += 1
            try:
                ops, por = pr.de_cj({"titulo": x["nameEn"], "precio": 0}, tok, lambda *a: [{"pid": x["id"], "img": x.get("bigImage"), "nombre": x["nameEn"], "tiendas": 0}], radar.cj_get, radar.cj_post)
            except Exception as e:
                ex("fallo", str(e)[:80]); continue
            ops = [o for o in ops if o["origen"] == pais]
            if not ops:
                ex(pais, q, x["nameEn"][:45], "costo", c, "NO:", (por or [""])[0][:60]); continue
            o = ops[0]; T[pais].append((c, o["envio"], o["puesto"]))
            ex(pais, q, x["nameEn"][:45], "| costo", c, "envio", o["envio"], "puesto", o["puesto"], o["dias"], "stock", o.get("stock"), "| venta", round((o["puesto"] + 20) / .92, 2))
for p, t in T.items():
    if t:
        m = lambda i: sorted(z[i] for z in t)[len(t) // 2]
        ex("RESUMEN", p, len(t), "costo mediana", m(0), "envio", m(1), "puesto", m(2), "venta", round((m(2) + 20) / .92, 2), "puesto<=15:", sum(z[2] <= 15 for z in t), "<=25:", sum(z[2] <= 25 for z in t), "envio 0:", sum(not z[1] for z in t))
ex("puntos", radar.cj_quedan())
