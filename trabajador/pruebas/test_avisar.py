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


def test_validacion_con_numero_para_aprobar(monkeypatch):
    monkeypatch.setattr(avisar, "fichas_pendientes", lambda links: [
        {"id": "95", "producto": "organizador", "puntaje": "78", "precio_cop": "89900", "video": "v", "imagen": "i"}])
    t = avisar.texto("validar_links", True, {"gestor": [{"estado": "validado", "motivo": "ok", "link": "https://www.tiktok.com/@a/video/1"}]})
    assert "Nº 95" in t and "aprobar 95" in t and "89.900" in t
