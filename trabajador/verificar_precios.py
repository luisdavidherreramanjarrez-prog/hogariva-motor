"""Agente de precios: que ningún producto de la tienda se venda con menos de la ganancia acordada (11-dic).

Todos los días (y cuando Luis lo pide a Hermes) revisa cada producto ACTIVO de la tienda:
1. Costo de HOY en el proveedor (AliExpress: precio normal de la variante más cara con stock, nunca promoción ni
   nuevo comprador; CJ: variante más cara) y envío de hoy a CADA país donde está publicado.
2. Los precios que debería tener (la misma fórmula del panel: $50.000 COP de ganancia en el país con el envío más
   caro, con el 4 % de pago y el Lleva 2 aguantando el 8 % de bienvenida).
3. La ganancia real en cada país (en COP; la tienda convierte a la moneda de cada país).
4. Si gana menos de lo acordado → SUBE los precios solo y avisa (antes → ahora, por qué). Nunca los baja solo: si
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
  nodes { id title handle
    ae: metafield(namespace: "hogariva", key: "ae_pid") { value }
    cj: metafield(namespace: "hogariva", key: "cj_pid") { value }
    link: metafield(namespace: "hogariva", key: "proveedor_link") { value }
    hist: metafield(namespace: "hogariva", key: "costo_historial") { value }
    variants(first: 5) { nodes { id title price compareAtPrice } }
    %s } } }""" % " ".join(f'{cc}: publishedOnPublication(publicationId: "gid://shopify/Publication/{pid}")'
                          for cc, pid in CATALOGOS.items())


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


def variantes(n):
    out = {}
    for v in ((n.get("variants") or {}).get("nodes") or []):
        m = re.search(r"(\d)", v.get("title") or "")
        if m:
            out[int(m.group(1))] = v
    return out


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


def costo_y_envios(tipo, pid, paises, tok_cj, fx):
    """(costo_usd, {cc: envio_usd}, nota) con datos de HOY del proveedor."""
    if tipo == "ae":
        import aliexpress
        import ae_principal
        det = aliexpress.detalle(pid, "MX")
        skus = ae_principal._skus(det)
        if not skus:
            return None, {}, "AliExpress no muestra variantes con precio y stock (¿se agotó?)"
        sku, costo = max(skus, key=lambda x: x[1])
        envs = {}
        for cc in paises:
            r, _ = aliexpress.envio(pid, sku, cc)  # devuelve ((usd, días, servicio), respuesta cruda)
            if r and r[0] is not None:
                envs[cc] = float(r[0])
        return costo, envs, ""
    if tipo == "cj":
        import radar
        p = radar.cotizar(tok_cj, {"pid": pid}, fx)
        if not p:
            return None, {}, "CJ no dio costo o envíos (o ya no llega a 3 países)"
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
        nodos += pr.get("nodes") or []
        if not (pr.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = pr["pageInfo"]["endCursor"]
    try:  # para los productos viejos que no tienen el proveedor guardado en Shopify
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            tablero = n8n_tablas.filas(db, "Candidatos supervisor", "proveedor_link IS NOT NULL AND proveedor_link <> ''", (), limite=3000)
    except Exception:
        tablero = []
    subidos, sugeridos, avisos, bien, cambiados = [], [], [], 0, []
    for n in nodos:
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
            continue
        if not paises:
            avisos.append(f"• {n['title']}: no está habilitado en ningún país (no lo ve nadie en la tienda)")
            continue
        try:
            costo, envs, nota = costo_y_envios(tipo, pid, paises, tok_cj, fx)
        except Exception as e:
            costo, envs, nota = None, {}, f"{type(e).__name__}: {str(e)[:80]}"
        if costo is None:
            avisos.append(f"• {n['title']}: {nota}")
            continue
        sin = [NOMBRE[c] for c in paises if c not in envs]
        cam, hist = cambios((n.get("hist") or {}).get("value"), costo, envs)
        finanzas.gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                     {"m": [{"ownerId": n["id"], "namespace": "hogariva", "key": "costo_historial", "type": "json",
                             "value": json.dumps(hist)}]})
        if cam:
            cambiados.append(f"• {n['title']}: " + " · ".join(cam))
        r = revisar(n, costo, envs, cop)
        if sin:
            avisos.append(f"• {n['title']}: sin envío hoy a {', '.join(sin)} (sigue publicado ahí)")
        if r["accion"] == "avisar":
            avisos.append(f"• {n['title']}: {r['motivo']}")
        elif r["accion"] == "subir":
            p1, p2, p3 = r["necesario"]
            vs = variantes(n)
            cambios = [{"id": vs[1]["id"], "price": str(p1)}, {"id": vs[2]["id"], "price": str(p2), "compareAtPrice": str(p1 * 2)}]
            if 3 in vs:
                cambios.append({"id": vs[3]["id"], "price": str(p3)})
            res = finanzas.gql(tok, "mutation($p: ID!, $v: [ProductVariantsBulkInput!]!) { productVariantsBulkUpdate("
                                    "productId: $p, variants: $v) { userErrors { message } } }", {"p": n["id"], "v": cambios}) or {}
            err = ((res.get("productVariantsBulkUpdate") or {}).get("userErrors") or [])
            if err:
                avisos.append(f"• {n['title']}: quise subir el precio y Shopify dijo: {err[0]['message']}")
            else:
                a = r["actual"]
                subidos.append(f"• {n['title']}: Lleva 1 ${a[0]:,.0f} → ${p1:,.0f} · Lleva 2 ${a[1]:,.0f} → ${p2:,.0f} "
                               f"(costo hoy {costo:.2f} USD, envío máx {max(envs.values()):.2f} USD; ganaba ${r['peor']:,.0f})"
                               .replace(",", "."))
        elif r["accion"] == "sugerir_bajar":
            sugeridos.append(f"• {n['title']}: Lleva 1 está en ${r['actual'][0]:,.0f}; con ${r['necesario'][0]:,.0f} "
                             f"ya ganas $50.000".replace(",", "."))
        else:
            bien += 1
    partes = [f"💲 Revisión de precios: {len(nodos)} productos · {bien} bien"]
    if subidos:
        partes.append("⬆️ Subí el precio (ganaban menos de $50.000):\n" + "\n".join(subidos))
    if sugeridos:
        partes.append("💡 Podrías bajar el precio (sobra margen; no lo cambié):\n" + "\n".join(sugeridos))
    if cambiados:
        partes.append("📈 Cambió el costo o el envío en el proveedor:\n" + "\n".join(cambiados))
    if avisos:
        partes.append("⚠️ Revisa:\n" + "\n".join(avisos))
    if subidos or sugeridos or avisos or cambiados:
        avisar.enviar("\n\n".join(partes))
    json.dump({"nota": partes[0] + f" · {len(subidos)} subidos · {len(avisos)} avisos"}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
