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
