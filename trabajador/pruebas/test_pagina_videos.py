"""22-dic: la página del link del perfil muestra primero el producto del video más nuevo."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")


def test_fecha_del_ultimo_video_por_producto():
    import psycopg
    from trabajador import usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DROP TABLE IF EXISTS bm.usa_video_tienda")
    db.execute("INSERT INTO bm.usa_productos (producto, handle, datos) VALUES ('A','a','{}'), ('B','b',NULL), ('C','c','{\"archivado\": true}'), ('D','d','{}')")
    v = lambda p, u, f, cuando: db.execute("INSERT INTO bm.usa_videos (producto, video, franja, publicado, estado) VALUES (%s,%s,%s,"
                                           + (cuando or "NULL") + ",%s)", (p, u, f, "en_cola" if f else "pendiente"))
    v("A", "v1", "2026-12-20:08", "'2026-12-20 13:00+00'")
    v("A", "v2", "2026-12-21:08", "'2026-12-21 13:00+00'")
    v("B", "v3", "2026-12-21:11", "'2026-12-21 16:00+00'")
    v("B", "v4", "2099-01-01:08", "now()")          # acaba de salir: todavía no
    v("C", "v5", "2026-12-21:14", "'2026-12-21 19:00+00'")  # archivado: no
    v("D", "v6", None, None)                          # pendiente: no
    puesto, falla = {}, set()

    def gql(tok, q, x):
        if "metafieldsSet" in q:
            m = x["m"][0]
            if m["ownerId"] in falla:
                return {"data": {"metafieldsSet": {"userErrors": [{"message": "no"}]}}}
            puesto[m["ownerId"]] = (m["key"], m["value"])
            return {"data": {"metafieldsSet": {"userErrors": []}}}
        return {"data": {"productByIdentifier": {"id": "id-" + x["h"]}}}
    falla.add("id-b")
    assert usa.fechas_en_tienda(db, gql, "t") == 1 and puesto == {"id-a": ("ultimo_video", "2026-12-21 13:00")}
    falla.clear()  # lo que falló se reintenta; lo que ya quedó no se repite
    puesto.clear()
    assert usa.fechas_en_tienda(db, gql, "t") == 1 and puesto == {"id-b": ("ultimo_video", "2026-12-21 16:00")}
    assert usa.fechas_en_tienda(db, None, "t") == 0  # sin cambios no llama a Shopify
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos")
