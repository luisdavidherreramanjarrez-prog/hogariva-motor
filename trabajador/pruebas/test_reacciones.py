import datetime as dt
import os

import pytest

from trabajador import proveedores as pr, reacciones as re_

UTC = dt.timezone.utc


def test_cuando_vuelve_segun_la_falla():
    t = dt.datetime(2026, 12, 23, 18, 0, tzinfo=UTC)
    assert re_.cuando_volver("FALLA: la IA gratis no contesta (sin cupo por ahora)", t) == dt.datetime(2026, 12, 24, 8, 5, tzinfo=UTC)
    assert re_.cuando_volver("FALLA: la IA gratis no contesta", t.replace(hour=3)) == dt.datetime(2026, 12, 23, 8, 5, tzinfo=UTC)
    assert re_.cuando_volver("FALLA: los proveedores no responden", t) == t + dt.timedelta(minutes=30)
    assert re_.cuando_volver("FALLA: no puedo leer los seguidores de los creadores", t) == t + dt.timedelta(hours=3)


def test_ajusta_solo_lo_ajustable():
    assert re_.ajustes([]) == re_.ajustes([{"proveedor": 5}]) == {"precio_min": 11.0, "primero": "", "regla": ""}
    assert re_.ajustes([{"proveedor": 30, "valido": 10}])["regla"] == ""  # va bien: no se toca
    a = [{"proveedor": 40, "videos": 5}]
    assert re_.ajustes(a)["precio_min"] == 16 and re_.ajustes(a * 2)["precio_min"] == 21 and re_.ajustes(a * 9)["precio_min"] == 25
    assert re_.ajustes([{"videos": 40, "proveedor": 10}])["primero"] == "videos"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_avisa_una_vez_si_se_repite():
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(re_.SQL)
    db.execute("DELETE FROM bm.reacciones")
    av = []
    for _ in range(4):
        re_.anotar(db, "proveedores_caidos", "x", False)
        re_.repetida(db, "los proveedores no responden", av.append)
    assert len(av) == 1 and "3 veces" in av[0]
    h = re_.pagina(db, str)
    assert "Si pasa esto" in h and "<td>4</td>" in h
    db.execute("DELETE FROM bm.reacciones")


def test_aliexpress_insiste_y_no_confunde_no_contesta_con_no_hay(monkeypatch):
    """23-dic: 'shoe rack', 'shower caddy' y 'laundry hamper' salieron con 0 vendedores porque AliExpress dejó de contestar."""
    import aliexpress
    import turnos
    monkeypatch.setattr(turnos, "esperar", lambda *a, **k: None)
    monkeypatch.setattr(aliexpress, "token", lambda: "t")
    monkeypatch.setattr(aliexpress.time, "sleep", lambda s: None)
    rs = [{"error_response": {"code": "ApiCallLimit"}}] * 2 + [{"ok": 1}]

    class R:
        def json(self):
            return rs.pop(0)
    monkeypatch.setattr(aliexpress.requests, "post", lambda *a, **k: R())
    assert aliexpress.llamar("m", {}) == {"ok": 1}
    P = {"titulo": "Shoe Rack", "en": "shoe rack", "img": "u", "precio": 30}
    malo = lambda pid: {"error_response": {"code": "ApiCallLimit"}}
    ops, porque = pr.de_aliexpress(P, b"x", lambda p, r: [{"pid": "1", "img": "i", "nombre": "n", "tiendas": 0, "resenas": 0}], malo)
    assert ops == [] and pr.NO_CONTESTA in pr.motivo_corto(porque + ["sin stock suficiente"] * 9)


def test_reacciona_cuando_solo_hay_en_china(monkeypatch):
    china, eeuu = [{"pid": "1", "nombre": "3 Tier Rack", "img": "i"}], [{"pid": "1", "nombre": "x", "img": "i"}, {"pid": "2", "nombre": "y", "img": "i"}]
    pedidos, notas = [], []
    monkeypatch.setattr(pr, "candidatos_ae", lambda p, ref, textos=None: pedidos.append(textos) or (eeuu if textos else china))
    monkeypatch.setattr(pr, "de_aliexpress", lambda p, ref, c, **k: (
        [{"pid": x["pid"], "origen": "US", "fuente": "AliExpress", "vs": []} for x in c(p, ref) if x["pid"] == "2"], ["el envío desde China tarda más de 7 días"]))
    monkeypatch.setattr(pr, "de_cj", lambda *a: ([], []))
    ops, _ = pr.opciones({"titulo": "Rack", "img": "u", "precio": 30}, "t", None, None, None, bajar=lambda u: b"x", anotar=lambda *a: notas.append(a))
    assert [o["pid"] for o in ops] == ["2"] and pedidos == [None, ["3 Tier Rack"]] and notas == [("sin_eeuu", "Rack", True)]


def test_catalogo_solo_lo_que_puede_dar_cuentas():
    ae = [{"itemId": "5", "itemMainPic": "u", "title": "Shelf", "targetSalePrice": "12", "orders": "90"}, {"itemId": "6", "itemMainPic": "u", "title": "Caro", "targetSalePrice": "90"},
          {"itemId": "7", "itemMainPic": "u", "title": "Visto", "targetSalePrice": "9"}]
    cj = {"data": {"content": [{"productList": [{"id": "C1", "nameEn": "Rack", "bigImage": "b", "sellPrice": "8.5 -- 12", "listedNum": 40}, {"id": "C2", "nameEn": "Sofa", "bigImage": "b", "sellPrice": "300"}]}]}}
    xs = pr.catalogo(["shelf"], "t", {"ae:7"}, cj_get=lambda *a, **k: cj, buscar_ae=lambda q: ae)
    assert {x["id"] for x in xs} == {"ae:5", "cj:C1"} and all(x["fijo"]["pid"] and x["precio"] == 0 for x in xs)
