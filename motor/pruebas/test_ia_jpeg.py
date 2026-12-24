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
    assert ia._claude("claude-haiku-5-5", "x", max_tokens=300, diario=False, bloques=[b"f"]) and pedido["max_tokens"] >= 6000   # con fotos piensa más


def test_mismo_video_usa_claude_si_gemini_no_responde(monkeypatch):
    """16-dic: sin cupo de Gemini todo quedaba 'dudoso'. Ahora confirma Claude (dos modelos para acusar)."""
    import ia
    monkeypatch.setattr(ia, "_a_jpeg", lambda b: b)
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    usados = []
    distinto = '{"detalles": [{"detalle": "fondo", "en_instagram": false}, {"detalle": "mano", "en_instagram": false}, {"detalle": "texto", "en_instagram": false}]}'
    monkeypatch.setattr(ia, "_claude", lambda m, p, **k: usados.append(m) or distinto)
    si, por = ia.mismo_video([b"c1"], b"ig")
    assert si is False and usados and usados[0].startswith("claude")
