import datetime as dt
import io
import os

import pytest


def test_tarjeta_con_precio_real():
    import sys
    sys.path.insert(0, "contenido")
    import tarjeta_historia
    from PIL import Image
    foto = io.BytesIO()
    Image.new("RGB", (800, 800), (200, 180, 150)).save(foto, "JPEG")
    b = tarjeta_historia.crear("4-Tier Rolling Storage Cart with Wheels, Khaki", foto.getvalue(), 76.99, 108.99, us=False)
    im = Image.open(io.BytesIO(b))
    assert im.size == (1080, 1920)


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_historia_de_producto_rota_y_no_repite(tmp_path, monkeypatch):
    """21-dic (Luis): historias con foto y precio; solo productos que se pueden comprar; una por horario."""
    import psycopg
    from zoneinfo import ZoneInfo
    import publicar as pub
    from trabajador import historias_usa as hu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(hu.SQL)
    db.execute("DELETE FROM bm.historias_usa")
    monkeypatch.setattr(pub, "cuenta_usa", lambda l: {"A": ("instagram", "IG"), "B": ("facebook", "FB")}[l])
    monkeypatch.setenv("MEDIOS_URL", "https://m")
    prods = [{"handle": "cart", "title": "Cart", "featuredMedia": {"preview": {"image": {"url": "https://f/c.jpg"}}},
              "variants": {"nodes": [{"price": "76.99", "availableForSale": True}, {"price": "108.99", "availableForSale": True}]},
              "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "origen_envio", "value": "CN"}]}},
             {"handle": "agotado", "title": "Basket", "featuredMedia": {"preview": {"image": {"url": "https://f/b.jpg"}}},
              "variants": {"nodes": [{"price": "59", "availableForSale": False}]},
              "metafields": {"nodes": [{"key": "mercado", "value": "US"}]}}]
    gql = lambda tok, q, v: {"products": {"nodes": prods, "pageInfo": {"hasNextPage": False}}}
    hechos = []
    from PIL import Image
    f = io.BytesIO()
    Image.new("RGB", (400, 400)).save(f, "JPEG")
    diez = dt.datetime(2026, 12, 22, 10, 5, tzinfo=ZoneInfo("America/New_York"))
    r = hu.correr(db, diez, gql, "t", publicar=lambda *a, **k: hechos.append((a[0], k["tipo"], k["historia"])) or {"id": "x"},
                  bajar=lambda u: f.getvalue(), medios=str(tmp_path))
    assert "Cart" in r["nota"] and hechos == [("instagram", "image", True), ("facebook", "image", True)]
    assert (tmp_path / "historias").exists()
    assert hu.correr(db, diez, gql, "t", publicar=lambda *a, **k: hechos.append(1), bajar=lambda u: f.getvalue(),
                     medios=str(tmp_path))["nota"] == "ya salió"
    assert hu.correr(db, diez.replace(hour=12), gql, "t")["nota"] == "fuera de horario"
