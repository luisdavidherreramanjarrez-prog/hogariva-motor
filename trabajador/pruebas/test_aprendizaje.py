from datetime import datetime, timedelta, timezone

from trabajador import aprendizaje as ap


def test_tramos_ganchos_y_franjas():
    assert ap.tramo(25, [15, 30, 60], " s") == "hasta 30 s" and ap.tramo(90, [15, 30, 60], " s") == "más de 60 s"
    assert ap.tramo(None, [1]) is None
    assert ap.tipo_gancho("¿Te pasa que la estufa queda grasosa?") == "pregunta"
    assert ap.tipo_gancho("Cansada de restregar la estufa") == "dolor directo"
    assert ap.tipo_gancho("3 usos que no conocías") == "con número"
    assert ap.tipo_gancho("Mira lo que hace esto") == "curiosidad"
    assert ap.tipo_gancho("") == "sin gancho"
    assert ap.franja(datetime(2026, 12, 12, 19, 30, tzinfo=timezone.utc)) == "14-16 h"  # 14:30 en Bogotá


def test_producto_nuevo_no_se_juzga_y_viejo_si():
    ahora = datetime(2026, 12, 30, tzinfo=timezone.utc)
    assert ap.resultado_producto({"pedidos": 3}, ahora - timedelta(days=5), ahora) is None
    r = ap.resultado_producto({"pedidos": 2, "cop": 180000}, ahora - timedelta(days=20), ahora)
    assert r["exito"] == 1 and r["pedidos"] == 2
    assert ap.resultado_producto(None, ahora - timedelta(days=20), ahora)["exito"] == 0


def test_atributos_y_resultado_del_reel():
    m = {"publicaciones": {"instagram": {"estado": "publicado", "id": "1", "fecha": "2026-12-12T16:05:00-0500"}},
         "edicion": {"gancho": "¿Harta de la grasa?", "palabra": "ESTUFA", "rotulos": [{"rotulo": "x"}]},
         "origen": {"duracion": 22.5}, "pasos": {"subtitulos": "12 frases"}, "tiene_ia": False}
    a = ap.atributos_video(m, {"hashtags": ["#a", "#b", "#c"]}, {"problema": "suciedad y limpieza difícil"}, "Cocina")
    assert a["franja"] == "16-18 h" and a["dia"] == "sábado" and a["duracion"] == "hasta 30 s"
    assert a["gancho"] == "pregunta" and a["hashtags"] == "3" and a["rotulos"] == "sí" and a["subtitulos"] == "sí"
    r = ap.resultado_video({"reach": 2000, "saved": 10}, ["ESTUFA", "precio?", "qué lindo", "link porfa"], "ESTUFA")
    assert r["leads"] == 3 and r["leads_x_mil"] == 1.5 and r["guardados"] == 10


def test_comparar_necesita_casos_y_dice_quien_gana():
    regs = [{"atributos": {"problema": "plagas"}, "resultados": {"exito": 1}} for _ in range(5)]
    regs += [{"atributos": {"problema": "decoración"}, "resultados": {"exito": 0}} for _ in range(5)]
    hs = ap.comparar(regs, {"problema": "problema que ataca"}, lambda r: r["exito"], 4)
    assert {h["valor"] for h in hs} == {"plagas", "decoración"}
    gana = next(h for h in hs if h["mejor"])
    assert gana["valor"] == "plagas" and gana["tipo"] == "observacion" and gana["casos"] == 5
    assert "MEJOR" in ap.enunciado(gana, "Productos")
    # pocos casos: nada (un caso suelto nunca es regla)
    assert ap.comparar(regs[:3] + regs[5:8], {"problema": "x"}, lambda r: r["exito"], 4) == []
    # con muchos casos pasa a confirmado
    muchos = regs * 3
    assert any(h["tipo"] == "confirmado" for h in ap.comparar(muchos, {"problema": "x"}, lambda r: r["exito"], 4))


def test_comparar_reels_por_leads():
    regs = [{"atributos": {"duracion": "hasta 30 s"}, "resultados": {"leads_x_mil": 4.0}} for _ in range(6)]
    regs += [{"atributos": {"duracion": "más de 60 s"}, "resultados": {"leads_x_mil": 0.5}} for _ in range(6)]
    hs = ap.comparar(regs, {"duracion": "duración del reel"}, lambda r: r["leads_x_mil"], 6)
    gana = next(h for h in hs if h["mejor"])
    assert gana["valor"] == "hasta 30 s" and "leads por cada 1.000" in ap.enunciado(gana, "Reels")


def test_diagnostico_dice_en_que_paso_se_cae():
    nada = {"resultados": {"exito": 0}}
    assert "vende" in ap.diagnostico({"resultados": {"exito": 1}}, [])
    assert "sin datos" in ap.diagnostico(nada, [])
    assert "nadie lo vio" in ap.diagnostico(nada, [{"resultados": {"alcance": 300, "leads": 0}}])
    assert "nadie lo pidió" in ap.diagnostico(nada, [{"resultados": {"alcance": 5000, "leads": 1}}])
    assert "no compraron" in ap.diagnostico(nada, [{"resultados": {"alcance": 5000, "leads": 20}}])


class _DB:
    def __init__(self, filas):
        self.filas = filas

    def execute(self, *a):
        return self

    def fetchall(self):
        return self.filas


def test_lecciones_y_consultas_ganadoras():
    assert ap.lecciones(_DB([])) == ""
    t = ap.lecciones(_DB([("confirmado", "Reels: duración = 'hasta 30 s' funciona MEJOR")]))
    assert "[confirmado]" in t and "hasta 30 s" in t
    assert ap.consultas_ganadoras(_DB([("Protector De Estufa Antigrasa 20 Piezas",)])) == ["protector estufa antigrasa piezas"]
