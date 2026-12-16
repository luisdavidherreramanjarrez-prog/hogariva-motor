import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motor"))
import ia  # noqa: E402


def test_portada_webp_se_vuelve_jpeg_y_lo_que_no_es_foto_se_descarta():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (50, 40), (200, 10, 10)).save(b, "WEBP")
    assert ia.a_jpeg(b.getvalue())[:3] == b"\xff\xd8\xff"
    assert ia.a_jpeg(b"<html>error 403</html>") is None


def test_claude_siempre_da_espacio_para_responder(monkeypatch):
    """16-dic: con max_tokens=80 el modelo devolvía vacío (pensaba y no le quedaba espacio)."""
    import ia
    pedido = {}

    class R:
        status_code = 200
        def json(self): return {"content": [{"type": "text", "text": '{"hashtags": ["a", "b"]}'}], "usage": {}}
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "_cache", lambda clave, texto=None: None)
    monkeypatch.setattr(ia, "gasto_mes", lambda: 0.0)
    monkeypatch.setattr(ia, "_anotar_gasto", lambda m, u: None)
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: pedido.update(k["json"]) or R())
    assert ia._claude("claude-haiku-5-5", "x", max_tokens=80, diario=False)
    assert pedido["max_tokens"] >= 1024
