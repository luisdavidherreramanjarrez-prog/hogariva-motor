import json, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar, turnos, requests
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
def g(**p):
    turnos.esperar("cj")
    r = requests.get(radar.CJ + "/product/listV2", headers={"CJ-Access-Token": tok}, params={"page": 1, "size": 10, **p}, timeout=40).json()
    d = r.get("data") or {}
    return r, d
r, d = g(countryCode="US")
ex("claves", [k for k in d], {k: v for k, v in d.items() if not isinstance(v, (list, dict))}, r.get("code"), str(r.get("message"))[:80], json.dumps(r.get("pointsInfo")))
def tot(**p):
    r, d = g(**p); return d.get("totalRecords", d.get("total")) if r.get("code") == 200 else str(r.get("message"))[:60]
ex("todo", tot())
ex("EEUU total", tot(countryCode="US"), "con 50+ unidades", tot(countryCode="US", startWarehouseInventory=50))
ex("China con 50+", tot(countryCode="CN", startWarehouseInventory=50))
ex("EEUU 50+ de 5 a 40 USD", tot(countryCode="US", startWarehouseInventory=50, startSellPrice=5, endSellPrice=40))
for q in ("organizer", "storage", "kitchen", "cleaning", "bathroom", "laundry", "shelf", "pet"):
    ex(q, "EEUU 50+ 5-40USD", tot(countryCode="US", startWarehouseInventory=50, startSellPrice=5, endSellPrice=40, keyWord=q), "China 50+", tot(countryCode="CN", startWarehouseInventory=50, keyWord=q))
r, d = g(countryCode="US", startWarehouseInventory=50, startSellPrice=5, endSellPrice=40, keyWord="organizer")
ex("puntos", json.dumps(r.get("pointsInfo")))
for x in [x for k in d.get("content") or [] for x in k.get("productList") or []][:8]: ex("ej", x.get("nameEn","")[:60], x.get("sellPrice"), x.get("warehouseInventoryNum"), x.get("listedNum"), x.get("addMarkStatus"))
