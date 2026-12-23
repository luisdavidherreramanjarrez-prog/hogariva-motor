"""Agente de precios: que ningún producto de la tienda se venda con menos de la ganancia acordada (11-dic).

Todos los días (y cuando Luis lo pide a Hermes) revisa cada producto ACTIVO de la tienda:
1. Costo de HOY en el proveedor (AliExpress: precio normal de la variante más cara con stock, nunca promoción ni
   nuevo comprador; CJ: variante más cara) y envío de hoy a CADA país donde está publicado.
2. Los precios que debería tener (la misma fórmula del panel: $50.000 COP de ganancia en el país con el envío más
   caro, con el 4 % de pago y el Lleva 2 aguantando el 8 % de bienvenida).
3. La ganancia real en cada país (en COP; la tienda convierte a la moneda de cada país).
4. Que tenga exactamente 3 ofertas (Lleva 1, 2 y 3) con precios bien escalonados, y avisa si al proveedor le quedan
   menos de 50 unidades (16-dic).
5. Si gana menos de lo acordado → SUBE los precios solo y avisa (antes → ahora, por qué). Nunca los baja solo: si
   sobra mucho margen, solo lo sugiere. Si no puede ver el costo o no hay stock → avisa, no toca nada.
No usa IA: es aritmética con los datos del proveedor. Costo en IA: 0.
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

GANANCIA = 50000
CATALOGOS = {"CO": "237837353123", "MX": "237512523939", "CL": "237512556707", "EC": "237512589475",
             "PE": "237512622243", "US": "237512655011", "ES": "237512687779", "VE": "237512917155",
             "AR": "240393552035"}
NOMBRE = {"MX": "México", "CO": "Colombia", "CL": "Chile", "EC": "Ecuador", "PE": "Perú", "US": "Estados Unidos",
          "VE": "Venezuela", "AR": "Argentina", "ES": "España"}
SOBRA = 0.15  # si el precio está 15 % por encima de lo necesario, se sugiere bajar (no se baja solo)

CONSULTA = """query($n: Int!, $c: String) { products(first: $n, after: $c, query: "status:active") {
  pageInfo { hasNextPage endCursor }
  nodes { id title handle featuredMedia { preview { image { url } } }
    ae: metafield(namespace: "hogariva", key: "ae_pid") { value }
    cj: metafield(namespace: "hogariva", key: "cj_pid") { value }
    link: metafield(namespace: "hogariva", key: "proveedor_link") { value }
    hist: metafield(namespace: "hogariva", key: "costo_historial") { value }
    ben: metafield(namespace: "hogariva", key: "beneficios") { value }
    inc: metafield(namespace: "hogariva", key: "incluye") { value }
    faq: metafield(namespace: "hogariva", key: "faq") { value }
    uni: metafield(namespace: "hogariva", key: "unidades") { value }
    mercado: metafield(namespace: "hogariva", key: "mercado") { value }
    unid: metafield(namespace: "hogariva", key: "unidad") { value }
    variants(first: 30) { nodes { id title sku price compareAtPrice inventoryPolicy inventoryItem { tracked } } }
    %s } } }""" % " ".join(f'{cc}: publishedOnPublication(publicationId: "gid://shopify/Publication/{pid}")'
                          for cc, pid in CATALOGOS.items())


def solo_colombia(nodos):
    """23-dic: este agente calcula en PESOS. Un producto de EE. UU. a 36.99 (dólares) lo leía como 37 pesos y podía
    subirlo a 150.000. Los de EE. UU. tienen sus propios agentes: stock_usa y costos_usa."""
    return [n for n in nodos if (n.get("mercado") or {}).get("value") != "US"]


def proveedor(n):
    """("ae"|"cj", pid) o (None, None)."""
    if (n.get("ae") or {}).get("value"):
        return "ae", n["ae"]["value"]
    link = (n.get("link") or {}).get("value") or ""
    m = re.search(r"aliexpress\.[a-z.]+/item/(\d+)", link)
    if m:
        return "ae", m.group(1)
    if (n.get("cj") or {}).get("value"):
        return "cj", n["cj"]["value"]
    m = re.search(r"-p-(\d+)", link)
    return ("cj", m.group(1)) if m else (None, None)


def _palabras(t):
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", str(t or "").lower()) if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 2}


def proveedor_por_titulo(titulo, filas):
    """Productos viejos sin el proveedor guardado en Shopify: se busca en el tablero (Candidatos) el que tenga el
    mismo nombre (o casi: 60 % de palabras en común) y un link de proveedor. (link, fila) o (None, None)."""
    a = _palabras(titulo)
    mejor, puntaje = None, 0.0
    for f in filas:
        link = str(f.get("proveedor_link") or "")
        if not re.search(r"aliexpress\.[a-z.]+/item/\d+|-p-\d+", link):
            continue
        b = _palabras(f.get("producto"))
        if not a or not b:
            continue
        j = len(a & b) / len(a | b)
        if j > puntaje:
            mejor, puntaje = f, j
    return (str(mejor["proveedor_link"]), mejor) if mejor and puntaje >= 0.6 else (None, None)


def paises_publicados(n):
    return [cc for cc in CATALOGOS if n.get(cc)]


def todas_por_cantidad(n):
    """{1: [variantes Lleva 1 de todos los colores], 2: [...], 3: [...]}"""
    out = {}
    for v in ((n.get("variants") or {}).get("nodes") or []):
        m = re.search(r"Lleva (\d)", v.get("title") or "") or re.search(r"(\d)", v.get("title") or "")
        if m:
            out.setdefault(int(m.group(1)), []).append(v)
    return out


def variantes(n):
    """Una variante por cantidad: la de MENOR precio (con colores, se revisa el peor caso)."""
    return {k: min(vs, key=lambda v: float(v.get("price") or 0)) for k, vs in todas_por_cantidad(n).items()}


# ---------- Stock (Luis, 11-dic): que nadie compre algo agotado en el proveedor ----------
def stock_ae(det):
    """{sku_id: unidades} de AliExpress (None = no lo dice)."""
    import aliexpress
    import ae_colombia
    skus = aliexpress._primero(det or {}, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    out = {}
    for sk in skus if isinstance(skus, list) else []:
        st = sk.get("sku_available_stock")
        out[str(sk.get("sku_id"))] = None if st is None else int(ae_colombia._num(st) or 0)
    return out


def _sku_id(sku_tienda, pid):
    """AE-<pid>-<sku_id>[-X2] → sku_id (solo los productos con color lo llevan)."""
    m = re.match(rf"AE-{pid}-(\d+)", str(sku_tienda or ""))
    return m.group(1) if m else None


def decidir_stock(n, pid, stock):
    """([ids a marcar agotado], [ids que volvieron a tener stock], hay_alguno). Nunca pasa el producto a borrador:
    la variante queda visible como 'Agotado' y se reactiva sola cuando el proveedor repone."""
    hay = any(x is None or x > 0 for x in stock.values())
    agotar, reponer = [], []
    for v in ((n.get("variants") or {}).get("nodes") or []):
        sid = _sku_id(v.get("sku"), pid)
        disp = (stock.get(sid) is None or stock.get(sid) > 0) if sid and sid in stock else hay
        cerrado = v.get("inventoryPolicy") == "DENY" and (v.get("inventoryItem") or {}).get("tracked")
        if not disp and not cerrado:
            agotar.append(v["id"])
        elif disp and cerrado:
            reponer.append(v["id"])
    return agotar, reponer, hay


# ---------- Ofertas y stock bajo (Luis, 16-dic: "que todo esté correcto") ----------
STOCK_BAJO = 50


def revisar_ofertas(n):
    """'' si el producto tiene exactamente Lleva 1, 2 y 3 bien escalonados; si no, el problema en palabras simples.
    16-dic: con colores la página mostraba "Lleva 4 por el precio de 1"."""
    vs = (n.get("variants") or {}).get("nodes") or []
    titulos = [v.get("title") or "" for v in vs]
    if titulos != ["Lleva 1", "Lleva 2", "Lleva 3"]:
        return (f"tiene {len(vs)} opciones ({', '.join(titulos[:6])}{'…' if len(titulos) > 6 else ''}); deben ser solo "
                "Lleva 1, Lleva 2 y Lleva 3. Revísalo antes de que alguien compre")
    p1, p2, p3 = (float(v.get("price") or 0) for v in vs)
    if not (0 < p1 < p2 < p3):
        return f"los precios no suben en orden (Lleva 1 {p1:,.0f} · Lleva 2 {p2:,.0f} · Lleva 3 {p3:,.0f})"
    if p2 >= 2 * p1:
        return f"el Lleva 2 ({p2:,.0f}) no ahorra nada frente a 2 de Lleva 1 ({2 * p1:,.0f})"
    if p3 > 3 * p1:
        return f"el Lleva 3 ({p3:,.0f}) cuesta más que 3 de Lleva 1 ({3 * p1:,.0f})"
    return ""


def stock_bajo(n, pid, stock):
    """Unidades del proveedor de la variante que se vende, si quedan pocas (menos de STOCK_BAJO); si no, None."""
    sids = {_sku_id(v.get("sku"), pid) for v in (n.get("variants") or {}).get("nodes") or []} - {None}
    vals = [stock[s] for s in sids if stock.get(s) is not None] if sids else \
        [x for x in stock.values() if x is not None]
    if not vals:
        return None
    u = max(vals) if not sids else min(vals)
    return u if 0 < u < STOCK_BAJO else None


# ---------- Cambio automático de proveedor (Luis, 16-dic) ----------
# "Si se acaba el stock es señal de que se va a seguir vendiendo": no se avisa nada más, se busca OTRO vendedor del
# MISMO producto y se cambia solo. Solo si no hay ninguno, la variante queda Agotada.
MAX_CAMBIOS = 3  # por revisión (cada búsqueda usa la IA que mira fotos: centavos)


def nuevos_skus(n, pid_nuevo, sku_nuevo):
    """[{id, inventoryItem: {sku}}] con los SKU del proveedor nuevo: AE-<pid>-<sku>, -X2 y -X3 como antes."""
    base = f"AE-{pid_nuevo}" + (f"-{sku_nuevo}" if sku_nuevo else "")
    out = []
    for v in (n.get("variants") or {}).get("nodes") or []:
        m = re.search(r"-X(\d)$", str(v.get("sku") or ""))
        out.append({"id": v["id"], "inventoryPolicy": "CONTINUE",
                    "inventoryItem": {"sku": base + (f"-X{m.group(1)}" if m else ""), "tracked": False}})
    return out


def respaldos_de(n):
    """16-dic: los proveedores de RESPALDO (mismo modelo) que guardó la validación del producto de la semana."""
    try:
        from trabajador import cola
        with cola.conectar() as db:
            r = db.execute("SELECT datos->'proveedor'->'respaldo' FROM bm.semana_productos WHERE (link LIKE %s OR "
                           "lower(producto) = lower(%s)) AND datos ? 'proveedor' ORDER BY creado DESC LIMIT 1",
                           (f"%/products/{n.get('handle') or '-'}%", n.get("title") or "")).fetchone()
        v = r[0] if r else None
        return json.loads(v) if isinstance(v, str) else (v or [])
    except Exception:
        return []


def toca_buscar(shopify_id, agotado):
    """16-dic: si una búsqueda de reemplazo no encontró nada, no se repite cada 3 h (gasta IA): 6 h si está agotado,
    20 h si solo queda poco stock. True = se puede buscar (y queda anotado)."""
    try:
        from trabajador import cola
        with cola.conectar() as db:
            db.execute("CREATE TABLE IF NOT EXISTS bm.busquedas_proveedor (shopify_id text PRIMARY KEY, cuando timestamptz)")
            horas = 6 if agotado else 20
            r = db.execute("INSERT INTO bm.busquedas_proveedor (shopify_id, cuando) VALUES (%s, now()) ON CONFLICT (shopify_id) "
                           "DO UPDATE SET cuando = now() WHERE bm.busquedas_proveedor.cuando < now() - make_interval(hours => %s) "
                           "RETURNING 1", (shopify_id, horas)).fetchone()
        return bool(r)
    except Exception:
        return True


def cambiar_proveedor(gql, tok, n, pid, fx, det=None, stock_actual=0):
    """(proveedor nuevo, "") si encontró y aplicó otro vendedor del mismo producto; (None, motivo) si no."""
    import ia
    import ojos
    import ae_principal
    urls = [((n.get("featuredMedia") or {}).get("preview") or {}).get("image", {}).get("url")]
    urls += ae_principal._fotos(det or {}, "")[:1]
    fotos = [ia.bajar_imagen(u) for u in urls if u]
    nuevo, motivo = ojos.reemplazo(fotos, n.get("title") or "", fx, excluir=[pid], respaldo=respaldos_de(n),
                                   stock_actual=stock_actual)
    if not nuevo:
        return None, motivo
    r = gql(tok, "mutation($p: ID!, $v: [ProductVariantsBulkInput!]!) { productVariantsBulkUpdate(productId: $p, variants: $v) "
                 "{ userErrors { message } } }", {"p": n["id"], "v": nuevos_skus(n, nuevo["pid"], nuevo.get("sku"))}) or {}
    err = (r.get("productVariantsBulkUpdate") or {}).get("userErrors") or []
    if err:
        return None, "Shopify no dejó cambiar el proveedor: " + err[0]["message"]
    link_viejo = (n.get("link") or {}).get("value") or f"https://es.aliexpress.com/item/{pid}.html"
    mf = [("ae_pid", str(nuevo["pid"])), ("proveedor_link", nuevo["link"]), ("proveedor_anterior", link_viejo)]
    gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
        {"m": [{"ownerId": n["id"], "namespace": "hogariva", "key": k, "type": "single_line_text_field", "value": v}
               for k, v in mf]})
    return nuevo, ""


def aplicar_stock(gql, tok, pid_producto, agotar, reponer):
    vs = ([{"id": i, "inventoryPolicy": "DENY", "inventoryItem": {"tracked": True}} for i in agotar]
          + [{"id": i, "inventoryPolicy": "CONTINUE", "inventoryItem": {"tracked": False}} for i in reponer])
    if not vs:
        return ""
    r = gql(tok, "mutation($p: ID!, $v: [ProductVariantsBulkInput!]!) { productVariantsBulkUpdate(productId: $p, variants: $v) "
                 "{ userErrors { message } } }", {"p": pid_producto, "v": vs}) or {}
    err = (r.get("productVariantsBulkUpdate") or {}).get("userErrors") or []
    return err[0]["message"] if err else ""


def calcular(costo_usd, envios_usd, cop_usd):
    """Precios necesarios (p1, p2, p3) y ganancia por país del precio necesario. envios_usd: {cc: usd}."""
    import radar
    pres = [{"pais": NOMBRE.get(cc, cc), "envio_usd": e} for cc, e in envios_usd.items()]
    return radar.precios_cop(str(costo_usd), pres, cop_usd)


def ganancias(p1, p2, costo_usd, envios_usd, cop_usd):
    """{cc: (ganancia Lleva 1, ganancia Lleva 2 con bienvenida)} en COP con los precios dados."""
    out = {}
    for cc, e in envios_usd.items():
        g1 = p1 * 0.96 - (costo_usd + e) * cop_usd
        g2 = p2 * 0.92 * 0.96 - (2 * costo_usd + 1.5 * e) * cop_usd
        out[cc] = (round(g1), round(g2))
    return out


CAMBIO = 0.10  # un cambio de 10 % o más en el costo o en el envío se avisa aunque el precio siga bien


def cambios(hist_json, costo, envios):
    """Compara el costo y el envío de hoy con la última revisión guardada. ([textos de cambios], historial nuevo)."""
    import datetime
    try:
        hist = json.loads(hist_json or "[]")
    except ValueError:
        hist = []
    hoy = {"f": datetime.date.today().isoformat(), "c": round(costo, 2), "e": round(max(envios.values()), 2) if envios else None}
    out = []
    if hist:
        a = hist[-1]
        if a.get("c") and abs(costo - a["c"]) / a["c"] >= CAMBIO:
            out.append(f"costo {a['c']:.2f} → {costo:.2f} USD ({'+' if costo > a['c'] else ''}{(costo / a['c'] - 1) * 100:.0f} % desde el {a['f']})")
        if a.get("e") and hoy["e"] is not None and abs(hoy["e"] - a["e"]) / a["e"] >= CAMBIO:
            out.append(f"envío máx {a['e']:.2f} → {hoy['e']:.2f} USD")
    if not hist or hist[-1].get("c") != hoy["c"] or hist[-1].get("e") != hoy["e"]:
        hist.append(hoy)
    return out, hist[-30:]  # 30 cambios guardados: alcanza para ver la tendencia de meses


def revisar(n, costo_usd, envios_usd, cop_usd):
    """Decide qué hacer con un producto. {"accion": "subir"|"sugerir_bajar"|"ok"|"avisar", ...}"""
    vs = variantes(n)
    if 1 not in vs or 2 not in vs:
        return {"accion": "avisar", "motivo": "no tiene las variantes Lleva 1 y Lleva 2"}
    if not envios_usd:
        return {"accion": "avisar", "motivo": "el proveedor no tiene envío a ninguno de los países donde está publicado"}
    nec = calcular(costo_usd, envios_usd, cop_usd)
    if not nec:
        return {"accion": "avisar", "motivo": "no pude calcular el precio necesario"}
    p1, p2 = float(vs[1]["price"]), float(vs[2]["price"])
    g = ganancias(p1, p2, costo_usd, envios_usd, cop_usd)
    peor = min(min(a, b) for a, b in g.values())
    base = {"actual": (p1, p2, float(vs[3]["price"]) if 3 in vs else None), "necesario": nec, "ganancias": g, "peor": peor}
    if peor < GANANCIA * 0.97:  # 3 % de colchón por redondeo y cambio de moneda
        return {"accion": "subir", **base}
    if p1 > nec[0] * (1 + SOBRA):
        return {"accion": "sugerir_bajar", **base}
    return {"accion": "ok", **base}


DETALLES = {}
DIAS = {}  # {pid: {cc: "días de envío"}} de la última revisión (lo usa el asistente de mensajes)
MONEDA = {"CO": "COP", "MX": "MXN", "CL": "CLP", "PE": "PEN", "AR": "ARS", "US": "USD", "EC": "USD", "VE": "USD", "ES": "EUR"}
SQL_FOTO = """CREATE TABLE IF NOT EXISTS bm.precios_tienda (shopify_id text PRIMARY KEY, titulo text, handle text, imagen text,
  proveedor text, costo_usd numeric, precios jsonb, paises jsonb, stock text, accion text, nota text,
  revisado timestamptz NOT NULL DEFAULT now());
ALTER TABLE bm.precios_tienda ADD COLUMN IF NOT EXISTS ventas jsonb;
ALTER TABLE bm.precios_tienda ADD COLUMN IF NOT EXISTS unidades int;
ALTER TABLE bm.precios_tienda ADD COLUMN IF NOT EXISTS proveedor_link text;
ALTER TABLE bm.precios_tienda ADD COLUMN IF NOT EXISTS trafico jsonb"""
UNIDADES = {}  # {shopify_id: unidades del proveedor de la variante que se vende} (16-dic: el panel muestra el stock)
LINKS = {}  # {shopify_id: link del proveedor actual}

# 16-dic (Luis): sección de notificaciones en el panel, además de Telegram
SQL_NOTI = """CREATE TABLE IF NOT EXISTS bm.notificaciones (id bigserial PRIMARY KEY, creada timestamptz NOT NULL DEFAULT now(),
  tipo text NOT NULL, producto text, texto text NOT NULL, link text)"""
NOTIS = []


def notificar(tipo, producto, texto, link=""):
    """tipo: cambio_proveedor | sin_proveedor | stock_bajo | ofertas | precio."""
    NOTIS.append((tipo, producto or "", texto, link or ""))


def guardar_notificaciones():
    if not NOTIS:
        return
    from trabajador import cola
    with cola.conectar() as db:
        db.execute(SQL_NOTI)
        for t in NOTIS:
            db.execute("INSERT INTO bm.notificaciones (tipo, producto, texto, link) VALUES (%s,%s,%s,%s)", t)
        db.execute("DELETE FROM bm.notificaciones WHERE creada < now() - interval '60 days'")
    NOTIS.clear()


def unidades_de(n, pid, stock):
    """Unidades del proveedor de la variante que se vende (None si AliExpress no lo dice)."""
    sids = {_sku_id(v.get("sku"), pid) for v in (n.get("variants") or {}).get("nodes") or []} - {None}
    vals = [stock[x] for x in sids if stock.get(x) is not None] if sids else [x for x in stock.values() if x is not None]
    if not vals:
        return None
    return min(vals) if sids else max(vals)


def foto_producto(n, tipo, costo, envs, r, cop, fx, stock="", nota=""):
    """Lo que ve el panel en Publicados: precios reales de la tienda y ganancia verificada por país y oferta."""
    r = r or {}
    act = r.get("actual") or ()
    g = r.get("ganancias") or {}
    if r.get("accion") == "subir" and r.get("necesario"):  # el precio se sube en esta misma revisión
        act = tuple(r["necesario"])
        g = ganancias(act[0], act[1], costo, envs, cop)
    paises = []
    for cc in paises_publicados(n):
        m = MONEDA.get(cc, "USD")
        tasa = (fx.get(m) or 0) / cop if cop else 0
        paises.append({"cc": cc, "pais": NOMBRE.get(cc, cc), "moneda": m, "envio_usd": envs.get(cc),
                       "lleva1_local": round(act[0] * tasa, 2) if act and act[0] and tasa else None,
                       "lleva2_local": round(act[1] * tasa, 2) if len(act) > 1 and act[1] and tasa else None,
                       "gana1": (g.get(cc) or (None, None))[0], "gana2": (g.get(cc) or (None, None))[1]})
    img = ((((n.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}).get("url")) or ""
    return {"shopify_id": n["id"], "titulo": n.get("title"), "handle": n.get("handle"), "imagen": img,
            "proveedor": {"ae": "AliExpress", "cj": "CJ"}.get(tipo, "?"), "costo_usd": costo,
            "precios": {"lleva1": act[0] if act else None, "lleva2": act[1] if len(act) > 1 else None,
                        "lleva3": act[2] if len(act) > 2 else None, "necesario": list(r.get("necesario") or [])},
            "paises": paises, "stock": stock, "accion": r.get("accion") or "", "nota": nota}


SQL_TRAFICO = ("FROM sessions SHOW sessions, sessions_with_cart_additions, sessions_that_reached_checkout, "
               "sessions_that_completed_checkout GROUP BY landing_page_path SINCE -29d UNTIL today "
               "ORDER BY sessions DESC LIMIT 500")


def trafico_por_handle(gql, tok):
    """16-dic (Luis, panel "En la tienda"): visitas de los últimos 30 días que ENTRARON por la página de cada producto
    (los reels mandan directo al producto), y cuántas añadieron al carrito, llegaron al pago y compraron.
    {handle: {"visitas", "carrito", "pago", "compras"}}. Necesita el permiso read_reports de la app."""
    d = gql(tok, '{ shopifyqlQuery(query: "%s") { parseErrors tableData { rows } } }' % SQL_TRAFICO, {}) or {}
    q = d.get("shopifyqlQuery") or {}
    if q.get("parseErrors"):
        raise RuntimeError("ShopifyQL: " + str(q["parseErrors"])[:120])
    out = {}
    for r in (q.get("tableData") or {}).get("rows") or []:
        ruta = str(r.get("landing_page_path") or "")
        if not ruta.startswith("/products/"):
            continue
        h = ruta.split("/products/", 1)[1].split("/")[0].split("?")[0]
        x = out.setdefault(h, {"visitas": 0, "carrito": 0, "pago": 0, "compras": 0})
        x["visitas"] += int(float(r.get("sessions") or 0))
        x["carrito"] += int(float(r.get("sessions_with_cart_additions") or 0))
        x["pago"] += int(float(r.get("sessions_that_reached_checkout") or 0))
        x["compras"] += int(float(r.get("sessions_that_completed_checkout") or 0))
    return out


def abandonados_por_producto(gql, tok, dias=30):
    """{shopify_id: carritos que llegaron al pago y no se completaron} de los últimos `dias`. Necesita read_orders."""
    import datetime as _dt
    desde = (_dt.datetime.utcnow() - _dt.timedelta(days=dias)).strftime("%Y-%m-%d")
    d = gql(tok, """query($q: String) { abandonedCheckouts(first: 100, query: $q, sortKey: CREATED_AT, reverse: true) {
        nodes { completedAt lineItems(first: 10) { nodes { product { id } } } } } }""", {"q": f"created_at:>={desde}"}) or {}
    out = {}
    for c in (d.get("abandonedCheckouts") or {}).get("nodes") or []:
        if c.get("completedAt"):
            continue
        for pid in {(li.get("product") or {}).get("id") for li in (c.get("lineItems") or {}).get("nodes") or []}:
            if pid:
                out[pid] = out.get(pid, 0) + 1
    return out


def ventas_por_producto(pedidos):
    """{shopify_id: {"pedidos", "unidades", "cop", "ofertas": {"Lleva 1": {"n", "cop"}}, "paises": {"CO": n}}} de los
    pedidos pagados y no cancelados. Así se ve qué oferta vende más y en qué país."""
    out = {}
    for p in pedidos or []:
        if p.get("cancelledAt") or p.get("displayFinancialStatus") not in ("PAID", "PARTIALLY_REFUNDED"):
            continue
        cc = (p.get("shippingAddress") or {}).get("countryCodeV2") or "?"
        for li in (p.get("lineItems") or {}).get("nodes") or []:
            pid = (li.get("product") or {}).get("id")
            if not pid:
                continue
            m = re.search(r"Lleva \d", li.get("variantTitle") or "")
            of = m.group(0) if m else (li.get("variantTitle") or "Sin oferta")
            try:
                monto = float(li["originalTotalSet"]["shopMoney"]["amount"])
                if li["originalTotalSet"]["shopMoney"]["currencyCode"] != "COP":
                    monto = None  # solo se suma lo que ya viene en COP (la tienda cobra en COP)
            except (KeyError, TypeError, ValueError):
                monto = None
            x = out.setdefault(pid, {"pedidos": 0, "unidades": 0, "cop": 0.0, "ofertas": {}, "paises": {}})
            x["pedidos"] += 1
            x["unidades"] += int(li.get("quantity") or 1)
            x["cop"] += monto or 0
            o = x["ofertas"].setdefault(of, {"n": 0, "cop": 0.0})
            o["n"] += int(li.get("quantity") or 1)
            o["cop"] += monto or 0
            x["paises"][cc] = x["paises"].get(cc, 0) + 1
    return out


def ficha_catalogo(n, foto, pid=None):
    """Lo que el asistente de mensajes puede decir de un producto: solo datos reales de la tienda y del proveedor."""
    def val(k):
        return ((n.get(k) or {}).get("value")) or ""
    def js(k):
        try:
            return json.loads(val(k) or "null")
        except ValueError:
            return None
    dias = DIAS.get(pid) or {}
    return {"titulo": n.get("title"), "handle": n.get("handle"),
            "url": f"https://hogariva.shop/products/{n.get('handle')}" if n.get("handle") else "",
            "beneficios": js("ben") or [], "incluye": val("inc"), "faq": js("faq") or [],
            "unidades": val("uni"), "unidad": val("unid"), "precios": foto.get("precios") or {},
            "paises": [{**{k: x.get(k) for k in ("cc", "pais", "moneda", "lleva1_local", "lleva2_local")},
                        "dias": dias.get(x.get("cc"), "")} for x in foto.get("paises") or []],
            "stock": foto.get("stock") or ""}


def guardar_catalogo(fichas):
    """/medios/catalogo.json: lo lee el servicio de ventas (asistente de DMs y comentarios)."""
    import os
    from pathlib import Path
    d = Path(os.environ.get("MEDIOS_DIR", "/medios"))
    if not d.is_dir() or not fichas:
        return False
    tmp = d / "catalogo.json.tmp"
    tmp.write_text(json.dumps({"productos": fichas}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(d / "catalogo.json")
    return True


def guardar_fotos(fotos):
    from trabajador import cola
    with cola.conectar() as db:
        db.execute(SQL_FOTO)
        for f in fotos:
            db.execute("INSERT INTO bm.precios_tienda (shopify_id, titulo, handle, imagen, proveedor, costo_usd, precios, paises, "
                       "stock, accion, nota, ventas, unidades, proveedor_link, trafico, revisado) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) ON CONFLICT (shopify_id) DO "
                       "UPDATE SET titulo=EXCLUDED.titulo, handle=EXCLUDED.handle, imagen=EXCLUDED.imagen, proveedor=EXCLUDED.proveedor, "
                       "costo_usd=EXCLUDED.costo_usd, precios=EXCLUDED.precios, paises=EXCLUDED.paises, stock=EXCLUDED.stock, "
                       "accion=EXCLUDED.accion, nota=EXCLUDED.nota, ventas=EXCLUDED.ventas, unidades=EXCLUDED.unidades, "
                       "proveedor_link=EXCLUDED.proveedor_link, trafico=EXCLUDED.trafico, revisado=now()",
                       (f["shopify_id"], f["titulo"], f["handle"], f["imagen"], f["proveedor"], f["costo_usd"],
                        json.dumps(f["precios"]), json.dumps(f["paises"], ensure_ascii=False), f["stock"], f["accion"], f["nota"],
                        json.dumps(f.get("ventas") or {}, ensure_ascii=False),
                        UNIDADES.get(f["shopify_id"]), LINKS.get(f["shopify_id"]),
                        json.dumps(f.get("trafico") or {}, ensure_ascii=False)))
        if fotos:  # lo que ya no está activo en la tienda sale del panel
            db.execute("DELETE FROM bm.precios_tienda WHERE NOT (shopify_id = ANY(%s))", ([f["shopify_id"] for f in fotos],))


def costo_y_envios(tipo, pid, paises, tok_cj, fx, sku_venta=None):
    """(costo_usd, {cc: envio_usd}, nota) con datos de HOY del proveedor.
    16-dic: si el SKU de la tienda dice qué variante se vende, se usa el costo de ESA variante (la "más cara" podía ser
    otro paquete u otro tamaño y subir el precio sin razón); si no, la más cara."""
    if tipo == "ae":
        import aliexpress
        import ae_principal
        det = aliexpress.detalle(pid, "MX")
        DETALLES[pid] = det
        skus = ae_principal._skus(det)
        if not skus:
            return None, {}, "AliExpress no muestra variantes con precio y stock (¿se agotó?)"
        sku, costo = next((x for x in skus if str(x[0]) == str(sku_venta)), None) or max(skus, key=lambda x: x[1])
        envs = {}
        for cc in paises:
            r, _ = aliexpress.envio(pid, sku, cc)  # devuelve ((usd, días, servicio), respuesta cruda)
            if r and r[0] is not None:
                envs[cc] = float(r[0])
                if len(r) > 1 and r[1]:
                    DIAS.setdefault(pid, {})[cc] = str(r[1])
        return costo, envs, ""
    if tipo == "cj":
        import radar
        p = radar.cotizar(tok_cj, {"pid": pid}, fx)
        if not p:
            return None, {}, "CJ no dio costo o envíos (o ya no llega a 3 países)"
        DIAS[pid] = {cc: str(x.get("dias") or "") for cc, x in p["paises"].items() if cc in paises}
        return float(p["costo"]), {cc: float(x["envio"]) for cc, x in p["paises"].items() if cc in paises}, ""
    return None, {}, "no sé quién es el proveedor (sin link ni pid guardado)"


def main():
    from trabajador import avisar, finanzas
    import radar
    tok = finanzas.token()
    fx = radar.tasas() or {}
    cop = fx.get("COP")
    if not cop:
        json.dump({"nota": "sin tasa de cambio: no reviso precios hoy"}, open("resultado.json", "w"))
        return
    try:
        tok_cj = radar.cj_token()
    except Exception:
        tok_cj = None
    nodos, cur = [], None
    while True:
        d = finanzas.gql(tok, CONSULTA, {"n": 50, "c": cur}) or {}
        pr = d.get("products") or {}
        nodos += solo_colombia(pr.get("nodes") or [])
        if not (pr.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = pr["pageInfo"]["endCursor"]
    try:  # para los productos viejos que no tienen el proveedor guardado en Shopify
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            tablero = n8n_tablas.filas(db, "Candidatos supervisor", "proveedor_link IS NOT NULL AND proveedor_link <> ''", (), limite=3000)
    except Exception:
        tablero = []
    subidos, sugeridos, avisos, bien, cambiados, agotados, repuestos = [], [], [], 0, [], [], []
    cambios_prov = []
    fotos = []
    for n in nodos:
        estado_stock = ""
        tipo, pid = proveedor(n)
        paises = paises_publicados(n)
        if not tipo:
            link, _ = proveedor_por_titulo(n["title"], tablero)
            if link:
                tipo, pid = proveedor({"link": {"value": link}})
                finanzas.gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                             {"m": [{"ownerId": n["id"], "namespace": "hogariva", "key": "proveedor_link",
                                     "type": "single_line_text_field", "value": link}]})  # queda guardado para la próxima
        if not tipo:
            avisos.append(f"• {n['title']}: no encontré su proveedor (ni en Shopify ni en el tablero): revísalo a mano")
            fotos.append(foto_producto(n, None, None, {}, None, cop, fx, nota="sin proveedor conocido"))
            continue
        if not paises:
            avisos.append(f"• {n['title']}: no está habilitado en ningún país (no lo ve nadie en la tienda)")
            fotos.append(foto_producto(n, tipo, None, {}, None, cop, fx, nota="no está habilitado en ningún país"))
            continue
        mal = revisar_ofertas(n)
        if mal:
            avisos.append(f"• 🚨 {n['title']}: {mal}")
            notificar("ofertas", n["title"], mal)
        try:
            costo, envs, nota = costo_y_envios(tipo, pid, paises, tok_cj, fx, sku_venta=next(
                (_sku_id(v.get("sku"), pid) for v in (n.get("variants") or {}).get("nodes") or [] if _sku_id(v.get("sku"), pid)), None))
        except Exception as e:
            costo, envs, nota = None, {}, f"{type(e).__name__}: {str(e)[:80]}"
        if tipo == "ae" and pid in DETALLES:
            try:
                ag, rp, hay = decidir_stock(n, pid, stock_ae(DETALLES[pid]))
                estado_stock = "agotado" if not hay else ("parcial" if ag or any(
                    v.get("inventoryPolicy") == "DENY" and (v.get("inventoryItem") or {}).get("tracked") and v["id"] not in rp
                    for v in (n.get("variants") or {}).get("nodes") or []) else "ok")
                UNIDADES[n["id"]] = unidades_de(n, pid, stock_ae(DETALLES[pid]))
                pocas = stock_bajo(n, pid, stock_ae(DETALLES[pid])) if hay else None
                if (ag or not hay or pocas) and len(cambios_prov) < MAX_CAMBIOS and toca_buscar(n["id"], bool(ag or not hay)):
                    antes = "se agotó" if (ag or not hay) else f"le quedan solo {pocas} unidades"
                    try:
                        nuevo, por_que = cambiar_proveedor(finanzas.gql, tok, n, pid, fx, DETALLES.get(pid),
                                                           stock_actual=0 if (ag or not hay) else (pocas or 0))
                    except Exception as e:
                        nuevo, por_que = None, f"falló la búsqueda ({str(e)[:60]})"
                    if nuevo:
                        cambios_prov.append(f"• {n['title']}: el proveedor {antes} → cambié SOLO a otro vendedor del mismo "
                                            f"producto con {nuevo.get('stock')} unidades, costo {nuevo['costo']} USD, "
                                            f"{nuevo.get('pedidos') or 0} pedidos: {nuevo['link']}"
                                            + (f" ({nuevo['nota_stock']})" if nuevo.get("nota_stock") else ""))
                        notificar("cambio_proveedor", n["title"], f"El proveedor {antes}. Cambié solo a otro vendedor del mismo "
                                  f"producto: {nuevo.get('stock')} unidades, costo {nuevo['costo']} USD, {nuevo.get('pedidos') or 0} pedidos."
                                  + (f" ({nuevo['nota_stock']})" if nuevo.get("nota_stock") else ""),
                                  nuevo["link"])
                        pid = str(nuevo["pid"])
                        UNIDADES[n["id"]] = nuevo.get("stock")
                        n = {**n, "variants": {"nodes": [{**v, "sku": x["inventoryItem"]["sku"], "inventoryPolicy": "CONTINUE"}
                                                         for v, x in zip((n.get("variants") or {}).get("nodes") or [],
                                                                         nuevos_skus(n, pid, nuevo.get("sku")))]}}
                        ag, rp, hay, pocas, estado_stock = [], [], True, None, "ok (proveedor nuevo)"
                        try:
                            costo, envs, nota = costo_y_envios(tipo, pid, paises, tok_cj, fx, sku_venta=nuevo.get("sku"))
                        except Exception as e:
                            costo, envs, nota = None, {}, f"{type(e).__name__}: {str(e)[:80]}"
                    else:
                        txt = (f"El proveedor {antes} y no encontré otro vendedor del mismo producto ({por_que})"
                               + (": queda Agotado para que nadie pague sin proveedor" if (ag or not hay) else ": lo vuelvo a buscar mañana"))
                        avisos.append(f"• {n['title']}: {txt}")
                        notificar("sin_proveedor" if (ag or not hay) else "stock_bajo", n["title"], txt,
                                  (n.get("link") or {}).get("value") or "")
                elif pocas:  # ya se buscó hace poco (o se usaron los 3 cambios): el aviso de esa búsqueda ya está en el panel
                    avisos.append(f"• {n['title']}: al proveedor le quedan solo {pocas} unidades; busco otro vendedor en la "
                                  "próxima vuelta")
                err = aplicar_stock(finanzas.gql, tok, n["id"], ag, rp)
                if err:
                    avisos.append(f"• {n['title']}: quise marcar el stock y Shopify dijo: {err}")
                else:
                    if ag:
                        agotados.append(f"• {n['title']}: " + ("TODO el producto" if not hay else f"{len(ag)} opción(es) (color)")
                                        + " → aparece como Agotado en la tienda")
                    if rp:
                        repuestos.append(f"• {n['title']}: {len(rp)} opción(es) disponibles otra vez")
            except Exception as e:
                avisos.append(f"• {n['title']}: no pude revisar el stock ({str(e)[:60]})")
        LINKS[n["id"]] = (f"https://es.aliexpress.com/item/{pid}.html" if tipo == "ae"
                          else (n.get("link") or {}).get("value") or "")
        if costo is None:
            avisos.append(f"• {n['title']}: {nota}")
            fotos.append(foto_producto(n, tipo, None, {}, None, cop, fx, estado_stock, nota))
            continue
        sin = [NOMBRE[c] for c in paises if c not in envs]
        cam, hist = cambios((n.get("hist") or {}).get("value"), costo, envs)
        finanzas.gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                     {"m": [{"ownerId": n["id"], "namespace": "hogariva", "key": "costo_historial", "type": "json",
                             "value": json.dumps(hist)}]})
        if cam:
            cambiados.append(f"• {n['title']}: " + " · ".join(cam))
        r = revisar(n, costo, envs, cop)
        try:
            fotos.append(foto_producto(n, tipo, costo, envs, r, cop, fx, estado_stock))
        except Exception:
            pass
        if sin:
            avisos.append(f"• {n['title']}: sin envío hoy a {', '.join(sin)} (sigue publicado ahí)")
        if r["accion"] == "avisar":
            avisos.append(f"• {n['title']}: {r['motivo']}")
        elif r["accion"] == "subir":
            p1, p2, p3 = r["necesario"]
            tv = todas_por_cantidad(n)
            nuevos_precios = ([{"id": v["id"], "price": str(p1)} for v in tv.get(1, [])]
                       + [{"id": v["id"], "price": str(p2), "compareAtPrice": str(p1 * 2)} for v in tv.get(2, [])]
                       + [{"id": v["id"], "price": str(p3)} for v in tv.get(3, [])])
            res = finanzas.gql(tok, "mutation($p: ID!, $v: [ProductVariantsBulkInput!]!) { productVariantsBulkUpdate("
                                    "productId: $p, variants: $v) { userErrors { message } } }", {"p": n["id"], "v": nuevos_precios}) or {}
            err = ((res.get("productVariantsBulkUpdate") or {}).get("userErrors") or [])
            if err:
                avisos.append(f"• {n['title']}: quise subir el precio y Shopify dijo: {err[0]['message']}")
            else:
                a = r["actual"]
                subidos.append(f"• {n['title']}: Lleva 1 ${a[0]:,.0f} → ${p1:,.0f} · Lleva 2 ${a[1]:,.0f} → ${p2:,.0f} "
                               f"(costo hoy {costo:.2f} USD, envío máx {max(envs.values()):.2f} USD; ganaba ${r['peor']:,.0f})"
                               .replace(",", "."))
                notificar("precio", n["title"], f"Subí el precio para no ganar menos de $50.000: Lleva 1 ${a[0]:,.0f} → "
                          f"${p1:,.0f} · Lleva 2 ${a[1]:,.0f} → ${p2:,.0f}".replace(",", "."))
        elif r["accion"] == "sugerir_bajar":
            sugeridos.append(f"• {n['title']}: Lleva 1 está en ${r['actual'][0]:,.0f}; con ${r['necesario'][0]:,.0f} "
                             f"ya ganas $50.000".replace(",", "."))
        else:
            bien += 1
    try:
        por_id = {n["id"]: n for n in nodos}
        guardar_catalogo([ficha_catalogo(por_id[f["shopify_id"]], f, proveedor(por_id[f["shopify_id"]])[1])
                          for f in fotos if f["shopify_id"] in por_id and f.get("stock") != "agotado"])
    except Exception as e:
        avisos.append(f"• No pude guardar el catálogo para los mensajes ({str(e)[:80]})")
    try:
        vts = ventas_por_producto(finanzas.pedidos(tok, dias=90))
        for f in fotos:
            f["ventas"] = vts.get(f["shopify_id"]) or {}
    except Exception as e:
        avisos.append(f"• No pude leer las ventas para el panel ({str(e)[:80]})")
    # 16-dic: visitas, carrito, pago y carritos abandonados por producto (si falta un permiso, el panel lo dice)
    traf, aband, nota_t = {}, {}, ""
    try:
        traf = trafico_por_handle(finanzas.gql, tok)
    except Exception as e:
        nota_t = "visitas: " + ("falta el permiso read_reports en la app de Shopify" if "access" in str(e).lower()
                                else str(e)[:80])
    try:
        aband = abandonados_por_producto(finanzas.gql, tok)
    except Exception as e:
        nota_t += (" · " if nota_t else "") + "carritos: " + ("falta el permiso read_orders" if "access" in str(e).lower()
                                                             else str(e)[:80])
    for f in fotos:
        f["trafico"] = {**(traf.get(f.get("handle")) or {"visitas": 0, "carrito": 0, "pago": 0, "compras": 0}),
                        "abandonados": aband.get(f["shopify_id"], 0), "nota": nota_t}
    try:
        guardar_fotos(fotos)
    except Exception as e:
        avisos.append(f"• No pude guardar la foto de precios para el panel ({str(e)[:80]})")
    try:
        guardar_notificaciones()
    except Exception as e:
        avisos.append(f"• No pude guardar las notificaciones del panel ({str(e)[:80]})")
    partes = [f"💲 Revisión de precios: {len(nodos)} productos · {bien} bien"]
    if subidos:
        partes.append("⬆️ Subí el precio (ganaban menos de $50.000):\n" + "\n".join(subidos))
    if sugeridos:
        partes.append("💡 Podrías bajar el precio (sobra margen; no lo cambié):\n" + "\n".join(sugeridos))
    if cambiados:
        partes.append("📈 Cambió el costo o el envío en el proveedor:\n" + "\n".join(cambiados))
    if cambios_prov:
        partes.append("🔄 Cambié de proveedor solo (para no perder ventas; los pedidos nuevos salen con el proveedor nuevo):\n" + "\n".join(cambios_prov))
    if agotados:
        partes.append("🚫 Agotado en el proveedor (sigue ACTIVO, no lo pasé a borrador; nadie puede comprarlo hasta que "
                      "repongan):\n" + "\n".join(agotados))
    if repuestos:
        partes.append("✅ Volvió el stock:\n" + "\n".join(repuestos))
    if avisos:
        partes.append("⚠️ Revisa:\n" + "\n".join(avisos))
    import os
    silencioso = os.environ.get("SILENCIOSO") == "si" or os.environ.get("TIPO_TAREA") == "panel_tienda"
    if silencioso:  # revisión del panel (cada 3 h): solo avisa lo que cambia la tienda (precio subido, agotado, repuesto)
        partes = [partes[0]] + [x for x in partes[1:] if x.startswith(("⬆️", "🚫", "✅"))]
        if subidos or agotados or repuestos:
            avisar.enviar("\n\n".join(partes))
    elif subidos or sugeridos or avisos or cambiados or agotados or repuestos or cambios_prov:
        avisar.enviar("\n\n".join(partes))
    json.dump({"nota": partes[0] + f" · {len(subidos)} subidos · {len(avisos)} avisos"}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
