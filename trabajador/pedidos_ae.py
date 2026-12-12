"""Pedidos de AliExpress: cuando se vende un producto cuyo proveedor es AliExpress, avisa a Luis por Telegram
con todo lo necesario para hacer el pedido (Blueprint 2.2: en la primera etapa el pedido al proveedor lo hace
Luis a mano; el sistema no dice que lo hace solo mientras esa integración no exista y esté probada).
La dirección de la clienta no se copia al mensaje: está en el pedido de Shopify (link incluido)."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trabajador import finanzas  # noqa: E402

CONSULTA = """query($desde: String!, $after: String) {
  orders(first: 50, after: $after, query: $desde, sortKey: CREATED_AT) {
    nodes { id name createdAt displayFinancialStatus cancelledAt shippingAddress { countryCodeV2 }
      lineItems(first: 30) { nodes { quantity variantTitle sku product { id title
        link: metafield(namespace: "hogariva", key: "proveedor_link") { value } } } } }
    pageInfo { hasNextPage endCursor } } }"""
SQL = "CREATE TABLE IF NOT EXISTS bm.pedidos_avisados (ref text PRIMARY KEY, avisado timestamptz DEFAULT now())"


def proveedor_de(link):
    l = str(link or "").lower()
    return "AliExpress" if "aliexpress" in l else "CJ" if "cjdropshipping" in l else "Otro"


def ventas_ae(pedidos):
    """Líneas pagadas y no canceladas cuyo proveedor es AliExpress."""
    out = []
    for p in pedidos:
        if p.get("cancelledAt") or p.get("displayFinancialStatus") not in ("PAID", "PARTIALLY_REFUNDED"):
            continue
        for i, li in enumerate((p.get("lineItems") or {}).get("nodes") or []):
            prod = li.get("product") or {}
            link = (prod.get("link") or {}).get("value")
            if proveedor_de(link) == "AliExpress":
                out.append({"ref": f"{p['id']}:{i}", "pedido": p["name"], "pedido_id": p["id"].rsplit("/", 1)[-1],
                            "producto": prod.get("title"), "variante": li.get("variantTitle") or "", "cantidad": li.get("quantity"),
                            "pais": (p.get("shippingAddress") or {}).get("countryCodeV2") or "?", "link": link,
                            "sku": li.get("sku") or ""})
    return out


def mensaje(v, tienda_admin="https://admin.shopify.com/store/c4pttu-n2"):
    return (f"🛒 Venta con proveedor AliExpress · pedido {v['pedido']}\n"
            f"• {v['producto']}" + (f" ({v['variante']})" if v["variante"] else "") + f" × {v['cantidad']} · envío a {v['pais']}\n"
            f"• Comprar en AliExpress: {v['link']}\n"
            f"• Dirección y datos de la clienta: {tienda_admin}/orders/{v['pedido_id']}\n"
            "El pedido a AliExpress todavía se hace a mano (con tu cuenta). Cuando lo hagas, pega el número de pedido de "
            "AliExpress en el panel (pestaña Pedidos): la guía pasa sola a Shopify y la clienta recibe el aviso de envío.")


def agotado(v):
    """True si en AliExpress HOY no hay stock de lo que compró la clienta (su color, o el producto entero).
    None si no se pudo saber. Nunca bloquea el aviso del pedido."""
    try:
        import re as _re
        import aliexpress
        from trabajador import verificar_precios as vp
        m = _re.search(r"aliexpress\.[a-z.]+/item/(\d+)", str(v.get("link") or ""))
        if not m:
            return None
        pid = m.group(1)
        st = vp.stock_ae(aliexpress.detalle(pid, "MX"))
        if not st:
            return None
        sid = vp._sku_id(v.get("sku"), pid)
        if sid and sid in st:
            return st[sid] is not None and st[sid] <= 0
        return all(x is not None and x <= 0 for x in st.values())
    except Exception:
        return None


QUE_HACER = ("⚠️ OJO: lo que compró la clienta está AGOTADO hoy en ese vendedor de AliExpress. Qué hacer, en orden:\n"
             "1) Busca el mismo producto en OTRO vendedor de AliExpress (mismo producto, otra tienda) y pídelo ahí.\n"
             "2) Si no hay, escríbele a la clienta: ofrécele otro color o un producto parecido.\n"
             "3) Si no acepta, haz el reembolso completo desde el pedido en Shopify (botón Reembolsar). "
             "Rápido y amable: eso evita reclamos y que la pasarela te castigue.\n\n")


def main():
    from trabajador import avisar, cola
    if not (os.environ.get("SHOPIFY_CLIENT_ID") and os.environ.get("SHOPIFY_CLIENT_SECRET")):
        json.dump({"nota": "esperando el acceso a Shopify (claves.sh)"}, open("resultado.json", "w"))
        sys.exit(75)
    tok = finanzas.token()
    import datetime as dt
    desde = (dt.datetime.utcnow() - dt.timedelta(days=14)).strftime("%Y-%m-%d")
    pedidos, after = [], None
    while True:
        d = finanzas.gql(tok, CONSULTA, {"desde": f"created_at:>={desde}", "after": after})["orders"]
        pedidos += d["nodes"]
        if not d["pageInfo"]["hasNextPage"]:
            break
        after = d["pageInfo"]["endCursor"]
    nuevos = 0
    with cola.conectar() as db:
        db.execute(SQL)
        for v in ventas_ae(pedidos):
            if db.execute("SELECT 1 FROM bm.pedidos_avisados WHERE ref = %s", (v["ref"],)).fetchone():
                continue
            if avisar.enviar((QUE_HACER if agotado(v) else "") + mensaje(v)):  # solo se marca como avisado si el mensaje salió
                db.execute("INSERT INTO bm.pedidos_avisados (ref) VALUES (%s) ON CONFLICT DO NOTHING", (v["ref"],))
                nuevos += 1
                try:  # queda en la pestaña Pedidos esperando el número de AliExpress (guía automática)
                    from trabajador import seguimiento
                    db.execute(seguimiento.SQL)
                    db.execute("INSERT INTO bm.pedidos_proveedor (pedido_id, pedido, nota) VALUES (%s, %s, %s) "
                               "ON CONFLICT (pedido_id) DO NOTHING",
                               (v["pedido_id"], v["pedido"], f"{v['producto']} ({v['variante']}) × {v['cantidad']} · {v['pais']}"))
                except Exception:
                    pass
    json.dump({"nota": f"{len(pedidos)} pedidos revisados · {nuevos} ventas de AliExpress avisadas"}, open("resultado.json", "w"))


if __name__ == "__main__":
    main()
