"""21-dic: coherencia del catálogo (Luis: 'que todo genere confianza y mantenga firmemente la coherencia')."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import coherencia as coh  # noqa: E402


def test_fotos_solo_las_del_mismo_producto():
    urls = ["u1", "u2", "u3", "u4"]
    ver = lambda p, b, **k: {"fotos": [{"n": 1, "ok": True}, {"n": 2, "ok": False, "por_que": "collage of other items"},
                                       {"n": 3, "ok": False, "por_que": "3PCS pack"}, {"n": 4, "ok": True}]}
    buenas, malas = coh.revisar_fotos(urls, "ref", "Pet Hair Remover Glove", ver=ver, bajar=lambda u: b"x")
    assert buenas == ["u1", "u4"] and [u for u, _ in malas] == ["u2", "u3"]


def test_fotos_sin_ia_queda_solo_la_principal():
    buenas, malas = coh.revisar_fotos(["u1", "u2"], "ref", "x", ver=lambda *a, **k: None, bajar=lambda u: b"x")
    assert buenas == ["u1"] and len(malas) == 1


def test_producto_repuesto_no_es_coherente():
    texto = lambda p, json_mode=True: {"coherente": False, "motivo": "el proveedor manda un engranaje, no el set"}
    r = coh.revisar_producto("Durable Spin Mop & Bucket Set", "61-inch handle, wringer, 3 pads",
                             "1 engranaje de repuesto compatible con cubos giratorios", texto=texto)
    assert r["coherente"] is False and "engranaje" in r["motivo"]
    assert coh.revisar_producto("x", "y", "z", texto=lambda *a, **k: None)["coherente"] is None


def test_promesas():
    html = "<p>🚚 Ships from a US warehouse · Estimated delivery: 7 business days or less.</p>"
    v = [("Buy 1", "20.00", None), ("Buy 2 · BEST DEAL (save 25%)", "30.00", "40.00"), ("Buy 3", "50.00", "55.00")]
    ps = coh.promesas(html, "CN", v)
    assert any("bodega en EE. UU." in p for p in ps) and any("Buy 3" in p for p in ps)
    assert coh.promesas(html, "US", [("Buy 1", "20", None), ("Buy 2", "30", "40.00"), ("Buy 3", "45", "60.00")]) == []
    assert any("ahorra menos" in p for p in coh.promesas(html, "US", [("Buy 1", "20", None), ("Buy 2", "40", "40")]))


def test_armar_no_sube_si_el_proveedor_no_coincide(monkeypatch):
    from trabajador import usa as _u
    monkeypatch.setattr(_u, "MIN_FOTOS", 1)
    monkeypatch.setattr(coh, "sin_repetidas", lambda urls: urls)
    from trabajador import usa
    monkeypatch.setattr(usa, "textos_en", lambda t: {"title": "Spin Mop Set", "hook": "", "bullets": [], "cover": "x"})
    monkeypatch.setattr(usa, "fotos", lambda pv, img: ["https://x/1.jpg", "https://x/2.jpg"])
    monkeypatch.setattr(coh, "revisar_fotos", lambda urls, ref, t, **k: (urls[:1], [(urls[1], "otro")]))
    monkeypatch.setattr(coh, "_imagen", lambda u: b"x")
    monkeypatch.setattr(coh, "revisar_producto", lambda *a, **k: {"coherente": False, "motivo": "es un engranaje"})
    a, motivo = usa.armar({"producto": "Mopa", "titulo": "Spin mop", "precio": 31.99, "img": "i",
                           "proveedor": {"ok": True, "fuente": "CJ", "pid": "P", "origen": "US", "costo": 5, "envio": 4,
                                         "nombre_cj": "Mop gear"}})
    assert a is None and "engranaje" in motivo
    monkeypatch.setattr(coh, "revisar_producto", lambda *a, **k: {"coherente": True, "motivo": ""})
    a, _ = usa.armar({"producto": "Mopa", "titulo": "Spin mop", "precio": 31.99, "img": "i",
                      "proveedor": {"ok": True, "fuente": "CJ", "pid": "P", "origen": "US", "costo": 5, "envio": 4}})
    assert [f["originalSource"] for f in a["entrada"]["files"]] == ["https://x/1.jpg"]  # la foto mala no entra


class _Coh:
    revisar_fotos = staticmethod(lambda urls, ref, t: ([u for u in urls if "malo" not in u], [(u, "otro producto") for u in urls if "malo" in u]))
    proveedor_desde_metacampos = staticmethod(coh.proveedor_desde_metacampos)
    resumen_promesa = staticmethod(coh.resumen_promesa)
    promesas = staticmethod(coh.promesas)
    revisar_producto = staticmethod(lambda t, prom, prov: {"coherente": "engranaje" not in prov, "motivo": "es un repuesto"})


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_supervisor_avisa_una_vez_y_resuelve_solo():
    import psycopg
    from trabajador import supervisor_catalogo as sc
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(sc.SQL)
    db.execute("DELETE FROM bm.supervision")
    tienda = {"ps": [
        {"id": "1", "handle": "mop", "title": "Spin Mop Set", "descriptionHtml": "<p>🚚 Ships from a US warehouse</p>",
         "onlineStoreUrl": None, "media": {"nodes": [{"image": {"url": "https://f/mop.jpg"}}]},
         "variants": {"nodes": [{"title": "Buy 1", "price": "31.99", "compareAtPrice": None}]},
         "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "origen_envio", "value": "CN"},
                                  {"key": "incluye", "value": "1 engranaje de repuesto"}]}},
        {"id": "2", "handle": "glove", "title": "Pet Glove", "descriptionHtml": "", "onlineStoreUrl": None,
         "media": {"nodes": [{"image": {"url": "https://f/g1.jpg"}}, {"image": {"url": "https://f/malo.jpg"}}]},
         "variants": {"nodes": []}, "metafields": {"nodes": [{"key": "mercado", "value": "US"}]}}]}
    gql = lambda tok, q, v: {"data": {"products": {"nodes": tienda["ps"], "pageInfo": {"hasNextPage": False}}}}
    avisos = []
    r = sc.correr(db, gql=gql, tok="t", enviar=avisos.append, coh=_Coh, huella=lambda u: None, parecidas=lambda a, b: False)
    assert r["nuevos"] == 3 and len(avisos) == 1  # proveedor + promesa (bodega) del mop, foto del guante
    assert "engranaje" not in avisos[0] or "repuesto" in avisos[0]
    sc.correr(db, gql=gql, tok="t", enviar=avisos.append, coh=_Coh, huella=lambda u: None, parecidas=lambda a, b: False)
    assert len(avisos) == 1  # lo mismo no se vuelve a avisar
    tienda["ps"] = tienda["ps"][1:]  # el mop se corrigió (ya no está activo)
    tienda["ps"][0]["media"]["nodes"] = tienda["ps"][0]["media"]["nodes"][:1]  # y se quitó la foto mala
    sc.correr(db, gql=gql, tok="t", enviar=avisos.append, coh=_Coh, huella=lambda u: None, parecidas=lambda a, b: False)
    assert sc.abiertos(db) == []


def test_modelo_exacto_del_proveedor(monkeypatch):
    from trabajador import usa as _u
    monkeypatch.setattr(_u, "MIN_FOTOS", 1)
    monkeypatch.setattr(coh, "sin_repetidas", lambda urls: urls)
    """21-dic: el carrito tenía 11 modelos en el proveedor y la página no decía cuál llega."""
    from trabajador import ensayo_usa as eu, usa
    v = eu._variante({"vid": "V4", "variantNameEn": "Large 4layer universal wheel Shallow khaki", "variantImage": "https://v/4.jpg"})
    assert v == {"vid": "V4", "variante": "Large 4layer universal wheel Shallow khaki", "variante_img": "https://v/4.jpg"}
    pedidos = {}
    monkeypatch.setattr(usa, "textos_en", lambda t: pedidos.setdefault("t", t) and {"title": "4-Tier Rolling Cart", "hook": "",
                        "bullets": [], "cover": "x", "model": "4 tiers with wheels, khaki"})
    monkeypatch.setattr(usa, "fotos", lambda pv, img: [pv["variante_img"], "https://x/2.jpg"])
    def fotos_mod(urls, ref, t, modelo=""):
        pedidos["ref"], pedidos["modelo"] = ref, modelo
        return urls, []
    monkeypatch.setattr(coh, "revisar_fotos", fotos_mod)
    monkeypatch.setattr(coh, "_imagen", lambda u: b"x")
    monkeypatch.setattr(coh, "revisar_producto", lambda *a, **k: {"coherente": True, "motivo": ""})
    a, _ = usa.armar({"producto": "Carrito", "titulo": "Rolling cart", "precio": 70, "img": "i",
                      "proveedor": {"ok": True, "fuente": "CJ", "pid": "P", "origen": "CN", "costo": 4, "envio": 18, **v}})
    e = a["entrada"]
    assert "model: Large 4layer" in pedidos["t"] and pedidos["ref"] == "https://v/4.jpg" and pedidos["modelo"].startswith("Large 4layer")
    assert "What you get: 1 unit, 4 tiers with wheels, khaki." in e["descriptionHtml"]
    mf = {m["key"]: m["value"] for m in e["metafields"]}
    assert mf["variante"].startswith("Large 4layer") and mf["cj_vid"] == "V4"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_supervisor_proactivo_arregla_solo():
    """21-dic (Luis): 'en vez de avisarme solamente, que también solucione'."""
    import psycopg
    from trabajador import supervisor_catalogo as sc
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(sc.SQL)
    db.execute("DELETE FROM bm.supervision")
    ps = [{"id": "P9", "handle": "tree", "title": "Olive Tree", "descriptionHtml": "", "onlineStoreUrl": None,
           "media": {"nodes": [{"id": f"M{i}", "image": {"url": f"https://f/{'malo' if i == 3 else 'ok'}{i}.jpg"}} for i in range(1, 5)]},
           "variants": {"nodes": []},
           "metafields": {"nodes": [{"key": "mercado", "value": "US"}, {"key": "incluye", "value": "1 engranaje"}]}}]
    muts = []

    def gql(tok, q, v):
        if "fileUpdate" in q:
            muts.append(v["f"])
            return {"fileUpdate": {"userErrors": []}}
        return {"data": {"products": {"nodes": ps, "pageInfo": {"hasNextPage": False}}}}
    avisos = []
    r = sc.correr(db, gql=gql, tok="t", enviar=avisos.append, coh=_Coh, huella=lambda u: None, parecidas=lambda a, b: False,
                  reemplazar=lambda pid, pq: ("• Olive Tree: lo SOLUCIONÉ: cambié a AliExpress", True))
    assert muts == [[{"id": "M3", "referencesToRemove": ["P9"]}]]
    assert r["arreglados"] == 2 and r["nuevos"] == 0 and "lo que arreglé solo" in avisos[0]
    assert sc.abiertos(db) == []


def test_supervisor_detecta_pagina_entera_de_otra_cosa():
    """El trapeador: todas las fotos eran del engranaje; con la foto de los videos como referencia se detecta."""
    from trabajador import supervisor_catalogo as sc

    class C(_Coh):
        revisar_fotos = staticmethod(lambda urls, ref, t: ([], [(u, "es un engranaje") for u in urls]))
        sin_repetidas = staticmethod(lambda urls: urls)
    p = {"titulo": "Spin Mop Set", "html": "", "fotos": ["https://f/g1.jpg", "https://f/g2.jpg"], "variantes": [],
         "mf": {"incluye": "un trapeador con balde"}, "ref": "https://tiktok/mop.jpg"}
    probs = sc.revisar(p, C)
    assert any(a == "proveedor" and "NINGUNA foto" in pq for a, pq, _ in probs) and p["toda_mal"]
    assert sc.quitar_fotos(None, None, {**p, "_malas": p["fotos"], "media": {}}) == 0  # no deja la página sin fotos


def test_minimo_de_fotos_para_entrar(monkeypatch):
    """21-dic (Luis): 'por qué solo dos imágenes' → con menos de 3 fotos buenas del modelo exacto no entra."""
    from trabajador import usa
    monkeypatch.setattr(coh, "revisar_fotos", lambda urls, ref, t, **k: (urls[:2], []))
    monkeypatch.setattr(coh, "sin_repetidas", lambda urls: urls)
    buenas, motivo = usa.revisar_coherencia({"img": "i", "titulo": "Cart"}, {}, {"title": "Cart"}, ["a", "b", "c"])
    assert buenas == [] and "solo 2 foto" in motivo


def test_supervisor_completa_fotos_del_mismo_modelo():
    from trabajador import supervisor_catalogo as sc

    class C(_Coh):
        revisar_fotos = staticmethod(lambda urls, ref, t, **k: ([u for u in urls if "otro" not in u], []))
        sin_repetidas = staticmethod(lambda urls: urls)
    muts = []
    gql = lambda tok, q, v: muts.append(v) or {"productUpdate": {"userErrors": []}}
    p = {"id": "P", "titulo": "4-Tier Cart Khaki", "fotos": ["https://f/1.jpg", "https://f/2.jpg"], "mf": {"variante": "4 layer khaki"}}
    n = sc.completar_fotos(gql, "t", p, C, candidatas=["https://f/2.jpg", "https://s/a.jpg", "https://s/otro.jpg", "https://s/b.jpg"])
    assert n == 2 and [m["originalSource"] for m in muts[0]["m"]] == ["https://s/a.jpg", "https://s/b.jpg"]


def test_descripcion_sin_promesas_sin_respaldo():
    """21-dic (Luis: credibilidad): '35-gallon' cuando era de 200 → se corrige."""
    ver = lambda p, b, max_tokens=0: {"ok": False, "bullets": ["200-gallon capacity", "Lockable lid"], "motivo": "capacidad mal"}
    r = coh.revisar_bullets("Deck Box", ["35-gallon capacity", "Lockable lid"], "200 gallon metal deck box", [b"x"], ver=ver)
    assert r["ok"] is False and r["bullets"][0] == "200-gallon capacity"
    html = "<p>Hi</p><ul>\n<li>35-gallon capacity</li>\n<li>Lockable lid</li>\n</ul><p>🚚 Ships</p>"
    assert coh.bullets_de(html) == ["35-gallon capacity", "Lockable lid"]
    nuevo = coh.cambiar_bullets(html, r["bullets"])
    assert "200-gallon" in nuevo and "35-gallon" not in nuevo and nuevo.endswith("<p>🚚 Ships</p>")
