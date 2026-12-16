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


def test_perfil_de_instagram_directo(monkeypatch):
    j = {"data": {"user": {"is_private": False, "edge_owner_to_timeline_media": {"edges": [
        {"node": {"shortcode": "ABC", "thumbnail_src": "https://cdn/t.jpg", "display_url": "https://cdn/d.jpg",
                  "edge_media_to_caption": {"edges": [{"node": {"text": "mira esto"}}]}}}]}}}}
    monkeypatch.setattr(tiktok.requests, "get", lambda *a, **k: R(200, j))
    monkeypatch.setattr(tiktok, "APIFY_TOKEN", "")
    existe, posts, nota = tiktok.perfil_ig("alguien")
    assert existe and posts[0]["link"] == "https://www.instagram.com/p/ABC/" and posts[0]["imgs"][0] == "https://cdn/t.jpg"
    monkeypatch.setattr(tiktok.requests, "get", lambda *a, **k: R(404, {}))
    assert tiktok.perfil_ig("nadie")[0] is False
    monkeypatch.setattr(tiktok.requests, "get", lambda *a, **k: R(429, {}))
    assert tiktok.perfil_ig("x")[0] is None  # Instagram no respondió: no se sabe (nunca "no está")


def test_si_instagram_bloquea_usa_apify(monkeypatch):
    monkeypatch.setattr(tiktok.requests, "get", lambda *a, **k: R(401, {}))
    monkeypatch.setattr(tiktok, "APIFY_TOKEN", "t")
    monkeypatch.setattr(tiktok, "APIFY_EXTRA", True)  # 16-dic: solo con APIFY_EXTRA=si
    item = [{"username": "Alguien", "private": False, "latestPosts": [{"shortCode": "Z9", "url": "https://www.instagram.com/p/Z9/",
                                                                       "displayUrl": "https://cdn/z.jpg", "caption": "hola"}]}]
    monkeypatch.setattr(tiktok.requests, "post", lambda *a, **k: R(201, item))
    existe, posts, nota = tiktok.perfil_ig("alguien")
    assert existe and posts[0]["imgs"] == ["https://cdn/z.jpg"] and "Apify" in nota
    monkeypatch.setattr(tiktok.requests, "post", lambda *a, **k: R(402, {}))
    assert tiktok.perfil_ig("alguien")[0] is None  # sin saldo: no se sabe, nunca "no está"


def test_busqueda_por_imagen_gratis(monkeypatch):
    import types

    class It:
        def __init__(self, url, thumb):
            self.url, self.title, self.thumbnail = url, "t", thumb

    class Motor:
        def __init__(self, client=None, **k):
            self.k = k

        async def search(self, file=None, url=None):
            if self.k.get("search_type") == "exact_matches":
                return types.SimpleNamespace(raw=[It("https://www.instagram.com/reel/AAA/", "https://img/a.jpg")])
            raise RuntimeError("bloqueado")

    class Net:
        def __init__(self, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False
    monkeypatch.setitem(sys.modules, "PicImageSearch", types.SimpleNamespace(GoogleLens=Motor, Bing=Motor, Yandex=Motor, Network=Net))
    tiktok.ULTIMA_REVISION_IG.clear()
    r = tiktok.lens_gratis(b"jpg")
    assert r == [{"link": "https://www.instagram.com/reel/AAA/", "title": "t", "thumbnailUrl": "https://img/a.jpg"}]
    m = tiktok.ULTIMA_REVISION_IG["motores_imagen"]
    assert m["lens"] == "1 resultados" and m["bing"].startswith("falló") and tiktok.ULTIMA_REVISION_IG["ok"] == 1
