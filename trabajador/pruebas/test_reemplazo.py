from trabajador import reemplazo as rz


def test_buscar_solo_acepta_el_mismo_producto_y_que_gane():
    ok = {"ok": True, "pid": "N1", "fuente": "AliExpress", "origen": "US", "ganancia": 25}
    si = lambda q, pv: {"coherente": True}
    p = {"titulo": "Olive Tree", "img": "i", "precio": 60}
    assert rz.buscar(p, "OLD", proveedor=lambda q: ok, coherente=si, unidades=lambda pv: 900)[0]["pid"] == "N1"
    assert rz.buscar(p, "OLD", proveedor=lambda q: ok, coherente=si, unidades=lambda pv: 20)[0] is None  # poco stock
    assert rz.buscar(p, "N1", proveedor=lambda q: ok, coherente=si, unidades=lambda pv: 900)[0] is None  # es el mismo de ahora
    assert rz.buscar(p, "OLD", proveedor=lambda q: {**ok, "ganancia": 9}, coherente=si)[0] is None  # no deja ganar 20
    assert rz.buscar(p, "OLD", proveedor=lambda q: ok, coherente=lambda q, pv: {"coherente": None})[0] is None  # sin confirmar
    assert rz.buscar(p, "OLD", proveedor=lambda q: {"ok": False, "motivo": "nada"}, coherente=si) == (None, "nada")


def test_aplicar_cambia_datos_y_entrega_honesta():
    llamadas = []

    def gql(tok, q, v):
        llamadas.append((q, v))
        return {"productUpdate": {"userErrors": []}, "metafieldsSet": {"userErrors": []}}
    html = "<p>Nice</p><p>🚚 Ships internationally with tracking · Estimated delivery: up to 12 business days.</p>"
    pv = {"fuente": "AliExpress", "pid": "N1", "link": "https://www.aliexpress.com/item/N1.html", "origen": "US", "dias_max": 5}
    assert rz.aplicar(gql, "t", "P", pv, html, viejas=("cj_pid", "cj_vid", "variante", "proveedor")) == ""
    v = llamadas[0][1]
    assert "Ships from a US warehouse" in v["p"]["descriptionHtml"] and "internationally" not in v["p"]["descriptionHtml"]
    mf = {m["key"]: m["value"] for m in v["m"]}
    assert mf["ae_pid"] == "N1" and mf["proveedor"] == "AliExpress" and mf["origen_envio"] == "US"
    assert {m["key"] for m in llamadas[1][1]["m"]} == {"cj_pid", "cj_vid", "variante"}  # se borra el proveedor viejo
