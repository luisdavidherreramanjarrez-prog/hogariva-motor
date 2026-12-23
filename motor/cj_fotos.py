import json, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import aliexpress as ae, ae_colombia
from trabajador import proveedores as pr
def ex(*a): print("EX", *a, flush=True)
P=[0]
def crudo(d):
    if P[0] < 2: P[0]+=1; ex("CRUDO", json.dumps(d)[:1500])
    o = ae._primero(d, "delivery_options") or {}
    o = ae._primero(o, "delivery_option_d_t_o") if isinstance(o, dict) else o
    o = [o] if isinstance(o, dict) else o or []
    return [(z.get("company"), z.get("shipping_fee_cent") or z.get("free_shipping"), z.get("min_delivery_days"), z.get("max_delivery_days"), z.get("ship_from_country"), z.get("delivery_date_desc")) for z in o]
for q in ("drawer organizer", "microfiber duster", "laundry hamper", "pet hair remover", "shoe rack"):
  for us in (True, False):
    l, _ = ae.buscar_texto(q, "US", 20, desde="US" if us else None)
    for x in l[:3]:
        c = ae_colombia._normal(x)
        if not c: continue
        for o, vs in pr.variantes_ae(ae.detalle(c["pid"], "US")).items():
            if (o == "US") != us: continue
            v = min(vs, key=lambda v: v["variantSellPrice"])
            _, d = ae.envio(c["pid"], v["vid"], "US", desde=o)
            ex("US" if us else "CN", q, c["pid"], v["variantSellPrice"], crudo(d) or json.dumps(d)[:300])
