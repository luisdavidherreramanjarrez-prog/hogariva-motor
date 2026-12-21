"""21-dic: los videos se bajan en HD y nunca con la marca de agua de TikTok."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tiktok  # noqa: E402


class R:
    def __init__(self, n):
        self.content = b"x" * n


def test_prefiere_hd_y_nunca_wmplay(monkeypatch):
    pedidos = []
    monkeypatch.setattr(tiktok, "tikwm_video", lambda u: {"hdplay": "https://hd", "play": "https://sd", "wmplay": "https://wm"})
    monkeypatch.setattr(tiktok.requests, "get", lambda u, **k: pedidos.append(u) or R(200000))
    assert len(tiktok.bajar_mp4("https://t/v/1")) == 200000 and pedidos == ["https://hd"]


def test_sin_version_limpia_no_baja_la_de_marca(monkeypatch):
    pedidos = []
    monkeypatch.setattr(tiktok, "tikwm_video", lambda u: {"wmplay": "https://wm"})
    monkeypatch.setattr(tiktok.requests, "get", lambda u, **k: pedidos.append(u) or R(200000))
    assert tiktok.bajar_mp4("https://t/v/1") is None and pedidos == []


def test_hd_pesado_ya_no_se_pierde(monkeypatch):
    monkeypatch.setattr(tiktok, "tikwm_video", lambda u: {"hdplay": "https://hd"})
    monkeypatch.setattr(tiktok.requests, "get", lambda u, **k: R(30 * 1024 * 1024))
    assert tiktok.bajar_mp4("https://t/v/1") is not None
