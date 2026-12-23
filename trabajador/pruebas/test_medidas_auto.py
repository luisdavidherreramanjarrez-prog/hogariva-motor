"""22-dic: medidas y caja automáticas. Datos reales de proveedores (CJ)."""
import json

from trabajador import medidas as m

PUFF = 'Spacious 35-gallon capacity with adjustable divider. Folds down to 4 inches thick. Dimensions: 15”D x 43""W x 15”H'
TORRE = "Color: Grey Overall Dimension:39.5\"Lx 11.75\"W x 21.25\"H - Large Drawer Size:18.25\"W x 11\"D x 8.75\"H Package Includes: 1 x 5-drawer Storage Cabinet Instruction."
LIBRERO = 'Product Dimensions 12" x 9" x 71" Weight Capacity 22 lbs Package Includes 1 x Bookcase 1 x User Guide'
ia = lambda **k: (lambda *a, **kw: {"w": None, "d": None, "h": None, "min": None, "max": None, "espacio": True, "caja": [], **k})


def test_del_texto_solo_lo_escrito():
    assert m.del_texto("Bench", "", PUFF, [], ia(w=43, d=15, h=15)) == ({"w": 43, "d": 15, "h": 15}, [], False)
    assert m.del_texto("Bench", "", PUFF, [], ia(w=43, d=15, h=18))[0] == {}  # la IA se inventó la altura
    assert m.del_texto("Dresser", "", TORRE, [], ia(w=39.5, d=11.75, h=21.25, caja=["1 storage cabinet", "2 lamps", "1 magic wand"])) == \
        ({"w": 39.5, "d": 11.75, "h": 21.25}, ["1 storage cabinet"], False)
    assert m.del_texto("Bench", "", PUFF, [], lambda *a, **k: None)[0] is None and m.del_texto("x", "", "", [], None) == ({}, [], False)
    assert m.del_texto("Glove", "", "Size 24 x 18 cm wide", [], ia(w=9.45, h=7.09, espacio=False))[0] == {}
    assert m.del_texto("Cart", "", "Width 33cm depth 27cm height 99cm", [], ia(w=13, d=10.6, h=39))[0] == {"w": 13, "d": 10.6, "h": 39}
    assert m.del_texto("Shelf", "", "Length 38 to 60cm Width 35 cm", [], ia(min=15, max=23.6, d=13.8))[0] == {"min": 15, "max": 23.6, "d": 13.8}


def test_dudoso_lo_confirman_las_fotos():
    p = {"titulo": "Bookshelf, 71 in Tall", "mf": {}, "fotos": ["a"]}
    v = ia(w=12, d=9, h=71)
    ver = lambda *o: (lambda pr, bl, max_tokens=0, c=[0]: (c.__setitem__(0, c[0] + 1), o[(c[0] - 1) % len(o)])[1])
    b = lambda **k: {"espacio": True, "d": None, **k}
    rv = lambda x: m.revisar(p, (LIBRERO, [], []), v, x, lambda u: b"x")["talla"]
    assert m.del_texto("B", "", LIBRERO, [], v)[2] is True  # sin letras no es seguro cuál es el ancho
    assert rv(ver(b(w=12, d=9, h=71), b(w=12, d=9, h=71))) == {"w": 12, "d": 9, "h": 71}
    assert rv(ver(b(w=12, d=9, h=71), b(w=9, d=12, h=71))) == {}   # las dos lecturas no coinciden
    assert rv(ver(b(w=71, d=9, h=12), b(w=71, d=9, h=12))) == {}   # las fotos dicen otra cosa que el texto
    assert m.revisar(p, (LIBRERO, [], []), v, lambda *a, **k: None, lambda u: b"x") is None  # sin IA: se reintenta
    p["titulo"] = "Bookshelf, 60 in Tall"
    assert rv(ver(b(w=12, d=9, h=71), b(w=12, d=9, h=71))) == {}   # contradice el título
    # medida de la caja de envío: también la confirman las fotos
    assert m.del_texto("B", "", "Size 43\"W x 15\"D x 15\"H", [[43.2, 15.1, 15.1]], ia(w=43, d=15, h=15))[2] is True


def _gql(ps, llamadas, falla=False):
    def f(tok, q, v):
        if "metafieldsSet" in q:
            llamadas.append(v)
            return {"data": {"metafieldsSet": {"userErrors": [{"message": "x"}] if falla else []}, "productUpdate": {"userErrors": []}}}
        return {"data": {"products": {"nodes": [{"id": h, "handle": h, "title": "Bench " + h, "descriptionHtml": ht, "media": {"nodes": []}, "variants": {"nodes": []},
                "metafields": {"nodes": [{"key": k, "value": x} for k, x in {"mercado": "US", **mf}.items()]}} for h, ht, mf in ps], "pageInfo": {"hasNextPage": False}}}}
    return f


def test_pone_una_vez_y_no_toca_lo_hecho_a_mano():
    H = "<ul>\n<li>Soft &amp; padded</li>\n</ul><p>🚚 Ships</p>"
    ps = [("nuevo", H, {"cj_pid": "1", "caja": json.dumps({"si": ["1 × Bench"], "no": []}, ensure_ascii=False)}), ("visto", H, {"cj_pid": "2", "medidas_rev": "2"}),
          ("mano", "<ul><li>About 9 in wide</li></ul>", {"cj_pid": "3", "talla": "{}", "caja": '{"si":["1 bench"]}'}), ("cambio", H, {"cj_pid": "5", "medidas_rev": "4"}),
          ("sin", H, {})]
    ll, av = [], []
    r = {"talla": {"w": 43, "d": 15, "h": 15}, "caja": ["1 bench"]}
    assert m.correr(None, _gql(ps, ll), "t", av.append, lambda mf: ("", [], []), lambda p, d: r) == {"revisados": 3, "puestos": 2}
    a, b, c = [({x["key"]: x["value"] for x in v["m"]}, (v.get("p") or {}).get("descriptionHtml")) for v in ll]
    assert set(a[0]) == {"medidas_rev", "talla", "medidas", "caja"} and a[0]["medidas"] == "About 43 in wide, 15 in deep and 15 in tall"
    assert a[1].startswith("<ul>\n<li>About 43 in wide") and "Soft &amp; padded" in a[1] and "&amp;amp;" not in a[1] and "🚚 Ships" in a[1]
    assert set(b[0]) == {"medidas_rev"} and b[1] is None and "talla" in c[0] and len(av) == 1
    ll.clear()  # sin respuesta o con error de Shopify no se marca como revisado
    assert m.correr(None, _gql(ps[:1], ll), "t", av.append, lambda mf: None) == {"revisados": 1, "puestos": 0} and not ll
    assert m.correr(None, _gql(ps[:1], ll, True), "t", av.append, lambda mf: ("", [], []), lambda p, d: r)["puestos"] == 0 and len(av) == 1
