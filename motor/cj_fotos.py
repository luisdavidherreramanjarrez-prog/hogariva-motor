import sys, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar, ia
from trabajador import proveedores as pr, cruces as cr
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token(); vistos = {}
for q in cr.tipos()[:12]:
    for pag in (1, 2):
        t = time.time(); ps = pr.catalogo([q], tok, cj_get=radar.cj_get, pagina={q: pag}, paises=("US",))
        n0 = len(vistos); vistos.update({p["id"]: p for p in ps}); ex(q, "pag", pag, "trae", len(ps), "nuevos", len(vistos) - n0, "seg", round(time.time() - t, 1))
t = time.time(); fs = [ia.bajar_imagen(p["img"]) for p in list(vistos.values())[:20]]; ex("20 fotos seg", round(time.time() - t, 1), sum(map(bool, fs)))
t = time.time(); ds = [cr._dias_de(i.split(":")[1]) for i in list(vistos)[::max(1, len(vistos) // 25)][:25]]
ex("envio de 25, seg", round(time.time() - t, 1), ds, "7 o menos:", sum(1 for d in ds if d and cr._max(d) <= 7))
