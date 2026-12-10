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
    assert tiktok.ULTIMA_REVISION_IG["fallos_serper"] == 1 and "credits" in tiktok.ULTIMA_REVISION_IG["error_serper"]


def test_serper_bien_no_anota_falla(monkeypatch):
    tiktok.ULTIMA_REVISION_IG.clear()
    monkeypatch.setattr(tiktok.requests, "post", lambda *a, **k: R(200, {"organic": [{"link": "https://instagram.com/p/1"}]}))
    assert tiktok._serper("lens", {"url": "u"})["organic"]
    assert not tiktok.ULTIMA_REVISION_IG.get("fallos_serper")


def test_instagram_se_busca_gratis_con_duckduckgo(monkeypatch):
    import types
    class D:
        def text(self, q, **k):
            return [{"href": "https://www.instagram.com/p/ABC/", "title": "t", "body": "b"}]
        def images(self, q, **k):
            return [{"url": "https://www.instagram.com/reel/XYZ/", "image": "https://img/1.jpg", "thumbnail": "https://img/t.jpg"}]
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=D))
    monkeypatch.setattr(tiktok, "SERPER_KEY", "")
    monkeypatch.setattr(tiktok.time, "sleep", lambda s: None)
    tiktok.ULTIMA_REVISION_IG.clear()
    r = tiktok._buscar_ig('site:instagram.com "algo"')
    assert [x["link"] for x in r] == ["https://www.instagram.com/p/ABC/", "https://www.instagram.com/reel/XYZ/"]
    assert r[1]["thumbnailUrl"] == "https://img/t.jpg" and tiktok.ULTIMA_REVISION_IG["ok"] == 1
