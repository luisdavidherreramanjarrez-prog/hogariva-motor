"""Vías hacia la tienda (22-dic, Luis: "saber de dónde viene cada lead, su estado, de dónde viene cada compra y el
rendimiento de las vías, porque tenemos varias vías hacia la tienda").

Cada 3 horas, para los últimos 7 y 30 días:
  - visitas, carritos, llegadas al pago (informes de Shopify), en total y solo desde Estados Unidos;
  - compras e ingresos de cada vía: la de la última visita antes de comprar; solo pedidos pagados y no cancelados;
  - leads: quien le escribió a Emma (por red) y quien dejó el correo (por la etiqueta "via-…" del formulario).
Lo que no se puede saber se dice ("sin identificar"); nunca se reparte ni se adivina. Aquí no se guardan correos.
No usa IA. Costo: 0.
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SQL = "CREATE TABLE IF NOT EXISTS bm.vias (dias int PRIMARY KEY, datos jsonb NOT NULL, medido timestamptz NOT NULL DEFAULT now())"
VENTANAS = (7, 30)
NOMBRES = {"emma_ig": "Emma en Instagram", "emma_fb": "Emma en Facebook", "instagram": "Instagram (perfil y reels)",
           "facebook": "Facebook", "pinterest": "Pinterest", "correo": "Correos", "tiktok": "TikTok", "buscador": "Buscadores",
           "directo": "Directo o sin rastro", "otra": "Otras páginas", "nada": "Sin identificar"}
CERO = {"visitas": 0, "usa": 0, "carrito": 0, "pago": 0, "leads": 0, "compras": 0, "ingresos": 0.0}
SESIONES = ("FROM sessions SHOW sessions, sessions_with_cart_additions, sessions_that_reached_checkout {w}"
            "GROUP BY referrer_source, referrer_name, utm_source, utm_medium SINCE -{d}d UNTIL today ORDER BY sessions DESC LIMIT 500")
# Visitas que ENTRARON por la página del producto (Shopify no da las que pasaron de una página a otra)
ENTRADAS = ("FROM sessions SHOW sessions, sessions_with_cart_additions, sessions_that_reached_checkout "
            "WHERE landing_page_path CONTAINS '/products/' {w}GROUP BY landing_page_path, referrer_source, referrer_name, utm_source, utm_medium "
            "SINCE -{d}d UNTIL today ORDER BY sessions DESC LIMIT 1000")
# 22-dic (Luis): quien no comenta y toca el link del perfil entra por la página "As seen in our videos"
PERFIL = ("FROM sessions SHOW sessions, sessions_with_cart_additions, sessions_that_reached_checkout "
          "WHERE landing_page_path CONTAINS '/pages/videos' {w}GROUP BY utm_source SINCE -{d}d UNTIL today ORDER BY sessions DESC LIMIT 100")
PROD0 = {"visitas": 0, "usa": 0, "carrito": 0, "pago": 0, "compras": 0, "unidades": 0, "ingresos": 0.0}
# 22-dic (Luis): qué hace cada persona en la tienda con el link que le mandó Emma
PERSONAS = ("FROM sessions SHOW sessions, sessions_with_cart_additions, sessions_that_reached_checkout WHERE utm_source IN ('emma-ig', 'emma-fb') "
            "GROUP BY utm_campaign SINCE -{d}d UNTIL today ORDER BY sessions DESC LIMIT 1000")
PASOS = ["Escribió", "Recibió el link", "Entró a la tienda", "Agregó al carrito", "Llegó al pago", "Compró"]
PEDIDOS = """query($c: String, $q: String) { orders(first: 100, after: $c, query: $q) { nodes { createdAt test cancelledAt
  displayFinancialStatus totalPriceSet { shopMoney { amount } }
  lineItems(first: 20) { nodes { quantity product { handle } discountedTotalSet { shopMoney { amount } } } } customerJourneySummary { customerOrderIndex
  firstVisit { source utmParameters { source medium campaign } } lastVisit { source utmParameters { source medium campaign } } } }
  pageInfo { hasNextPage endCursor } } }"""
CORREOS = """query($c: String) { customers(first: 100, after: $c, query: "tag:'guia-closet'") { nodes { id createdAt numberOfOrders tags amountSpent { amount }
  defaultEmailAddress { marketingState } } pageInfo { hasNextPage endCursor } } }"""


def via(utm="", medio="", nombre="", tipo=""):
    """La vía de una visita. Manda la marca que pusimos en el link (utm); si no hay, la página de donde vino."""
    u, m, n, t = (str(x or "").strip().lower() for x in (utm, medio, nombre, tipo))
    if u in ("emma-ig", "emma-fb"):
        return u.replace("-", "_")
    if m == "email" or u in ("email", "shopify_email", "shopify-email", "newsletter"):
        return "correo"
    for x in (u, n):
        if "pinterest" in x:
            return "pinterest"
        if x in ("ig", "instagram") or "instagram" in x:
            return "instagram"
        if x in ("fb", "facebook") or "facebook" in x or "messenger" in x:
            return "facebook"
        if "tiktok" in x:
            return "tiktok"
    if t == "search" or re.search(r"\b(google|bing|yahoo|duckduckgo|ecosia)\b", n):
        return "buscador"
    if t == "direct" or n == "direct":
        return "directo"
    if u or n and "unknown" not in n or t:
        return "otra"
    return "nada"


def _filas(gql, tok, consulta):
    d = gql(tok, '{ shopifyqlQuery(query: "%s") { parseErrors tableData { rows } } }' % consulta, {}) or {}
    q = d.get("shopifyqlQuery") or {}
    if q.get("parseErrors"):
        raise RuntimeError("ShopifyQL: " + str(q["parseErrors"])[:120])
    return (q.get("tableData") or {}).get("rows") or []


def _todos(gql, tok, consulta, campo, **v):
    out, cur = [], None
    for _ in range(20):
        c = (gql(tok, consulta, {"c": cur, **v}) or {}).get(campo) or {}
        out += c.get("nodes") or []
        if not (c.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = c["pageInfo"]["endCursor"]
    return out


def _handle(ruta):
    m = re.search(r"/products/([^/?#]+)", str(ruta or ""))
    return m.group(1) if m else ""


def _visita(v):
    p = (v or {}).get("utmParameters") or {}
    return via(p.get("source"), p.get("medium"), (v or {}).get("source"))


def _fecha(t):
    return dt.datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def camino(p, marcas=None):
    """Hasta dónde llegó una persona: 0 (escribió) a 5 (compró). None en "tienda" = su link es de antes de las marcas."""
    ms = [(marcas or {}).get(m) for m in p.get("marcas") or []]
    ms = [m for m in ms if m]
    t = {k: sum(m[k] for m in ms) for k in ("visitas", "carrito", "pago", "compras", "ingresos")}
    paso = 5 if t["compras"] else 4 if t["pago"] else 3 if t["carrito"] else 2 if t["visitas"] else 1 if p.get("enviado") else 0
    return {**t, "paso": paso, "sin_rastro": bool(p.get("enviado")) and not p.get("marcas")}


TIPOS = ["ready", "ship", "size", "trust", "price", "returns"]


def tipos(personas, marcas=None):
    """{tipo de persona: {"personas", "entraron", "carrito", "pago", "compraron", "ingresos", "productos": {producto: n}}} de los leads de Emma.
    "" = todavía no se sabe. Cada persona cuenta una sola vez, en el paso más lejano al que llegó."""
    out = {}
    for p in personas or []:
        if p.get("prueba"):
            continue
        t = p.get("tema") if p.get("tema") in TIPOS else ""
        x, c = out.setdefault(t, {"personas": 0, "entraron": 0, "carrito": 0, "pago": 0, "compraron": 0, "ingresos": 0.0, "productos": {}}), camino(p, marcas)
        x["personas"] += 1
        for k, paso in (("entraron", 2), ("carrito", 3), ("pago", 4), ("compraron", 5)):
            x[k] += c["paso"] >= paso
        x["ingresos"] = round(x["ingresos"] + c["ingresos"], 2)
        if p.get("producto"):
            x["productos"][p["producto"]] = x["productos"].get(p["producto"], 0) + 1
    return out


def que_frena(ts):
    """Qué conviene arreglar según las dudas. Con menos de 10 personas con duda no se concluye."""
    dudas = {t: x for t, x in (ts or {}).items() if t not in ("", "ready")}
    n = sum(x["personas"] for x in dudas.values())
    if n < 10:
        return ("Todavía nadie llega" if not n else "Va 1 persona" if n == 1 else f"Van {n} personas") + " con una duda clara. Desde 10 te digo qué conviene arreglar primero."
    t = max(dudas, key=lambda k: dudas[k]["personas"])
    arreglo = {"size": "pon las medidas en las fotos y en los videos", "ship": "di en el video en cuánto llega", "trust": "muestra más cómo se protege el pedido",
               "price": "explica mejor qué incluye el precio y el Buy 2", "returns": "di más temprano cómo es la devolución"}[t]
    pr = max(dudas[t]["productos"].items(), key=lambda kv: kv[1], default=None)
    return (f"Lo que más frena: {TIPO_ES[t].lower()} ({dudas[t]['personas']} de {n} personas con dudas). Conviene: {arreglo}"
            + (f", empezando por {pr[0]}" if pr else "") + ".")


TIPO_ES = {"ready": "Ya lo quiere", "ship": "Duda de la entrega", "size": "Duda de la medida", "trust": "Duda si es confiable", "price": "Duda del precio",
           "returns": "Duda de la devolución", "": "Todavía no se sabe"}


def leads_emma(url=None, clave=None):
    """[{red, fecha, producto, estado, nombre, prueba}] de quien le escribió a Emma. None si no se pudo leer."""
    url, clave = url or os.environ.get("VENTAS_URL", ""), clave or os.environ.get("REVISAR_CLAVE", "")
    if not (url and clave):
        return None
    try:
        import requests
        r = requests.get(url.rstrip("/") + "/panel/personas", headers={"x-clave": clave}, timeout=10)
        return (r.json() or {}).get("personas") if r.status_code == 200 else None
    except Exception:
        return None


DUDAS = {"size": ("📏", "¿Me cabe?"), "ship": ("🚚", "¿Cuándo llega?"), "box": ("📦", "¿Qué trae la caja?"), "trust": ("🛡️", "¿Es seguro comprar?")}


def toques(url=None, clave=None):
    """Qué dudas tocan en la página del producto (30 días). None si no se pudo leer."""
    url, clave = url or os.environ.get("VENTAS_URL", ""), clave or os.environ.get("REVISAR_CLAVE", "")
    if not (url and clave):
        return None
    try:
        import requests
        r = requests.get(url.rstrip("/") + "/panel/toques", headers={"x-clave": clave}, timeout=8)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def medir(dias, gql, tok, emma=None, ahora=None):
    """{"vias": {vía: números}, "recompras", "correos", "productos": {handle: números + "vias"}, "faltan": [lo que no se pudo leer]}"""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    desde = ahora - dt.timedelta(days=dias)
    vs, faltan, recompras, correos = {}, [], 0, {"total": 0, "compraron": 0, "suscritas": 0, "lista": []}
    de = lambda k: vs.setdefault(k, dict(CERO))
    productos, marcas = {}, {}
    marca = lambda k: marcas.setdefault(k, {"visitas": 0, "carrito": 0, "pago": 0, "compras": 0, "ingresos": 0.0})
    prod = lambda h: productos.setdefault(h, {**PROD0, "vias": {}})
    try:
        for r in _filas(gql, tok, SESIONES.format(w="", d=dias - 1)):
            x = de(via(r.get("utm_source"), r.get("utm_medium"), r.get("referrer_name"), r.get("referrer_source")))
            for k, c in (("visitas", "sessions"), ("carrito", "sessions_with_cart_additions"), ("pago", "sessions_that_reached_checkout")):
                x[k] += int(float(r.get(c) or 0))
        for r in _filas(gql, tok, SESIONES.format(w="WHERE session_country = 'United States' ", d=dias - 1)):
            de(via(r.get("utm_source"), r.get("utm_medium"), r.get("referrer_name"), r.get("referrer_source")))["usa"] += int(float(r.get("sessions") or 0))
    except Exception as e:
        faltan.append(f"visitas ({type(e).__name__})")
    try:
        for r in _filas(gql, tok, PERSONAS.format(d=dias - 1)):
            if r.get("utm_campaign"):
                x = marca(r["utm_campaign"])
                for k, c in (("visitas", "sessions"), ("carrito", "sessions_with_cart_additions"), ("pago", "sessions_that_reached_checkout")):
                    x[k] += int(float(r.get(c) or 0))
    except Exception as e:
        faltan.append(f"el camino de cada persona ({type(e).__name__})")
    try:
        for w in ("", "AND session_country = 'United States' "):
            for r in _filas(gql, tok, ENTRADAS.format(w=w, d=dias - 1)):
                h, n = _handle(r.get("landing_page_path")), int(float(r.get("sessions") or 0))
                if not h:
                    continue
                x = prod(h)
                if w:
                    x["usa"] += n
                    continue
                k = via(r.get("utm_source"), r.get("utm_medium"), r.get("referrer_name"), r.get("referrer_source"))
                x["visitas"] += n
                x["vias"][k] = x["vias"].get(k, 0) + n
                x["carrito"] += int(float(r.get("sessions_with_cart_additions") or 0))
                x["pago"] += int(float(r.get("sessions_that_reached_checkout") or 0))
    except Exception as e:
        faltan.append(f"entradas por producto ({type(e).__name__})")
    perfil = {"visitas": 0, "usa": 0, "carrito": 0, "pago": 0}
    try:
        for r in _filas(gql, tok, PERFIL.format(w="", d=dias - 1)):
            for k, c in (("visitas", "sessions"), ("carrito", "sessions_with_cart_additions"), ("pago", "sessions_that_reached_checkout")):
                perfil[k] += int(float(r.get(c) or 0))
        for r in _filas(gql, tok, PERFIL.format(w="AND session_country = 'United States' ", d=dias - 1)):
            perfil["usa"] += int(float(r.get("sessions") or 0))
    except Exception as e:
        faltan.append(f"página de los videos ({type(e).__name__})")
    try:
        for o in _todos(gql, tok, PEDIDOS, "orders", q=f"created_at:>='{desde:%Y-%m-%dT%H:%M:%SZ}'"):
            if o.get("test") or o.get("cancelledAt") or o.get("displayFinancialStatus") not in ("PAID", "PARTIALLY_REFUNDED"):
                continue
            j = o.get("customerJourneySummary") or {}
            x = de(_visita(j.get("lastVisit") or j.get("firstVisit")))
            x["compras"] += 1
            x["ingresos"] = round(x["ingresos"] + float(((o.get("totalPriceSet") or {}).get("shopMoney") or {}).get("amount") or 0), 2)
            for v in (j.get("lastVisit"), j.get("firstVisit")):
                u = (v or {}).get("utmParameters") or {}
                if str(u.get("source") or "").startswith("emma-") and u.get("campaign"):
                    z = marca(u["campaign"])
                    z["compras"] += 1
                    z["ingresos"] = round(z["ingresos"] + float(((o.get("totalPriceSet") or {}).get("shopMoney") or {}).get("amount") or 0), 2)
                    break
            vistos = set()
            for li in (o.get("lineItems") or {}).get("nodes") or []:
                h = (li.get("product") or {}).get("handle")
                if not h:
                    continue
                y = prod(h)
                y["compras"] += h not in vistos
                vistos.add(h)
                y["unidades"] += int(li.get("quantity") or 0)
                y["ingresos"] = round(y["ingresos"] + float(((li.get("discountedTotalSet") or {}).get("shopMoney") or {}).get("amount") or 0), 2)
            recompras += int(j.get("customerOrderIndex") or 1) > 1
    except Exception as e:
        faltan.append(f"compras ({type(e).__name__})")
    try:
        for c in _todos(gql, tok, CORREOS, "customers"):
            if _fecha(c["createdAt"]) < desde:
                continue
            m = next((t[4:] for t in c.get("tags") or [] if t.startswith("via-")), "")
            de(m if m in NOMBRES else "nada")["leads"] += 1
            correos["total"] += 1
            correos["lista"].append({"id": str(c.get("id") or "").split("/")[-1], "via": m if m in NOMBRES else "nada", "fecha": _fecha(c["createdAt"]).timestamp(),
                                     "compras": int(c.get("numberOfOrders") or 0), "gastado": float((c.get("amountSpent") or {}).get("amount") or 0)})
            correos["compraron"] += int(c.get("numberOfOrders") or 0) > 0
            correos["suscritas"] += (c.get("defaultEmailAddress") or {}).get("marketingState") == "SUBSCRIBED"
    except Exception as e:
        faltan.append(f"correos ({type(e).__name__})")
    if emma is None:
        faltan.append("personas que escribieron a Emma")
    for p in emma or []:
        if not p.get("prueba") and float(p.get("fecha") or 0) >= desde.timestamp():
            de({"instagram": "emma_ig", "facebook": "emma_fb"}.get(p.get("red"), "nada"))["leads"] += 1
    return {"vias": vs, "recompras": recompras, "correos": correos, "productos": productos, "marcas": marcas, "perfil": perfil, "faltan": faltan}


def leer(db):
    """{dias: {**datos, "medido"}} para el panel. {} si todavía no se ha medido."""
    try:
        db.execute(SQL)
        return {d: {**(x if isinstance(x, dict) else json.loads(x)), "medido": m}
                for d, x, m in db.execute("SELECT dias, datos, medido FROM bm.vias").fetchall()}
    except Exception:
        return {}


def conclusion(x, dias=7):
    """Lo que dicen los números, sin exagerar."""
    vs = (x or {}).get("vias") or {}
    if any(f.startswith(("visitas", "compras")) for f in (x or {}).get("faltan") or []):
        return "Faltan datos: no saco conclusiones hasta poder leer visitas y compras."
    t = {k: sum(v[k] for v in vs.values()) for k in CERO}
    if not t["visitas"]:
        return "Todavía no hay visitas en este periodo."
    ls = []
    if t["compras"]:
        k = max(vs, key=lambda k: (vs[k]["ingresos"], vs[k]["compras"]))
        ls.append(f"La vía que más vende: {NOMBRES[k]} ({vs[k]['compras']} compras, ${vs[k]['ingresos']:.2f}).")
    else:
        ls.append(f"{t['visitas']} visitas y ninguna compra todavía.")
    p = 100 * t["usa"] / t["visitas"]
    ls.append(f"Desde Estados Unidos: {t['usa']} de {t['visitas']} ({p:.0f} %)."
              + (" Es lo primero que hay que subir: solo vendemos allá." if p < 50 else ""))
    if t["visitas"] < 300:
        ls.append("Son pocas visitas para decidir cuál vía es mejor.")
    return " ".join(ls)


def resumen_semanal(db, x, enviar=None, ahora=None):
    """Los domingos desde las 6 p. m. de Colombia, una sola vez."""
    b = (ahora or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone(dt.timedelta(hours=-5)))
    if b.weekday() != 6 or b.hour < 18 or not x.get("vias"):
        return False
    db.execute("CREATE TABLE IF NOT EXISTS bm.semana_marcas (clave text PRIMARY KEY, creado timestamptz DEFAULT now())")
    if not db.execute("INSERT INTO bm.semana_marcas (clave) VALUES (%s) ON CONFLICT DO NOTHING RETURNING clave", (f"vias:{b:%Y-%m-%d}",)).fetchone():
        return False
    filas = sorted(x["vias"].items(), key=lambda kv: (-kv[1]["compras"], -kv[1]["leads"], -kv[1]["visitas"]))
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    enviar("🧭 De dónde llegaron esta semana\n" + "\n".join(
        f"• {NOMBRES[k]}: {v['visitas']} visitas, {v['leads']} leads, {v['compras']} compras" for k, v in filas)
        + "\n\n➡️ " + conclusion(x))
    return True


def correr(db, gql=None, tok=None, emma=None, enviar=None, ahora=None):
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
        emma = leads_emma()
    out = {}
    for d in VENTANAS:
        x = medir(d, gql, tok, emma, ahora)
        db.execute("INSERT INTO bm.vias (dias, datos) VALUES (%s, %s) ON CONFLICT (dias) DO UPDATE SET datos = EXCLUDED.datos, medido = now()",
                   (d, json.dumps(x)))
        out[d] = x
    resumen_semanal(db, out[7], enviar, ahora)
    return out


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump({str(k): v for k, v in r.items()}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
