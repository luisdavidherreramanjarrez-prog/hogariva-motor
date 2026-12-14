import os
os.environ.setdefault("HG_CLAVE", "x")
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
    # 14-dic (Luis): ya no se le exige nada al producto: lo que importa es que sea novedoso y del nicho
    assert pp.sirve({**base, "precio": 80})[0]
    assert pp.sirve({**base, "pedidos": 10})[0]
    assert pp.sirve({"precio": None, "pedidos": None, "nota": None})[0]  # sin datos no se descarta


def test_elige_videos_en_espanol_recientes_y_del_producto():
    ahora = time.time()
    v = lambda i, t, dias, vistas: {"video_id": str(i), "title": t, "create_time": int(ahora - dias * 86400), "play_count": vistas}
    vs = [v(1, "Este organizador de nevera para la casa", 10, 90000),
          v(2, "Mira este organizador de nevera para mamá", 80, 900000),
          v(3, "Organizador de nevera para la cocina", 200, 9000000),   # muy viejo
          v(4, "Mira esto para la casa", 5, 500000),                    # no habla del producto
          v(5, "This fridge organizer is great for the home", 5, 500000)]  # inglés
    out = pp.elegir_videos(vs, "organizador de nevera", vistos={"99"}, ahora=ahora, n=2)
    assert [x["video_id"] for x in out] == ["2", "1"]  # 11.250 vistas por día antes que 9.000
    # si los que nombran el producto ya se vieron, rellena con los que no lo nombran (la IA revisa después que sea el producto)
    assert [x["video_id"] for x in pp.elegir_videos(vs, "organizador de nevera", vistos={"1", "2"}, ahora=ahora)] == ["4"]


def test_semillas_rotan_y_lo_que_vendio_va_primero():
    s = pp.semillas_del_dia(n=4, extra=["protector estufa"], ahora=1_800_000_000)
    assert s[0] == "protector estufa" and len(s) == 5


def test_fuera_negocios_fisicos_y_artesanias_y_ugc_primero():
    ahora = time.time()
    v = lambda i, t, autor="ana", vistas=50000: {"video_id": str(i), "title": t, "create_time": int(ahora - 10 * 86400),
                                                  "play_count": vistas, "author": {"unique_id": autor}}
    vs = [v(1, "Organizador de nevera, visítanos en nuestra tienda del centro", vistas=900000),
          v(2, "Organizador de nevera hecho a mano en crochet", vistas=900000),
          v(3, "Organizador de nevera para la casa", autor="ferreteria_lopez", vistas=900000),
          v(4, "Este organizador de nevera para la casa", vistas=60000),
          v(5, "Organizador de nevera, link en el carrito naranja #tiktokshop", vistas=40000)]
    out = pp.elegir_videos(vs, "organizador de nevera", vistos=set(), ahora=ahora)
    assert [x["video_id"] for x in out] == ["5", "4"]  # el UGC de TikTok Shop primero; los negocios y artesanías fuera
    assert pp.es_negocio(vs[0]) and pp.es_negocio(vs[1]) and pp.es_negocio(vs[2]) and not pp.es_negocio(vs[3])


def test_error_de_aliexpress_en_palabras():
    assert pp.error_ae({"error_response": {"code": 27, "msg": "Invalid session"}}) == "Invalid session"
    assert pp.error_ae({"error": "sin token"}) == "sin token"
    assert pp.error_ae({"aliexpress_ds_text_search_response": {"result": {"msg": "no data"}}}) == "no data"
    assert pp.error_ae({}) == ""


def test_novedosos_usa_la_eleccion_de_la_ia(monkeypatch):
    import ia
    fs = [{"nombre": f"p{i}", "pedidos": i, "nota": 4.5} for i in range(5)]
    monkeypatch.setattr(ia, "texto", lambda prompt, json_mode=True: {"elegidos": [3, 1, 3, 99]})
    assert [f["nombre"] for f in pp.novedosos(fs, "x")] == ["p2", "p0"]
    monkeypatch.setattr(ia, "texto", lambda prompt, json_mode=True: None)
    assert [f["nombre"] for f in pp.novedosos(fs, "x", 2)] == ["p4", "p3"]  # sin IA: los más vendidos
