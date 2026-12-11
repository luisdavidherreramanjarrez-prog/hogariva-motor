"""Importa las ventas de Shopify a la cuenta de cada producto (bm.movimientos) para el interés compuesto.

Usa la app "Hogariva n8n" del Dev Dashboard (lee pedidos y productos) con el permiso de client credentials:
el servidor cambia el ID y el secreto por una llave que dura ~24 h y la pide de nuevo cada vez que corre.
Reglas: un pedido cancelado o sin pagar no cuenta; nunca se inventa un costo (si no se conoce, queda sin
convertir y el sistema no autoriza reinvertir hasta que se complete); cada movimiento se registra una sola vez.
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TIENDA = os.environ.get("SHOPIFY_TIENDA", "c4pttu-n2.myshopify.com")
VERSION = os.environ.get("SHOPIFY_API_VERSION", "2026-10")
COMISION_PAGO = 0.04
LIMITE_MEDIO_COP = 150000  # Blueprint: ticket medio hasta COP 150.000

CONSULTA = """query($desde: String!, $after: String) {
  orders(first: 50, after: $after, query: $desde, sortKey: CREATED_AT) {
    nodes { id name createdAt displayFinancialStatus cancelledAt
      shippingAddress { countryCodeV2 }
      lineItems(first: 30) { nodes { quantity variantTitle product { id title }
        originalTotalSet { shopMoney { amount currencyCode } } } } }
    pageInfo { hasNextPage endCursor } } }"""


def token():
    cid, sec = os.environ.get("SHOPIFY_CLIENT_ID"), os.environ.get("SHOPIFY_CLIENT_SECRET")
    if not (cid and sec):
        raise RuntimeError("faltan SHOPIFY_CLIENT_ID y SHOPIFY_CLIENT_SECRET en el servidor")
    r = requests.post(f"https://{TIENDA}/admin/oauth/access_token", timeout=30,
                      data={"grant_type": "client_credentials", "client_id": cid, "client_secret": sec})
    r.raise_for_status()
    return r.json()["access_token"]


def gql(tok, query, variables):
    r = requests.post(f"https://{TIENDA}/admin/api/{VERSION}/graphql.json", timeout=60,
                      headers={"X-Shopify-Access-Token": tok, "Content-Type": "application/json"},
                      json={"query": query, "variables": variables})
    r.raise_for_status()
    j = r.json()
    if j.get("errors"):
        raise RuntimeError(str(j["errors"])[:300])
    return j["data"]


def pedidos(tok, dias=60):
    desde = (dt.datetime.utcnow() - dt.timedelta(days=dias)).strftime("%Y-%m-%d")
    after, out = None, []
    while True:
        d = gql(tok, CONSULTA, {"desde": f"created_at:>={desde}", "after": after})["orders"]
        out += d["nodes"]
        if not d["pageInfo"]["hasNextPage"]:
            return out
        after = d["pageInfo"]["endCursor"]


def tasas():
    try:
        return requests.get("https://open.er-api.com/v6/latest/USD", timeout=20).json().get("rates", {})
    except Exception:
        return {}


def a_cop(monto, moneda, fx):
    """Convierte a COP con la tasa del día; None si no hay tasa (no se adivina)."""
    if moneda == "COP":
        return round(monto, 2)
    if not fx.get("COP") or not fx.get(moneda):
        return None
    return round(monto / fx[moneda] * fx["COP"], 2)


def costos_conocidos(filas):
    """{nombre en minúsculas: (costo_usd, envio_usd)} de lo que Luis aprobó/publicó (tabla del panel)."""
    out = {}
    for f in filas:
        if str(f.get("estado") or "").upper() not in ("PUBLICADO", "APROBADO"):
            continue
        try:
            out[str(f.get("producto") or "").strip().lower()] = (float(f.get("costo_usd") or 0), float(f.get("envio_usd") or 0))
        except ValueError:
            continue
    return out


def movimientos_de(pedido, costos, fx):
    """Los movimientos de un pedido pagado: venta, comisión de pago y costo + envío (si se conoce)."""
    if pedido.get("cancelledAt") or pedido.get("displayFinancialStatus") not in ("PAID", "PARTIALLY_REFUNDED"):
        return []
    pais = ((pedido.get("shippingAddress") or {}).get("countryCodeV2") or None)
    out = []
    for i, li in enumerate((pedido.get("lineItems") or {}).get("nodes") or []):
        prod = li.get("product") or {}
        if not prod.get("id"):
            continue
        m = li["originalTotalSet"]["shopMoney"]
        monto, mon, qty = float(m["amount"]), m["currencyCode"], int(li.get("quantity") or 1)
        ref = f"{pedido['id']}:{i}"
        base = {"shopify_id": prod["id"], "titulo": prod.get("title") or "", "pais": pais, "fecha": pedido["createdAt"]}
        venta_cop = a_cop(monto, mon, fx)
        out.append({**base, "tipo": "venta", "monto": monto, "moneda": mon, "monto_cop": venta_cop, "referencia": ref + ":venta"})
        out.append({**base, "tipo": "comision_pago", "monto": -round(monto * COMISION_PAGO, 2), "moneda": mon,
                    "monto_cop": None if venta_cop is None else -round(venta_cop * COMISION_PAGO, 2), "referencia": ref + ":comision"})
        c = costos.get(base["titulo"].strip().lower())
        if c:
            usd = -(c[0] + c[1]) * qty
            out.append({**base, "tipo": "costo_producto", "monto": usd, "moneda": "USD", "monto_cop": a_cop(usd, "USD", fx),
                        "referencia": ref + ":costo"})
        else:  # costo desconocido: queda marcado y bloquea reinvertir hasta que se complete
            out.append({**base, "tipo": "costo_producto", "monto": 0, "moneda": "USD", "monto_cop": None, "referencia": ref + ":costo"})
    return out


def guardar(db, movs):
    nuevos = 0
    for mv in movs:
        r = db.execute("SELECT id FROM bm.productos WHERE shopify_id = %s", (mv["shopify_id"],)).fetchone()
        if r:
            pid = r[0]
        else:
            linea = "alto" if mv["tipo"] == "venta" and (mv["monto_cop"] or 0) > LIMITE_MEDIO_COP else "medio"
            pid = db.execute("INSERT INTO bm.productos (nombre, linea, origen, shopify_id, estado) "
                             "VALUES (%s, %s, 'link_manual', %s, 'publicado') RETURNING id",
                             (mv["titulo"][:200] or "sin nombre", linea, mv["shopify_id"])).fetchone()[0]
        pais = mv["pais"] if mv["pais"] and db.execute("SELECT 1 FROM bm.paises WHERE codigo = %s", (mv["pais"],)).fetchone() else None
        cur = db.execute("INSERT INTO bm.movimientos (producto_id, pais, tipo, monto, moneda, monto_cop, referencia, confirmado, fuente, fecha) "
                         "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'shopify',%s) ON CONFLICT (referencia) DO NOTHING",
                         (pid, pais, mv["tipo"], mv["monto"], mv["moneda"], mv["monto_cop"], mv["referencia"], mv["fecha"]))
        nuevos += cur.rowcount
    return nuevos


def main():
    from trabajador import cola, n8n_tablas
    if not (os.environ.get("SHOPIFY_CLIENT_ID") and os.environ.get("SHOPIFY_CLIENT_SECRET")):
        json.dump({"nota": "esperando el ID y el secreto de la app de Shopify (claves.sh)"}, open("resultado.json", "w"))
        sys.exit(75)  # espera sin contar como error
    tok = token()
    ps = pedidos(tok)
    with n8n_tablas.conectar() as n8n:
        costos = costos_conocidos(n8n_tablas.filas(n8n, "Candidatos supervisor", limite=3000))
    fx = tasas()
    movs = [m for p in ps for m in movimientos_de(p, costos, fx)]
    with cola.conectar() as db:
        nuevos = guardar(db, movs)
        sin = db.execute("SELECT count(*) FROM bm.movimientos WHERE monto_cop IS NULL").fetchone()[0]
    json.dump({"nota": f"{len(ps)} pedidos de los últimos 60 días · {nuevos} movimientos nuevos · {sin} sin costo o sin convertir"},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
