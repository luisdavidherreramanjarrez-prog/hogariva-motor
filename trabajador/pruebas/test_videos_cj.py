"""25-dic: los videos que CJ publica del mismo producto que manda."""
import time

import pytest

from trabajador import cruces as cr
from trabajador import videos_cj as vc
from trabajador.pruebas.test_cruces import db, pytestmark  # noqa: F401


def V(i="60ba58e1f04a71f084c95017f0f90102", **k):
    return {"videoId": i, "isFree": "1", "videoState": "ON_STATE", "videoUrl": "https://x/v.mp4", "width": 540, "height": 960, "duration": 20.0, **k}


def test_solo_videos_publicables():
    assert vc.sirve(V())
    assert not vc.sirve(V(width=960, height=540))      # horizontal
    assert not vc.sirve(V(isFree="0")) and not vc.sirve(V(videoUrl="1.mp4")) and not vc.sirve(V(duration=None)) and not vc.sirve(V(duration=90))


def test_lo_que_no_vendemos_no_gasta():
    for t in ("Pet Shampoo", "LED Night Light", "Kids Toy Storage", "Kitchen Grease Cleaner", "Women Dress"):
        assert vc.FUERA.search(t), t
    for t in ("Shoe Storage Box Stackable", "Oil Filter Pot With Mesh Filter", "Duvet Cover Set", "Cat Scratcher House"):
        assert not vc.FUERA.search(t), t


def test_url_ida_y_vuelta():
    a, b = vc.url_de("123-AB", "60ba58e1f04a71f084c95017f0f90102"), vc.url_de("123-AB", "b06531c3533271f0b35e6733a68f0102")
    assert vc.es(a) and a[-6:] != b[-6:]
    pedidos = []
    post = lambda tok, ruta, cuerpo: pedidos.append(cuerpo) or {"data": [V("b06531c3533271f0b35e6733a68f0102", videoUrl="https://x/otro"), V()]}
    assert vc.bajar(a, tok="t", post=post, traer=lambda u: b"x" * 60_000 if u == "https://x/v.mp4" else None) == b"x" * 60_000
    assert pedidos == [{"productId": "123-AB"}]
    assert vc.bajar(a, tok="t", post=lambda *k: {"data": []}, traer=lambda u: 1 / 0) is None


def test_llega_al_examen_ya_cruzado_y_no_se_repite(db):
    def x(i, t, **k):
        return {"id": i, "nameEn": t, "sellPrice": "12.5 -- 20", "listedNum": 9, "bigImage": f"i{i}", "videoList": ["1"], **k}
    paginas = {1: {"content": [{"productList": [x("1", "Oil Filter Pot"), x("2", "Dog Shampoo"), x("3", "Shoe Rack", videoList=[]), x("4", "Cat House")]}]}}
    listar = lambda q, pag: paginas.get(pag, {"content": []}) if q == cr.tipos()[0] else {"content": []}
    pedidos = []
    post = lambda tok, ruta, c: pedidos.append(c["productId"]) or {"data": [V()] if c["productId"] == "1" else [V("a" * 32, width=960, height=540)]}
    assert vc.llenar(db, time.time() + 60, listar, post, lambda: None) == (2, 1) and pedidos == ["1", "4"]
    db.execute("UPDATE bm.album_cj SET envio=true, dias='3-5'")
    assert cr.cuantos(db) == 1 and cr.cuantos_directos(db) == 1
    ps = cr.listos(db, filtrar=lambda xs: [{**p, "nombre": "olla para aceite", "en": "oil pot"} for p in xs])
    assert [p["id"] for p in ps] == ["cj:1"] and ps[0]["videos_tipo"][0]["origen"] == "cj" and vc.es(ps[0]["videos_tipo"][0]["url"])
    db.execute("DELETE FROM bm.album_avance WHERE lado='vcj'")
    assert vc.llenar(db, time.time() + 60, listar, post, lambda: None) == (0, 0) and len(pedidos) == 2


def test_si_cj_no_contesta_la_pagina_se_repite_despues(db):
    listar = lambda q, pag: {"content": [{"productList": [{"id": "1", "nameEn": "Oil Pot", "sellPrice": "9", "bigImage": "i", "videoList": ["1"]}]}]}
    assert vc.llenar(db, time.time() + 60, listar, lambda *a: {"sin_cupo": True}, lambda: None) == (0, 0)
    assert not db.execute("SELECT 1 FROM bm.album_avance WHERE lado LIKE 'vcj%'").fetchone()


def test_medir_pide_verse_bien_y_en_ingles(monkeypatch):
    from trabajador import ensayo_usa as eu, simulacro
    monkeypatch.setattr(simulacro, "_mp4", lambda u: b"x")
    vids = [{"url": str(i), "origen": "cj", "play_count": 0} for i in range(4)]
    oir = lambda v: {"0": "sin_voz", "1": "otro", "2": None, "3": "ingles"}[v["url"]]
    notas = iter([(True, 8, "bien"), (True, 6, "oscuro")])
    vc.medir({"nombre": "x"}, vids, oir=oir, mirar=lambda *a: next(notas))
    assert [v["ganador"] for v in vids] == [True, False, False, False]
    assert vids[1]["motivo"] == "habla en otro idioma" and vids[2]["motivo"].startswith("no se pudo") and vids[3]["motivo"].startswith("calidad visual 6")
    # por la puerta de siempre: los del proveedor no pasan por las vistas ni gastan comentarios
    import ia
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"i")
    monkeypatch.setattr(eu, "idioma_audio", lambda v: "sin_voz")
    from trabajador import nota_video as nv
    monkeypatch.setattr(nv, "mirar", lambda *a: (True, 7, "bien"))
    a, b = eu.medir_videos({"nombre": "x", "img": "i"}, {}, vids=[{"url": "0", "origen": "cj", "play_count": 0}], minimo=1, portada=False)
    assert a[0]["ganador"] and a[0]["medidas"]["nota"] == 70 and b == []
