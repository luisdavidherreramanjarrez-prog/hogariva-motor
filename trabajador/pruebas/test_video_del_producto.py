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


def test_emparejar_reparte_videos_entre_productos(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "GEMINI_VISION", ["m"])
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, json_mode=True:
                        '{"pares": [{"v": 1, "p": 2, "seguro": true}, {"v": 3, "p": 1, "seguro": false}, {"v": 9, "p": 1}]}')
    r = vdp.emparejar([b"p0", b"p1"], [b"v0", b"v1", b"v2"])
    assert r == {0: (1, "igual"), 2: (0, "probable")}


def test_videos_por_grupo_sin_llave_usa_tiktok(monkeypatch):
    import ia
    from trabajador import descubrir
    monkeypatch.delenv("SCRAPECREATORS_KEY", raising=False)
    ahora = int(time.time())
    vs = [{"video_id": str(i), "title": "mira esto para la casa", "create_time": ahora - 86400, "play_count": 5000 + i,
           "cover": f"c{i}", "author": {"unique_id": "a"}} for i in range(3)]
    monkeypatch.setattr(descubrir, "buscar", lambda q: vs)
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"x")
    monkeypatch.setattr(vdp, "emparejar", lambda provs, objs, que="": {0: (1, "igual"), 2: (1, "probable")})
    monkeypatch.setattr(ia, "comparar_fotos", lambda a, b: {"mismo": "igual"})
    r = vdp.videos_por_grupo([{"pid": "A", "img": "a"}, {"pid": "B", "img": "b"}], "organizador", set(), 3)
    assert list(r) == ["B"] and len(r["B"]) == 2 and r["B"][0]["mismo"] == "igual"
    # si la comparación 1 a 1 no confirma, el par propuesto en grupo NO pasa (error de los tacones y la estufa)
    monkeypatch.setattr(ia, "comparar_fotos", lambda a, b: {"mismo": "distinto"})
    assert vdp.videos_por_grupo([{"pid": "A", "img": "a"}, {"pid": "B", "img": "b"}], "organizador", set(), 3) == {}


def test_avisa_una_vez_cuando_quedan_pocos_creditos(monkeypatch, tmp_path):
    from trabajador import avisar
    enviados = []
    monkeypatch.setenv("MEDIOS_DIR", str(tmp_path))
    monkeypatch.setattr(avisar, "enviar", lambda m: enviados.append(m))
    vdp.vigilar_creditos({"credits_remaining": 5000})
    vdp.vigilar_creditos({"credits_remaining": 120})
    vdp.vigilar_creditos({"credits_remaining": 90})
    assert len(enviados) == 1 and "120" in enviados[0]
