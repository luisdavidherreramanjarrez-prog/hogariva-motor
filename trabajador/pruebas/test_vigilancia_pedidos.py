import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import pedidos_ae as pa  # noqa: E402


def pedido(link, estado="PAID", cancelado=None):
    return {"id": "gid://shopify/Order/77", "name": "#1003", "displayFinancialStatus": estado, "cancelledAt": cancelado,
            "shippingAddress": {"countryCodeV2": "MX"},
            "lineItems": {"nodes": [{"quantity": 2, "variantTitle": "Blanco",
                                     "product": {"id": "p", "title": "Organizador", "link": {"value": link}}}]}}


def test_solo_ventas_pagadas_de_aliexpress():
    ae = "https://es.aliexpress.com/item/100.html"
    assert len(pa.ventas_ae([pedido(ae)])) == 1
    assert pa.ventas_ae([pedido("https://cjdropshipping.com/product/x.html")]) == []
    assert pa.ventas_ae([pedido(ae, estado="PENDING")]) == []
    assert pa.ventas_ae([pedido(ae, cancelado="2026-12-10")]) == []


def test_mensaje_trae_lo_necesario_sin_datos_personales():
    v = pa.ventas_ae([pedido("https://es.aliexpress.com/item/100.html")])[0]
    m = pa.mensaje(v)
    assert "#1003" in m and "× 2" in m and "MX" in m and "aliexpress.com/item/100" in m and "/orders/77" in m
    assert "a mano" in m


def test_proveedor_por_link():
    assert pa.proveedor_de("https://cjdropshipping.com/x") == "CJ" and pa.proveedor_de(None) == "Otro"


def test_pedido_de_color_agotado(monkeypatch):
    import sys, types
    from trabajador import pedidos_ae
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
        {"sku_id": "11", "sku_available_stock": 0}, {"sku_id": "22", "sku_available_stock": 5}]}}
    monkeypatch.setitem(sys.modules, "aliexpress", types.SimpleNamespace(
        detalle=lambda pid, p: det, _primero=lambda d, *ks: next((d[k] for k in ks if isinstance(d, dict) and k in d), None)))
    v = {"link": "https://es.aliexpress.com/item/9.html", "sku": "AE-9-11"}
    assert pedidos_ae.agotado(v) is True
    assert pedidos_ae.agotado({**v, "sku": "AE-9-22-X2"}) is False
    assert pedidos_ae.agotado({**v, "link": "https://cj.com/x"}) is None


def _cj(titulo="Buy 2 · BEST DEAL (save 12%)", estado="PAID", cant=1):
    return {"id": "gid://shopify/Order/77", "name": "#1003", "displayFinancialStatus": estado, "cancelledAt": None, "shippingAddress": {"countryCodeV2": "US"},
            "lineItems": {"nodes": [{"quantity": cant, "variantTitle": titulo, "sku": "CJ-P-X2", "product": {"id": "p", "title": "Rolling Cart",
                "link": {"value": "https://cjdropshipping.com/product/producto-p-P.html"},
                "metafields": {"nodes": [{"key": "cj_pid", "value": "P"}, {"key": "cj_vid", "value": "2"}, {"key": "origen_envio", "value": "US"}]}}}]}}


def test_venta_de_cj_dice_que_pedir():
    """23-dic: todos los productos de EE. UU. son de CJ y una venta no avisaba nada."""
    from trabajador import pedidos_ae as pa
    assert pa.ventas_ae([_cj()]) == [] and pa.ventas_cj([_cj(estado="PENDING")]) == []
    v = pa.ventas_cj([_cj(cant=2)])[0]
    assert v["unidades"] == 4  # 2 veces la oferta de 2
    vs = [{"vid": "1", "variantKey": "Green", "variantSku": "G", "variantSellPrice": 3}, {"vid": "2", "variantKey": "Khaki 4 tier", "variantSku": "K4", "variantSellPrice": 4}]
    get = lambda t, r, **k: {"data": {"variants": vs}} if "query" in r and "stock" not in r else {"data": [{"countryCode": "US", "storageNum": 900}]}
    d = pa.detalle_cj(v, get, lambda t, r, b: {"data": [{"logisticPrice": 6, "logisticAging": "3-5", "logisticName": "USPS"}]}, "t")
    m = pa.mensaje_cj(v, d)
    assert "4 unidades" in m and "Khaki 4 tier · SKU K4" in m and "$16.00 + envío $6.00 = $22.00" in m and "orders/77" in m and "Green" not in m
    assert "no estaba fijada" not in m and "CJ no respondió" in pa.mensaje_cj(v, {})


def test_guia_de_cj():
    from trabajador import seguimiento as s
    g = lambda n: lambda t, r, **k: {"data": {"trackNumber": n, "logisticName": "USPS"}}
    assert s.guia_cj("2108", g("9400"), "t") == ("9400", "USPS")
    assert s.guia_cj("2108", g(None), "t") == (None, None) and s.guia_cj("1", lambda *a, **k: {}, "t") == (None, None)
    assert s.ae_numero("pedido #1003 = 210823100016290555") == "210823100016290555"
