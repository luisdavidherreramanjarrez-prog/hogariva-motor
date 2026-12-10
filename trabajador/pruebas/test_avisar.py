import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import avisar  # noqa: E402


def test_descubrir_lista_productos():
    t = avisar.texto("descubrir", True, {"elegidos": [{"producto": "organizador", "e1": 70, "e3": 55, "url": "u1"}]})
    assert "organizador" in t and "u1" in t and "no se publica nada solo" in t


def test_validacion_cuenta_y_omite_reintentos():
    r = {"gestor": [{"estado": "validado", "motivo": "CJ · 80/100"}, {"estado": "rechazado", "motivo": "ya está en Instagram"},
                    {"estado": "error", "reintentar": True}]}
    t = avisar.texto("validar_links", True, r)
    assert "1 de 2" in t and "Revisar" in t


def test_sin_aviso_para_tareas_de_rutina_y_sin_token(monkeypatch):
    assert avisar.texto("vigilar_cadena", True, {}) is None
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert avisar.tarea("descubrir", True, {"elegidos": []}) is False


def test_validacion_manda_tarjeta_como_el_panel(monkeypatch):
    import json
    f = {"id": "95", "producto": "organizador", "puntaje": "78", "precio_cop": "89900", "video": "https://www.tiktok.com/@a/video/1",
         "imagen": "https://img/portada.jpg", "foto_producto": "https://ae/foto.jpg", "proveedor_link": "https://es.aliexpress.com/item/9.html",
         "costo_usd": "6.5", "envio_usd": "3.1", "intencion": "35",
         "detalle": json.dumps({"precio_todos_cop": 92900, "colombia": {"precio_cop": 79900, "dias": "8-12"},
                                "envios": "México: 559 MXN (10-14 días)"})}
    t = avisar.texto("validar_links", True, {"gestor": [{"estado": "validado", "motivo": "ok", "link": f["video"]}]})
    assert "1 de 1 pasaron" in t and "botones" in t
    foto, txt, bot = avisar.ficha(f, "https://panel.hogariva.shop", "CLAVE")
    assert foto == "https://ae/foto.jpg"
    assert "Nº 95" in txt and "$92.900 COP" in txt and "35% quieren comprar" in txt and "ganancia $50.000" in txt and "Colombia" in txt
    urls = [b["url"] for fila in bot for b in fila]
    assert "https://es.aliexpress.com/item/9.html" in urls
    assert "https://panel.hogariva.shop/webhook/hogariva-decidir-CLAVE?id=95&a=aprobar&v=0" in urls
    assert any("a=rechazar&m=precio+alto" in u for u in urls)
    _, _, sin_clave = avisar.ficha(f, None, None)  # sin clave: solo video y proveedor, nunca botones rotos
    assert all("decidir" not in b["url"] for fila in sin_clave for b in fila)
