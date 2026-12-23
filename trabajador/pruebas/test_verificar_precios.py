from trabajador import verificar_precios as vp

COP = 3700.0


def prod(p1, p2, p3=None):
    vs = [{"id": "v1", "title": "Lleva 1", "price": str(p1)}, {"id": "v2", "title": "Lleva 2", "price": str(p2)}]
    if p3:
        vs.append({"id": "v3", "title": "Lleva 3", "price": str(p3)})
    return {"id": "p", "title": "Protectores", "variants": {"nodes": vs}, "CO": True, "MX": True, "US": False}


def test_sube_si_gana_menos_de_50000():
    # Protectores: validados con precio de nuevo comprador; costo real ~18.9 USD
    r = vp.revisar(prod(78900, 108900, 236700), 18.9, {"CO": 2.0, "MX": 3.0}, COP)
    assert r["accion"] == "subir" and r["peor"] < 0
    p1, p2, p3 = r["necesario"]
    g = vp.ganancias(p1, p2, 18.9, {"CO": 2.0, "MX": 3.0}, COP)
    assert min(min(a, b) for a, b in g.values()) >= 50000 * 0.97


def test_bien_y_sugerir_bajar():
    nec = vp.calcular(2.0, {"CO": 2.0, "MX": 3.0}, COP)
    assert vp.revisar(prod(nec[0], nec[1]), 2.0, {"CO": 2.0, "MX": 3.0}, COP)["accion"] == "ok"
    assert vp.revisar(prod(nec[0] * 1.5, nec[1] * 1.5), 2.0, {"CO": 2.0, "MX": 3.0}, COP)["accion"] == "sugerir_bajar"


def test_sin_envio_o_sin_variantes_solo_avisa():
    assert vp.revisar(prod(100000, 150000), 2.0, {}, COP)["accion"] == "avisar"
    n = prod(100000, 150000)
    n["variants"]["nodes"] = n["variants"]["nodes"][:1]
    assert vp.revisar(n, 2.0, {"CO": 2.0}, COP)["accion"] == "avisar"


def test_proveedor_y_paises():
    n = {"ae": None, "cj": None, "link": {"value": "https://es.aliexpress.com/item/1005007454744612.html"}, "CO": True, "MX": False}
    assert vp.proveedor(n) == ("ae", "1005007454744612")
    assert vp.proveedor({"link": {"value": "https://cjdropshipping.com/product/x-p-1427871668268830720.html"}}) == ("cj", "1427871668268830720")
    assert vp.paises_publicados(n) == ["CO"]


def test_proveedor_por_titulo():
    filas = [{"producto": "Cubreasiento desechable para baño", "proveedor_link": "https://cjdropshipping.com/product/x-p-1562348087937609728.html"},
             {"producto": "Otra cosa", "proveedor_link": "https://es.aliexpress.com/item/1005.html"},
             {"producto": "Cubreasiento desechable", "proveedor_link": ""}]
    link, f = vp.proveedor_por_titulo("Cubreasiento desechable para baño, práctico e higiénico", filas)
    assert link and "-p-1562348087937609728" in link
    assert vp.proveedor_por_titulo("Lámpara de pared", filas) == (None, None)


def test_envio_aliexpress_devuelve_tupla(monkeypatch):
    import sys, types
    ae = types.SimpleNamespace(detalle=lambda pid, p: {}, envio=lambda pid, sku, cc: ((2.5, 15, "AliExpress"), {"raw": 1}))
    ap = types.SimpleNamespace(_skus=lambda det: [("s1", 4.0), ("s2", 6.0)])
    monkeypatch.setitem(sys.modules, "aliexpress", ae)
    monkeypatch.setitem(sys.modules, "ae_principal", ap)
    c, envs, nota = vp.costo_y_envios("ae", "1", ["CO", "MX"], None, {})
    assert c == 6.0 and envs == {"CO": 2.5, "MX": 2.5}


def test_avisa_cambios_de_costo_y_envio():
    import json
    out, hist = vp.cambios(None, 5.0, {"CO": 2.0})
    assert out == [] and hist[-1]["c"] == 5.0
    out, hist = vp.cambios(json.dumps(hist), 5.2, {"CO": 2.0})  # +4 %: no avisa
    assert out == []
    out, hist = vp.cambios(json.dumps(hist), 6.5, {"CO": 3.0})  # subió el costo y el envío
    assert len(out) == 2 and "costo 5.20 → 6.50" in out[0] and "envío" in out[1] and len(hist) == 3


def _var(i, titulo, sku, cerrado=False, precio="100"):
    return {"id": i, "title": titulo, "sku": sku, "price": precio,
            "inventoryPolicy": "DENY" if cerrado else "CONTINUE", "inventoryItem": {"tracked": cerrado}}


def test_stock_por_color_y_reposicion():
    n = {"variants": {"nodes": [_var("r1", "Rojo / Lleva 1", "AE-9-11"), _var("r2", "Rojo / Lleva 2", "AE-9-11-X2"),
                                _var("n1", "Negro / Lleva 1", "AE-9-22", cerrado=True)]}}
    ag, rp, hay = vp.decidir_stock(n, "9", {"11": 0, "22": 40})
    assert ag == ["r1", "r2"] and rp == ["n1"] and hay  # rojo agotado; negro volvió


def test_stock_producto_sin_colores():
    n = {"variants": {"nodes": [_var("a", "Lleva 1", "AE-9"), _var("b", "Lleva 2", "AE-9-X2")]}}
    assert vp.decidir_stock(n, "9", {"11": 0, "22": 0})[:2] == (["a", "b"], [])  # todo agotado
    assert vp.decidir_stock(n, "9", {"11": 0, "22": 3})[:2] == ([], [])          # queda alguno: sigue a la venta


def test_precio_con_colores_cambia_todas_las_variantes():
    n = {"variants": {"nodes": [_var("r1", "Rojo / Lleva 1", "x", precio="90"), _var("n1", "Negro / Lleva 1", "y", precio="80"),
                                _var("r2", "Rojo / Lleva 2", "z", precio="150")]}}
    assert len(vp.todas_por_cantidad(n)[1]) == 2
    assert vp.variantes(n)[1]["id"] == "n1"  # se revisa el precio más bajo (peor caso)


def test_foto_para_el_panel():
    n = {"id": "gid://shopify/Product/9", "title": "Bolsas", "handle": "bolsas", "CO": True, "MX": True,
         "featuredMedia": {"preview": {"image": {"url": "https://cdn/x.jpg"}}},
         "variants": {"nodes": [{"id": "a", "title": "Lleva 1", "price": "60000"}, {"id": "b", "title": "Lleva 2", "price": "90000"}]}}
    r = vp.revisar(n, 3.0, {"CO": 2.0, "MX": 3.0}, COP)
    f = vp.foto_producto(n, "ae", 3.0, {"CO": 2.0, "MX": 3.0}, r, COP, {"COP": COP, "MXN": 18.0}, "ok")
    assert f["imagen"] == "https://cdn/x.jpg" and f["proveedor"] == "AliExpress"
    if r["accion"] == "subir":  # el panel muestra el precio nuevo, no el viejo
        assert f["precios"]["lleva1"] == r["necesario"][0]
    mx = next(p for p in f["paises"] if p["cc"] == "MX")
    assert mx["moneda"] == "MXN" and mx["lleva1_local"] == round(f["precios"]["lleva1"] * 18.0 / COP, 2) and mx["gana1"] >= 48500


def test_ventas_por_oferta_y_pais():
    li = lambda pid, vt, q, monto: {"quantity": q, "variantTitle": vt, "product": {"id": pid},
                                    "originalTotalSet": {"shopMoney": {"amount": str(monto), "currencyCode": "COP"}}}
    peds = [{"displayFinancialStatus": "PAID", "shippingAddress": {"countryCodeV2": "CO"},
             "lineItems": {"nodes": [li("p1", "Rojo / Lleva 2", 1, 239900)]}},
            {"displayFinancialStatus": "PAID", "shippingAddress": {"countryCodeV2": "MX"},
             "lineItems": {"nodes": [li("p1", "Lleva 1", 1, 140900)]}},
            {"displayFinancialStatus": "PENDING", "lineItems": {"nodes": [li("p1", "Lleva 1", 1, 140900)]}},
            {"displayFinancialStatus": "PAID", "cancelledAt": "x", "lineItems": {"nodes": [li("p1", "Lleva 3", 1, 1)]}}]
    v = vp.ventas_por_producto(peds)["p1"]
    assert v["pedidos"] == 2 and v["cop"] == 380800 and v["paises"] == {"CO": 1, "MX": 1}
    assert v["ofertas"] == {"Lleva 2": {"n": 1, "cop": 239900.0}, "Lleva 1": {"n": 1, "cop": 140900.0}}


def test_catalogo_para_el_asistente(tmp_path, monkeypatch):
    import json as _j
    monkeypatch.setenv("MEDIOS_DIR", str(tmp_path))
    vp.DIAS["55"] = {"CO": "13-18"}
    n = {"id": "g", "title": "Bolsas", "handle": "bolsas", "ben": {"value": _j.dumps([{"t": "Ahorra espacio"}])},
         "inc": {"value": "1 bolsa"}, "faq": {"value": _j.dumps([{"p": "¿Sirve?", "r": "Sí"}])}, "uni": {"value": "1"}}
    foto = {"precios": {"lleva1": 106900}, "paises": [{"cc": "CO", "pais": "Colombia", "moneda": "COP", "lleva1_local": 106900}],
            "stock": "ok"}
    f = vp.ficha_catalogo(n, foto, "55")
    assert f["url"] == "https://hogariva.shop/products/bolsas" and f["beneficios"][0]["t"] == "Ahorra espacio"
    assert f["paises"][0]["dias"] == "13-18" and f["incluye"] == "1 bolsa"
    assert vp.guardar_catalogo([f]) and _j.loads((tmp_path / "catalogo.json").read_text())["productos"][0]["titulo"] == "Bolsas"


def test_main_no_tapa_funciones_del_modulo():
    """11-dic: una lista llamada 'cambios' dentro de main tapó la función cambios() → UnboundLocalError y la revisión
    de precios dejó de correr. Ninguna variable de main puede llamarse igual que una función del módulo."""
    import symtable
    import inspect
    t = symtable.symtable(inspect.getsource(vp), "vp", "exec")
    main = next(c for c in t.get_children() if c.get_name() == "main")
    locales = {s.get_name() for s in main.get_symbols() if s.is_assigned() and not s.is_imported()}
    funciones = {n for n, o in vars(vp).items() if inspect.isfunction(o) and o.__module__ == vp.__name__}
    assert not (locales & funciones), locales & funciones


def test_revisar_ofertas_detecta_colores_y_precios_raros():
    from trabajador import verificar_precios as vp
    def n(*vs):
        return {"variants": {"nodes": [{"title": t, "price": p} for t, p in vs]}}
    assert vp.revisar_ofertas(n(("Lleva 1", "100"), ("Lleva 2", "180"), ("Lleva 3", "300"))) == ""
    assert "6 opciones" in vp.revisar_ofertas(n(*[("Negro / Lleva 1", "100")] * 6))
    assert "no ahorra" in vp.revisar_ofertas(n(("Lleva 1", "100"), ("Lleva 2", "200"), ("Lleva 3", "300")))
    assert "más que 3" in vp.revisar_ofertas(n(("Lleva 1", "100"), ("Lleva 2", "180"), ("Lleva 3", "310")))


def test_stock_bajo_de_la_variante_que_se_vende():
    from trabajador import verificar_precios as vp
    n = {"variants": {"nodes": [{"sku": "AE-9-111"}, {"sku": "AE-9-111-X2"}]}}
    assert vp.stock_bajo(n, "9", {"111": 12, "222": 900}) == 12
    assert vp.stock_bajo(n, "9", {"111": 400}) is None


def test_nuevos_skus_conserva_x2_x3():
    from trabajador import verificar_precios as vp
    n = {"variants": {"nodes": [{"id": "a", "sku": "AE-1-9"}, {"id": "b", "sku": "AE-1-9-X2"}, {"id": "c", "sku": "AE-1-9-X3"}]}}
    assert [x["inventoryItem"]["sku"] for x in vp.nuevos_skus(n, "777", "55")] == ["AE-777-55", "AE-777-55-X2", "AE-777-55-X3"]
    assert all(x["inventoryPolicy"] == "CONTINUE" for x in vp.nuevos_skus(n, "777", "55"))


def test_cambiar_proveedor_aplica_el_nuevo(monkeypatch):
    import sys
    from trabajador import verificar_precios as vp
    import ojos
    import ia
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"x")
    monkeypatch.setattr(vp, "respaldos_de", lambda n: [])
    monkeypatch.setattr(ojos, "reemplazo", lambda fotos, nombre, fx, excluir=(), **kw: (
        {"pid": "777", "sku": "55", "link": "https://es.aliexpress.com/item/777.html", "costo": 5, "stock": 900}, ""))
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(v)
        return {}
    n = {"id": "P", "title": "Organizador", "featuredMedia": {"preview": {"image": {"url": "https://x/a.jpg"}}},
         "variants": {"nodes": [{"id": "a", "sku": "AE-1-9"}, {"id": "b", "sku": "AE-1-9-X2"}, {"id": "c", "sku": "AE-1-9-X3"}]}}
    nuevo, motivo = vp.cambiar_proveedor(gql, "t", n, "1", {}, {})
    assert nuevo["pid"] == "777" and motivo == ""
    assert llamadas[0]["v"][1]["inventoryItem"]["sku"] == "AE-777-55-X2"
    claves = {m["key"]: m["value"] for m in llamadas[1]["m"]}
    assert claves["ae_pid"] == "777" and "item/1.html" in claves["proveedor_anterior"]


def test_reemplazo_elige_el_mas_barato_con_stock(monkeypatch):
    import ojos
    import ia
    monkeypatch.setattr(ia, "a_jpeg", lambda b: b)
    monkeypatch.setattr(ojos, "_fichas", lambda o: [{"pid": "1"}, {"pid": "2"}, {"pid": "3"}])
    monkeypatch.setattr(ojos, "comparar", lambda o, f: [(x, "mismo", "") for x in f])
    monkeypatch.setattr(ojos, "busquedas_de", lambda n: ([n], []))
    monkeypatch.setattr(ojos, "_cotizar_mismos", lambda o, m, fx, cuantos=6: ([
        {"pid": "2", "stock": 10, "venta": 50}, {"pid": "3", "stock": 500, "venta": 90}], ""))
    nuevo, _ = ojos.reemplazo([b"img"], "Organizador", {}, excluir=["1"])
    assert nuevo["pid"] == "3"  # el de 10 unidades no sirve: se agotaría pronto


def test_trafico_por_handle_y_abandonados():
    from trabajador import verificar_precios as vp
    filas = [{"landing_page_path": "/", "sessions": "316", "sessions_with_cart_additions": "1",
              "sessions_that_reached_checkout": "1", "sessions_that_completed_checkout": "0"},
             {"landing_page_path": "/products/organizador-deslizante", "sessions": "17", "sessions_with_cart_additions": "3",
              "sessions_that_reached_checkout": "2", "sessions_that_completed_checkout": "1"},
             {"landing_page_path": "/products/organizador-deslizante?variant=1", "sessions": "3", "sessions_with_cart_additions": "0",
              "sessions_that_reached_checkout": "0", "sessions_that_completed_checkout": "0"}]
    gql = lambda tok, q, v: {"shopifyqlQuery": {"parseErrors": [], "tableData": {"rows": filas}}}
    t = vp.trafico_por_handle(gql, "t")
    assert t == {"organizador-deslizante": {"visitas": 20, "carrito": 3, "pago": 2, "compras": 1}}
    ab = {"abandonedCheckouts": {"nodes": [
        {"completedAt": None, "lineItems": {"nodes": [{"product": {"id": "P1"}}, {"product": {"id": "P1"}}]}},
        {"completedAt": "2026-12-10", "lineItems": {"nodes": [{"product": {"id": "P1"}}]}},
        {"completedAt": None, "lineItems": {"nodes": [{"product": {"id": "P2"}}]}}]}}
    assert vp.abandonados_por_producto(lambda tok, q, v: ab, "t") == {"P1": 1, "P2": 1}


def test_errores_de_shopifyql_no_pasan_callados():
    import pytest
    from trabajador import verificar_precios as vp
    with pytest.raises(RuntimeError):
        vp.trafico_por_handle(lambda tok, q, v: {"shopifyqlQuery": {"parseErrors": ["mal"], "tableData": None}}, "t")



def _ojos_falso(monkeypatch, buenos_busqueda, buenos_respaldo=()):
    import ojos
    import ia
    llamadas = []
    monkeypatch.setattr(ia, "a_jpeg", lambda b: b)
    monkeypatch.setattr(ojos, "busquedas_de", lambda n: ([n, "molinillo electrico"], ["electric spice grinder"]))
    monkeypatch.setattr(ojos, "_fichas", lambda o: [{"pid": str(b["pid"])} for b in buenos_busqueda])
    monkeypatch.setattr(ojos, "comparar", lambda o, f: [(x, "mismo", "") for x in f])

    def cot(o, m, fx, cuantos=6):
        llamadas.append([f["pid"] for f, _ in m])
        de_respaldo = m and m[0][1] == "respaldo guardado en la validación"
        return (list(buenos_respaldo) if de_respaldo else list(buenos_busqueda)), ""
    monkeypatch.setattr(ojos, "_cotizar_mismos", cot)
    return ojos, llamadas


def test_reemplazo_usa_primero_el_respaldo(monkeypatch):
    ojos, llamadas = _ojos_falso(monkeypatch, [], [{"pid": "9", "stock": 300, "venta": 80}])
    nuevo, _ = ojos.reemplazo([b"img"], "Mini procesador", {}, excluir=["1"], respaldo=[{"pid": "9"}], stock_actual=8)
    assert nuevo["pid"] == "9" and llamadas == [["9"]]  # no hizo la búsqueda amplia


def test_reemplazo_sin_50_elige_el_de_mas_stock_si_supera_al_actual(monkeypatch):
    ojos, _ = _ojos_falso(monkeypatch, [{"pid": "2", "stock": 12, "venta": 50}, {"pid": "3", "stock": 40, "venta": 90}])
    nuevo, _ = ojos.reemplazo([b"img"], "Mini procesador", {}, excluir=["1"], stock_actual=8)
    assert nuevo["pid"] == "3" and "40 vs 8" in nuevo["nota_stock"]
    nada, motivo = ojos.reemplazo([b"img"], "Mini procesador", {}, excluir=["1"], stock_actual=45)
    assert nada is None and "40 unidades" in motivo and "45" in motivo


def test_nunca_toca_precios_en_dolares():
    """23-dic: a un producto de $36.99 (USD) lo leía como 37 pesos y su decisión era SUBIRLO."""
    us = {"mercado": {"value": "US"}, "title": "Brush", "variants": {"nodes": [
        {"id": "1", "title": "Buy 1", "price": "36.99"}, {"id": "2", "title": "Buy 2", "price": "51.99"}, {"id": "3", "title": "Buy 3", "price": "83.99"}]}}
    assert vp.revisar(us, 13.52, {"US": 0.0}, 4100)["accion"] == "subir"  # el peligro era real
    co = {"mercado": None, "title": "Cepillo"}
    assert vp.solo_colombia([us, co, {**co, "mercado": {"value": "CO"}}]) == [co, {**co, "mercado": {"value": "CO"}}]
