import os

import pytest

from trabajador import costos_usa as c


def test_cuenta_desde_china_y_desde_eeuu():
    o = c.cuentas(76.99, 1, 4.19, 32.70, us=False)
    assert o["impuestos"] == 3.68 and o["total"] == 46.73 and o["ganancia"] == 30.26
    o = c.cuentas(161.99, 2, 64.41, 0, us=True)
    assert o["impuestos"] == 0 and o["producto"] == 128.82 and o["ganancia"] == 20.21
    assert c.cuentas(50, 1, 10, 5, False, imp_proveedor=3)["impuestos"] == 3


def test_envio_que_cumple_la_promesa():
    ops = [{"logisticPrice": 12.89, "logisticAging": "4-8"}, {"logisticPrice": 15.98, "logisticAging": "4-7"},
           {"logisticPrice": 30, "logisticAging": "2-4"}]
    assert c.mejor_envio(ops, False)["usd"] == 15.98  # el de 8 días es más barato, pero la tienda promete 7
    assert c.mejor_envio(ops[:1], False)["usd"] == 12.89
    assert c.mejor_envio([], True) is None


def test_variante():
    vs = [{"vid": "1", "variantSellPrice": 2, "variantSku": "CJSB32UF", "variantKey": "Small"}, {"vid": "2", "variantSellPrice": 5, "variantKey": "Big"}]
    assert c.variante_cj(vs, {"cj_vid": "1"}) == (vs[0], True)
    assert c.variante_cj(vs, {"variante": "Small · Khaki (SKU QSSB32UF)"}) == (vs[0], True)
    assert c.variante_cj(vs, {}) == (vs[1], False)


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_se_calcula_solo_y_avisa_una_vez():
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(c.SQL)
    db.execute("DELETE FROM bm.costos_usa")
    precio = ["76.99"]
    gql = lambda t, q, v: {"products": {"pageInfo": {"hasNextPage": False}, "nodes": [{
        "id": "1", "handle": "cart", "title": "Cart", "variants": {"nodes": [{"title": "Buy 1", "price": precio[0]}, {"title": "Buy 2", "price": "108.99"}]},
        "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "cj_pid", "value": "P"}, {"key": "origen_envio", "value": "CN"}]}}]}}
    n = []
    get = lambda t, r, **k: {"data": {"variants": [{"vid": "9", "variantSellPrice": 4.19, "variantKey": "Big"}]}}
    envios = [32.70]
    post = lambda t, r, b: n.append(b) or {"data": [{"logisticPrice": envios[0] * b["products"][0]["quantity"], "logisticAging": "4-7", "taxesFee": 0}] if envios[0] else []}
    av = []
    f = lambda: c.correr(db, gql, "t", (get, post, "tok"), av.append)
    assert f()["revisados"] == 1 and not av
    d = c.leer(db)["cart"]
    assert d["ofertas"][0]["ganancia"] == 30.26 and d["estimado"] and len(d["ofertas"]) == 2
    assert f()["revisados"] == 0 and len(n) == 2  # nada cambió: no vuelve a preguntar
    precio[0] = "60.99"
    assert f()["avisos"] == 1 and "Buy 1" in av[0] and "No cambié" in av[0]
    db.execute("UPDATE bm.costos_usa SET actualizado = now() - interval '1 day'")
    f()
    assert len(av) == 1  # el mismo problema no se repite
    precio[0], envios[0] = "70.99", 0
    f()
    assert "cart" not in c.leer(db)  # cambió el precio y no hay envío: mejor sin cuenta que una vieja
    from herramientas import panel_usa as p
    assert "se calculan" in p._costos(None)
    h = p._costos(d)
    assert "$46.73" in h and "estimado" in h and "$30.26" in h
    assert "no paga impuestos" in p._costos({"us": True, "estimado": False, "ofertas": [c.cuentas(91.99, 1, 64.41, 0, True)]})
