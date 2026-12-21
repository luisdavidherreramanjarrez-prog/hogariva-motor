"""22-dic: OpenRouter solo con modelos GRATIS (Luis: '¿es totalmente gratis?')."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ia  # noqa: E402


class R:
    def __init__(self, code, j):
        self.status_code, self._j = code, j

    def json(self):
        return self._j


def test_solo_entran_modelos_gratis(monkeypatch):
    modelos = {"data": [
        {"id": "qwen/qwen2.5-vl-72b-instruct:free", "pricing": {"prompt": "0", "completion": "0"},
         "architecture": {"input_modalities": ["text", "image"]}, "context_length": 32000},
        {"id": "meta-llama/llama-3.3-70b-instruct:free", "pricing": {"prompt": "0", "completion": "0"},
         "architecture": {"input_modalities": ["text"]}, "context_length": 128000},
        {"id": "openai/gpt-5", "pricing": {"prompt": "0.000005", "completion": "0.00002"},
         "architecture": {"input_modalities": ["text", "image"]}, "context_length": 400000},
        {"id": "raro/gratis-pero-sin-sufijo", "pricing": {"prompt": "0", "completion": "0"},
         "architecture": {"input_modalities": ["text"]}},
        {"id": "truco/dice-free:free", "pricing": {"prompt": "0", "completion": "0.001"},
         "architecture": {"input_modalities": ["text"]}}]}
    monkeypatch.setattr(ia.requests, "get", lambda *a, **k: R(200, modelos))
    monkeypatch.setattr(ia, "OPENROUTER_KEY", "k")
    ia._OR_LISTA.clear()
    assert ia.modelos_gratis(vision=True) == ["qwen/qwen2.5-vl-72b-instruct:free"]
    assert ia.modelos_gratis() == ["meta-llama/llama-3.3-70b-instruct:free", "qwen/qwen2.5-vl-72b-instruct:free"]
    ia._OR_LISTA.clear()
    monkeypatch.setattr(ia, "OPENROUTER_KEY", "")
    assert ia.modelos_gratis() == []  # sin llave no se pregunta nada


def test_nunca_llama_un_modelo_de_pago(monkeypatch):
    llamadas = []
    monkeypatch.setattr(ia, "OPENROUTER_KEY", "k")
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: llamadas.append(k["json"]["model"]) or
                        R(200, {"choices": [{"message": {"content": '{"ok": 1}'}}]}))
    assert ia._openrouter("openai/gpt-5", "hola") is None and llamadas == []
    assert ia._openrouter("meta-llama/llama-3.3-70b-instruct:free", "hola") == '{"ok": 1}'
    # cupo gratis agotado (429) o pediría pagar (402): ese modelo se salta el resto de la corrida
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: R(402, {}))
    assert ia._openrouter("qwen/qwen3-235b-a22b:free", "x") is None
    assert "qwen/qwen3-235b-a22b:free" in ia._agotados
    ia._agotados.discard("qwen/qwen3-235b-a22b:free")


def test_texto_usa_openrouter_si_groq_y_gemini_fallan(monkeypatch):
    monkeypatch.setattr(ia, "_groq", lambda *a, **k: None)
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    monkeypatch.setattr(ia, "modelos_gratis", lambda vision=False: ["x/y:free"])
    monkeypatch.setattr(ia, "_openrouter", lambda m, c, json_mode=True, timeout=90: '{"r": "ok"}')
    assert ia.texto("p") == {"r": "ok"}
