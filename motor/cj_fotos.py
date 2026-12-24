import sys, json
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
for q in ("shelf rack", "pet hair remover", "scrub brush"):
    d = radar.cj_get(tok, "/product/listV2", page=1, size=20, keyWord=q, countryCode="US", startWarehouseInventory=100, orderBy=1, sort="desc").get("data") or {}
    x = [x for k in d.get("content") or [] for x in k.get("productList") or []][1]
    ex("LISTA", json.dumps({k: v for k, v in x.items() if k not in ("bigImage", "description", "descriptionEn")})[:1100])
    p = (radar.cj_get(tok, "/product/query", pid=x["id"]).get("data") or {})
    ex("FICHA", json.dumps({k: v for k, v in p.items() if any(w in k.lower() for w in ("ship", "price", "free", "weight", "fee", "logist"))})[:700])
    v = (p.get("variants") or [{}])[0]
    ex("VAR", json.dumps({k: y for k, y in v.items() if k not in ("variantImage",)})[:600])
    for n in (1, 2):
        r = radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US", "endCountryCode": "US", "products": [{"quantity": n, "vid": v.get("vid")}]})
        ex("ENVIO US x", n, json.dumps(r.get("data"))[:900])
    r = radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US", "endCountryCode": "US", "zip": "90001", "products": [{"quantity": 1, "vid": v.get("vid")}]})
    ex("CON ZIP", json.dumps(r.get("data"))[:400])
