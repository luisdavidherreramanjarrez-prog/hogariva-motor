import datetime as dt
import json
import os

import pytest

from trabajador import coherencia as coh
from trabajador import reemplazo as rz
from trabajador import respaldos as rs
from trabajador import stock_usa as su


def test_juntar_sin_el_actual_ni_repetidos():
    assert [x["pid"] for x in rs.juntar("A", [{"pid": "A"}, {"pid": "B"}], [{"pid": "B"}, {"pid": "C"}, {}])] == ["B", "C"]


def test_minimo_sube_si_se_vende_rapido():
    assert su.minimo(0) == 100 and su.minimo(3) == 100 and su.minimo(50) == 500


def test_ritmo_cuenta_unidades_reales_y_lo_no_despachado():
    ahora = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc)
    li = lambda t, q, s: {"quantity": q, "unfulfilledQuantity": s, "variantTitle": t, "product": {"handle": "x"}}
    ns = [{"createdAt": "2026-12-21T00:00:00Z", "lineItems": {"nodes": [li("Buy 2 · BEST DEAL", 3, 3)]}},
          {"createdAt": "2026-12-10T00:00:00Z", "lineItems": {"nodes": [li("Buy 1", 5, 0)]}},
          {"createdAt": "2026-12-21T00:00:00Z", "cancelledAt": "x", "lineItems": {"nodes": [li("Buy 1", 99, 99)]}}]
    gql = lambda t, q, v: {"orders": {"nodes": ns, "pageInfo": {"hasNextPage": False}}}
    assert su.ritmo(gql, "t", ahora) == {"x": (2.0, 6)}
    assert su.ritmo(lambda *a: 1 / 0, "t", ahora) == {}


def test_respaldo_gana_el_de_mas_stock_y_nunca_uno_peor():
    d = {"respaldo": {"value": json.dumps([{"pid": "A"}, {"pid": "B"}])}}
    st = {"A": 90, "B": 5000}
    assert rz.de_respaldo(d, "X", lambda pv: st[pv["pid"]], minimo=124)[0]["pid"] == "B"
    st["B"] = 0
    assert rz.de_respaldo(d, "X", lambda pv: st[pv["pid"]], minimo=124)[0] is None


def _gql(guardado):
    def gql(tok, q, v):
        if q == rz.DATOS:
            return {"product": {"id": "P", "handle": "mopa", "title": "Mopa", "descriptionHtml": "<p>x</p>",
                    "featuredMedia": {"preview": {"image": {"url": "i"}}}, "variants": {"nodes": [{"price": "60"}]},
                    "respaldo": {"value": json.dumps([{"fuente": "CJ", "pid": "B", "origen": "US", "dias_max": 4}])},
                    "metafields": {"nodes": [{"key": "cj_pid", "value": "VIEJO"}, {"key": "proveedor", "value": "CJ"}]}}}
        for m in v.get("m") or []:
            guardado[m["key"]] = m.get("value")
        return {}
    return gql


class _Db:
    def execute(self, *a):
        raise RuntimeError


def test_el_agotado_queda_de_respaldo_pero_el_equivocado_no():
    g = {}
    _, ok = rz.intentar(_Db(), _gql(g), "t", "P", "sin unidades", unidades_fn=lambda pv: 900, quedan=0, apto=lambda pv, *a, **k: (pv, ""))
    assert ok and g["cj_pid"] == "B" and [x["pid"] for x in json.loads(g["proveedores_respaldo"])] == ["VIEJO"]
    g = {}
    _, ok = rz.intentar(_Db(), _gql(g), "t", "P", "no manda lo que promete", unidades_fn=lambda pv: 900, apto=lambda pv, *a, **k: (pv, ""))
    assert ok and json.loads(g["proveedores_respaldo"]) == []
    # justo antes de publicar no se hace la búsqueda completa
    txt, ok = rz.intentar(_Db(), _gql(g), "t", "P", "sin unidades", unidades_fn=lambda pv: 900, quedan=0, apto=lambda *a, **k: (None, "manda el verde"))
    assert not ok and "manda el verde" in txt and "no lo cambié" in txt  # 23-dic: parecido no es igual
    assert rz.intentar(_Db(), _gql({}), "t", "P", "x", unidades_fn=lambda pv: 0, quedan=0, solo_respaldo=True) == ("", False)


def test_kit_incompleto_no_es_el_mismo_producto():
    r = coh.revisar_producto("Toilet Brush and Plunger Kit", "", "Toilet brush with 40 refills", b"a", b"b",
                             ver=lambda *a, **k: {"coherente": True, "faltan": ["destapador"], "motivo": ""})
    assert r["coherente"] is False and "destapador" in r["motivo"]
    r = coh.revisar_producto("Kit", "", "Kit", b"a", b"b", ver=lambda *a, **k: {"coherente": True, "faltan": []})
    assert r["coherente"] is True


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="sin Postgres")
def test_llena_respaldos_sin_tocar_nada_mas(monkeypatch):
    monkeypatch.setattr(rs, "POR_CORRIDA", 2)
    import psycopg
    with psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True) as db:
        db.execute("CREATE SCHEMA IF NOT EXISTS bm")
        db.execute(rs.SQL); db.execute(su.SQL)
        db.execute("DELETE FROM bm.respaldos_usa; DELETE FROM bm.stock_usa")
        db.execute("INSERT INTO bm.stock_usa (handle, unidades, estado) VALUES ('a',5000,'ok'),('b',16,'pocas'),('c',300,'ok')")
        nodo = lambda h: {"id": h, "handle": h, "title": h, "featuredMedia": {"preview": {"image": {"url": "i"}}},
                          "variants": {"nodes": [{"price": "50"}]}, "respaldo": None,
                          "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "cj_pid", "value": "ACT"}]}}
        escritos = []

        def gql(tok, q, v):
            if "mutation" in q:
                escritos.append((q, v))
                return {"metafieldsSet": {"userErrors": []}}
            return {"products": {"nodes": [nodo(x) for x in "abc"], "pageInfo": {"hasNextPage": False}}}
        pedidos, avisos = [], []

        def buscar(p):
            pedidos.append(p["titulo"])
            return {"ok": True, "pid": "ACT", "stock": 9, "respaldos": [{"pid": "N1", "stock": 700}, {"pid": "N2", "stock": 300}]}
        r = rs.correr(db, gql, "t", buscar, avisos.append)
        assert pedidos == ["b", "c"] and r["revisados"] == 2  # primero los de menos stock
        assert all("metafieldsSet" in q and "productUpdate" not in q for q, _ in escritos)
        assert {m["key"] for _, v in escritos for m in v["m"]} == {"proveedores_respaldo"}
        assert rs.por_handle(db)["b"][:2] == (2, 1000) and "1,000 unidades más" in avisos[0]
        rs.correr(db, gql, "t", buscar, avisos.append)
        assert pedidos == ["b", "c", "a"]  # no repite los de hoy
        # si la búsqueda falla no se borra nada y queda la razón
        db.execute("UPDATE bm.respaldos_usa SET revisado = NULL")
        n = len(escritos)
        rs.correr(db, gql, "t", lambda p: 1 / 0, avisos.append)
        assert len(escritos) == n and "falló" in rs.por_handle(db)["b"][2]


def test_panel_respaldos():
    from herramientas import panel_usa as pu
    assert "buscando" in pu._respaldos(None) and "sin respaldo" in pu._respaldos((0, 0, "x", 1))
    assert pu._respaldos((2, 1000, "", 1)) == "🔁 2 de respaldo · 1,000 unidades más"
