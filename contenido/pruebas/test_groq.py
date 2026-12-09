import subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import preparar


class R:
    def __init__(self, code, j): self.status_code, self._j = code, j
    def json(self): return self._j


def video(tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=2", "-y", str(v)], check=True)
    return v


def test_sin_llave_usa_local(monkeypatch, tmp_path):
    monkeypatch.delenv("GROQ_KEY", raising=False)
    assert preparar.transcribir_groq(video(tmp_path)) is None


def test_groq_devuelve_palabras_y_prueba_otro_modelo(monkeypatch, tmp_path):
    import requests
    monkeypatch.setenv("GROQ_KEY", "x")
    usados = []

    def post(url, **kw):
        usados.append(kw["data"]["model"])
        if len(usados) == 1:
            return R(429, {})
        return R(200, {"words": [{"word": " Hola", "start": 0.1, "end": 0.4}, {"word": " ", "start": 0.4, "end": 0.5}]})
    monkeypatch.setattr(requests, "post", post)
    p = preparar.transcribir_groq(video(tmp_path))
    assert p == [{"t": "Hola", "ini": 0.1, "fin": 0.4}] and usados == preparar.GROQ_WHISPER
