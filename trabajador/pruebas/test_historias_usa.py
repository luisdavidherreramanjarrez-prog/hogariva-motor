import datetime as dt
import io
import json
import os
import sys

import pytest

sys.path.insert(0, "contenido")


def _jpg(color=(200, 180, 150), t=(800, 800)):
    from PIL import Image
    f = io.BytesIO()
    Image.new("RGB", t, color).save(f, "JPEG")
    return f.getvalue()


def test_tarjetas():
    import tarjeta_historia as t
    from PIL import Image
    f = _jpg()
    for b in (t.crear("4-Tier Rolling Storage Cart with Wheels, Khaki", f, 76.99, 108.99, us=False, seccion="Storage"),
              t.crear("Cart", f, 76.99, duda={"q": "Does it roll?", "a": "Yes, 4 wheels."}, seccion="Storage"), t.crear("Cart", f, 76.99),
              t.crear_foto("Cart", f, "About 13 in wide, 10.6 in deep and 39 in tall, wheels included", "Storage"),
              t.crear_caja("Cart", f, ["1 cart with 4 baskets (assembly required)", "4 wheels"], ["Food and jars shown in the photos"], "Storage")):
        assert Image.open(io.BytesIO(b)).size == (1080, 1920)


def test_secciones_como_en_la_tienda():
    from trabajador import historias_usa as hu
    assert [hu.seccion(x) for x in ("Cocina", "Organización", "Baño", "Lavandería", "Sala y comedor", "Exterior", "Mascotas", None)] == [
        "Kitchen", "Storage", "Clean & Bath", "Clean & Bath", "Living", "Outdoor", "Pets", "More finds"]
    assert all(len(s) <= 15 for s in hu.ORDEN)  # más largo, Instagram lo corta


def test_plan_no_repite_lo_mismo():
    from trabajador import historias_usa as hu
    p = {"medidas": "13 in wide", "bullets": ["Rolls easily"], "caja": {"si": ["1 cart"]}}
    f = ["a", "b", "c"]
    assert [x[0] for x in hu.plan(p, f, True)] == ["precio", "foto", "caja"]
    assert [x[1] for x in hu.plan(p, f, True)] == ["a", "b", "c"]
    dudas = [{"q": "Q", "a": "A"}]
    assert hu.plan(p, f, False, dudas, 1)[1][0] == "duda"
    assert hu.plan(p, f, False, dudas, 2)[1][:2] == ("foto", "b")
    assert [x[0] for x in hu.plan({"medidas": "", "bullets": [], "caja": {}}, ["a"], True)] == ["precio"]  # sin datos no se inventa


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_fotos_del_mismo_producto_detras_de_su_video(tmp_path, monkeypatch):
    """23-dic (Luis): "las que publica son las de otros productos y eso enreda todo"."""
    import psycopg
    import publicar as pub
    from trabajador import historias_usa as hu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(hu.SQL)
    db.execute("DELETE FROM bm.historias_reel")
    monkeypatch.setattr(pub, "cuenta_usa", lambda l: {"A": ("instagram", "IG"), "B": ("facebook", "FB")}[l])
    monkeypatch.setenv("MEDIOS_URL", "https://m")

    def prod(h, t, sub, venta=True):
        return {"handle": h, "title": t, "descriptionHtml": "<ul><li>Fits small spaces</li></ul>",
                "media": {"nodes": [{"image": {"url": f"https://f/{h}{i}.jpg"}} for i in range(3)]},
                "variants": {"nodes": [{"price": "76.99", "availableForSale": venta}, {"price": "108.99", "availableForSale": venta}]},
                "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "subnicho", "value": sub},
                                         {"key": "caja", "value": '{"si":["1 cart"],"no":[]}'}]}}
    prods = [prod("otro", "Other", "Cocina"), prod("cart", "Cart", "Organización"), prod("agotado", "Basket", "Baño", False)]
    gql = lambda tok, q, v: {"products": {"nodes": prods, "pageInfo": {"hasNextPage": False}}}
    ahora = dt.datetime.now(dt.timezone.utc)

    def reel(carpeta, handle, hace, historia="publicado"):
        d = tmp_path / carpeta
        d.mkdir(exist_ok=True)
        f = (ahora - dt.timedelta(minutes=hace)).strftime("%Y-%m-%dT%H:%M:%S%z")
        (d / "textos.json").write_text(json.dumps({"link": f"https://hogariva.shop/products/{handle}?utm_source=instagram"}))
        (d / "manifiesto.json").write_text(json.dumps({"producto": handle, "publicaciones": {
            k: v for x in "AB" for k, v in ((f"usa_{x}", {"estado": "publicado", "fecha": f}),
                                            (f"usa_{x}_historia", {"estado": historia}))}}))
    hechos, falla = [], []

    def publicar(red, cid, url, texto, **k):
        assert k["tipo"] == "image" and k["historia"] is True
        if falla:
            raise RuntimeError(falla.pop())
        hechos.append((red, url.rsplit("/", 1)[-1]))
        return {"id": "x"}
    ver = lambda t, b: {"fotos": [{"n": i + 1, "nota": 8 + (i == 2), "texto": False, "producto": True} for i in range(len(b))]}
    correr = lambda: hu.correr(db, ahora, gql, "t", publicar, lambda u: _jpg(), str(tmp_path), ver)
    db.execute("DROP TABLE IF EXISTS bm.pin_fotos")
    assert correr()["nota"] == "sin videos nuevos"
    reel("viejo", "otro", 60 * 7)
    assert correr()["nota"] == "sin videos nuevos"  # ya pasó: sus fotos quedarían detrás de otro
    reel("r1", "cart", 5, "error")
    assert correr()["nota"] == "sin videos nuevos"  # primero su video
    reel("r1", "cart", 5)
    falla.append("Zernio caído")
    correr()
    assert hechos == [("facebook", "r1-1.jpg")]  # la 2 espera a que la 1 salga en las dos redes
    correr()
    assert [h for h in hechos if h[0] == "instagram"] == [("instagram", f"r1-{i}.jpg") for i in (1, 2, 3)]
    assert len(hechos) == 6
    correr()
    assert len(hechos) == 6  # nunca dos veces
    assert {r[0] for r in db.execute("SELECT DISTINCT handle FROM bm.historias_reel").fetchall()} == {"cart"}
    assert db.execute("SELECT foto FROM bm.historias_reel WHERE n=1").fetchone()[0] == "https://f/cart2.jpg"  # la mejor primero
    reel("r2", "cart", 1)
    correr()
    assert len(hechos) == 10  # el mismo producto otra vez: solo 2 por red
    txt = hu.aviso_destacadas(db)
    assert "Storage" in txt and "Cart: el video y sus 3 fotos" in txt and "Other" not in txt
    reel("r3", "agotado", 0)
    assert "no está a la venta" in correr()["nota"]
