import sys, random, collections
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar
from trabajador import proveedores as pr, cruces as cr
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token(); random.seed(2); c = collections.Counter(); n = 0
ex("cj libres", radar.cj_libres())
for q in ("shoe rack", "mattress topper", "laundry basket", "shower caddy", "pet bed", "spice rack", "travel organizer bags", "wall hooks"):
    ps = pr.catalogo([q], tok, cj_get=radar.cj_get, pagina={q: 1}, paises=("US",))
    for p in random.sample(ps, min(4, len(ps))):
        n += 1; d = cr._dias_de(p["fijo"]["pid"]); notas = []
        ops, por = pr.opciones(p, tok, lambda *a, **k: [], radar.cj_get, radar.cj_post, anotar=lambda *a: notas.append(a))
        c["ok" if ops else por[:70]] += 1
        ex(q, p["fijo"]["pid"], "costo", p["fijo"]["costo_lista"], "dias", d, "->", len(ops), por[:200], notas[:2])
ex(n, c.most_common())
