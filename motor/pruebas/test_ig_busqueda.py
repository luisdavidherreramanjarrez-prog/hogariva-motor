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


def test_respaldos(monkeypatch):
    import requests
    monkeypatch.setattr(ig, "serpapi_lens", lambda u: [])
    monkeypatch.setattr(ig, "searchapi_lens", lambda u: [{"link": "https://www.instagram.com/p/Y/", "title": "", "thumbnailUrl": ""}])
    assert ig.lens_exacto("https://img")[0]["link"].endswith("/p/Y/")  # SerpApi caído → SearchApi

    class R:
        status_code = 201

        def json(self):
            return [{"url": "https://www.instagram.com/reel/H/", "displayUrl": "https://cdn/h.jpg", "caption": "c"}]
    monkeypatch.setattr(ig, "USUARIO", "")
    ig._CLIENTE[0] = None
    monkeypatch.setenv("APIFY_TOKEN", "t")
    monkeypatch.setattr(requests, "post", lambda *a, **k: R())
    r = ig.buscar(["bolsas vacio"], ["organizacion"])
    assert r[0]["link"].endswith("/reel/H/") and "respaldo Apify" in ig.ESTADO["nota"]


def test_perfil_desde_adentro(monkeypatch):
    import types, ig_busqueda

    class NoExiste(Exception):
        pass
    NoExiste.__name__ = "UserNotFound"

    class C:
        def user_info_by_username_v1(s, u):
            if u == "nadie":
                raise NoExiste("not found")
            return types.SimpleNamespace(pk=1, is_private=False)

        def user_medias_v1(s, pk, n):
            return [types.SimpleNamespace(code="ABC", thumbnail_url="https://t/1.jpg", caption_text="luz bici")]
    monkeypatch.setattr(ig_busqueda, "cliente", lambda: C())
    e, posts, nota = ig_busqueda.perfil("creador")
    assert e is True and posts[0]["link"] == "https://www.instagram.com/p/ABC/"
    assert ig_busqueda.perfil("nadie")[0] is False
    monkeypatch.setattr(ig_busqueda, "cliente", lambda: None)
    assert ig_busqueda.perfil("x")[0] is None


def test_perfil_ig_usa_la_cuenta_de_busqueda_si_instagram_bloquea(monkeypatch):
    import tiktok, ig_busqueda
    monkeypatch.setattr(tiktok, "_perfil_directo", lambda u: (None, [], "Instagram respondió 429"))
    monkeypatch.setattr(ig_busqueda, "perfil", lambda u: (True, [{"link": "l", "imgs": [], "texto": ""}], "1 publicaciones"))
    e, posts, nota = tiktok.perfil_ig("creador")
    assert e is True and "cuenta de búsqueda" in nota


def test_apify_una_vez_por_producto_y_tope(monkeypatch):
    """16-dic: los videos de un producto comparten la consulta (7 días) y nunca se pasa del tope del mes."""
    import ig_busqueda as g
    llamadas = []

    class DB:
        guardado = []
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, q, p=()):
            class R:
                def __init__(s, v): s.v = v
                def fetchone(s): return s.v
            if q.startswith("SELECT datos"):
                hit = [d for c, n, d in DB.guardado if c == p[0]]
                return R((hit[-1],) if hit else None)
            if q.startswith("SELECT coalesce"):
                return R((sum(n for _, n, _ in DB.guardado),))
            if q.startswith("INSERT"):
                DB.guardado.append(p)
            return R(None)
    monkeypatch.setattr(g, "_uso_db", lambda: DB())
    monkeypatch.setenv("APIFY_TOKEN", "t")
    monkeypatch.setattr(g, "_apify_pedir", lambda tok, hs, n: llamadas.append(hs) or [{"link": f"l{i}"} for i in range(n)])
    assert len(g.apify_hashtags(["organizadordecocina", "organizador"])) == 30
    assert len(g.apify_hashtags(["organizador", "organizadordecocina"])) == 30  # mismo producto: no se vuelve a pagar
    assert len(llamadas) == 1
    monkeypatch.setattr(g, "APIFY_TOPE_MES", 50)
    assert g.apify_hashtags(["otro", "producto"]) == [] and "tope de Apify" in g.ESTADO["nota"]


def test_apify_guarda_aunque_la_conexion_se_cierre_al_salir(monkeypatch):
    """16-dic: la conexión se cerraba con el primer 'with' y el resultado no se guardaba (cada video volvía a pagar)."""
    import ig_busqueda as g
    guardado = []

    class DB:
        def __init__(self): self.cerrada = False
        def __enter__(self): return self
        def __exit__(self, *a): self.cerrada = True; return False
        def execute(self, q, p=()):
            if self.cerrada:
                raise RuntimeError("the connection is closed")
            class R:
                def fetchone(s): return (sum(x[1] for x in guardado),) if q.startswith("SELECT coalesce") else None
            if q.startswith("INSERT"):
                guardado.append(p)
            return R()
    monkeypatch.setattr(g, "_uso_db", lambda: DB())
    monkeypatch.setenv("APIFY_TOKEN", "t")
    monkeypatch.setattr(g, "_apify_pedir", lambda tok, hs, n: [{"link": "x"}])
    assert g.apify_hashtags(["organizadordecocina"]) == [{"link": "x"}] and len(guardado) == 1
