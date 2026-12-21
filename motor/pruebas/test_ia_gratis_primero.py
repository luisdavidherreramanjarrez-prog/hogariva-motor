"""20-dic: con el saldo de Claude casi en 0, las IA gratis van primero y Claude queda solo de respaldo."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ia  # noqa: E402


def test_texto_fino_y_barato_usan_gratis_primero(monkeypatch):
    llamadas = []
    monkeypatch.setattr(ia, "texto", lambda p, j=True: {"ok": 1})
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: llamadas.append(a) or '{"ok": 2}')
    assert ia.texto_fino("x") == {"ok": 1} and ia.texto_barato("x") == {"ok": 1} and ia.corto("x") == {"ok": 1}
    assert llamadas == []


def test_claude_de_respaldo_si_las_gratis_fallan(monkeypatch):
    monkeypatch.setattr(ia, "texto", lambda p, j=True: None)
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: '{"ok": 2}')
    assert ia.texto_fino("x") == {"ok": 2} and ia.corto("x") == {"ok": 2}


def test_ver_json_gemini_primero(monkeypatch):
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, timeout=60: '{"v": 1}')
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debía llamar a Claude")))
    assert ia.ver_json("p", [b"jpg", "texto"]) == {"v": 1}


def test_sin_saldo_no_insiste(monkeypatch):
    class R:
        status_code = 400
        text = '{"error":{"message":"Your credit balance is too low to access the Anthropic API."}}'
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "_cache", lambda *a: None)
    monkeypatch.setattr(ia, "gasto_mes", lambda: 0.0)
    monkeypatch.setattr(ia, "gasto_hoy", lambda: 0.0)
    n = []
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: n.append(1) or R())
    monkeypatch.setattr(ia, "_SIN_SALDO", [])
    assert ia._claude("claude-haiku-5-5", "x") is None and ia._claude("claude-haiku-5-5", "y") is None
    assert n == [1]
