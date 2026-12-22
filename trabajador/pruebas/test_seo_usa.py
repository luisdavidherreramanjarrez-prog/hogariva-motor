import os

import pytest

from trabajador import seo_usa as s

HTML = "<p><strong>Adds seating &amp; hidden storage.</strong></p><ul><li>Hidden compartment stores blankets</li><li>" + "x" * 150 + "</li><li>Padded seat</li></ul>"


def test_textos():
    assert s.descripcion(HTML) == "Adds seating & hidden storage. Hidden compartment stores blankets. Padded seat."
    assert s.titulo("200 Gallon Metal Deck Box, Lockable & Waterproof (Gray)") == "200 Gallon Metal Deck Box, Lockable & Waterproof (Gray)"
    assert len(s.titulo("word " * 30)) <= 60


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_llena_lo_vacio_y_respeta_lo_de_luis():
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(s.SQL)
    db.execute("DELETE FROM bm.seo_usa")
    p = {"id": "P", "handle": "o", "title": "Ottoman", "descriptionHtml": HTML, "seo": {"title": None, "description": None},
         "media": {"nodes": [{"id": "M1", "alt": ""}, {"id": "M2", "alt": "mine"}, {}]}, "metafields": {"nodes": [{"key": "mercado", "value": "US"}]}}

    def gql(tok, q, v):
        if "productUpdate" in q:
            p["seo"].update(v["p"]["seo"])
            return {"productUpdate": {"userErrors": []}}
        if "fileUpdate" in q:
            for f in v["f"]:
                next(m for m in p["media"]["nodes"] if m.get("id") == f["id"])["alt"] = f["alt"]
            return {"fileUpdate": {"userErrors": []}}
        return {"products": {"nodes": [p], "pageInfo": {"hasNextPage": False}}}
    assert s.correr(db, gql, "t") == {"seo": 1, "fotos": 1, "errores": 0}
    assert p["media"]["nodes"][0]["alt"] == "Ottoman" and p["media"]["nodes"][1]["alt"] == "mine"
    assert s.correr(db, gql, "t") == {"seo": 0, "fotos": 0, "errores": 0}
    p["descriptionHtml"] = "<p><strong>New text.</strong></p>"  # se corrigió la página → el SEO la sigue
    s.correr(db, gql, "t")
    assert p["seo"]["description"] == "New text."
    p["seo"]["description"] = "Lo escribió Luis"
    p["descriptionHtml"] = "<p><strong>Other.</strong></p>"
    s.correr(db, gql, "t")
    assert p["seo"]["description"] == "Lo escribió Luis"
