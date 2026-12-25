"""24-dic: el servidor deja su diagnóstico donde Claude lo puede leer, sin claves ni datos de nadie."""
import json
import os

import pytest

from trabajador import diagnostico as dg


def test_no_deja_pasar_claves_ni_datos_personales():
    t = dg.limpio("error 401 api_key=sk-ant-REDACTED ana.perez@gmail.com +57 300 123 4567 token: shpat_abc123")
    assert not any(x in t for x in ("abcDEF", "ana.perez", "300 123", "shpat")) and "error 401" in t
    assert "7430000000000000001" in dg.limpio("https://www.tiktok.com/@a/video/7430000000000000001")


def test_si_no_puede_en_la_tienda_usa_un_producto_oculto():
    pedidos = []

    def gql(tok, q, v):
        if "shop {" in q:
            return {"shop": {"id": "gid://shopify/Shop/1"}}
        if "products(" in q:
            return {"products": {"nodes": [{"id": "gid://shopify/Product/9"}]}}
        m = v["m"][0]
        pedidos.append(m["ownerId"])
        return {"metafieldsSet": {"userErrors": [{"message": "Access denied"}] if "Shop/" in m["ownerId"] else []}}
    assert "Product/9" in dg.guardar({"a": 1}, gql, "t")["nota"] and len(pedidos) == 2


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_arma_el_resumen_completo():
    import psycopg
    from trabajador import cruces, ensayo_usa as eu, usa, video_igual
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL), db.execute(usa.SQL), db.execute(video_igual.SQL)
    v = "x20990606000000b"
    pon = lambda c, d: db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,0,%s)", (v, c, json.dumps(d)))
    db.execute("DELETE FROM bm.ensayo_shop WHERE version=%s", (v,))
    pon("__productos__", [1]), pon("p", {"titulo": "Rack", "paso": "proveedor", "motivo": "sin proveedor: no contestó", "proveedor": {"ok": False, "motivo": "no contestó"}, "videos": [{"url": "https://t/1", "vistas": 70000, "motivo": "nota 61"}]})
    d = dg.armar(db)
    assert not [k for k, x in d.items() if isinstance(x, dict) and 'error' in x and not k.startswith('log_') and k != 'memoria_mb'], d
    db.execute("DELETE FROM bm.ensayo_shop WHERE version=%s", (v,))
    p = d["busquedas"][0]["productos"][0]
    assert p["motivo"] == "sin proveedor: no contestó" and p["videos"][0]["v"] == 70000
    malos = {k: x for k, x in d.items() if isinstance(x, dict) and "error" in x and not k.startswith("log_")}
    assert not malos, malos
    for t in ("album_cj", "album_tt", "album_avance", "cruces"):
        db.execute(f"DROP TABLE bm.{t}")
