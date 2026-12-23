import json, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar, turnos, requests, base64
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
ult = [None]
def g(nom, m, ruta, **k):
    turnos.esperar("cj")
    r = requests.request(m, radar.CJ + ruta, headers={"CJ-Access-Token": tok}, timeout=40, **k)
    try: j = r.json()
    except Exception: j = {}
    p = j.get("pointsInfo") or {}
    ex(nom, r.status_code, j.get("code"), str(j.get("message"))[:90], json.dumps(p), "costó", (p.get("usedToday") or 0) - (ult[0] or 0) if ult[0] else None)
    ult[0] = p.get("usedToday") or ult[0]
    return j
pid = "1405780725881507840"; vid = "1405780727349514240"
for _ in range(2):
    g("inventario pid", "GET", "/product/stock/getInventoryByPid", params={"pid": pid})
    g("inventario vid", "GET", "/product/stock/queryByVid", params={"vid": vid})
    g("detalle", "GET", "/product/query", params={"pid": pid})
    g("lista", "GET", "/product/listV2", params={"keyWord": "mop", "page": 1, "size": 20})
    g("flete", "POST", "/logistic/freightCalculate", json={"startCountryCode": "CN", "endCountryCode": "US", "products": [{"quantity": 1, "vid": vid}]})
