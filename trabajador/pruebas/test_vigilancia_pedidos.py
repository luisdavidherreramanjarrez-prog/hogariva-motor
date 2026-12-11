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
