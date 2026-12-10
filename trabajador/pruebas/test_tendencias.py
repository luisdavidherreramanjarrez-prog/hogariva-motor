import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import tendencias as t  # noqa: E402

AHORA = 1_800_000_000
DIA = 86400


def video(vid, autor, dias, vistas, comp=0.0, guard=0.0, coment=0.0):
    return {"video_id": vid, "author": {"unique_id": autor}, "create_time": AHORA - int(dias * DIA),
            "play_count": vistas, "share_count": int(vistas * comp), "collect_count": int(vistas * guard),
            "comment_count": int(vistas * coment), "digg_count": vistas // 20}


def test_prediccion_premia_velocidad_y_compartidos():
    lento = video("a", "x", 10, 50_000)
    rapido = video("b", "y", 1, 50_000, comp=0.01, guard=0.01, coment=0.005)
    assert t.prediccion(rapido, AHORA) > t.prediccion(lento, AHORA)
    assert 0 <= t.prediccion(rapido, AHORA) <= 100


def test_e3_acepta_reciente_y_viejo_sin_distribucion():
    assert t.es_candidato_e3(video("a", "x", 5, 100_000, coment=0.001), AHORA)
    assert not t.es_candidato_e3(video("b", "x", 40, 900_000, coment=0.001), AHORA)
    assert t.es_candidato_e3(video("c", "x", 90, 8_000, coment=0.002), AHORA)


def test_e3_no_acepta_video_sin_conversacion():
    assert not t.es_candidato_e3(video("a", "x", 5, 579_000, coment=0.00001), AHORA)  # 5 comentarios
    assert not t.es_candidato_e3(video("c", "x", 90, 8_000), AHORA)


def test_e1_solo_cuenta_los_ultimos_14_dias():
    vs = [video(str(i), f"c{i}", 40 + i, 200_000) for i in range(5)]
    s, motivo, _ = t.calificar_e1(vs, AHORA)
    assert s is None and "14 días" in motivo


def test_e1_pide_varios_creadores():
    vs = [video(str(i), "mismo", 2, 200_000) for i in range(5)]
    s, motivo, _ = t.calificar_e1(vs, AHORA)
    assert s is None and "creadores" in motivo


def test_e1_descarta_saturado():
    vs = [video(str(i), f"c{i}", 3, 3_000_000) for i in range(5)]
    s, motivo, _ = t.calificar_e1(vs, AHORA)
    assert s is None and "saturado" in motivo


def test_elegir_toma_producto_en_tendencia_y_salta_vistos():
    vs = [video(f"v{i}", f"c{i}", 1 + i, 120_000, comp=0.004, coment=0.001) for i in range(4)]
    vs += [video("z1", "solo", 2, 300_000)]
    nombres = {f"v{i}": "organizador de cocina" for i in range(4)}
    nombres["z1"] = "lámpara"
    elegidos, descartes = t.elegir(vs, nombres, vistos={"v0"}, ahora=AHORA)
    assert [x["producto"] for x in elegidos] == ["organizador de cocina"]
    assert elegidos[0]["video"]["video_id"] != "v0"
    assert any(d["producto"] == "lámpara" for d in descartes)
