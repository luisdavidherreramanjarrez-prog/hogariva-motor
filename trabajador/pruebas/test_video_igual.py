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
    monkeypatch.setattr(vi, "foto_del_proveedor", lambda mf, *a: "prov.jpg")
    monkeypatch.setattr(vi, "juzgar_proveedor", lambda *a: (manda[0], "manda el gris"))
    gql = lambda t, q, v: {"products": {"pageInfo": {"hasNextPage": False}, "nodes": [
        {"handle": "cart", "title": "Cart", "media": {"nodes": [{"image": {"url": foto[0]}}]},
         "metafields": {"nodes": [{"key": "cj_pid", "value": prov[0]}]}}]}}
    dice = {"https://t/v/1": ("no", "5 niveles; vendemos 4"), "https://t/v/2": ("si", ""), "https://t/v/3": (None, "sin respuesta")}
    monkeypatch.setattr(vi, "juzgar", lambda mp4, *a: dice[mp4])
    av = []
    f = lambda: vi.correr(db, gql, "t", lambda u: u, lambda u: b"x", None, av.append, cj=(None, None))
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
