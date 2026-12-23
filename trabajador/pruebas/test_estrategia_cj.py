"""La estrategia de Luis (23-dic, 15:50): partir de lo que CJ entrega en 7 días o menos, pedirle poco al proveedor, buscarle videos a
cada producto, 2 ganadores como mínimo, y seguir hasta juntar 14 días (42 videos)."""
import json
import os

import pytest

from trabajador import busqueda_exacta as be, nota_video as nv, proveedores as pr


def test_parametros_de_hoy():
    from trabajador import ensayo_usa as eu
    assert (nv.MIN_GANADORES, pr.MAX_DIAS_US, eu.MAX_DIAS_CN, pr.RESPALDO_OBLIGATORIO, be.PRECIO_MIN) == (2, 7, 7, 0, 15.0)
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
    assert f(5, [{"url": "s", "id": "1", "precio": 9.0}])["paso"] == "ticket"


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
    assert con["paso"] == "riesgo" and "Sopami" in con["motivo"] and con["creditos"] == 0  # con marca ajena ni se busca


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
