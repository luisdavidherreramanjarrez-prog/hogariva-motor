import datetime as dt
import os

import pytest


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_rescate_7_dias_y_descarte():
    """21-dic (Luis): '¿qué se hace con sus videos?' → 7 días buscando proveedor; si no, se descartan."""
    import psycopg
    from trabajador import rescate, usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM bm.usa_alias")
    db.execute("""INSERT INTO bm.usa_productos (producto, handle, datos) VALUES
        ('Mopa', 'mopa', '{"archivado": true, "archivado_desde": "2026-12-21"}'),
        ('Guante2', 'guante-2', '{"archivado": true, "archivado_desde": "2026-12-01"}')""")
    db.execute("INSERT INTO bm.usa_alias (producto, destino) VALUES ('Guante2', 'Guante')")  # repetido: no se rescata
    db.execute("INSERT INTO bm.usa_videos (orden, producto, video) VALUES (1,'Mopa','v1'), (2,'Mopa','v2'), (3,'Guante2','v3')")
    pedidos, avisos, muts = [], [], []

    def gql(tok, q, v):
        if "productUpdate" in q:
            muts.append(v["p"])
            return {"productUpdate": {"userErrors": []}}
        return {"productByIdentifier": {"id": "PM", "title": "Spin Mop Set", "status": "DRAFT", "no": None}}
    # día 2: encuentra proveedor → vuelve a la tienda, sus videos siguen en su lugar
    r = rescate.correr(db, gql, "t", avisos.append, intentar=lambda pid, pq: pedidos.append(pid) or ("• Spin Mop: lo SOLUCIONÉ", True),
                       hoy=dt.date(2026, 12, 23))
    assert r["rescatados"] == 1 and pedidos == ["PM"] and muts == [{"id": "PM", "status": "ACTIVE"}]
    assert db.execute("SELECT datos->>'archivado' FROM bm.usa_productos WHERE producto='Mopa'").fetchone()[0] == "false"
    # otro caso: 7 días sin proveedor → se descartan sus videos pendientes
    db.execute("""UPDATE bm.usa_productos SET datos = '{"archivado": true, "archivado_desde": "2026-12-21"}' WHERE producto='Mopa'""")
    r = rescate.correr(db, gql, "t", avisos.append, intentar=lambda pid, pq: ("", False), hoy=dt.date(2026, 12, 28))
    assert r["descartados"] == 1 and "descarté sus 2" in avisos[-1]
    assert db.execute("SELECT count(*) FROM bm.usa_videos WHERE producto='Mopa' AND estado='descartado'").fetchone()[0] == 2
    assert db.execute("SELECT estado FROM bm.usa_videos WHERE producto='Guante2'").fetchone()[0] == "pendiente"
