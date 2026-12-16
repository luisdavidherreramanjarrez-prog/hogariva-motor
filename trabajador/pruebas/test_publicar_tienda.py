import json

from trabajador import publicar_tienda as pt

PRES = [{"pais": "México", "envio_usd": 2.99, "costo_total": 130}, {"pais": "Colombia", "envio_usd": 1.99, "costo_total": 25000},
        {"pais": "Estados Unidos", "envio_usd": 4.71, "costo_total": 10}]


def test_precios_iguales_al_panel():
    # mismo cálculo que tablero_datos_para_publicar.js
    cop = 25000 / (3.0 + 1.99)
    c, e = 3.0 * cop, 4.71 * cop
    p1 = pt.r9((c + e + 50000) / 0.96)
    p2 = pt.r9((2 * c + 1.5 * e + 50000) / 0.96 / 0.92)
    assert pt.precios_cop("3.0", PRES) == (p1, p2, p1 * 3)
    assert str(p1).endswith("900")
    assert pt.precios_cop("", PRES) is None and pt.precios_cop("3", []) is None


def test_paises_y_pid():
    assert pt.paises_de(PRES) == ["MX", "CO", "US"]
    assert pt.pid_aliexpress("https://es.aliexpress.com/item/1005013424873447.html") == "1005013424873447"
    assert pt.pid_aliexpress("https://cjdropshipping.com/product/x-p-1.html") is None


def fila(**k):
    return {"id": 110, "producto": "Cortina térmica para ventana", "costo_usd": "3.0", "foto_producto": "https://img/a.jpg",
            "proveedor_link": "https://es.aliexpress.com/item/1005013424873447.html", "video": "https://www.tiktok.com/@x/video/1",
            "detalle": json.dumps({"presupuesto": PRES}), **k}


def test_armar_aliexpress():
    det = {"ae_multimedia_info_dto": {"image_urls": "https://img/b.jpg;https://img/c.jpg"}}
    e, paises = pt.armar(fila(), det)
    assert paises == ["MX", "CO", "US"]
    assert [v["optionValues"][0]["name"] for v in e["variants"]] == ["Lleva 1", "Lleva 2", "Lleva 3"]
    assert e["variants"][1]["compareAtPrice"] == str(int(e["variants"][0]["price"]) * 2)
    assert e["files"][0]["originalSource"] == "https://img/a.jpg" and e["status"] == "ACTIVE"
    assert any(m["key"] == "candidato_id" and m["value"] == "110" for m in e["metafields"])


def test_armar_rechaza_cj_y_sin_datos():
    assert pt.armar(fila(proveedor_link="https://cjdropshipping.com/product/x-p-1.html"), {})[0] is None
    assert pt.armar(fila(detalle="{}"), {})[0] is None
    assert pt.armar(fila(foto_producto=""), {})[0] is None  # sin fotos no publica


def test_publicar_confirma_que_existe():
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(q.split("(")[0].split()[-1] if "mutation" in q else "query")
        if "productSet" in q:
            return {"productSet": {"product": {"id": "gid://shopify/Product/9", "handle": "cortina"}, "userErrors": []}}
        if "publishablePublish" in q:
            assert len(v["input"]) == 3 + 2
            return {"publishablePublish": {"userErrors": []}}
        return {"product": {"id": "gid://shopify/Product/9", "handle": "cortina", "status": "ACTIVE"}}
    r = pt.publicar(gql, "t", {"title": "x"}, ["CO", "MX"])
    assert r["ok"] and r["url"].endswith("/cortina") and len(llamadas) == 3


def test_publicar_no_dice_ok_si_shopify_no_lo_tiene():
    def gql(tok, q, v):
        if "productSet" in q:
            return {"productSet": {"product": {"id": "gid://shopify/Product/9", "handle": "c"}, "userErrors": []}}
        if "publishablePublish" in q:
            return {"publishablePublish": {"userErrors": []}}
        return {"product": None}
    assert pt.publicar(gql, "t", {}, ["CO"])["ok"] is False

    def gql2(tok, q, v):
        return {"productSet": {"product": None, "userErrors": [{"field": "x", "message": "Precio inválido"}]}}
    assert pt.publicar(gql2, "t", {}, ["CO"]) == {"ok": False, "error": "Precio inválido"}


def test_ahorro_lleva2_caro_vs_barato():
    import radar
    ah = lambda pr: round(100 * (1 - pr[1] / (2 * pr[0])))
    # costo alto (~29 USD, como la Cortina): el Lleva 2 casi no ahorra
    caro = radar.precios_cop("29", [{"pais": "Colombia", "envio_usd": 1.99, "costo_total": 31 * 3700}, {"pais": "México", "envio_usd": 2.99}])
    # costo bajo (~2 USD, como el Cubreasiento): la oferta se nota
    barato = radar.precios_cop("2", [{"pais": "Colombia", "envio_usd": 1.99, "costo_total": 4 * 3700}, {"pais": "México", "envio_usd": 2.99}])
    assert ah(caro) < 25 <= ah(barato)


def test_publica_con_el_costo_real_de_hoy():
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
        {"sku_id": "1", "offer_sale_price": "1.05", "sku_price": "18.90", "sku_available_stock": 50}]}}
    c, aviso = pt.costo_para_publicar({"costo_usd": "6.9"}, det)  # tarjeta vieja con precio de nuevo comprador
    assert c == 18.9 and "real" in aviso
    c, aviso = pt.costo_para_publicar({"costo_usd": "19.0"}, det)
    assert c == 19.0 and aviso == ""
    assert pt.costo_para_publicar({"costo_usd": "5"}, {})[0] is None  # sin precio real no publica


def _sku(sid, color, img="", stock=10):
    return {"sku_id": sid, "offer_sale_price": "3.0", "sku_available_stock": stock,
            "ae_sku_property_dtos": {"ae_sku_property_d_t_o": [{"sku_property_name": "Color", "sku_property_value": color,
                                                                 "sku_image": img}]}}


def test_colores_con_foto_y_stock():
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
        _sku("1", "Red", "https://img/r.jpg"), _sku("2", "Black", "https://img/n.jpg"),
        _sku("3", "red"), _sku("4", "Blue", stock=0)]}}
    cs = pt.colores(det)
    assert [c["nombre"] for c in cs] == ["Rojo", "Negro"]  # sin repetidos ni agotados, en español
    assert cs[0]["sku_id"] == "1" and cs[0]["img"] == "https://img/r.jpg"
    assert pt.colores({"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [_sku("1", "Red")]}}) == []  # 1 color = sin opción


def test_armar_con_colores():
    det = {"ae_multimedia_info_dto": {"image_urls": "https://img/b.jpg"},
           "ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [_sku("11", "Red", "https://img/r.jpg"), _sku("22", "White")]}}
    e, _ = pt.armar(fila(), det)
    assert [o["name"] for o in e["productOptions"]] == ["Color", "Elige cuántas quieres"]
    assert len(e["variants"]) == 6
    rojo1 = e["variants"][0]
    assert [x["name"] for x in rojo1["optionValues"]] == ["Rojo", "Lleva 1"]
    assert rojo1["sku"] == "AE-1005013424873447-11" and rojo1["file"]["originalSource"] == "https://img/r.jpg"
    assert e["variants"][4]["sku"] == "AE-1005013424873447-22-X2" and "file" not in e["variants"][4]
    assert len({v["price"] for v in e["variants"][::3]}) == 1  # mismo precio en todos los colores
    # Shopify exige que la foto de la variante también esté en las fotos del producto (error del N° 177)
    assert "https://img/r.jpg" in [f["originalSource"] for f in e["files"]]


def test_productos_por_proveedor_detecta_duplicado_aunque_cambie_el_nombre():
    paginas = [{"products": {"pageInfo": {"hasNextPage": True, "endCursor": "c1"}, "nodes": [
                   {"handle": "protectores", "title": "Protectores de aluminio", "ae": {"value": "1005"}, "link": None}]}},
               {"products": {"pageInfo": {"hasNextPage": False}, "nodes": [
                   {"handle": "cortina", "title": "Cortina", "ae": None,
                    "link": {"value": "https://es.aliexpress.com/item/2006.html"}},
                   {"handle": "cj", "title": "De CJ", "ae": None, "link": {"value": "https://cjdropshipping.com/product/x-p-9.html"}}]}}]
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(v["c"])
        return paginas[len(llamadas) - 1]
    r = pt.productos_por_proveedor(gql, "t")
    assert set(r) == {"1005", "2006"} and r["2006"]["handle"] == "cortina" and llamadas == [None, "c1"]


def test_colores_sin_numero_al_final():
    """16-dic: AliExpress trae "black1" / "WHITE1"; en la tienda deben verse "Negro" / "Blanco"."""
    def sk(i, nombre):
        return {"sku_id": i, "sku_available_stock": 5, "ae_sku_property_dtos": {"ae_sku_property_d_t_o": [
            {"sku_property_name": "Color", "sku_property_value": nombre}]}}
    d = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [sk("1", "black1"), sk("2", "WHITE1")]}}
    assert [c["nombre"] for c in pt.colores(d)] == ["Negro", "Blanco"]
