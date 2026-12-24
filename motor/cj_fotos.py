import sys, random
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import radar, ia
from trabajador import proveedores as pr, cruces as cr, video_del_producto as vdp
def ex(*a): print("EX", *a, flush=True)
tok = radar.cj_token(); random.seed(1); bien = otros = ciegos = total = 0
for q in ("shoe rack", "laundry basket", "shower caddy"):
    ps = pr.catalogo([q], tok, cj_get=radar.cj_get, pagina={q: 1}, paises=("US",))
    ex(q, len(ps), {p["fijo"]["pais"] for p in ps}, [p["fijo"]["costo_lista"] for p in ps[:5]])
    ps = ps[:7]; fotos = [ia.bajar_imagen(p["img"]) for p in ps]
    for i, p in enumerate(ps[:4]):
        d = radar.cj_get(tok, "/product/query", pid=p["fijo"]["pid"]).get("data") or {}
        g = [u for u in d.get("productImageSet") or [] if u != p["img"]]
        if not g: continue
        otra = ia.bajar_imagen(g[len(g) // 2])
        if not otra: continue
        c0 = vdp.DETALLE.get("fotos sin IA", 0)
        m = vdp.mismos(otra, fotos, cr.QUE["v"], prompt=cr.PROMPT)
        ciegos += vdp.DETALLE.get("fotos sin IA", 0) - c0; total += 1; bien += i in m; otros += len(set(m) - {i})
        ex(q, "producto", i, "->", m, p["titulo"][:60])
ex("aciertos", bien, "de", total, "| marcó otros:", otros, "| sin IA:", ciegos)
