"""24-dic (Luis: "debemos estar seguros de que queda totalmente automatizado"): un producto con UN video exacto recorre solo el camino,
del examen a la fila de publicación, y el video sale una sola vez."""
import json
import os

import pytest

from trabajador import busqueda_exacta as be, ensayo_usa as eu, usa

pytestmark = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
URL = "https://t/cadena1"


def test_del_examen_a_la_publicacion(monkeypatch):
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL), db.execute(usa.SQL)
    from trabajador import video_igual
    db.execute(video_igual.SQL)

    def limpiar():
        db.execute("DELETE FROM bm.usa_videos WHERE video=%s", (URL,))
        db.execute("DELETE FROM bm.usa_productos WHERE producto LIKE 'cadena%%'")
        db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE '%%20990505%%'")
    limpiar()
    try:
        from trabajador import cola
        monkeypatch.setattr(cola, "encolar", lambda *a, **k: None)
        v = "x20990505000000b"
        x = {"producto": "cadena brush", "titulo": "Floor Scrub Brush", "valido": True, "sirven": 1, "venden": 1, "url": "u", "img": "i",
             "proveedor": {"ok": True, "pid": "77", "origen": "US"}, "videos": [{"url": URL, "ganador": True, "igual": "si", "vende": True, "nota": 81, "vistas": 90000},
                                                                               {"url": "https://t/otro", "ganador": True, "igual": "no"}]}
        db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,'cadena brush',0,%s)", (v, json.dumps(x)))
        assert be.activar(db, v, "cadena brush") == (True, "cadena brush")                       # basta un video exacto
        todo = eu.leer_todo(db)
        assert todo["cadena brush"]["sirven"] == 1                                               # la tienda lo encuentra para subirlo
        db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES ('cadena brush','floor-brush','https://x','Floor Brush','{}')")
        usa.cargar(db)
        assert db.execute("SELECT producto, estado FROM bm.usa_videos WHERE video=%s", (URL,)).fetchone() == ("cadena brush", "pendiente")
        assert db.execute("SELECT count(*) FROM bm.usa_videos WHERE video='https://t/otro'").fetchone()[0] == 0
        mio = lambda: [f for f in [usa.siguiente(db)] if f and f[1] == URL]
        assert not mio()                                                                         # sin el juez no sale
        assert any(p[2] == URL for p in video_igual.pendientes(db))                              # el juez sí lo tiene en su lista
        db.execute("UPDATE bm.usa_videos SET igual='si' WHERE video=%s", (URL,))
        assert mio()                                                                             # y ahora le toca publicarse
        db.execute("UPDATE bm.usa_videos SET estado='en_cola', publicado=now() WHERE video=%s", (URL,))
        usa.cargar(db)
        assert not mio()                                                                         # no se repite
    finally:
        limpiar()
