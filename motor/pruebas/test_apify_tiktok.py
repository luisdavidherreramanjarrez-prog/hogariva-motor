import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import apify_tiktok as at  # noqa: E402


class _R:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data
    def json(self):
        return self._d


FILA = {"id": "7400000000000000001", "text": "organizador genial", "playCount": 1_500_000, "diggCount": 9000,
        "commentCount": 300, "shareCount": 50, "createTime": int(time.time()) - 86400,
        "webVideoUrl": "https://www.tiktok.com/@ana/video/7400000000000000001",
        "authorMeta": {"name": "ana", "nickName": "Ana"}, "videoMeta": {"coverUrl": "https://c/x.jpg"}}


def _sin_base(monkeypatch):
    monkeypatch.setattr(at, "_db", lambda: None)
    monkeypatch.setattr(at.time, "sleep", lambda s: None)
    monkeypatch.setenv("APIFY_TOKEN", "t")


def test_video_queda_en_el_formato_del_sistema():
    v = at.video(FILA)
    assert v["video_id"] == FILA["id"] and v["play_count"] == 1_500_000 and v["author"]["unique_id"] == "ana"
    assert v["cover"] == "https://c/x.jpg" and v["fuente"] == "apify" and v["url"].endswith(FILA["id"])
    assert at.video({"id": "1"}) is None  # sin autor no sirve


def test_buscar_filtra_viejos_y_ordena(monkeypatch):
    _sin_base(monkeypatch)
    vieja = dict(FILA, id="2", playCount=9_000_000, createTime=int(time.time()) - 400 * 86400)
    otra = dict(FILA, id="3", playCount=2_000_000)
    pedidos = []
    monkeypatch.setattr(at.requests, "post", lambda url, **k: pedidos.append((url, k["json"])) or _R(200, [FILA, vieja, otra]))
    vs = at.buscar("organizador de cocina")
    assert [v["video_id"] for v in vs] == ["3", FILA["id"]]
    assert "clockworks~tiktok-scraper" in pedidos[0][0] and pedidos[0][1]["searchQueries"] == ["organizador de cocina"]


def test_sin_creditos_de_apify_no_insiste(monkeypatch):
    _sin_base(monkeypatch)
    n = []
    monkeypatch.setattr(at.requests, "post", lambda url, **k: n.append(1) or _R(402, {}))
    assert at.buscar("x") == [] and len(n) == 1


def test_tope_del_mes(monkeypatch):
    _sin_base(monkeypatch)
    monkeypatch.setattr(at, "uso_mes", lambda: at.TOPE_MES)
    monkeypatch.setattr(at.requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debía pagar")))
    assert at.comentarios("https://www.tiktok.com/@a/video/1") == [] and "tope" in at.ESTADO["nota"]


def test_comentarios(monkeypatch):
    _sin_base(monkeypatch)
    monkeypatch.setattr(at.requests, "post", lambda url, **k: _R(201, [{"text": "dónde lo compro"}, {"text": ""}]))
    assert at.comentarios("https://www.tiktok.com/@a/video/1") == ["dónde lo compro"]
