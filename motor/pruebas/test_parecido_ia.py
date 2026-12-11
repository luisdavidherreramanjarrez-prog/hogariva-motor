"""Plan B de videos con IA (11-dic): busca el producto real más parecido y NUNCA se aprueba solo."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os
os.environ.setdefault("HG_CLAVE", "x")
import ia  # noqa: E402


def _preparar(monkeypatch, respuesta):
    monkeypatch.setattr(ia, "_video_parte", lambda mp4: {"text": "video"})
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, timeout=120: respuesta)
    monkeypatch.setattr(ia, "_anotar", lambda *a, **k: None)


def test_elige_parecido_con_seguridad(monkeypatch):
    _preparar(monkeypatch, '{"indice": 1, "seguridad": "media", "diferencias": "es magnética, no de velcro"}')
    k, por_que = ia.elegir_parecido(b"mp4", [b"a", b"b"], "cortina plegable")
    assert k == 1 and por_que.startswith("[media]") and "magnética" in por_que


def test_no_elige_con_seguridad_baja_ni_fuera_de_rango(monkeypatch):
    _preparar(monkeypatch, '{"indice": 0, "seguridad": "baja", "diferencias": "otra función"}')
    assert ia.elegir_parecido(b"mp4", [b"a"], "x")[0] is None
    _preparar(monkeypatch, '{"indice": 5, "seguridad": "alta", "diferencias": ""}')
    assert ia.elegir_parecido(b"mp4", [b"a"], "x")[0] is None


def test_por_confirmar_nunca_queda_aprobado():
    codigo = (Path(__file__).resolve().parents[1] / "gestor.py").read_text()
    assert 'fila["estado"] = "APROBADO" if PUBLICAR and not por_confirmar else "PENDIENTE"' in codigo
