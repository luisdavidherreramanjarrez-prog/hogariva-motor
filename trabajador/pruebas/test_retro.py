import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import retro as r  # noqa: E402


def _v(i, crecio, comp, vph=1000):
    return {"producto": f"p{i}", "crecio": crecio, "vph": vph, "comp": comp, "guard": 0.005, "coment": 0.002,
            "intencion": 10.0, "edad": 3.0}


def test_pocos_videos_no_concluye():
    assert "pocos" in r.por_que_crecieron([_v(1, 2.0, 0.01)])["nota"]


def test_encuentra_que_los_compartidos_explican_el_crecimiento():
    vs = [_v(i, crecio=i / 10, comp=0.001 * (i + 1)) for i in range(12)]
    a = r.por_que_crecieron(vs)
    assert a["correlaciones"]["comp"] == 1.0 and a["mejor"] == "p11"
    assert any("compartidos" in h for h in a["hallazgos"])


def test_ajuste_de_pesos_es_suave_y_suma_100():
    nuevos = r.ajustar_pesos(dict(r.PESOS_BASE), {"comp": 1.0, "vph": -1.0, "guard": None})
    assert round(sum(nuevos.values())) == 100
    assert nuevos["comp"] > 25 and nuevos["vph"] < 40
    assert nuevos["comp"] <= 25 * 1.2 * 100 / 92 + 0.1  # nunca más de +20% antes de normalizar


def test_embudo_y_errores_repetidos():
    val = [{"gestor": [{"estado": "validado"}, {"estado": "rechazado", "motivo": "Ya está en Instagram: x"},
                       {"estado": "sin proveedor", "motivo": "Ningún proveedor es exactamente el mismo"},
                       {"estado": "rechazado", "motivo": "ya está en instagram"}, {"reintentar": True}]}]
    e = r.embudo(val, [{"motivos": {"pocos creadores": 4}}, {"motivos": {"pocos creadores": 2, "crece lento": 1}}])
    assert e["validados"] == 4 and e["pasaron"] == 1 and e["caidas"][0] == ("ya estaba en Instagram", 2)
    assert e["descartes_busqueda"][0] == ("pocos creadores", 6)
    errs = [{"proceso": "preparar", "mensaje": f"falló tarea {i}", "resuelto": None} for i in range(3)]
    er = r.errores_repetidos(errs + [{"proceso": "x", "mensaje": "una vez"}])
    assert er == [{"proceso": "preparar", "error": "falló tarea #", "veces": 3, "sin_resolver": 3}]
    t = r.texto({"videos": {"nota": "pocos"}, "pesos_nuevos": None, "embudo": e, "errores": er})
    assert "Instagram" in t and "×3" in t


def test_senal_igual_en_todos_no_cambia_su_peso():
    vs = [_v(i, crecio=i / 10, comp=0.001 * (i + 1)) for i in range(12)]  # vph igual en todos
    assert r.por_que_crecieron(vs)["correlaciones"]["vph"] is None
