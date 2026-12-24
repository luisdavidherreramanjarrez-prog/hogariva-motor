"""La estrategia de Luis (23-dic, 15:50): partir de lo que CJ entrega en 7 días o menos, pedirle poco al proveedor, buscarle videos a
cada producto, 2 ganadores como mínimo, y seguir hasta juntar 14 días (42 videos)."""
import json
import os

import pytest

from trabajador import busqueda_exacta as be, nota_video as nv, proveedores as pr


@pytest.fixture(autouse=True)
def _dos_ganadores(monkeypatch, request):
    if "parametros" not in request.node.name:   # las demás prueban la mecánica con 2; desde el 24-dic el valor real es 1
        monkeypatch.setattr(nv, "MIN_GANADORES", 2)


@pytest.fixture(autouse=True)
def _ya_es_hora(monkeypatch):
    monkeypatch.setattr(be, "NO_ANTES", be.dt.datetime(2026, 1, 1, tzinfo=be.dt.timezone.utc))
    be.YA_PEDIDO.clear()


def test_espera_hasta_las_4(monkeypatch):
    monkeypatch.setattr(be, "NO_ANTES", be.dt.datetime(2099, 1, 1, tzinfo=be.dt.timezone.utc))
    monkeypatch.setattr("trabajador.usa.SQL", "")

    class DB:
        def execute(self, *a):
            return self
    v, por = be.pendiente(DB())
    assert v is None and "4:00" in por


def test_creditos_por_etapas():
    """1 crédito si ya aparece en TikTok Shop; el segundo si no; el tercero solo si algo se pareció."""
    def correr(herm, frase, parecidos=()):
        pedidos = []

        def mas(p, qs=None):
            pedidos.append(("tienda", tuple(qs)))
            p["parecidos"] = list(parecidos)
            return herm.pop(0) if herm else []
        r = be.fase1({**FIJO}, "t", f={"opciones": lambda p: ([OP], ""), "mas": mas, "frase": lambda p: pedidos.append(("videos",)) or list(range(frase)), "frases": lambda p: (["a b", "c d"], "")})
        return r["paso"], [x[0] for x in pedidos]
    s = {"url": "s", "id": "1", "precio": 29.0}
    assert correr([[s]], 0) == ("con_proveedor", ["tienda"])
    assert correr([], 3) == ("con_proveedor", ["tienda", "videos"])
    assert correr([], 0) == ("videos", ["tienda", "videos"])
    assert correr([[], [s]], 0, [s]) == ("con_proveedor", ["tienda", "videos", "tienda"])


def test_no_paga_dos_veces_la_misma_busqueda(monkeypatch):
    from trabajador import video_del_producto as vdp
    n = []
    monkeypatch.setattr(vdp, "_pedir", lambda ruta, **k: n.append(k["query"]) or {"search_item_list": [{}]})
    p = {**FIJO, "frases": ["a b", "c d", "e f"]}
    be.videos_por_frase(p, mismos=lambda *a: {}, bajar=lambda u: b"x", rapido=True)
    be.videos_por_frase(p, mismos=lambda *a: {}, bajar=lambda u: b"x")
    assert n == ["a b", "c d", "e f"]


def test_parametros_de_hoy():
    from trabajador import ensayo_usa as eu
    assert (nv.MIN_GANADORES, pr.MAX_DIAS_US, eu.MAX_DIAS_CN, pr.RESPALDO_OBLIGATORIO, be.PRECIO_MIN, be.COMPARAR_COSTO) == (1, 7, 7, 0, 0.0, False)
    assert be.META_DIAS * eu.POR_DIA_REAL == 42 and nv.GANADOR == 70 and not pr.usa_ae()


def test_catalogo_solo_cj_sin_repetidos_y_por_paginas():
    pedidos = []

    def cj(tok, ruta, **k):
        pedidos.append((k["countryCode"], k["page"]))
        x = lambda i, n, p: {"id": f"{k['countryCode']}{i}", "nameEn": n, "bigImage": "b", "sellPrice": p, "listedNum": i}
        return {"data": {"content": [{"productList": [x(1, "Rolling Cart", "13.5"), x(2, "Rolling Cart", "14"), x(3, "Sofa", "300"), x(4, f"Rack {k['countryCode']}", "9")]}]}}
    xs = pr.catalogo(["cart"], "t", cj_get=cj, pagina={"cart": 2})
    assert [x["id"] for x in xs] == ["cj:US1", "cj:US4", "cj:CN4"] and pedidos == [("US", 2), ("CN", 2)]
    assert xs[0]["fijo"]["pais"] == "US"


FIJO = {"id": "cj:9", "nombre": "carrito", "titulo": "Rolling Cart", "en": "rolling cart", "url": "u", "img": "i", "precio": 0.0, "fijo": {"fuente": "CJ", "pid": "9", "pais": "US"}}
OP = {"fuente": "CJ", "pid": "9", "origen": "US", "img": "i", "envio": 0.0, "dias": "3-5", "dias_max": 5, "stock": 300, "puesto": 13.52, "nota": 60, "vs": [{"vid": "1", "variantSellPrice": 13.52}]}


def test_primero_se_mira_si_tiene_videos():
    vistos = []
    f = lambda frase, mas=(): be.fase1({**FIJO}, "t", f={"opciones": lambda p: vistos.append(1) or ([OP], ""), "mas": lambda p, qs=None: list(mas), "frase": lambda p: list(range(frase)), "frases": lambda p: (["rolling cart"], "")})
    r = f(1)
    assert r["paso"] == "videos" and not vistos  # sin videos no se gasta el cupo de CJ en el detalle
    r = f(2)
    assert r["paso"] == "con_proveedor" and r["p"]["precio"] == 0.0 and r["resumen1"]["puesto"] == 13.52  # nadie más lo vende igual: no descarta
    r = f(0, [{"url": "s", "id": "1", "precio": 29.0}])
    assert r["paso"] == "con_proveedor" and r["p"]["hermanos"] == [{"url": "s"}]
    assert f(5, [{"url": "s", "id": "1", "precio": 9.0}])["paso"] == "con_proveedor"  # el precio de otras tiendas no descarta (cuesta 13,52 y otros lo venden a 9)


def test_busca_en_tiktok_con_lo_que_se_ve_en_la_foto():
    p = {**FIJO, "titulo": "Multifunctional Household Creative Layered Trolley Nordic"}
    fs, marca = be.frases_de_la_foto(p, ver=lambda t, b: {"frases": ["rolling storage cart", "4 tier slim rolling cart!", "cart", "small space kitchen cart"], "marca": ""}, bajar=lambda u: b"foto")
    assert fs == ["rolling storage cart", "4 tier slim rolling cart"] or fs == ["rolling storage cart", "4 tier slim rolling cart", "small space kitchen cart"]
    assert be.frases_de_la_foto(p, ver=lambda t, b: None, bajar=lambda u: b"foto") == ([], "")
    q, tienda = [], []
    be.videos_por_frase({**p, "frases": fs}, pedir=lambda ruta, **k: q.append(k["query"]) or {}, mismos=lambda *a: {}, bajar=lambda u: b"x")
    be.mas_publicaciones({**p, "frases": fs}, buscar=lambda t, r: tienda.append(t) or [], mismos=lambda *a: {}, bajar=lambda u: b"x")
    assert q[:2] == fs[:2] and tienda == fs[:2] and p["titulo"][:50] not in tienda
    con = be.fase1({**FIJO}, "t", f={"opciones": lambda p: 1 / 0, "mas": lambda p, qs=None: 1 / 0, "frases": lambda p: (["a b"], "Sopami")})
    assert con["paso"] == "marca" and "Sopami" in con["motivo"] and con["creditos"] == 0  # con marca ajena ni se busca


def test_sin_precio_de_referencia_se_vende_a_lo_que_deja_la_ganancia():
    base = {"fuente": "CJ", "origen": "US", "costo": 40.0, "envio": 0.0, "dias_max": 5, "stock": 300}
    pv, _ = pr.cuentas(base, {"precio": 0})
    assert 20 <= pv["ganancia"] < 21.5
    assert "más de 7" in pr.cuentas({**base, "dias_max": 13}, {"precio": 0})[1]


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_corrida_de_punta_a_punta(monkeypatch):
    """Con proveedor, sigue de una vez con sus videos; sin cupo de CJ no gasta créditos y espera."""
    import psycopg
    import radar
    from trabajador import ensayo_usa as eu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    be.pendiente(db)
    borrar = lambda: db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")
    borrar()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "OBREROS", 1)
    monkeypatch.setattr(be, "REVISION", "x20000101000000b")
    monkeypatch.setattr(radar, "cj_token", lambda: "t")
    monkeypatch.setattr(radar, "cj_get", lambda *a, **k: {})
    monkeypatch.setattr(radar, "cj_sin_cupo", lambda: True)
    monkeypatch.setattr(be, "del_catalogo", lambda ya, qs: 1 / 0)
    assert "CJ sin cupo" in be.correr(db, "x20990101000000b", tok="t", enviar=lambda m: None, pensar=lambda t: {"frases": []})["nota"]
    assert "cupo de CJ" in be.por_que_parar(db, {})
    assert not be.versiones(db)  # ni lista vacía ni búsquedas dadas por usadas
    monkeypatch.setattr(radar, "cj_sin_cupo", lambda: False)
    monkeypatch.setattr(be, "de_la_tienda", lambda db: [])
    monkeypatch.setattr(be, "del_catalogo", lambda ya, qs: [FIJO])
    monkeypatch.setattr(be, "fase1", lambda p, t, v, anotar=None: {"producto": p["nombre"], "titulo": "x", "paso": "con_proveedor", "p": p, "ops": [OP], "creditos": 3})
    monkeypatch.setattr(be, "probar", lambda p, t, v, anotar=None: {"producto": p["nombre"], "titulo": "x", "paso": "final", "valido": True, "sirven": 2, "creditos": 9,
                                                                   "proveedor": {"ok": True, "fuente": "CJ", "origen": "US", "venta": 36.99, "ganancia": 20.4, "variante": "Grey", "stock": 300}, "videos": []} if p["ops"] else 1 / 0)
    av = []
    r = be.correr(db, "x20990101000001b", tok="t", enviar=av.append, pensar=lambda t: {"frases": []})
    assert r["validos"] == 1 and r["por_delante"] >= 2 and any("Producto validado" in x for x in av)
    assert eu.leer_version(db, "x20990101000001b")["carrito"]["creditos"] == 12
    be.paginas(db, eu.leer_version(db, "x20990101000001b")["__consultas__"])
    assert set(be.PAGINA.values()) == {2}  # la próxima vez, los 40 siguientes
    be.PAGINA.clear()
    borrar()


def test_la_reserva_baja_cerca_de_la_renovacion(monkeypatch):
    import radar
    monkeypatch.setattr(radar, "RESERVA", [10_000])
    dia = 86400 * 20000
    assert radar.reserva(dia + 60) == 10_000 and radar.reserva(dia + 21.5 * 3600) == 1500  # 4:30 p. m. de Colombia
    monkeypatch.setattr(radar, "cj_quedan", lambda: 3700)
    monkeypatch.setattr(radar.time, "time", lambda: dia + 21.5 * 3600)
    assert not radar.cj_sin_cupo() and radar.cj_libres() == 2200
    monkeypatch.setattr(radar.time, "time", lambda: dia + 12 * 3600)
    assert radar.cj_sin_cupo()


def _foto(c=(200, 30, 30)):
    import io
    from PIL import Image
    o = io.BytesIO()
    Image.new("RGB", (600, 400), c).save(o, "JPEG")
    return o.getvalue()


def test_sin_ia_de_fotos_no_se_cae(monkeypatch):
    """23-dic, 16:20: sin cupo de Google, el respaldo no estaba instalado en el servidor y todos los productos daban error."""
    import clip_memoria
    import ia
    from trabajador import video_del_producto as vdp
    mandado = []

    class R:
        status_code = 200

        def __init__(self, n):
            self.n = n

        def json(self):
            return {"parecido": [0.9, 0.5, None][:self.n] + [0.1] * max(0, self.n - 3)}
    monkeypatch.setattr(clip_memoria.requests, "post", lambda url, json=None, timeout=None: mandado.append(json) or R(len(json["candidatos"])))
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    f = _foto()
    assert vdp.mismos(f, [f, f, f]) == {0: "probable"}  # el comparador propio nunca dice "igual"
    assert mandado[0]["candidatos"][0].startswith("data:image/jpeg;base64,")
    vistas = []
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, **k: vistas.append(len(partes) - 2) or '{"iguales": [2], "probables": []}')
    assert vdp.mismos(f, [f] * 30) == {0: "igual"} and vistas == [8]  # de 30 fotos, la IA mira solo las 8 más parecidas

    def caido(*a, **k):
        raise OSError("sin servicio")
    monkeypatch.setattr(clip_memoria.requests, "post", caido)
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    monkeypatch.setattr(ia, "modelos_gratis", lambda vision=False: [])
    monkeypatch.setitem(__import__("sys").modules, "clip_local", None)
    assert vdp.mismos(f, [f]) == {} and ia.comparar_fotos(f, f)["mismo"] == ""

    def a_ciegas(p, qs=None):
        vdp.DETALLE["fotos sin IA"] = vdp.DETALLE.get("fotos sin IA", 0) + 1
        return []
    r = be.fase1({**FIJO}, "t", f={"opciones": lambda p: 1 / 0, "mas": a_ciegas, "frase": lambda p: [], "frases": lambda p: ([], "")})
    assert "no contestó" in r["reintentar"]  # no se descarta: se vuelve a mirar


def test_sin_ninguna_ia_para_y_vuelve_a_las_3(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "OPENROUTER_KEY", "")
    monkeypatch.setattr(ia, "_agotados", set(ia.GEMINI_CONFIRMA + ia.GEMINI_VISION))
    assert ia.sin_vista()
    monkeypatch.setattr(ia, "_agotados", {ia.GEMINI_VISION[0]})
    assert not ia.sin_vista()


def test_el_resumen_se_entiende_sin_abrir_el_panel():
    datos = {"a": {"titulo": "Rolling Cart", "paso": "final", "sirven": 1, "ganadores": 3, "motivo": "solo 1 video(s) del producto exacto"},
             "b": {"titulo": "Rack", "paso": "caro", "motivo": "nos cuesta $30.00 y en otras tiendas lo venden a $19.00"}, "c": {"titulo": "X", "paso": "videos", "motivo": "no hay"}}
    t = be.resumen(datos, {"validos": 0, "vistos": 3, "usados": 9, "fase": 2, "por_delante": 0})
    assert "Los que estuvieron cerca" in t and "Rolling Cart: 1 video(s)" in t and "$30.00" in t and "X:" not in t


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_los_que_tumbo_el_precio_vuelven_de_primeros():
    import psycopg
    from trabajador import ensayo_usa as eu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")
    P = lambda i: {**FIJO, "id": f"cj:{i}", "nombre": f"p{i}"}
    antes, v1, v2 = eu.VERSION, "x20990101000000b", "x20990102000000b"
    try:
        eu.VERSION = v1
        eu.guardar(db, "__productos__", -1, [P(i) for i in range(5)])
        for i, paso, m in ((0, "riesgo", "trae la marca Zed impresa"), (1, "caro", "nos cuesta"), (2, "ticket", "vale $9"), (3, "videos", "no hay")):
            eu.guardar(db, f"p{i}", 1, {"paso": paso, "motivo": m})
        eu.VERSION = v2
        eu.guardar(db, "__productos__", -1, [{**P(8), "nombre": "p1"}, P(9)])
        assert be.poner_perdonados(db, v2) == 3
        ps = eu.leer_version(db, v2)["__productos__"]
        assert [p["id"] for p in ps] == ["cj:1", "cj:2", "cj:0", "cj:8", "cj:9"] and ps[0]["nombre"] == "p1 bis"
        for p in ps[:3]:
            eu.guardar(db, p["nombre"], 1, {"paso": "videos", "motivo": "solo 1"})
        assert not be.perdonados(db) and "cj:1" in be.ya_vistos(db)  # se miran una sola vez más
    finally:
        eu.VERSION = antes
        db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")


def test_stock_segun_los_videos_y_aliexpress_de_respaldo():
    from trabajador import ensayo_usa as eu, stock_usa as su
    assert eu.STOCK_MIN_ENTRADA == 100 and su.minimo(0, 2) == 100 and su.minimo(0, 8) == 400 and su.minimo(60, 8) == 600
    base = {"fuente": "AliExpress", "origen": "US", "costo": 12.0, "envio": 6.0, "dias_max": 13, "stock": 500}
    assert pr.cuentas(base, {"precio": 40})[0] is None  # de principal, 7 días
    assert pr.cuentas(base, {"precio": 40, "plazo_us": pr.RESPALDO_DIAS_US})[0]["ganancia"] >= 20  # de respaldo, sí


def test_orden_primero_eeuu_hasta_25_luego_caros_y_china_de_ultimo():
    p = lambda i, pais, costo=None, intento=1: {"id": i, "intento": intento, "fijo": {"pais": pais, "costo_lista": costo}}
    xs = [p("china", "CN", 6), p("repetido", "US", 9, 2), p("caro", "US", 44.8), p("viejo", "US"), p("justo", "US", 25), p("barato", "US", 12.5)]
    assert [x["id"] for x in sorted(xs, key=be.turno_de)] == ["justo", "barato", "caro", "viejo", "china", "repetido"]   # nada se pierde
