"""22-dic: pines automáticos por lista RSS."""
import io
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ), str(RAIZ / "motor"), str(RAIZ / "contenido")]
from trabajador import pinterest as pt  # noqa: E402

HTML = "<p>x</p><ul><li>Hidden compartment stores blankets</li><li>Padded linen seat</li></ul>"


def _foto(lado=900):
    from PIL import Image
    f = io.BytesIO()
    Image.new("RGB", (lado, lado), (180, 160, 130)).save(f, "JPEG")
    return f.getvalue()


def test_tablero_y_titulo_van_con_el_producto():
    casos = {"4-Tier Rolling Storage Cart with Wheels, Khaki": "kitchen", "8-Cube Narrow Bookshelf, 71 in Tall": "living",
             "Expandable Closet Shelf, No Drilling (15-23 in)": "closet", "Toilet Brush Set with Disposable Refill Pads": "cleaning",
             "Artificial Olive Tree, 5 ft Tall": "living", "Mesh Shoe Washing Bag for Laundry Machines": "cleaning",
             "Wall-Mounted Metal Paper Towel Holder": "kitchen", "Pet Hair Remover Glove": "cleaning",
             "5-Drawer Fabric Dresser with Wood-Look Top": "closet", "Foldable Storage Ottoman Bench": "living"}
    assert {t: pt.tablero(t) for t in casos} == casos
    assert "Bookshelf" in pt.titulos_de("8-Cube Narrow Bookshelf, 71 in Tall")[0]
    assert all(not pt.PROHIBIDO.search(x) for _, ts, ks in pt.TITULOS for x in ts + ks)


def test_descripcion_sin_promesas_ni_numeros_inventados():
    p = {"titulo": "Storage Ottoman", "bullets": ["Hidden compartment stores blankets", "Padded linen seat"]}
    t = "Hidden Storage Ideas"
    d = lambda s: pt.describir(p, t, lambda x: {"descripcion": s})
    bueno = "Looking for hidden storage ideas for a small living room? This ottoman keeps blankets out of sight and has a padded linen seat."
    assert d(bueno) == bueno
    base = pt.respaldo(p, t)
    assert d(bueno + " The best one, free shipping.") == base and d(bueno + " Holds 300 lbs.") == base
    assert pt.describir(p, t, lambda x: 1 / 0) == base and "Padded linen seat" in base


def test_reutiliza_fotos_sin_que_se_vean_repetidas():
    """Simula 60 días con 2 productos de 2 fotos."""
    ps = [{"handle": h, "titulo": "Ottoman Bench", "fotos": [f"https://c/{h}1.jpg?v=1", f"https://c/{h}2.jpg"], "bullets": []} for h in "ab"]
    hechos, por_dia = [], []
    for dia in range(60):
        n = 0
        while (s := pt.siguiente(ps, [(h, f, t, z, dia - d) for h, f, t, z, d in hechos])):
            p, f, t, z = s
            x = (p["handle"], pt.base_foto(f), t, z)
            assert x not in {y[:4] for y in hechos}
            antes = [y for y in hechos if y[:2] == x[:2]]
            assert all(dia - y[4] >= 7 for y in antes) and (not antes or antes[-1][3] != z)  # descansó y cambió de diseño
            assert not [y for y in hechos if y[0] == x[0] and y[4] == dia]  # uno por producto al día
            hechos.append((*x, dia))
            n += 1
        por_dia.append(n)
    assert por_dia[0] == 2 and por_dia[1] == 2 and por_dia[2] == 0 and por_dia[7] == 2 and len(hechos) >= 30


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_ronda_completa(tmp_path, monkeypatch):
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(pt.SQL)
    db.execute("DELETE FROM bm.pines; DELETE FROM bm.pin_fotos; DELETE FROM bm.pinterest_ventas")
    monkeypatch.setenv("MEDIOS_URL", "https://srv/medios")

    def nodo(h, t, vende=True):
        return {"handle": h, "title": t, "descriptionHtml": HTML, "media": {"nodes": [{"image": {"url": f"https://c/{h}{i}.jpg"}} for i in range(4)] + [{}]},
                "variants": {"nodes": [{"availableForSale": vende}]}, "metafields": {"nodes": [{"key": "mercado", "value": "US"}]}}

    def gql(tok, q, v):
        if "orders(" in q:
            return {"orders": {"nodes": [{"totalPriceSet": {"shopMoney": {"amount": "91.99"}}, "customerJourneySummary": {
                "firstVisit": {"source": "x", "utmParameters": {"source": "pinterest"}}, "lastVisit": None}},
                {"totalPriceSet": {"shopMoney": {"amount": "10"}}, "customerJourneySummary": None}], "pageInfo": {"hasNextPage": False}}}
        return {"products": {"nodes": [nodo("otto", "Storage Ottoman & Bench"), nodo("cart", "Rolling Storage Cart"), nodo("nada", "Mop", False)],
                             "pageInfo": {"hasNextPage": False}}}
    bajar = lambda u: _foto(200) if u.endswith("otto0.jpg") else _foto()  # una foto muy pequeña: se salta
    miradas = []

    def ver(prompt, fotos):
        miradas.append(len(fotos))
        return {"fotos": [{"n": 1, "nota": 9, "texto": False, "producto": True}, {"n": 2, "nota": 9, "texto": True, "producto": True},
                          {"n": 3, "nota": 7, "texto": False, "producto": True}, {"n": 4, "nota": 8, "texto": False, "producto": True}]}
    monkeypatch.setattr(pt, "POR_DIA", 6)
    monkeypatch.setattr(pt, "peso", lambda k, hoy=None: 1)
    # si la IA no puede mirar las fotos, no sale ningún pin feo
    assert pt.correr(db, gql, "t", bajar, lambda x: None, tmp_path, ver=lambda p, f: None)["nuevos"] == 0
    r = pt.correr(db, gql, "t", bajar, lambda x: None, tmp_path, ver=ver)
    assert r == {"nuevos": 2, "pedidos": 1, "sin_foto_buena": []} and miradas == [4, 4]  # uno por producto al día
    assert pt.correr(db, gql, "t", bajar, lambda x: None, tmp_path, ver=ver)["nuevos"] == 0 and miradas == [4, 4]  # cupo; no las mira dos veces
    for _ in range(2):  # pasan los días
        db.execute("UPDATE bm.pines SET creado = creado - interval '1 day'")
        assert pt.correr(db, gql, "t", bajar, lambda x: None, tmp_path, ver=ver)["nuevos"] >= 1
    usadas = [f for (f,) in db.execute("SELECT foto FROM bm.pines WHERE handle='cart' ORDER BY id").fetchall()]
    assert usadas == ["cart0.jpg", "cart3.jpg", "cart2.jpg"]  # la mejor primero; la 1 trae texto encima
    x = ET.parse(tmp_path / "pinterest" / "living.xml").getroot()
    items = x.findall("channel/item")
    assert x.get("version") == "2.0" and len(items) == 2
    for i in items:
        assert i.find("link").text.startswith("https://hogariva.shop/products/otto?utm_source=pinterest&utm_medium=organic")
        assert (tmp_path / "pinterest" / i.find("enclosure").get("url").rsplit("/", 1)[-1]).exists()
    assert ET.parse(tmp_path / "pinterest" / "closet.xml").getroot().findall("channel/item") == []
    handles = {h for (h,) in db.execute("SELECT handle FROM bm.pines").fetchall()}
    assert handles == {"otto", "cart"} and not db.execute("SELECT 1 FROM bm.pines WHERE foto='otto0.jpg'").fetchone()
    s = pt.resumen(db)
    from herramientas import panel_usa
    h = panel_usa._pinterest(s)
    assert "5 pines" in h and "1 pedidos" in h and "https://srv/medios/pinterest/kitchen.xml" in h and panel_usa._pinterest(None) == ""
    db.execute("UPDATE bm.pin_fotos SET texto=true WHERE foto='otto3.jpg'")
    assert pt.lista(db, "living").count("<item>") == 1  # un pin con foto mala se retira de la lista
    # si cambia el nombre de la tienda, los pines viejos no salen con la marca nueva
    monkeypatch.setenv("MARCA_NOMBRE", "Otra")
    assert "<item>" not in pt.lista(db, "living")


def test_en_enero_salen_mas_de_organizacion():
    import datetime as dt
    assert pt.peso("closet", dt.date(2027, 1, 5)) == 2 and pt.peso("closet", dt.date(2027, 5, 5)) == 1 and pt.peso("living", dt.date(2027, 1, 5)) == 1


def test_tres_disenos_distintos():
    import pin
    a = [pin.crear("Closet Organization Ideas", _foto(), "Hogariva", "hogariva.shop", 0, z) for z in range(pin.DISENOS)]
    assert len(set(a)) == 3 and all(a)


def test_pin_llena_con_la_foto_y_no_corta_las_de_fondo_blanco():
    import pin
    from PIL import Image
    a = Image.open(io.BytesIO(pin.crear("Closet Organization Ideas", _foto(), "Hogariva", "hogariva.shop")))
    assert a.size == (1000, 1500) and abs(a.getpixel((3, 800))[0] - 180) < 6  # la foto llega al borde
    f = io.BytesIO()
    im = Image.new("RGB", (900, 900), "white")
    im.paste((10, 10, 10), (0 + 40, 300, 860, 600))
    im.save(f, "JPEG")
    b = Image.open(io.BytesIO(pin.crear("Bookshelf Ideas", f.getvalue(), "Hogariva", "hogariva.shop")))
    assert b.getpixel((5, 800))[0] > 240 and pin.crear("x", _foto(400), "H", "h") is None
