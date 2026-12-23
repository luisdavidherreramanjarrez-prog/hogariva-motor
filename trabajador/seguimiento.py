"""Guía automática (Luis, 12-dic): cuando AliExpress despacha, el número de guía pasa solo a Shopify y la clienta
recibe el correo de "tu pedido va en camino".

Cómo funciona:
1. Luis hace el pedido en AliExpress (por ahora a mano) y en el panel (pestaña Pedidos) pega el número de pedido de
   AliExpress al lado del pedido de Shopify. También se puede decir a Hermes.
2. Cada hora, este programa pregunta a AliExpress por ese pedido. Cuando ya tiene guía, crea el despacho en
   Shopify con la guía y el link de rastreo (17track) y avisa a la clienta. Avisa a Luis por Telegram.
Nunca paga ni cancela nada: solo lee el pedido de AliExpress y marca el despacho en Shopify.
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

SQL = """CREATE TABLE IF NOT EXISTS bm.pedidos_proveedor (
  pedido_id text PRIMARY KEY,          -- número del pedido de Shopify (el de la URL del admin)
  pedido text,                         -- nombre visible (#1001)
  ae_pedido text,                      -- número de pedido en AliExpress
  guia text, transportadora text,
  despachado boolean NOT NULL DEFAULT false,
  nota text,
  actualizado timestamptz NOT NULL DEFAULT now());
ALTER TABLE bm.pedidos_proveedor ADD COLUMN IF NOT EXISTS proveedor text NOT NULL DEFAULT 'AliExpress'"""


def rastreo(guia):
    return f"https://t.17track.net/en#nums={guia}"


def guia_de(respuesta):
    """(guía, transportadora) de la respuesta de aliexpress.trade.ds.order.get, o (None, None) si aún no despachan."""
    import aliexpress
    lista = aliexpress._primero(respuesta or {}, "logistics_info_list", "aeop_order_logistics_info") or []
    if isinstance(lista, dict):
        lista = aliexpress._primero(lista, "ae_order_logistics_info", "aeop_order_logistics_info") or [lista]
    for x in lista if isinstance(lista, list) else [lista]:
        if not isinstance(x, dict):
            continue
        g = str(x.get("logistics_no") or "").strip()
        if g:
            return g, str(x.get("logistics_service") or x.get("logistics_service_name") or "").strip() or None
    return None, None


def guia_cj(numero, cj_get=None, tok=None):
    """(guía, transportadora) de un pedido de CJ, o (None, None) si aún no despachan."""
    if cj_get is None:
        import radar
        cj_get, tok = radar.cj_get, radar.cj_token()
    d = (cj_get(tok, "/shopping/order/getOrderDetail", orderId=numero) or {}).get("data") or {}
    g = str(d.get("trackNumber") or "").strip()
    return (g, str(d.get("logisticName") or "").strip() or None) if g and g.lower() != "null" else (None, None)


def ae_numero(texto):
    m = re.search(r"\d{12,24}", str(texto or ""))
    return m.group(0) if m else None


def despachar(gql, tok, pedido_id, guia, empresa):
    """Despacho en Shopify con guía; notifica a la clienta. '' si salió bien, o el error."""
    d = gql(tok, "query($id: ID!) { order(id: $id) { fulfillmentOrders(first: 10) { nodes { id status } } } }",
            {"id": f"gid://shopify/Order/{pedido_id}"}) or {}
    fos = [f["id"] for f in (((d.get("order") or {}).get("fulfillmentOrders") or {}).get("nodes") or [])
           if f.get("status") in ("OPEN", "IN_PROGRESS")]
    if not fos:
        return "el pedido no tiene nada pendiente por despachar en Shopify (¿ya estaba marcado?)"
    r = gql(tok, "mutation($f: FulfillmentInput!) { fulfillmentCreate(fulfillment: $f) { fulfillment { id } userErrors { message } } }",
            {"f": {"lineItemsByFulfillmentOrder": [{"fulfillmentOrderId": x} for x in fos], "notifyCustomer": True,
                   "trackingInfo": {"number": guia, "company": empresa or "Otro", "url": rastreo(guia)}}}) or {}
    err = (r.get("fulfillmentCreate") or {}).get("userErrors") or []
    return err[0]["message"] if err else ("" if (r.get("fulfillmentCreate") or {}).get("fulfillment") else "Shopify no respondió")


def main():
    import aliexpress
    from trabajador import avisar, cola, finanzas
    hechos, notas = 0, []
    with cola.conectar() as db:
        db.execute(SQL)
        filas = db.execute("SELECT pedido_id, pedido, ae_pedido, proveedor FROM bm.pedidos_proveedor "
                           "WHERE ae_pedido IS NOT NULL AND NOT despachado").fetchall()
        if not filas:
            json.dump({"nota": "sin pedidos esperando guía"}, open("resultado.json", "w"))
            return
        tok = finanzas.token()
        for pedido_id, pedido, ae, prov in filas:
            try:
                g, emp = guia_cj(ae) if prov == "CJ" else guia_de(aliexpress.llamar("aliexpress.trade.ds.order.get", {"single_order_query": json.dumps({"order_id": ae})}))
            except BaseException as e:  # un proveedor caído no frena las guías de los demás
                if isinstance(e, KeyboardInterrupt):
                    raise
                notas_log = f"{pedido}: {str(e)[:80]}"
                print("guía:", notas_log, flush=True)
                continue
            if not g:
                continue
            err = despachar(finanzas.gql, tok, pedido_id, g, emp)
            db.execute("UPDATE bm.pedidos_proveedor SET guia=%s, transportadora=%s, despachado=%s, nota=%s, actualizado=now() "
                       "WHERE pedido_id=%s", (g, emp, not err, err or None, pedido_id))
            if err:
                notas.append(f"⚠ {pedido}: {prov} ya tiene guía {g}, pero Shopify dijo: {err}")
            else:
                hechos += 1
                notas.append(f"📦 {pedido}: va en camino · guía {g} ({emp or 'transportadora'}) · la clienta ya recibió el correo")
    if notas:
        avisar.enviar("🚚 Guías de tus pedidos\n" + "\n".join(notas))
    json.dump({"nota": f"{len(filas)} pedidos esperando guía · {hechos} despachados"}, open("resultado.json", "w"))


if __name__ == "__main__":
    main()
