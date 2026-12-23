import json, sys, time, collections, traceback
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar
from trabajador import costos_usa as cu, stock_usa as su
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
T = collections.Counter(); dias = collections.Counter(); land = []
for q in ["oil sprayer", "spin mop", "gap cleaning brush", "can opener", "shoe rack", "shower caddy shelf", "kitchen scissors", "drawer organizer"]:
    d = radar.cj_get(tok, "/product/listV2", page=1, size=20, keyWord=q, orderBy=1) or {}
    ps = [x for g in (d.get("data") or {}).get("content") or [] for x in g.get("productList") or []][:6]
    lin = []
    for k, c in enumerate(ps):
        inv = radar.cj_get(tok, "/product/stock/getInventoryByPid", pid=c["id"])
        if q == "oil sprayer" and k == 0: ex("INV", json.dumps(inv)[:900]); ex("LISTA", json.dumps({z: c[z] for z in c if z not in ("description",)})[:900])
        us, cn = su.unidades(inv, "US"), su.unidades(inv, "CN")
        v = (radar.cj_get(tok, "/product/query", pid=c["id"]).get("data") or {}).get("variants") or []
        if not v: lin.append("sin variantes"); continue
        v0 = min(v, key=lambda z: cu._n(z.get("variantSellPrice")))
        ops = (radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "CN", "endCountryCode": "US", "products": [{"quantity": 1, "vid": v0["vid"]}]}) or {}).get("data") or []
        e = cu.mejor_envio(ops, False)
        T["todos"] += 1; T["cn>=50"] += (cn or 0) >= 50; T["cn>0"] += (cn or 0) > 0; T["cn None"] += cn is None
        ok = e and e["max"] <= 7
        T["envio<=7"] += bool(ok); dias[e["max"] if e else None] += 1
        costo = cu._n(v0["variantSellPrice"])
        if ok:
            tot = costo * 1.4 + 2 + e["usd"]; land.append(tot)
            T["todo ok"] += (cn or 0) >= 50
        lin.append(f"[us {us} cn {cn} listado {c.get('listedNum')} ${costo} +{e and e['usd']} {e and e['max']}d {e and e['nombre'][:14]}]")
    ex(q, " ".join(lin))
ex(dict(T)); ex("dias", dict(dias)); ex("puesto en EEUU:", sorted(round(x) for x in land))
