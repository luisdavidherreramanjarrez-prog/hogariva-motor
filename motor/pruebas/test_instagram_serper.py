import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("HG_CLAVE", "x")
import tiktok  # noqa: E402


class R:
    def __init__(self, code, d):
        self.status_code, self._d = code, d

    def json(self):
        return self._d


def test_serper_sin_creditos_queda_anotado(monkeypatch):
    tiktok.ULTIMA_REVISION_IG.clear()
    monkeypatch.setattr(tiktok.requests, "post", lambda *a, **k: R(400, {"message": "Not enough credits"}))
    assert tiktok._serper("search", {"q": "x"}) == {}
    assert tiktok.ULTIMA_REVISION_IG["fallos"] == 1 and "credits" in tiktok.ULTIMA_REVISION_IG["error"]


def test_serper_bien_no_anota_falla(monkeypatch):
    tiktok.ULTIMA_REVISION_IG.clear()
    monkeypatch.setattr(tiktok.requests, "post", lambda *a, **k: R(200, {"organic": [{"link": "https://instagram.com/p/1"}]}))
    assert tiktok._serper("lens", {"url": "u"})["organic"]
    assert not tiktok.ULTIMA_REVISION_IG.get("fallos")
