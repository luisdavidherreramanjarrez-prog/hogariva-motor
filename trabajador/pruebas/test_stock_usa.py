import os
import pytest
from trabajador import stock_usa as su


def test_unidades_por_bodega():
    r = {"data": [{"countryCode": "US", "totalInventoryNum": 12}, {"countryCode": "CN", "totalInventoryNum": 900}]}
    assert su.unidades(r, "US") == 12 and su.unidades(r, "CN") == 900
    assert su.unidades({"data": [{"countryCode": "CN", "storageNum": 5}]}, "US") == 0
    assert su.unidades({}, "US") is None and su.unidades({"data": None}, "US") is None


def test_decidir_ofertas():
    vs = [{"id": "1", "title": "Buy 1"}, {"id": "2", "title": "Buy 2 · BEST DEAL"}, {"id": "3", "title": "Buy 3 (save 24%)"}]
    assert su.decidir(vs, 0) == (["1", "2", "3"], [])
    assert su.decidir(vs, 2) == (["3"], [])  # 2 unidades: no alcanza el Buy 3
    assert su.decidir(vs, 0) == (["1", "2", "3"], [])
    assert su.decidir(vs, 12) == ([], [])
    cerradas = [{**v, "inventoryPolicy": "DENY", "inventoryItem": {"tracked": True}} for v in vs]
    assert su.decidir(cerradas, 80) == ([], ["1", "2", "3"])


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="sin Postgres")
def test_agota_reabre_y_no_toca_si_cj_falla():
    import psycopg
    with psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True) as db:
        db.execute("CREATE SCHEMA IF NOT EXISTS bm")
        db.execute("DROP TABLE IF EXISTS bm.stock_usa")
        db.execute("CREATE TABLE IF NOT EXISTS bm.usa_productos (producto text PRIMARY KEY, handle text, url text, titulo text, datos jsonb, creado timestamptz DEFAULT now())")
        db.execute("INSERT INTO bm.usa_productos (producto, handle, datos) VALUES ('Mopa','mopa','{}') ON CONFLICT (producto) DO UPDATE SET handle='mopa', datos='{}'")
        vs = [{"id": "v1", "title": "Buy 1"}, {"id": "v2", "title": "Buy 2"}]
        prod = {"data": {"products": {"nodes": [{"id": "P", "handle": "mopa", "title": "Mopa", "variants": {"nodes": vs},
                "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "cj_pid", "value": "X"},
                                         {"key": "origen_envio", "value": "US"}]}}], "pageInfo": {"hasNextPage": False}}}}
        cambios, avisos = [], []

        def gql(tok, q, v):
            if "productVariantsBulkUpdate" in q:
                cambios.append(v["v"])
                return {"productVariantsBulkUpdate": {"userErrors": []}}
            return prod
        stock = {"n": 0}
        cj = lambda t, ruta, **k: {"data": [{"countryCode": "US", "storageNum": stock["n"]}]} if stock["n"] is not None else {}
        nada = lambda pid, pq: ("", False)
        su.correr(db, gql, "t", cj, "c", avisos.append, reemplazar=nada)
        assert [x["id"] for x in cambios[-1]] == ["v1", "v2"] and "SIN unidades" in avisos[-1]
        assert db.execute("SELECT datos->>'agotado' FROM bm.usa_productos WHERE handle='mopa'").fetchone()[0] == "true"
        for v in vs:
            v.update(inventoryPolicy="DENY", inventoryItem={"tracked": True})
        stock["n"] = None  # CJ no responde: no se toca nada
        n = len(cambios)
        su.correr(db, gql, "t", cj, "c", avisos.append, reemplazar=nada)
        assert len(cambios) == n
        stock["n"] = 120
        su.correr(db, gql, "t", cj, "c", avisos.append, reemplazar=nada)
        assert cambios[-1][0]["inventoryPolicy"] == "CONTINUE" and "repuso" in avisos[-1]
        # proactivo: si se agota y hay otro proveedor, lo cambia y la venta sigue abierta
        stock["n"] = 0
        n = len(cambios)
        su.correr(db, gql, "t", cj, "c", avisos.append, reemplazar=lambda pid, pq: ("• Mopa: lo SOLUCIONÉ", True))
        assert len(cambios) == n + 1 and cambios[-1][0]["inventoryPolicy"] == "CONTINUE" and "SOLUCIONÉ" in avisos[-1]
        assert db.execute("SELECT datos->>'agotado' FROM bm.usa_productos WHERE handle='mopa'").fetchone()[0] == "false"
        assert db.execute("SELECT datos->>'agotado' FROM bm.usa_productos WHERE handle='mopa'").fetchone()[0] == "false"


def test_panel_muestra_stock():
    from herramientas import panel_usa as pu
    assert pu._stock((0, "agotado", None)) == ("AGOTADO en el proveedor", "mal")
    assert pu._stock((12, "pocas", None))[1] == "va" and pu._stock((900, "ok", None))[0].startswith("900")
    assert pu._stock(None)[1] == "no"
    d = {"productos": {"x": {"titulo": "Mopa", "url": "u", "imagen": "", "archivado": False, "fila": 2, "salieron": 1,
                             "d": {"precios": {"buy1": 30, "buy2": 50, "ganancia1": 20}}, "handle": "mopa",
                             "stock": (0, "agotado", None)}}}
    h = pu._productos(d)
    assert "AGOTADO en el proveedor" in h and "<th style='text-align:center'>Stock</th>" in h


def test_aliexpress_principal():
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [{"sku_id": "11", "sku_available_stock": 7},
                                                                  {"sku_id": "22", "sku_available_stock": 300}]}}
    assert su.unidades_ae(det, "999", ["AE-999-11", "AE-999-11-X2"]) == 7
    assert su.unidades_ae(det, "999", ["AE-999"]) == 300
    assert su.unidades_ae({}, "999", []) is None
    p = {"mf": {"ae_pid": "999", "cj_pid": "X"}, "skus": ["AE-999-22"]}
    assert su.consultar(lambda *a, **k: {"data": [{"countryCode": "US", "storageNum": 0}]}, "c", p, lambda pid: det) == 300


def test_orden_aliexpress_primero(monkeypatch):
    from trabajador import ensayo_usa as eu
    llamados = []
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: llamados.append("ae") or {"ok": True, "fuente": "AliExpress"})
    monkeypatch.setattr(eu, "_cj", lambda p, t, cn: llamados.append("cj") or {"ok": True, "fuente": "CJ"})
    assert eu.proveedor_cj({"img": "i"})["fuente"] == "AliExpress" and llamados == ["ae"]
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: cn.append({"fuente": "AliExpress", "dias_max": 7, "ganancia": 20}))
    monkeypatch.setattr(eu, "_cj", lambda p, t, cn: cn.append({"fuente": "CJ", "dias_max": 7, "ganancia": 25}) or {"ok": False})
    assert eu.proveedor_cj({"img": "i"})["fuente"] == "AliExpress"
