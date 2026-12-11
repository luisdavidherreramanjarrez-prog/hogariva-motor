import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("PG_CLAVE", "x")
os.environ["REVISAR_CLAVE"] = "K" * 48
os.environ.setdefault("LECTURA_CLAVE", "L" * 48)


def test_pagina_separa_manual_y_automatico():
    from herramientas import revisar
    of = [{"cc": "CO", "pais": "Colombia", "bandera": "🇨🇴", "moneda": "COP", "envio_usd": 2.0, "dias": "14-19",
           **{k: {"precio": 101900, "costo": 41900, "ganas": 55900} for k in ("lleva1", "lleva2", "bienvenida", "lleva3")}}]
    fs = [{"id": "1", "producto": "Bolsas", "detalle": json.dumps({"origen": "automatico", "ofertas": of}), "puntaje": "74"},
          {"id": "2", "producto": "Masilla", "detalle": json.dumps({"origen": "manual"})},
          {"id": "3", "producto": "Viejo", "detalle": "{}", "motivo_ia": "Video enviado por Luis"}]
    h = revisar.pagina(fs, "automatico", decidir="/revisar/K/decidir", base="/revisar/K/")
    assert "Bolsas" in h and "Masilla" not in h and "🖐 Manual <b>2</b>" in h and "🤖 Automático <b>1</b>" in h
    assert "/revisar/K/decidir?id=1&a=aprobar&v=0" in h and "m=precio+alto" in h
    assert "Colombia" in h and "$101.900" in h and "ganas $55.900" in h
    assert "Masilla" in revisar.pagina(fs, "manual")


def test_decidir_muestra_confirmacion(monkeypatch):
    import pytest
    pytest.importorskip("mcp")      # en la imagen del trabajador no está: esta prueba corre donde sí
    pytest.importorskip("httpx")
    from starlette.testclient import TestClient
    import importlib
    from herramientas import lectura
    importlib.reload(lectura)
    monkeypatch.setattr(lectura.s, "decidir_producto", lambda id, a, m="": {"producto": "Bolsas", "accion": a})
    app = lectura.lectura.streamable_http_app()
    with TestClient(app) as c:
        r = c.get(f"/revisar/{'K' * 48}/decidir?id=95&a=rechazar&m=precio+alto")
        assert r.status_code == 200 and "Rechazado (precio alto)" in r.text and "Bolsas" in r.text
        monkeypatch.setattr(lectura.s, "decidir_producto", lambda id, a, m="": {"error": "ya no está pendiente"})
        r = c.get(f"/revisar/{'K' * 48}/decidir?id=95&a=aprobar")
        assert r.status_code == 400 and "ya no está pendiente" in r.text
        assert c.get(f"/revisar/{'X' * 48}/decidir?id=1&a=aprobar").status_code == 404  # sin la clave, nada


def test_revisar_marca_proveedor_por_confirmar():
    import json
    from herramientas import revisar
    f = {"id": 7, "producto": "X", "detalle": json.dumps({"proveedor_por_confirmar": True})}
    assert "POR CONFIRMAR" in revisar.tarjeta(f)


def test_videos_listos(tmp_path):
    import json
    from herramientas import revisar
    c = tmp_path / "bolsas-123"
    c.mkdir()
    (c / "reel.mp4").write_bytes(b"x")
    (c / "manifiesto.json").write_text(json.dumps({"producto": "Bolsas", "edicion": {"palabra": "BOLSAS", "paises": ["MX", "CO"]}}))
    (c / "textos.json").write_text(json.dumps({"descripcion": "Ahorra espacio", "cta": "Comenta BOLSAS", "hashtags": ["#hogar"], "dm": "Hola!"}))
    (tmp_path / "incompleto").mkdir()
    vs = revisar.videos_listos(tmp_path)
    assert [v["carpeta"] for v in vs] == ["bolsas-123"]
    html = revisar.pagina([], "videos", videos=vs)
    assert "/medios/bolsas-123/reel.mp4" in html and "Comenta BOLSAS" in html and "Hola!" in html and "Videos listos <b>1</b>" in html
    assert "Todavía no hay videos" in revisar.pagina([], "videos", videos=[])


def test_panel_con_pestanas_y_buscador():
    from herramientas import revisar
    fs = [{"id": "90", "producto": "Luz bici", "estado": "RECHAZADO", "motivo_rechazo": "ya está en Instagram",
           "video": "https://www.tiktok.com/@x/video/111"},
          {"id": "91", "producto": "Bolsas", "estado": "PUBLICADO"},
          {"id": "92", "producto": "Termo", "estado": "NO PASÓ", "motivo_rechazo": "sin proveedor"},
          {"id": "93", "producto": "Masilla", "estado": "PENDIENTE", "detalle": "{}"}]
    h = revisar.pagina(fs, "rechazados", base="/r/")
    assert "Luz bici" in h and "ya está en Instagram" in h and "Bolsas" not in h and "❌ Rechazados <b>1</b>" in h
    assert "🛍️ Publicados <b>1</b>" in h and "🚫 No pasaron <b>1</b>" in h and "🖐 Manual <b>1</b>" in h
    b = revisar.pagina(fs, base="/r/", q="video/111")
    assert "Luz bici" in b and "1 resultado" in b and "Masilla" not in b
    assert "Nº 92" in revisar.pagina(fs, base="/r/", q="nº 92")
