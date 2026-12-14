import time

from trabajador import producto_primero as pp


def test_ficha_lee_lo_que_trae_aliexpress():
    f = pp.ficha({"itemId": 123, "itemMainPic": "//ae.com/a.jpg", "title": "Organizador de nevera", "targetSalePrice": "4.20",
                  "orders": "1.2k", "evaluateRate": "96.5%"})
    assert f["pid"] == "123" and f["img"].startswith("https:") and f["precio"] == 4.2
    assert f["pedidos"] == 1200 and round(f["nota"], 2) == 4.83
    assert pp.ficha({"title": "sin id"}) is None


def test_sirve_solo_lo_vendible():
    base = {"precio": 5.0, "pedidos": 300, "nota": 4.7}
    assert pp.sirve(base)[0]
    assert not pp.sirve({**base, "precio": 80})[0]
    assert not pp.sirve({**base, "pedidos": 10})[0]
    assert not pp.sirve({**base, "nota": 3.9})[0]
    assert pp.sirve({"precio": None, "pedidos": None, "nota": None})[0]  # sin datos no se descarta


def test_elige_videos_en_espanol_recientes_y_del_producto():
    ahora = time.time()
    v = lambda i, t, dias, vistas: {"video_id": str(i), "title": t, "create_time": int(ahora - dias * 86400), "play_count": vistas}
    vs = [v(1, "Este organizador de nevera para la casa", 10, 90000),
          v(2, "Mira este organizador de nevera para mamá", 80, 900000),
          v(3, "Organizador de nevera para la cocina", 200, 9000000),   # muy viejo
          v(4, "Mira esto para la casa", 5, 500000),                    # no habla del producto
          v(5, "This fridge organizer is great for the home", 5, 500000)]  # inglés
    out = pp.elegir_videos(vs, "organizador de nevera", vistos={"99"}, ahora=ahora)
    assert [x["video_id"] for x in out] == ["2", "1"]  # 11.250 vistas por día antes que 9.000
    assert pp.elegir_videos(vs, "organizador de nevera", vistos={"1", "2"}, ahora=ahora) == []


def test_semillas_rotan_y_lo_que_vendio_va_primero():
    s = pp.semillas_del_dia(n=4, extra=["protector estufa"], ahora=1_800_000_000)
    assert s[0] == "protector estufa" and len(s) == 5
