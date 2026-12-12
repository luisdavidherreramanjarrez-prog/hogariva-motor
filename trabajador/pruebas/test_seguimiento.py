import sys
import types

from trabajador import seguimiento as sg


def test_guia_de_la_respuesta_de_aliexpress(monkeypatch):
    def primero(d, *ks):
        if isinstance(d, dict):
            for k in ks:
                if k in d:
                    return d[k]
            for v in d.values():
                r = primero(v, *ks)
                if r is not None:
                    return r
        return None
    monkeypatch.setitem(sys.modules, "aliexpress", types.SimpleNamespace(_primero=primero))
    r = {"result": {"order_status": "WAIT_BUYER_ACCEPT_GOODS", "logistics_info_list": {"aeop_order_logistics_info": [
        {"logistics_no": "LP00123456789CN", "logistics_service": "AliExpress Standard Shipping"}]}}}
    assert sg.guia_de(r) == ("LP00123456789CN", "AliExpress Standard Shipping")
    assert sg.guia_de({"result": {"order_status": "WAIT_SELLER_SEND_GOODS"}}) == (None, None)


def test_despachar_con_guia():
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(v)
        if q.startswith("query"):
            return {"order": {"fulfillmentOrders": {"nodes": [{"id": "fo1", "status": "OPEN"}, {"id": "fo2", "status": "CLOSED"}]}}}
        return {"fulfillmentCreate": {"fulfillment": {"id": "f1"}, "userErrors": []}}
    assert sg.despachar(gql, "t", "555", "LP001", "Cainiao") == ""
    f = llamadas[1]["f"]
    assert f["lineItemsByFulfillmentOrder"] == [{"fulfillmentOrderId": "fo1"}] and f["notifyCustomer"]
    assert f["trackingInfo"]["url"].endswith("LP001")


def test_numero_de_aliexpress():
    assert sg.ae_numero("pedido 8187654321098765 gracias") == "8187654321098765" and sg.ae_numero("1001") is None
