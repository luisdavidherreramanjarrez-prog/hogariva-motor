from trabajador import subnichos as sn

COLS = [{"id": "c1", "title": "Baño", "handle": "bano", "sources": [{"inclusion": {"conditions": [{"values": ["baño"]}]}}]},
        {"id": "c2", "title": "Cocina", "handle": "cocina", "sources": [{"inclusion": {"conditions": [{"values": ["cocina"]}]}}]},
        {"id": "c3", "title": "Lo más vendido", "handle": "lo-mas-vendido", "sources": [{"inclusion": {"conditions": [{"values": ["top"]}]}}]},
        {"id": "c4", "title": "Envío · Perú", "handle": "envio-pe", "sources": [{"inclusion": {"conditions": [{"values": ["pe"]}]}}]},
        {"id": "c5", "title": "Manual", "handle": "manual", "sources": []}]


def test_solo_las_colecciones_de_una_etiqueta_son_subnichos():
    s = sn.subnichos_de(COLS)
    assert set(s) == {"baño", "cocina"} and s["baño"]["id"] == "c1"


def test_elegir_usa_el_existente_o_propone_nuevo():
    prods = [{"id": "p1", "title": "Toallero"}, {"id": "p2", "title": "Cepillo para perros"}, {"id": "p3", "title": "x"}]
    r = sn.elegir({"clasificacion": [{"n": 1, "subnicho": "baño"}, {"n": 2, "subnicho": "mascotas"},
                                     {"n": 3, "subnicho": "una frase demasiado larga para ser un subnicho"}]},
                  prods, sn.subnichos_de(COLS))
    assert r == [(prods[0], "Baño", False), (prods[1], "Mascotas", True)]


def test_menu_agrega_categorias_sin_tocar_lo_demas():
    items = [{"id": "m1", "title": "Inicio", "type": "FRONTPAGE", "url": "/"},
             {"id": "m2", "title": "Catálogo", "type": "CATALOG", "url": "/collections/all"},
             {"id": "m3", "title": "Contacto", "type": "PAGE", "url": "/pages/contact", "resourceId": "gid://shopify/Page/1"}]
    s = sn.subnichos_de(COLS)
    nuevo = sn.menu_con_categorias(items, [s["cocina"], s["baño"]])
    assert [i["title"] for i in nuevo] == ["Inicio", "Catálogo", "Categorías", "Contacto"]
    assert [h["title"] for h in nuevo[2]["items"]] == ["Baño", "Cocina"] and nuevo[3]["resourceId"] == "gid://shopify/Page/1"
    otra = sn.menu_con_categorias(nuevo, [s["baño"]])  # ya estaba: se actualiza en su lugar
    assert [i["title"] for i in otra] == ["Inicio", "Catálogo", "Categorías", "Contacto"] and len(otra[2]["items"]) == 1
    assert sn._firma(sn.menu_con_categorias(otra, [s["baño"]])) == sn._firma(otra)  # sin cambios = no se toca


def test_etiqueta_y_handle():
    assert sn.etiqueta("Baño") == "baño" and sn.handle("Sala y comedor") == "sala-y-comedor" and sn.handle("Iluminación") == "iluminacion"


def test_usa_la_etiqueta_real_de_la_coleccion(monkeypatch):
    cols = COLS + [{"id": "c6", "title": "Sala y comedor", "handle": "sala-y-comedor",
                    "sources": [{"inclusion": {"conditions": [{"values": ["sala"]}]}}]}]
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(("tagsAdd" if "tagsAdd" in q else q[:20], v))
        if "collections(" in q:
            return {"collections": {"nodes": cols}}
        if "products(" in q:
            return {"products": {"nodes": [{"id": "p1", "title": "Mesa auxiliar", "tags": []}], "pageInfo": {}}}
        if "menus(" in q:
            return {"menus": {"nodes": []}}
        return {}
    import types, sys
    monkeypatch.setitem(sys.modules, "ia", types.SimpleNamespace(texto=lambda p: {"clasificacion": [{"n": 1, "subnicho": "Sala y comedor"}]}))
    from trabajador import finanzas, avisar
    monkeypatch.setattr(finanzas, "token", lambda: "t")
    monkeypatch.setattr(finanzas, "gql", gql)
    monkeypatch.setattr(avisar, "enviar", lambda m: True)
    r = sn.clasificar()
    tags = [v for n, v in llamadas if n == "tagsAdd"]
    assert r["clasificados"] == 1 and tags[0]["t"] == ["sala"] and not r["nuevos"]
