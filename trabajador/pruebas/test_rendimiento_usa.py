import json
import os

import pytest


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_mide_publicaciones_y_ventas(tmp_path):
    """21-dic (Luis): rendimiento de cada producto en redes."""
    import psycopg
    from trabajador import rendimiento_usa as ru
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(ru.SQL)
    db.execute("DELETE FROM bm.rendimiento; DELETE FROM bm.ventas_producto")
    c = tmp_path / "reel_123456"
    c.mkdir()
    (c / "manifiesto.json").write_text(json.dumps({"producto": "Cart", "publicaciones": {
        "usa_A": {"estado": "publicado", "red": "instagram", "id": "Z1"},
        "usa_B": {"estado": "publicado", "red": "facebook", "id": "Z2"},
        "instagram": {"estado": "publicado", "id": "viejo"}}}))
    met = {"Z1": {"views": 1000, "likes": 50, "comments": 7, "shares": 3, "saved": 9, "reach": 800},
           "Z2": {"views": 400, "likes": 10, "comments": 1, "shares": 0, "saved": 2, "reach": 300}}
    assert ru.medir(db, str(tmp_path), metricas=lambda pid: met[pid]) == 2
    r = ru.por_carpeta(db)["reel_123456"]
    assert r["vistas"] == 1400 and r["likes"] == 60 and r["guardados"] == 11
    gql = lambda tok, q, v: {"orders": {"nodes": [{"lineItems": {"nodes": [
        {"quantity": 2, "product": {"handle": "cart"}, "originalTotalSet": {"shopMoney": {"amount": "108.99"}}}]}}],
        "pageInfo": {"hasNextPage": False}}}
    ru.ventas(db, gql, "t")
    assert ru.ventas_por_handle(db)["cart"] == {"pedidos": 1, "unidades": 2, "ingresos": 108.99}


def test_bloque_de_rendimiento_en_la_ficha():
    from herramientas import panel_usa as pu
    h = pu._rend({"vistas": 12345, "likes": 400, "comentarios": 30, "compartidos": 20, "guardados": 50, "leads": 8, "pedidos": 1})
    assert "12.3k" in h and "vistas" in h and "leads" in h and "ventas" in h and "4.1%" in h
