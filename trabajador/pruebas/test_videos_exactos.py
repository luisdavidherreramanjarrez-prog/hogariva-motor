import os

import pytest

from trabajador import videos_exactos as ve


def test_solo_pasa_el_mismo_producto():
    p = {"titulo": "4-Tier Cart", "fotos": ["mia"], "mf": {}}
    shop = [{"id": str(i), "url": f"u{i}", "img": f"i{i}", "vendidos": i} for i in range(5)]
    r = ve.iguales_en_shop(p, lambda u: u.encode(), lambda f, t: {"en": ["cart"]}, lambda q, reg: shop,
                           lambda a, b, t: ("si", "") if a[0] in (b"i1", b"i3") else ("no", "5 niveles"))
    assert [x["id"] for x in r] == ["3", "1"]  # el más vendido primero
    assert ve.iguales_en_shop(p, lambda u: u.encode(), lambda f, t: {}, lambda q, reg: shop, lambda a, b, t: (None, "sin IA")) == []


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_turno_y_fila():
    import psycopg
    from trabajador import usa, video_igual
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    for q in (usa.SQL, video_igual.SQL, video_igual.SQL_PROV, ve.SQL, "DELETE FROM bm.usa_videos", "DELETE FROM bm.usa_productos", "DELETE FROM bm.proveedor_igual", "DELETE FROM bm.videos_exactos"):
        db.execute(q)
    for x in "abc":
        db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo) VALUES (%s,%s,'u','T')", (x, "h" + x))
        db.execute("INSERT INTO bm.proveedor_igual (handle, firma, igual) VALUES (%s,'f',%s)", ("h" + x, "no" if x == "c" else "si"))
    db.execute("INSERT INTO bm.usa_videos (orden, producto, video, igual) VALUES (1,'a','https://t/1','si')")
    ps = {"h" + x: {"firma": "f", "titulo": "T", "fotos": ["f"], "mf": {"cj_pid": "P", "cj_vid": "V"}} for x in "abc"}
    assert ve.a_quien_le_toca(db, ps) == ("b", "hb")  # el que no tiene ninguno; el "c" no, su proveedor no coincide
    r = {"videos": [{"url": "https://t/2", "ganador": True}, {"url": "https://t/3", "ganador": False, "motivo": "otro color"}]}
    vio = []
    assert ve.buscar_para(db, "b", ps["hb"], lambda u: b"", "foto", lambda p, b: [{"url": "s", "img": "i"}],
                          lambda p, proveedor: vio.append(proveedor["vid"]) or r) == (1, 1)
    assert vio == ["V"]
    assert db.execute("SELECT video, producto, igual FROM bm.usa_videos WHERE producto='b'").fetchall() == [("https://t/2", "b", None)]
    db.execute("UPDATE bm.usa_videos SET igual='si'")
    db.execute("INSERT INTO bm.videos_exactos (handle, firma) VALUES ('ha','f'),('hb','f')")
    assert ve.a_quien_le_toca(db, ps) is None  # recién buscados
    ps["hb"]["firma"] = "otra"
    assert ve.a_quien_le_toca(db, ps) == ("b", "hb")  # cambió el producto: se busca de nuevo
