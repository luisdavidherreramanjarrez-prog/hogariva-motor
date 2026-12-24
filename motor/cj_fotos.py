import sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar, turnos, requests
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token()
def tot(**p):
    turnos.esperar("cj")
    r = requests.get(radar.CJ + "/product/listV2", headers={"CJ-Access-Token": tok}, params={"page": 1, "size": 10, **p}, timeout=40).json()
    d = r.get("data") or {}
    return d.get("totalRecords", d.get("total")) if r.get("code") == 200 else str(r.get("message"))[:60]
for q in ("bathroom", "organizer", "laundry"):
    ex(q, {s: tot(countryCode="US", startWarehouseInventory=s, startSellPrice=5, endSellPrice=40, keyWord=q) for s in (50, 200, 500)})
