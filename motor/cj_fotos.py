import sys, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
P = {"zapatero 10": "1958730821808918529", "quitapelos": "2118451209763098626", "cepillo": "2054387928486084610"}
for q in ("bathroom corner shelf", "laundry basket", "pet grooming glove", "vegetable chopper"):
    d = radar.cj_get(tok, "/product/listV2", page=1, size=20, keyWord=q, countryCode="US", startWarehouseInventory=100, orderBy=1, sort="desc").get("data") or {}
    for x in [x for k in d.get("content") or [] for x in k.get("productList") or []][:2]: P[x["nameEn"][:28]] = x["id"]
for nom, pid in P.items():
    p = radar.cj_get(tok, "/product/query", pid=pid).get("data") or {}
    v = (p.get("variants") or [{}])[0]
    out = []
    for et, extra in (("hoy", {}), ("tipo1", {"trialCalculationType": "1"}), ("tipo1zip", {"trialCalculationType": "1", "zip": "90001"}), ("tipo1x2", {"trialCalculationType": "1", "_n": 2})):
        n = extra.pop("_n", 1)
        r = radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US", "endCountryCode": "US", "products": [{"quantity": n, "vid": v.get("vid")}], **extra})
        ds = r.get("data")
        out.append((et, [(z.get("logisticName"), z.get("logisticPrice"), z.get("totalPostageFee"), z.get("logisticAging")) for z in ds or []][:3] or str(r.get("message"))[:80]))
    ex(nom, "tipo", p.get("productType"), "sup", p.get("supplierId"), "costo", v.get("variantSellPrice"), "peso", v.get("variantWeight"), out)
