import os

import pytest

from trabajador import video_igual as vi

BIEN = {"same": {k: True for k in vi.CLAVES}, "brand": "", "visible": True, "motivo": "es el mismo"}


def test_veredicto_estricto():
    assert vi.veredicto(BIEN) == ("si", "es el mismo")
    o = {**BIEN, "same": {**BIEN["same"], "parts": False}, "motivo": "el video muestra 5 niveles y vendemos 4"}
    assert vi.veredicto(o) == ("no", "el video muestra 5 niveles y vendemos 4")
    assert vi.veredicto({**BIEN, "same": {**BIEN["same"], "color": False}})[0] == "no"  # otro color tampoco
    assert vi.veredicto({**BIEN, "brand": "Scrub Daddy"}) == ("no", "es de la marca Scrub Daddy")
    assert vi.veredicto({**BIEN, "visible": False})[0] == "no"
    assert vi.veredicto({**BIEN, "same": {**BIEN["same"], "shape": None}})[0] == "no"
    assert vi.veredicto({**BIEN, "same": {**BIEN["same"], "size": None}})[0] == "si"
    assert vi.veredicto(None)[0] is None and vi.veredicto({})[0] is None


def test_dos_miradas(monkeypatch):
    monkeypatch.setattr(vi, "hojas", lambda m: [b"h"])
    r = [BIEN, {**BIEN, "same": {**BIEN["same"], "shape": False}}]
    assert vi.juzgar(b"v", [b"f"], "Cart", ver=lambda p, b, m: r.pop(0))[0] == "no"
    r = [BIEN, None]
    assert vi.juzgar(b"v", [b"f"], "Cart", ver=lambda p, b, m: r.pop(0))[0] is None  # sin segunda mirada, espera
    assert vi.juzgar(None, [b"f"], "Cart", ver=lambda *a: BIEN)[0] is None


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_solo_sale_lo_comprobado(monkeypatch):
    """23-dic (Luis): carrito de 5 niveles en el video y de 4 en la tienda."""
    import psycopg
    from trabajador import usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos")
    db.execute("DELETE FROM bm.usa_productos")
    db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo) VALUES ('c','cart','https://h/products/cart','Cart')")
    for i in (1, 2, 3):
        db.execute("INSERT INTO bm.usa_videos (orden, producto, video) VALUES (%s,'c',%s)", (i, f"https://t/v/{i}"))
    foto, prov, manda = ["a.jpg"], ["P1"], ["si"]
    db.execute(vi.SQL_PROV)
    db.execute("DELETE FROM bm.proveedor_igual")
    monkeypatch.setattr(vi, "fotos_del_proveedor", lambda *a: (["prov.jpg"], ""))
    monkeypatch.setattr(vi, "juzgar_proveedor", lambda *a: (manda[0], "manda el gris"))
    gql = lambda t, q, v: {"products": {"pageInfo": {"hasNextPage": False}, "nodes": [
        {"handle": "cart", "title": "Cart", "media": {"nodes": [{"image": {"url": foto[0]}}]},
         "metafields": {"nodes": [{"key": "cj_pid", "value": prov[0]}]}}]}}
    dice = {"https://t/v/1": ("no", "5 niveles; vendemos 4"), "https://t/v/2": ("si", ""), "https://t/v/3": (None, "sin respuesta")}
    monkeypatch.setattr(vi, "juzgar", lambda mp4, *a: dice[mp4])
    av = []
    monkeypatch.setattr(vi, "es_la_misma_foto", lambda *a: False)
    f = lambda: vi.correr(db, gql, "t", lambda u: u, lambda u: b"x", None, av.append, cj=(lambda *a, **k: {}, None))
    assert usa.siguiente(db) is None  # sin comprobar no sale nada
    r = f()
    assert (r["si"], r["no"], r["espera"], r["comprobados"]) == (1, 1, 1, 1)
    assert usa.siguiente(db)[1] == "https://t/v/2"
    assert "5 niveles" in av[0] and "No se borra nada" in av[0]
    assert db.execute("SELECT count(*) FROM bm.usa_videos WHERE estado='pendiente'").fetchone()[0] == 3
    i2 = db.execute("SELECT id FROM bm.usa_videos WHERE orden=2").fetchone()[0]
    assert vi.vigente(db, "usa_videos", i2, gql, "t")
    prov[0] = "P2"  # otro proveedor, y manda otro color: nada sale y se avisa
    manda[0] = "no"
    assert not vi.vigente(db, "usa_videos", i2, gql, "t")  # aunque todavía no haya pasado la revisión
    f()
    assert usa.siguiente(db) is None and "manda el gris" in av[-1]
    prov[0], manda[0] = "P3", "si"
    f()
    assert usa.siguiente(db)[1] == "https://t/v/2"
    foto[0] = "otra.jpg"  # cambió lo que vendemos: se revisa de nuevo
    dice["https://t/v/2"] = ("no", "otro modelo")
    f()
    assert usa.siguiente(db) is None


def _foto(u):
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 40)).save(b, "JPEG")
    return b.getvalue()


def test_fija_la_variante_exacta():
    """23-dic: el carrito viene en 20 variantes y no estaba anotada cuál se pide."""
    vs = [{"vid": "1", "variantKey": "5layer Green", "variantSellPrice": 4.19, "variantImage": "g"},
          {"vid": "2", "variantKey": "4layer Khaki", "variantSellPrice": 3.87, "variantImage": "k"}]
    p = lambda **mf: {"titulo": "4-Tier Cart", "fotos": ["a"], "variante": "", "mf": {"cj_pid": "P", **mf}}
    cj = (lambda t, r, **k: {"data": {"variants": vs}}, "t")
    fijas = []
    r = [{"n": 2}, {"n": 2}]
    assert vi.fotos_del_proveedor(p(), cj, _foto, lambda q, b: r.pop(0), fijas.append) == (["k"], "") and fijas == [vs[1]]
    r = [{"n": 2}, {"n": 1}]  # dos miradas distintas: no se adivina
    assert vi.fotos_del_proveedor(p(), cj, _foto, lambda q, b: r.pop(0), fijas.append)[0] == [] and len(fijas) == 1
    assert vi.fotos_del_proveedor(p(), cj, _foto, lambda q, b: {"n": None}, fijas.append)[0] == []
    assert vi.fotos_del_proveedor(p(cj_vid="1"), cj, _foto, None, fijas.append) == (["g"], "") and len(fijas) == 1


def test_misma_foto_sin_ia(monkeypatch):
    from trabajador import usa
    monkeypatch.setattr(usa, "huella", lambda u: {"a": "ff00", "a2": "ff01", "z": "00ff"}.get(u))
    p = {"fotos": ["a"]}
    una = {"variants": [{"vid": "1", "variantImage": "z"}], "productImageSet": ["z", "a2"]}
    assert vi.es_la_misma_foto(p, una)
    dos = {"variants": [{"vid": "1", "variantImage": "z"}, {"vid": "2", "variantImage": "a2"}], "productImageSet": ["a"]}
    assert not vi.es_la_misma_foto(p, dos, dos["variants"][0])  # con varias variantes solo vale la foto de la elegida
    assert vi.es_la_misma_foto(p, dos, dos["variants"][1])


def test_reemplazo_exacto():
    pv = {"fuente": "CJ", "pid": "P", "costo": 4.0}
    vs = [{"vid": "1", "variantKey": "Green", "variantSellPrice": 3, "variantImage": "g"}, {"vid": "2", "variantKey": "Khaki", "variantSellPrice": 3.9, "variantImage": "k"}]
    cj = (lambda t, r, **k: {"data": {"variants": vs}}, "t")
    igual = {"same": {k: True for k in vi.CLAVES}, "brand": "", "visible": True}
    ver = lambda q, b: {"n": 2} if "Which ONE variant" in q else igual
    r, _ = vi.apto_reemplazo(pv, "Cart", ["a"], cj, _foto, ver)
    assert r["vid"] == "2"
    assert vi.apto_reemplazo({**pv, "costo": 3.0}, "Cart", ["a"], cj, _foto, ver)[0] is None  # esa variante cuesta más
    assert vi.apto_reemplazo(pv, "Cart", ["a"], cj, _foto, lambda q, b: {"n": 2} if "Which ONE" in q else {**igual, "same": {**igual["same"], "color": False}})[0] is None
