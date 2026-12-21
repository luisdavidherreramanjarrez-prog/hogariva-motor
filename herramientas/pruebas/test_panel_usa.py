"""21-dic: panel de Estados Unidos (productos, calendario, próximas publicaciones, cuentas)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from herramientas import panel_usa  # noqa: E402


def test_proximos_horarios():
    from zoneinfo import ZoneInfo
    t = dt.datetime(2026, 12, 21, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    hs = [x.hour for x in panel_usa.proximos(t, horas=[8, 11, 14, 19], n=4)]
    assert hs == [11, 14, 19, 8]


def test_estado_video():
    m = {"m": {"publicaciones": {"usa_A": {"estado": "publicado", "enlace": "https://ig/x"}, "usa_B": {"estado": "error"}}}}
    assert panel_usa.estado_video("en_cola", m) == ("con problema", "mal")
    assert panel_usa.estado_video("pendiente", None)[1] == "fila"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_panel_completo(tmp_path, monkeypatch):
    import psycopg
    from trabajador import ensayo_usa, usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos")
    monkeypatch.setattr(ensayo_usa, "leer_todo", lambda db=None: {"__calendarios__": [
        {"cuenta": "A", "producto": "P1", "url": "https://t/@a/video/7000000000000123456"},
        {"cuenta": "B", "producto": "P2", "url": "https://t/@b/video/7000000000000654321"}]})
    db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s)",
               ("P1", "p1", "https://hogariva.shop/products/p1", "Sink Caddy",
                json.dumps({"precios": {"buy1": 31.99, "buy2": 38.99, "buy3": 66.99, "ganancia1": 20.4}, "origen": "US"})))
    db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s)",
               ("P2", "p2", "https://hogariva.shop/products/p2", "Old Rack", json.dumps({"archivado": True})))
    usa.cargar(db)
    db.execute("UPDATE bm.usa_videos SET estado='en_cola' WHERE producto='P1'")
    c = tmp_path / "sink-caddy-123456"
    c.mkdir()
    (c / "manifiesto.json").write_text(json.dumps({"publicaciones": {"usa_A": {"estado": "publicado", "enlace": "https://ig/r"}}}))
    monkeypatch.setenv("USA_CUENTA_A", "instagram:1")
    monkeypatch.delenv("USA_CUENTA_B", raising=False)
    d = panel_usa.leer(db, medios=str(tmp_path))
    h = panel_usa.pagina(d, base="/revisar/x/")
    assert "Sink Caddy" in h and "ver en Instagram" in h and "Falta configurar Facebook" in h
    assert "producto archivado: no sale" in h and "39%" in h


def test_rutas_panel_total():
    """21-dic: cualquier pestaña vieja (?v=semana) abre el panel de EE. UU.; el viejo vive en /colombia/."""
    src = (Path(__file__).resolve().parents[1] / "lectura.py").read_text(encoding="utf-8")
    assert 'f"/revisar/{REVISAR}/colombia/"' in src and 'f"/revisar/{REVISAR}/colombia/accion"' in src
    i = src.index("async def pagina_revisar")
    assert "panel_usa.leer" in src[i:i + 700] and "query_params" not in src[i:i + 700]
