import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import memoria_visual as mv  # noqa: E402


def test_pendientes_solo_decididos_y_nuevos():
    filas = [{"id": 1, "estado": "PUBLICADO", "imagen": "http://c1", "foto_producto": "http://p1", "producto": "A"},
             {"id": 2, "estado": "RECHAZADO", "imagen": "http://c2", "foto_producto": "", "motivo_rechazo": "caro"},
             {"id": 3, "estado": "PENDIENTE", "imagen": "http://c3"}]
    p = mv.pendientes(filas, ya={"c:1"})
    assert [(r[0], r[2]) for r in p] == [("p:1", "aprobado"), ("c:2", "rechazado")]
    assert p[1][4] == "caro"
