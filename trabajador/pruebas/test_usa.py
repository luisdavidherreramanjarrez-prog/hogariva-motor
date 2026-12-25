"""18-dic: sistema de Estados Unidos (tienda en inglés + 8 reels al día en cuentas A y B)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor")); sys.path.insert(0, str(RAIZ / "contenido"))

from trabajador import usa  # noqa: E402


def test_precios_de_la_orden_2():
    """Buy 1 deja 25, Buy 2 deja 20 en total, Buy 3 = 3 veces el Buy 1. El precio de otras tiendas no mueve nada."""
    for costo, envio, arancel in ((5, 4, 0), (26.4, 0, 0), (41, 0, 6), (250, 30, 0)):
        pv = {"costo": costo, "envio": envio, "arancel": arancel, "venta": 999}
        pr = usa.precios3(pv, 500)
        assert 25 <= pr["g1"] < 26 and 20 <= pr["g2"] < 21 and pr["buy3"] == round(3 * pr["buy1"], 2) and pr["buy2"] < 2 * pr["buy1"]
    p1, p2, antes, g1, g2 = usa.precios({"costo": 26.4, "envio": 0}, 0)
    assert (p1, p2) == (55.99, 79.99) and antes == 111.98


def test_entrega_honesta():
    assert "US warehouse" in usa.entrega({"origen": "US", "dias_max": 5})
    t = usa.entrega({"origen": "CN", "dias_max": 12})
    assert "12 business days" in t and "duties" in t


def test_armar_producto_en_ingles(monkeypatch):
    monkeypatch.setattr(usa, "textos_en", lambda t: {"title": "Sink Caddy Organizer", "hook": "No more mess.",
                                                     "bullets": ["Fits any sink"], "cover": "Sink hack"})
    monkeypatch.setattr(usa, "fotos", lambda pv, img: ["https://x/1.jpg"])
    monkeypatch.setattr(usa, "revisar_coherencia", lambda r, pv, tx, imgs: (imgs, ""))
    a, motivo = usa.armar({"producto": "Organizador", "titulo": "Sink caddy", "precio": 14.99, "img": "i",
                           "proveedor": {"ok": True, "fuente": "CJ", "pid": "P1", "origen": "US", "costo": 5, "envio": 4,
                                         "dias_max": 5, "link": "https://cj/p"}})
    e = a["entrada"]
    assert e["title"] == "Sink Caddy Organizer" and "US warehouse" in e["descriptionHtml"]
    nombres = [v["optionValues"][0]["name"] for v in e["variants"]]
    assert nombres[0] == "Buy 1" and "BEST DEAL" in nombres[1] and nombres[2].startswith("Buy 3")
    pr = a["precios"]
    assert pr["ganancia1"] >= 20 and pr["buy2"] / 2 < pr["buy1"] and pr["buy3"] / 3 > pr["buy2"] / 2
    assert e["variants"][1]["compareAtPrice"] == f"{2 * pr['buy1']:.2f}"
    assert usa.armar({"producto": "x", "proveedor": {"ok": False}})[0] is None


def test_turno_solo_en_los_horarios():
    from zoneinfo import ZoneInfo
    z = ZoneInfo(usa.ET)
    assert usa.turno(dt.datetime(2026, 12, 21, 11, 10, tzinfo=z)) == "2026-12-21:11"
    assert usa.turno(dt.datetime(2026, 12, 21, 11, 50, tzinfo=z)) is None and usa.turno(dt.datetime(2026, 12, 21, 8, 10, tzinfo=z)) is None
    assert usa.turno(dt.datetime(2026, 12, 21, 9, 5, tzinfo=z)) is None


def test_cuenta_usa_por_variable(monkeypatch):
    import publicar
    monkeypatch.setenv("USA_CUENTA_B", "facebook:123")
    assert publicar.cuenta_usa("B") == ("facebook", "123")
    monkeypatch.delenv("ZERNIO_KEY", raising=False)
    monkeypatch.delenv("USA_CUENTA_A", raising=False)
    assert publicar.cuenta_usa("A") is None


def test_textos_en_de_respaldo(monkeypatch):
    import preparar
    import ia
    monkeypatch.setattr(ia, "texto", lambda *a, **k: None)
    t = preparar.escribir_textos_en({"titulo": "Sink Caddy Organizer", "portada": "Sink hack"})
    assert t["portada"] == "Sink hack" and "link in bio" in t["cta"] and t["hashtags"][0].startswith("#")


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_publicar_turno_reparte_a_y_b_sin_repetir(monkeypatch):
    from zoneinfo import ZoneInfo
    import publicar as pub
    import psycopg
    from trabajador import cola, ensayo_usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    monkeypatch.setattr(usa, "conectar", lambda: db)
    monkeypatch.setattr(cola, "conectar", lambda: db)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM tareas WHERE tipo='preparar_video'")
    cal = [{"cuenta": "A", "producto": "P1", "url": "https://t/@a/video/1", "vende": True},
           {"cuenta": "B", "producto": "P2", "url": "https://t/@b/video/2"},
           {"cuenta": "A", "producto": "P2", "url": "https://t/@a/video/3"}]
    monkeypatch.setattr(ensayo_usa, "leer_todo", lambda db=None: {"__calendarios__": cal})
    for p in ("P1", "P2"):
        db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s)",
                   (p, p.lower(), f"https://hogariva.shop/products/{p.lower()}", f"Title {p}", json.dumps({"cover": "x"})))
    monkeypatch.setattr(pub, "cuenta_usa", lambda letra, sesion=None: ("instagram", "id" + letra))
    t = dt.datetime(2026, 12, 21, 11, 5, tzinfo=ZoneInfo(usa.ET))
    from trabajador import video_igual
    monkeypatch.setattr(video_igual, "vigente", lambda *a, **k: True)
    assert usa.publicar(t)["nota"] == "no hay videos comprobados del producto exacto"  # 23-dic: sin comprobar no sale
    db.execute("UPDATE bm.usa_videos SET igual='si'")
    monkeypatch.setattr(video_igual, "vigente", lambda *a, **k: False)
    assert usa.publicar(t)["nota"] == "no hay videos comprobados del producto exacto"  # la página cambió: tampoco
    monkeypatch.setattr(video_igual, "vigente", lambda *a, **k: True)
    # 21-dic: una sola fila con los videos de A y B; cada video va a Instagram y Facebook
    r = usa.publicar(t)
    assert r["nota"] == "Title P1 → Instagram + Facebook"
    assert usa.publicar(t)["nota"] == "nada que hacer"  # la misma franja no se repite
    tareas = db.execute("SELECT datos FROM tareas WHERE tipo='preparar_video'").fetchall()
    d0 = [(d if isinstance(d, dict) else json.loads(d)) for (d,) in tareas]
    assert len(d0) == 1 and d0[0]["usa"] and d0[0]["cuenta"] == "AB"
    assert usa.publicar(t.replace(hour=14))["nota"].startswith("Title P2")  # el de la cuenta B no se perdió
    assert usa.publicar(t.replace(hour=19))["nota"].startswith("Title P2")
    assert usa.publicar(t.replace(day=22))["nota"] == "no hay videos comprobados del producto exacto"
    assert db.execute("SELECT count(*) FROM bm.usa_videos").fetchone()[0] == 3


def test_un_producto_caro_entra_con_su_ahorro_real(monkeypatch):
    monkeypatch.setattr(usa, "textos_en", lambda t: {"title": "Deck Box", "hook": "", "bullets": [], "cover": "x"})
    monkeypatch.setattr(usa, "fotos", lambda pv, img: ["https://x/1.jpg"])
    monkeypatch.setattr(usa, "revisar_coherencia", lambda r, pv, tx, imgs: (imgs, ""))
    a, _ = usa.armar({"producto": "Caja", "titulo": "Deck box", "precio": 0, "img": "i",
                      "proveedor": {"ok": True, "fuente": "CJ", "pid": "P2", "origen": "US", "costo": 250, "envio": 30}})
    vs, pr = a["entrada"]["variants"], a["precios"]
    ahorro = round(100 * (1 - pr["buy2"] / (2 * pr["buy1"])))
    assert f"save {ahorro}%" in vs[1]["optionValues"][0]["name"] and 0 < ahorro < 20
    assert vs[2]["optionValues"][0]["name"] == "Buy 3" and "compareAtPrice" not in vs[2]      # sin descuento no se tacha nada
    assert "barely" not in a["entrada"]["descriptionHtml"]


def test_cuenta_usa_nunca_cae_en_la_cuenta_vieja(monkeypatch):
    """21-dic: sin USA_CUENTA_A no se publica, aunque Zernio tenga un Instagram conectado (era la cuenta vieja)."""
    import publicar
    import zernio
    monkeypatch.delenv("USA_CUENTA_A", raising=False)
    monkeypatch.setenv("ZERNIO_KEY", "k")
    monkeypatch.setattr(zernio, "cuentas", lambda s=None: {"instagram": "viejo"})
    monkeypatch.setattr(zernio, "lista_cuentas", lambda s=None: [{"red": "instagram", "id": "viejo", "usuario": "hogariva.co", "nombre": ""},
                                                                {"red": "instagram", "id": "nuevo", "usuario": "hogariva.us", "nombre": ""}])
    assert publicar.cuenta_usa("A") is None
    monkeypatch.setenv("USA_CUENTA_A", "instagram:@Hogariva.US")
    assert publicar.cuenta_usa("A") == ("instagram", "nuevo")
    monkeypatch.setenv("USA_CUENTA_A", "instagram:@otra")
    assert publicar.cuenta_usa("A") is None


def test_textos_en_marcan_eeuu(monkeypatch):
    """21-dic: el caption deja claro que es para EE. UU. (envío solo allá) y los hashtags son de cuentas americanas."""
    import ia
    import preparar
    monkeypatch.setattr(ia, "texto", lambda p, json_mode=True: {"portada": "No more mess", "descripcion": "My pantry finally makes sense.",
                                                              "hashtags": ["pantryorganization", "#momhacks", "#home hacks!"]})
    import datetime as _dt
    t = preparar.escribir_textos_en({"titulo": "Pantry Bins"}, hoy=_dt.date(2026, 12, 21))
    assert t["descripcion"].endswith("Free shipping in the US 🇺🇸")
    # 21-dic: 1 de la temporada en EE. UU. + 2 de la IA + 1 que rota por producto + la marca
    assert t["hashtags"][:3] == ["#holidayhome", "#pantryorganization", "#momhacks"] and t["hashtags"][-1] == "#hogariva"
    assert 4 <= len(t["hashtags"]) <= 5 and all(h in t["hashtags"] for h in ["#holidayhome", "#hogariva"])


def test_temporada_eeuu():
    import datetime as _dt
    import preparar
    assert "Thanksgiving" in preparar.momento_us(_dt.date(2027, 11, 10))[0]
    assert preparar.momento_us(_dt.date(2027, 1, 5))[1][0] == "#newyearreset"
    assert preparar.momento_us(_dt.date(2027, 4, 2))[1][0] == "#springcleaning"


def test_ciudad_y_cancion_en_instagram(monkeypatch):
    import publicar
    import zernio
    monkeypatch.setenv("USA_LUGARES", "Houston, TX=111;Dallas, TX=222;malo")
    assert publicar.lugares_usa() == [("Houston, TX", "111"), ("Dallas, TX", "222")]
    monkeypatch.setattr(zernio, "audios_tendencia", lambda c, s=None: [{"audioId": "A1"}, {"audioId": "A2"}])
    e = publicar.alcance_usa("instagram", "c", "video-1")
    assert e["lugar"] in ("111", "222") and e["audio"] in ("A1", "A2") and e == publicar.alcance_usa("instagram", "c", "video-1")
    cuerpos = []

    class R:
        status_code, content = 200, b"x"

        def __init__(self, b):
            self.b = b

        def json(self):
            return {"post": {"id": "p1"}}

    class S:
        def request(self, metodo, url, headers=None, timeout=None, json=None, **k):
            cuerpos.append(json)
            return R(json)
    zernio.publicar("instagram", "c", "https://v/reel.mp4", "hola", sesion=S(), lugar="111", audio="A1")
    op = cuerpos[-1]["platforms"][0]["platformOptions"]
    assert op["locationId"] == "111" and op["audioConfiguration"]["audioId"] == "A1" and op["audioConfiguration"]["audioVolume"] == 20
    zernio.publicar("instagram", "c", "https://v/reel.mp4", "hola", historia=True, sesion=S(), lugar="111", audio="A1")
    assert "locationId" not in cuerpos[-1]["platforms"][0]["platformOptions"]


def test_parecidas_detecta_repetidos():
    assert usa.parecidas("ffff0000ffff0000", "ffff0000ffff0001")
    assert not usa.parecidas("ffff0000ffff0000", "0000ffff0000ffff")
    assert not usa.parecidas(None, "ffff0000ffff0000")


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_producto_archivado_no_publica(monkeypatch):
    """21-dic: Luis archivó un portarrollos repetido: sus videos ya no salen (llevarían a una página que no existe)."""
    from zoneinfo import ZoneInfo
    import publicar as pub
    import psycopg
    from trabajador import cola, ensayo_usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    monkeypatch.setattr(usa, "conectar", lambda: db)
    monkeypatch.setattr(cola, "conectar", lambda: db)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM tareas WHERE tipo='preparar_video'")
    cal = [{"cuenta": "A", "producto": "P1", "url": "https://t/@a/video/1"}, {"cuenta": "B", "producto": "P2", "url": "https://t/@b/video/2"}]
    monkeypatch.setattr(ensayo_usa, "leer_todo", lambda db=None: {"__calendarios__": cal})
    for p in ("P1", "P2"):
        db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s)",
                   (p, p.lower(), f"https://hogariva.shop/products/{p.lower()}", f"Title {p}", json.dumps({"cover": "x"})))
    monkeypatch.setattr(pub, "cuenta_usa", lambda letra, sesion=None: ("instagram", "id" + letra))
    monkeypatch.setattr(usa, "activos", lambda tok=None: {"p2"})
    t = dt.datetime(2026, 12, 21, 11, 5, tzinfo=ZoneInfo(usa.ET))
    from trabajador import video_igual
    monkeypatch.setattr(video_igual, "vigente", lambda *a, **k: True)
    usa.cargar(db)
    db.execute("UPDATE bm.usa_videos SET igual='si'")
    assert usa.publicar(t)["nota"].startswith("Title P2")
    assert usa.publicar(t.replace(hour=14))["nota"] == "no hay videos comprobados del producto exacto"
    monkeypatch.setattr(usa, "activos", lambda tok=None: {"p1", "p2"})  # lo reactivó
    assert usa.publicar(t.replace(hour=19))["nota"].startswith("Title P1")


def test_publicado_en_cuenta_vieja_se_republica(tmp_path, monkeypatch):
    """21-dic: el reel que salió en la cuenta vieja (sin 'cuenta' anotada) se vuelve a publicar en la nueva, una vez."""
    import publicar
    import zernio
    c = tmp_path / "rack-123456"
    c.mkdir()
    (c / "manifiesto.json").write_text(json.dumps({"publicaciones": {"usa_A": {"estado": "publicado", "red": "instagram", "id": "viejo"}}}))
    (c / "textos.json").write_text(json.dumps({"descripcion": "x", "cta": "y", "hashtags": []}))
    monkeypatch.setenv("USA_CUENTA_A", "instagram:NUEVA")
    monkeypatch.setattr(publicar, "_config", lambda: {"MEDIOS_URL": "https://m"})
    llamadas = []
    monkeypatch.setattr(zernio, "publicar", lambda *a, **k: llamadas.append(a[1] + (":h" if k.get("historia") else "")) or {"id": "p1"})
    pubs = publicar.publicar_usa(c, "A")
    assert llamadas == ["NUEVA", "NUEVA:h"] and pubs["usa_A"]["cuenta"] == "NUEVA" and pubs["historial"][0]["id"] == "viejo"
    assert pubs["usa_A_historia"]["estado"] == "publicado"  # 21-dic: el video también como historia
    publicar.publicar_usa(c, "A")
    assert llamadas == ["NUEVA", "NUEVA:h"]  # ya no se repite (ni el reel ni la historia)


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_rehacer_cuenta_vieja_vuelve_a_la_fila():
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos")
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, estado, franja) VALUES "
               "(0,'A','P','https://t/v/1','en_cola','2026-12-21:08:A'), (1,'B','P','https://t/v/2','en_cola','2026-12-21:11')")
    assert len(usa.rehacer_cuenta_vieja(db)) == 1
    assert db.execute("SELECT video, estado FROM bm.usa_videos ORDER BY orden").fetchall() == [
        ("https://t/v/1", "pendiente"), ("https://t/v/2", "en_cola")]
    # 24-dic: un video apartado a ojo no sale, y no se borra
    db.execute("INSERT INTO bm.usa_videos (orden, producto, video) VALUES (2, 'P', %s)", (usa.APARTADOS[0],))
    usa.cargar(db)
    assert db.execute("SELECT estado FROM bm.usa_videos WHERE video=%s", (usa.APARTADOS[0],)).fetchone()[0] == "descartado"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_repetido_une_y_sus_videos_no_desordenan_el_calendario():
    """21-dic (Luis): 'no desordenemos el calendario: sus videos pasan al otro porque es el mismo producto'."""
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM bm.usa_alias")
    db.execute("INSERT INTO bm.usa_productos (producto, handle, datos) VALUES ('Guante','guante','{}'), ('Guante 2','guante-2','{}')")
    for i, prod in enumerate(["Guante", "Guante 2", "Guante", "Guante 2"], 1):
        db.execute("INSERT INTO bm.usa_videos (orden, producto, video) VALUES (%s,%s,%s)", (i, prod, f"https://t/v/{i}"))
    llamadas = []
    gql = lambda tok, q, v: llamadas.append(v) or {"productByIdentifier": {"id": "P2"}, "productUpdate": {"userErrors": []}}
    assert usa.unir(db, "Guante 2", "Guante", gql=gql, tok="t") == 2
    assert {"p": {"id": "P2", "status": "DRAFT"}} in llamadas
    assert [r for r in db.execute("SELECT orden, producto FROM bm.usa_videos ORDER BY orden").fetchall()] == \
        [(1, "Guante"), (2, "Guante"), (3, "Guante"), (4, "Guante")]
    # lo que llegue después con el nombre repetido también va al que queda
    db.execute("INSERT INTO bm.usa_videos (orden, producto, video) VALUES (5, 'Guante 2', 'https://t/v/5')")
    usa.fusionar(db)
    assert db.execute("SELECT producto FROM bm.usa_videos WHERE orden = 5").fetchone()[0] == "Guante"
    # 24-dic (Luis): otro producto validado con el mismo video es un repetido: sus videos van al de la tienda y el juez los mira de nuevo
    db.execute("UPDATE bm.usa_videos SET igual='si', igual_firma='f' WHERE orden IN (1, 5)")
    r = {"producto": "Guante 3", "videos": [{"url": "https://t/v/1", "igual": "si"}, {"url": "https://t/v/6", "igual": "si"}]}
    assert usa.del_mismo_video(db, r, ["Otro", "Guante"]) == 1
    assert usa.del_mismo_video(db, {**r, "videos": [{"url": "https://t/v/1", "igual": "no"}]}, ["Otro", "Guante"]) is None
    db.execute("INSERT INTO bm.usa_videos (orden, producto, video, igual, igual_firma) VALUES (6, 'Guante 3', 'https://t/v/6', 'si', 'x')")
    usa.unir(db, "Guante 3", "Guante")
    assert db.execute("SELECT orden, producto, igual FROM bm.usa_videos WHERE orden >= 5 ORDER BY orden").fetchall() == [(5, "Guante", "si"), (6, "Guante", None)]


def test_palabra_unica_por_producto():
    from trabajador import usa
    titulos = ["Toilet Brush Set with Disposable Refill Pads", "Rotating Floor Scrub Brush with Squeegee", "Mesh Shoe Washing Bag for Laundry Machines",
               "Durable Spin Mop & Bucket Set with Wringer", "Wall-Mounted Metal Paper Towel Holder", "Foldable Storage Ottoman Bench",
               "200 Gallon Metal Deck Box, Lockable & Waterproof (Gray)", "8-Cube Narrow Bookshelf, 71 in Tall",
               "4-Tier Rolling Storage Cart with Wheels, Khaki", "5-Drawer Fabric Dresser with Wood-Look Top", "Artificial Olive Tree, 5 ft Tall",
               "Pure Cotton Woven 3-Tier Over-the-Door Basket", "Expandable Closet Shelf, No Drilling (15-23 in)",
               "Press-Down Dish Soap Dispenser with Sponge Tray", "Pet Hair Remover Glove", "Rolling Cart", "Rolling Cart"]
    ws = []
    for t in titulos:
        ws.append(usa.elegir_palabra(t, ws))
    print(ws)
    assert ws[:15] == ["RESTROOM", "GROUT", "SNEAKERS", "MOP", "TOWELS", "OTTOMAN", "BACKYARD", "SHELFIE", "PANTRY", "DRESSER", "FAUX",
                       "ENTRYWAY", "CLOSET", "SUDS", "FURBABY"]
    assert len(set(ws)) == len(ws) and not {"LINK", "INFO", "PRICE"} & set(ws)


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_la_palabra_no_cambia_aunque_cambie_el_titulo():
    import psycopg
    from trabajador import usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_productos")
    db.execute("INSERT INTO bm.usa_productos (producto, handle, titulo, datos) VALUES ('a','a','Rolling Cart','{}'), ('b','b','Cart Organizer','{}')")
    uno = usa.asignar_palabras(db)
    assert len(set(uno.values())) == 2
    db.execute("UPDATE bm.usa_productos SET titulo='Kitchen Trolley'")
    assert usa.asignar_palabras(db) == uno
    db.execute("DELETE FROM bm.usa_productos")


def test_palabras_que_ya_traian_los_videos(tmp_path):
    from trabajador import usa
    for i, (w, h) in enumerate([("SHELF", "a"), ("LINK", "a"), ("PANTRY", "a"), ("CUTE", "a"), ("CUTE", "b"), ("BLOOM", "b")]):
        (tmp_path / str(i)).mkdir()
        (tmp_path / str(i) / "textos.json").write_text(json.dumps({"palabra": w, "link": f"https://hogariva.shop/products/{h}?utm=1"}))
    assert usa.palabras_de_videos(tmp_path, {"PANTRY"}) == {"a": ["SHELF"], "b": ["BLOOM"]}


def test_la_pagina_dice_que_talla_y_color_se_manda(monkeypatch):
    m = lambda v: usa.modelo_en({"variante": v})
    assert m("White 900g Queen") == "White 900g Queen" and m("40cm60cm") == "40 x 60 cm (15.7 x 23.6 in)" and m("40CM*50CM") == "40 x 50 cm (15.7 x 19.7 in)"
    assert m("") == m("as shown") == m("2pcs CJCJ27404400002") == ""
    monkeypatch.setattr(usa, "textos_en", lambda t: {"title": "Quilted Mattress Topper", "hook": "", "bullets": [], "cover": "x", "model": "450G, 900G, 1200GSM"})
    monkeypatch.setattr(usa, "fotos", lambda pv, img: ["https://x/1.jpg"])
    monkeypatch.setattr(usa, "revisar_coherencia", lambda r, pv, tx, imgs: (imgs, ""))
    a, _ = usa.armar({"producto": "t", "titulo": "t", "img": "i", "proveedor": {"ok": True, "fuente": "CJ", "pid": "P", "origen": "US", "costo": 46.77, "envio": 0, "variante": "White 900g Queen"}})
    e = a["entrada"]
    assert e["title"] == "Quilted Mattress Topper, White 900g Queen" and "White 900g Queen" in e["descriptionHtml"] and "1200GSM" not in e["descriptionHtml"]
