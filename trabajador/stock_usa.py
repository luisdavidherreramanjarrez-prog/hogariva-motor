"""Vigilante de stock EE. UU. (21-dic, Luis: "otro problema es el stock, ¿estamos bien?").

Antes NO había ninguno: en Shopify los productos de EE. UU. no llevan inventario (se venden siempre), y el agente de
precios viejo solo miraba el stock de AliExpress (Colombia). Si el proveedor de CJ se quedaba sin unidades, la clienta
pagaba algo que no se podía mandar.

Cada hora (y justo antes de publicar cada video), por cada producto activo de EE. UU.:
  1. Pregunta al proveedor cuántas unidades quedan. AliExpress (principal): unidades del SKU que se vende (o de todo
     el producto). CJ (respaldo): del MODELO que se vende (cj_vid; si no, del producto) en la bodega de la que sale.
  2. Sin unidades → busca SOLO otro proveedor del mismo producto (trabajador/reemplazo.py) y, si lo hay, lo cambia y la
     venta sigue. Si no hay → las ofertas quedan "Agotado" (nadie paga sin proveedor), los videos se pausan y al día
     siguiente lo vuelve a intentar.
     Si quedan menos de 3 / 2 unidades, se cierran solo los Buy 3 / Buy 2 (no alcanzan).
  3. Menos de 100 unidades, o menos de 10 días al ritmo de ventas de hoy (viral) → ya busca otro proveedor (no espera a que se acabe). En 0 → se pausa la venta y sigue buscando.
  4. Cuando el proveedor repone → se reabre solo y los videos vuelven.
  5. Si CJ no responde → no toca nada (nunca agota por un error) y avisa si pasa 2 veces seguidas.
Nunca pasa productos a borrador ni borra nada. No usa IA: costo 0.
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

POCAS = 100   # 21-dic (Luis: "no podemos tener stock tan bajo"): por debajo de esto ya se busca otro proveedor
CERRAR = 1    # 21-dic (Luis): solo se pausa la venta si de verdad no hay ni una unidad (nunca se cobra lo que no hay)
SQL = """CREATE TABLE IF NOT EXISTS bm.stock_usa (
  handle text PRIMARY KEY, titulo text, unidades int, estado text, fallos int NOT NULL DEFAULT 0,
  avisado text, actualizado timestamptz NOT NULL DEFAULT now())"""

CONSULTA = """query($c: String) {
  products(first: 50, after: $c, query: "status:active") {
    nodes { id handle title
      variants(first: 5) { nodes { id title sku price inventoryPolicy inventoryItem { tracked } } }
      metafields(first: 50, namespace: "hogariva") { nodes { key value } } }
    pageInfo { hasNextPage endCursor } } }"""

_CANT = ("storageNum", "totalInventoryNum", "totalInventory", "inventoryNum", "warehouseQuantity", "cjInventoryNum", "quantity", "num")


def unidades(resp, origen):
    """Unidades en las bodegas del país de salida (US o CN). None si CJ no dio datos."""
    if not resp or not isinstance(resp, dict) or resp.get("data") in (None, "", [], {}):
        return None
    origen = (origen or "US").upper()
    total, visto = 0, False

    def es_origen(x):
        pais = str(x.get("countryCode") or x.get("areaCountryCode") or "").upper()
        area = str(x.get("areaEn") or x.get("areaName") or x.get("countryNameEn") or "")
        if origen == "US":
            return pais == "US" or "US Warehouse" in area or "United States" in area
        return pais == "CN" or "China" in area

    def ver(x):
        nonlocal total, visto
        if isinstance(x, dict):
            if es_origen(x):
                for k in _CANT:
                    try:
                        if x.get(k) is not None:
                            total += max(0, int(float(x[k])))
                            visto = True
                            return
                    except (TypeError, ValueError):
                        pass
            for v in x.values():
                ver(v)
        elif isinstance(x, list):
            for v in x:
                ver(v)
    ver(resp.get("data"))
    return total if visto else 0


COBERTURA_DIAS = 10  # 22-dic (Luis: "si un video explota en ventas"): stock para al menos 10 días al ritmo de hoy

VENTAS = """query($c: String, $q: String) { orders(first: 100, after: $c, query: $q) {
  nodes { cancelledAt displayFulfillmentStatus createdAt lineItems(first: 20) { nodes { quantity unfulfilledQuantity
    variantTitle product { handle } } } }
  pageInfo { hasNextPage endCursor } } }"""


def ritmo(gql, tok, ahora=None):
    """{handle: (unidades vendidas al día en los últimos 3 días, unidades pagadas que aún no se han despachado)}.
    Un Buy 2 son 2 unidades del proveedor. {} si Shopify no responde (se usa el mínimo fijo de siempre)."""
    import datetime as dt
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    q = f"created_at:>='{(ahora - dt.timedelta(days=15)).strftime('%Y-%m-%dT%H:%M:%SZ')}'"
    out, cur = {}, None
    try:
        for _ in range(20):
            d = gql(tok, VENTAS, {"c": cur, "q": q}) or {}
            o = (d.get("data", d) or {}).get("orders") or {}
            for n in o.get("nodes") or []:
                if n.get("cancelledAt"):
                    continue
                creado = dt.datetime.fromisoformat(str(n["createdAt"]).replace("Z", "+00:00"))
                for li in (n.get("lineItems") or {}).get("nodes") or []:
                    h = (li.get("product") or {}).get("handle")
                    if not h:
                        continue
                    k = necesita(li.get("variantTitle"))
                    v, s = out.get(h, (0.0, 0))
                    if ahora - creado <= dt.timedelta(days=3):
                        v += k * int(li.get("quantity") or 0) / 3
                    out[h] = (v, s + k * int(li.get("unfulfilledQuantity") or 0))
            if not (o.get("pageInfo") or {}).get("hasNextPage"):
                break
            cur = o["pageInfo"]["endCursor"]
    except Exception:
        return {}
    return out


POR_VIDEO = 50       # 24-dic (Luis: "si le salen 8 videos ganadores y se viralizan 2 va a tener muchos pedidos"): 8 videos → 400 unidades


def minimo(por_dia, videos=0):
    """Unidades por debajo de las que ya se busca otro proveedor: 100, 10 días de ventas si se vende más rápido, o 50 por cada video."""
    import math
    return max(POCAS, math.ceil(por_dia * COBERTURA_DIAS), POR_VIDEO * int(videos or 0))


def videos_por_handle(db):
    """{handle: videos en fila o publicados en los últimos 14 días}: cada uno puede hacerse viral."""
    try:
        return {h: int(n) for h, n in db.execute(
            "SELECT p.handle, count(*) FROM bm.usa_videos v JOIN bm.usa_productos p ON p.producto = v.producto WHERE p.handle IS NOT NULL "
            "AND (v.estado = 'pendiente' OR v.publicado > now() - interval '14 days') GROUP BY 1").fetchall()}
    except Exception as e:
        print("videos por producto:", str(e)[:100], flush=True)
        return {}


def necesita(titulo_variante):
    """Unidades que pide cada oferta: Buy 1 → 1, Buy 2 → 2, Buy 3 → 3."""
    t = str(titulo_variante or "").lower()
    return 3 if t.startswith("buy 3") else 2 if t.startswith("buy 2") else 1


def decidir(variantes, u):
    """([ids a cerrar], [ids a reabrir]) según las unidades u. Con menos de CERRAR se cierra todo."""
    u = u if u >= CERRAR else 0
    cerrar, abrir = [], []
    for v in variantes:
        cerrada = v.get("inventoryPolicy") == "DENY" and (v.get("inventoryItem") or {}).get("tracked")
        alcanza = u >= necesita(v.get("title"))
        if not alcanza and not cerrada:
            cerrar.append(v["id"])
        elif alcanza and cerrada:
            abrir.append(v["id"])
    return cerrar, abrir


def productos(gql, tok):
    out, cur = [], None
    for _ in range(20):
        d = gql(tok, CONSULTA, {"c": cur})
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            if mf.get("mercado") == "US" and (mf.get("cj_pid") or mf.get("ae_pid")):
                out.append({"id": n["id"], "handle": n["handle"], "titulo": n["title"], "mf": mf,
                            "skus": [v.get("sku") or "" for v in (n.get("variants") or {}).get("nodes") or []],
                            "variantes": (n.get("variants") or {}).get("nodes") or []})
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


def unidades_ae(det, pid, skus=()):
    """Unidades en AliExpress del SKU que se vende (AE-<pid>-<sku_id>); si no se sabe cuál, el que más tiene.
    None si AliExpress no dice el stock."""
    from trabajador import verificar_precios as vp
    st = vp.stock_ae(det)
    if not st:
        return None
    ids = {vp._sku_id(s, pid) for s in skus} - {None}
    vals = [st[i] for i in ids if st.get(i) is not None] if ids else [x for x in st.values() if x is not None]
    if not vals:
        return None
    return min(vals) if ids else max(vals)


def consultar(cj_get, tok_cj, p, ae_detalle=None):
    mf = p["mf"]
    if mf.get("ae_pid"):
        if ae_detalle is None:
            import aliexpress
            ae_detalle = lambda pid: aliexpress.detalle(pid, pais="US")
        try:
            det = ae_detalle(mf["ae_pid"])
        except Exception:
            det = None
        # 23-dic: la variante exacta fijada en el producto manda sobre el SKU de la tienda (que no cambia al cambiar de proveedor)
        return unidades_ae(det, mf["ae_pid"], [f"AE-{mf['ae_pid']}-{mf['ae_sku']}"] if mf.get("ae_sku") else p.get("skus") or ())
    if not cj_get:
        return None
    if mf.get("cj_vid"):
        u = unidades(cj_get(tok_cj, "/product/stock/queryByVid", vid=mf["cj_vid"]), mf.get("origen_envio"))
        if u is not None:
            return u
    return unidades(cj_get(tok_cj, "/product/stock/getInventoryByPid", pid=mf["cj_pid"]), mf.get("origen_envio"))


def aplicar(gql, tok, pid, cerrar, abrir):
    vs = ([{"id": i, "inventoryPolicy": "DENY", "inventoryItem": {"tracked": True}} for i in cerrar]
          + [{"id": i, "inventoryPolicy": "CONTINUE", "inventoryItem": {"tracked": False}} for i in abrir])
    if not vs:
        return ""
    r = gql(tok, "mutation($p: ID!, $v: [ProductVariantsBulkInput!]!) { productVariantsBulkUpdate(productId: $p, variants: $v) "
                 "{ userErrors { message } } }", {"p": pid, "v": vs}) or {}
    r = r.get("data", r)
    err = (r.get("productVariantsBulkUpdate") or {}).get("userErrors") or []
    return err[0]["message"] if err else ""


def marcar_videos(db, handle, agotado):
    """Los videos de un producto agotado no salen (siguiente() salta los 'agotado')."""
    db.execute("UPDATE bm.usa_productos SET datos = coalesce(datos, '{}'::jsonb) || jsonb_build_object('agotado', %s::boolean) "
               "WHERE handle = %s", (agotado, handle))


def correr(db, gql=None, tok=None, cj_get=None, tok_cj=None, enviar=None, ae_detalle=None, reemplazar=None):
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if cj_get is None:
        import radar
        try:
            cj_get, tok_cj = radar.cj_get, tok_cj or radar.cj_token()
        except BaseException:  # sin CJ igual se revisa AliExpress
            cj_get = None
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    if reemplazar is None:
        from trabajador import reemplazo

        def reemplazar(pid, por_que):
            return reemplazo.intentar(db, gql, tok, pid, por_que, quedan=quedan["u"])
    quedan = {"u": 0}
    ventas, videos = ritmo(gql, tok), videos_por_handle(db)
    msgs, res = [], {"productos": 0, "agotados": 0, "pocas": 0, "sin_datos": 0, "cambiados": 0}
    intentos = 0
    ps = productos(gql, tok)
    ps.sort(key=lambda p: -ventas.get(p["handle"], (0, 0))[0])  # 22-dic: primero lo que más se está vendiendo
    for p in ps:
        res["productos"] += 1
        fila = db.execute("SELECT unidades, estado, fallos, avisado FROM bm.stock_usa WHERE handle = %s", (p["handle"],)).fetchone()
        antes_estado, fallos, avisado = (fila[1], fila[2], fila[3]) if fila else (None, 0, None)
        u = consultar(cj_get, tok_cj, p, ae_detalle)
        if u is None:
            res["sin_datos"] += 1
            fallos += 1
            db.execute("INSERT INTO bm.stock_usa (handle, titulo, estado, fallos) VALUES (%s,%s,'sin_datos',%s) "
                       "ON CONFLICT (handle) DO UPDATE SET fallos = EXCLUDED.fallos, actualizado = now()",
                       (p["handle"], p["titulo"], fallos))
            if fallos == 2:
                msgs.append(f"• {p['titulo'][:50]}: CJ no me dice cuántas unidades quedan (2 veces seguidas). "
                            "No toqué nada → revísalo en CJ")
            continue
        por_dia, sin_enviar = ventas.get(p["handle"], (0.0, 0))
        u = max(0, u - sin_enviar)  # lo ya pagado y sin despachar todavía va a salir de ese mismo stock
        quedan["u"] = u
        estado = "agotado" if u < CERRAR else "pocas" if u < minimo(por_dia, videos.get(p["handle"])) else "ok"
        txt_r = ""
        if estado != "ok" and intentos < 3:  # 21-dic (Luis): proactivo → con poco stock ya busca otro proveedor
            intentos += 1
            try:
                txt_r, cambio = reemplazar(p["id"], "el proveedor se quedó sin unidades" if estado == "agotado"
                                           else f"al proveedor le quedan solo {u} unidades"
                                           + (f" y se venden {por_dia:.0f} al día" if por_dia >= 1 else ""))
            except Exception as e:
                txt_r, cambio = f"• {p['titulo'][:50]}: sin unidades y la búsqueda de otro proveedor falló ({str(e)[:60]})", False
            if cambio:
                _, abrir = decidir(p["variantes"], 10 ** 6)
                aplicar(gql, tok, p["id"], [], abrir)
                marcar_videos(db, p["handle"], False)
                msgs.append(txt_r)
                res["cambiados"] += 1
                db.execute("INSERT INTO bm.stock_usa (handle, titulo, unidades, estado, fallos, avisado) VALUES (%s,%s,NULL,'ok',0,'ok') "
                           "ON CONFLICT (handle) DO UPDATE SET unidades = NULL, estado = 'ok', fallos = 0, avisado = 'ok', actualizado = now()",
                           (p["handle"], p["titulo"]))
                continue
        cerrar, abrir = decidir(p["variantes"], u)
        err = aplicar(gql, tok, p["id"], cerrar, abrir)
        marcar_videos(db, p["handle"], estado == "agotado")
        aviso = None
        if err:
            aviso = f"• {p['titulo'][:50]}: quedan {u} unidades pero Shopify no dejó cambiarlo ({err[:80]}) → revísalo"
        elif estado == "agotado" and txt_r:
            aviso = txt_r
        elif estado == "agotado" and antes_estado != "agotado":
            aviso = f"• {p['titulo'][:50]}: el proveedor se quedó SIN unidades → quedó Agotado en la tienda y sus videos pausados"
        elif estado != "agotado" and antes_estado == "agotado":
            aviso = f"• {p['titulo'][:50]}: el proveedor repuso ({u} unidades) → reabierto y sus videos vuelven"
        elif estado == "pocas" and txt_r and avisado != "pocas":
            aviso = txt_r.replace("queda Agotado (nadie paga sin proveedor)", "sigue a la venta mientras queden unidades")
        elif estado == "pocas" and avisado != "pocas":
            aviso = (f"• {p['titulo'][:50]}: al proveedor le quedan solo {u} unidades"
                     + (f" (cerré {len(cerrar)} oferta(s) que ya no alcanzan)" if cerrar else "") + " → ojo")
        if aviso:
            msgs.append(aviso)
        res["agotados"] += estado == "agotado"
        res["pocas"] += estado == "pocas"
        db.execute("INSERT INTO bm.stock_usa (handle, titulo, unidades, estado, fallos, avisado) VALUES (%s,%s,%s,%s,0,%s) "
                   "ON CONFLICT (handle) DO UPDATE SET titulo = EXCLUDED.titulo, unidades = EXCLUDED.unidades, "
                   "estado = EXCLUDED.estado, fallos = 0, avisado = EXCLUDED.avisado, actualizado = now()",
                   (p["handle"], p["titulo"], u, estado, estado if aviso or estado == "ok" else avisado))
    if msgs:
        enviar("📦 Stock EE. UU.:\n" + "\n".join(msgs[:15]))
    return res


UNO = """query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id handle title
  variants(first: 5) { nodes { id title sku price inventoryPolicy inventoryItem { tracked } } }
  metafields(first: 30, namespace: "hogariva") { nodes { key value } } } }"""


def revisar_producto(db, producto, gql=None, tok=None, cj_get=None, tok_cj=None, ae_detalle=None):
    """21-dic (Luis): justo antes de publicar un video, el stock EN VIVO de su producto. False = no hay (queda Agotado y
    el video no sale); True = hay; None = no se pudo saber."""
    db.execute(SQL)
    fila = db.execute("SELECT handle FROM bm.usa_productos WHERE producto = %s", (producto,)).fetchone()
    if not fila or not fila[0]:
        return None
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if cj_get is None:
        import radar
        try:
            cj_get, tok_cj = radar.cj_get, tok_cj or radar.cj_token()
        except BaseException:
            cj_get = None
    d = gql(tok, UNO, {"h": fila[0]}) or {}
    n = (d.get("data", d) or {}).get("productByIdentifier")
    if not n:
        return None
    mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
    vs = (n.get("variants") or {}).get("nodes") or []
    u = consultar(cj_get, tok_cj, {"mf": mf, "skus": [v.get("sku") or "" for v in vs]}, ae_detalle)
    if u is None:
        return None
    if u >= CERRAR:
        return True
    try:  # 22-dic: antes de saltar el video, el proveedor de respaldo (rápido, sin búsqueda ni IA)
        from trabajador import reemplazo
        txt, cambio = reemplazo.intentar(db, gql, tok, n["id"], "el proveedor se quedó sin unidades", quedan=0, solo_respaldo=True)
    except Exception:
        txt, cambio = "", False
    if cambio:
        _, abrir = decidir(vs, 10 ** 6)
        aplicar(gql, tok, n["id"], [], abrir)
        marcar_videos(db, n["handle"], False)
        try:
            from trabajador import avisar
            avisar.enviar("📦 Stock EE. UU.:\n" + txt)
        except Exception:
            pass
        return True
    cerrar, _ = decidir(vs, 0)
    aplicar(gql, tok, n["id"], cerrar, [])
    marcar_videos(db, n["handle"], True)
    db.execute("INSERT INTO bm.stock_usa (handle, titulo, unidades, estado, fallos) VALUES (%s,%s,%s,'agotado',0) "
               "ON CONFLICT (handle) DO UPDATE SET unidades = EXCLUDED.unidades, estado = 'agotado', actualizado = now()",
               (n["handle"], n["title"], u))
    return False


def resumen(db):
    """[(titulo, unidades, estado)] para el panel."""
    try:
        db.execute(SQL)
        return db.execute("SELECT titulo, unidades, estado FROM bm.stock_usa ORDER BY unidades NULLS FIRST").fetchall()
    except Exception:
        return []


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
