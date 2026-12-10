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
