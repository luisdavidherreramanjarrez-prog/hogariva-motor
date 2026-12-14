import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import video_del_producto as vdp  # noqa: E402


def test_video_de_tiktok_shop_se_convierte():
    x = {"item_id": "752", "play_count": "324944", "upload_time": str(int(time.time()) - 86400 * 10), "title": "#clippers",
         "cover_image_url": "https://c/x.jpg", "author_name": "Brittney",
         "url": "https://www.tiktok.com/@6680168318781539334/video/752"}
    v = vdp._video_shop(x, "US")
    assert v["video_id"] == "752" and v["play_count"] == 324944 and v["ugc_shop"] and v["mismo"] == "igual"
    assert v["author"]["unique_id"] == "6680168318781539334"


def test_mismos_lee_la_respuesta_de_la_ia(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "GEMINI_VISION", ["m"])
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, json_mode=True: '{"iguales": [2, 4], "probables": [3]}')
    r = vdp.mismos(b"prov", [b"a", None, b"b", b"c"])
    # imágenes válidas: a(0)→2, b(2)→3, c(3)→4
    assert r == {0: "igual", 2: "probable", 3: "igual"}


def test_ordenar_primero_el_mismo_y_el_ugc():
    ahora = time.time()
    v = lambda i, mismo, ugc, vistas: {"video_id": i, "mismo": mismo, "ugc_shop": ugc, "play_count": vistas,
                                       "create_time": int(ahora - 86400 * 5), "title": ""}
    out = vdp.ordenar([v("a", "probable", True, 9e6), v("b", "igual", False, 1e6), v("c", "igual", True, 5e3)], ahora)
    assert [x["video_id"] for x in out] == ["c", "b", "a"]


def test_sin_llave_no_gasta_en_tiktok_shop(monkeypatch):
    monkeypatch.delenv("SCRAPECREATORS_KEY", raising=False)
    assert vdp.de_tiktok_shop(b"x", ["q"], ["q"], set()) == []


def test_idioma(monkeypatch):
    monkeypatch.setattr(vdp, "_pedir", lambda ruta, **p: {"transcript": "WEBVTT 00:00.000 --> 00:02.000 this is the best thing for your kitchen you must have it with my home"})
    assert not vdp.idioma_ok({"url": "u"})
    monkeypatch.setattr(vdp, "_pedir", lambda ruta, **p: {"transcript": ""})
    assert vdp.idioma_ok({"url": "u"})  # sin voz: sirve con nuestros textos
