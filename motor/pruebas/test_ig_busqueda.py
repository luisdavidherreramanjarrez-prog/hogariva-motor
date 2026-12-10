import os
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("HG_CLAVE", "x")
import ig_busqueda as ig  # noqa: E402


def test_sin_cuenta_no_dice_que_no_esta(monkeypatch):
    monkeypatch.setattr(ig, "USUARIO", "")
    ig._CLIENTE[0] = None
    assert ig.buscar(["organizador"]) == [] and "sin cuenta" in ig.ESTADO["nota"]


def test_lee_reels_de_la_busqueda_y_hashtags(monkeypatch):
    serp = {"reels_serp_modules": [{"clips": [{"media": {"code": "R1", "image_versions2": {"candidates": [{"url": "https://cdn/r1.jpg"}]},
                                                          "caption": {"text": "bolsas al vacío"}}}]}]}

    class C:
        def fbsearch_reels_v2(self, q):
            return serp

        def hashtag_medias_reels_v1(self, h, amount=30):
            return [types.SimpleNamespace(code="R1", thumbnail_url="https://cdn/r1.jpg", caption_text=""),
                    types.SimpleNamespace(code="R2", thumbnail_url="https://cdn/r2.jpg", caption_text="x")]
    ig._CLIENTE[0] = C()
    ig.ESTADO["nota"] = ""
    monkeypatch.setattr(ig.time, "sleep", lambda s: None)
    r = ig.buscar(["bolsas al vacio"], ["organizacion"])
    assert [x["link"] for x in r] == ["https://www.instagram.com/reel/R1/", "https://www.instagram.com/reel/R2/"]
    assert r[0]["thumbnailUrl"] == "https://cdn/r1.jpg" and "2 reels revisados" in ig.ESTADO["nota"]
    ig._CLIENTE[0] = None


def test_serpapi_lens(monkeypatch):
    class R:
        status_code = 200

        def json(self):
            return {"exact_matches": [{"link": "https://www.instagram.com/p/X/", "title": "t", "thumbnail": "https://t"}]}
    import requests
    monkeypatch.setenv("SERPAPI_KEY", "k")
    monkeypatch.setattr(requests, "get", lambda *a, **k: R())
    assert ig.serpapi_lens("https://img") == [{"link": "https://www.instagram.com/p/X/", "title": "t", "thumbnailUrl": "https://t"}]
