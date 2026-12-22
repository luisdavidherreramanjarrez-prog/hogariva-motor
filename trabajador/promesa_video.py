"""Lo que el video DICE que trae = lo que el proveedor MANDA (22-dic, Luis: "lo que diga el video que trae, el proveedor
lo mande, y sea todo verídico: esa es la coherencia que manejamos nosotros").

Pasó con el kit de baño: los videos mostraban cepillo Y destapador y el proveedor solo manda el cepillo. No siempre es
culpa del proveedor: la del video puede vender un COMBO o dar un regalo. Por eso la referencia es el video, uno por uno:
  1. promesa(): con la voz, el texto y 6 capturas, qué recibe la clienta en UN pedido (piezas, cantidades, regalos). Lo
     que solo sale de utilería (el inodoro, la comida, la ropa) no cuenta.
  2. falta(): de esa lista, qué NO viene en el paquete del proveedor (ficha completa + foto).
  3. escoger(): entre los proveedores ya calificados gana el primero que cumple con TODOS los videos; si ninguno, el que
     cumple con más. Los videos que prometen algo que no se manda no entran. Los respaldos también tienen que cumplir.
Sin respuesta de la IA no se da por bueno. Solo IA gratis. No toca los videos que ya están en el calendario.
"""
import re
import tempfile

PROMPT_VIDEO = """These are frames, in order, of ONE shopping video about: "{producto}".
Voice: "{voz}"
Caption: "{texto}"
List what this video tells or clearly shows that the buyer RECEIVES in ONE order:
- the main product;
- every separate piece presented as part of the set (e.g. brush, plunger, holder);
- quantities it states ("comes with 40 refills", "set of 3", "two pack");
- free gifts or other products bundled in the offer.
Do NOT list props or things used only to demonstrate (furniture, food, clothes, toilet, other items in the room), nor
colors, features, sizes or prices. If unsure whether something is included or a prop, leave it out unless the voice or
text says it is included.
Answer ONLY JSON: {{"recibe": [{{"pieza": "short English name", "es": "nombre corto en español", "cantidad": number,
"principal": true/false}}]}}"""

PROMPT_PAQUETE = """A supplier ships this package for one order: "{paquete}".{foto}
A video promises the buyer will receive: {lista}.
Which promised items or quantities are NOT in the supplier's package? An item is included if the supplier data says so
or the supplier photo clearly shows it as part of the product. If neither does, it is missing. The same thing with
another name is included. A smaller quantity than promised is missing.
Answer ONLY JSON: {{"faltan": ["missing item in Spanish"]}}"""


def _limpio(html, n=900):
    """Texto de la ficha; si trae lista del paquete ("Packing list"), esa parte va primero."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(html or ""))).strip()
    m = re.search(r"(pack(?:ing|age)\s*(?:list|includ|content)|what'?s in the box|includes?\s*:)", t, re.I)
    return (t[m.start():m.start() + 400] + " | " + t[:n - 400]) if m else t[:n]


def paquete(pv, cj=None, ae=None):
    """Todo lo que dice el proveedor que manda: nombre, modelo exacto y ficha."""
    nombre = pv.get("nombre_cj") or pv.get("nombre") or ""
    partes = [nombre, f"model: {pv['variante']}" if pv.get("variante") else ""]
    try:
        if pv.get("fuente") == "AliExpress":
            if ae is None:
                import aliexpress
                ae = lambda pid: aliexpress.detalle(pid, pais="US")
            b = (ae(pv["pid"]) or {}).get("ae_item_base_info_dto") or {}
            partes += [b.get("subject") or "", _limpio(b.get("detail"))]
        else:
            if cj is None:
                import radar
                tok = radar.cj_token()
                cj = lambda pid: radar.cj_get(tok, "/product/query", pid=pid)
            d = (cj(pv["pid"]) or {}).get("data") or {}
            partes += [d.get("productNameEn") or "", _limpio(d.get("description"))]
    except BaseException as e:  # radar.cj_token puede terminar con SystemExit
        if isinstance(e, KeyboardInterrupt):
            raise
    return " · ".join(dict.fromkeys(p for p in partes if p))[:1500]


def hechos(titulo, pv, paq="", pagina=""):
    """Lo que SÍ es verdad del producto y de la tienda, para comparar lo que promete un video."""
    from trabajador import usa
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(pagina or ""))).strip()
    return (f"Product: {titulo}. One model only"
            + (f" ({pv['variante']})" if pv.get("variante") else "") + ", no choice of color or size. "
            + usa.entrega(pv) + " Free shipping in the US. Returns: 14 days if you change your mind, 30 days if it arrives "
            "damaged. No warranty beyond that. We sell only the physical product: no chemicals, liquids or cleaners included. "
            + (f"Our page says: {t[:600]} " if t else "") + (f"Supplier data: {paq[:900]}" if paq else "")).strip()


PAGINA = """query($h: String!) { productByIdentifier(identifier: {handle: $h}) { title descriptionHtml
  metafields(first: 40, namespace: "hogariva") { nodes { key value } } } }"""


def hechos_de_tienda(handle, gql=None, tok=None, paquete_fn=None):
    """hechos() con lo que dice hoy la página (ya revisada) y su proveedor actual. '' si Shopify no responde."""
    try:
        if gql is None:
            from trabajador import finanzas
            gql, tok = finanzas.gql, finanzas.token()
        d = gql(tok, PAGINA, {"h": handle}) or {}
        n = (d.get("data", d) or {}).get("productByIdentifier")
        if not n:
            return ""
        mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
        pv = {"fuente": mf.get("proveedor") or "CJ", "pid": mf.get("ae_pid") or mf.get("cj_pid"), "variante": mf.get("variante"),
              "origen": mf.get("origen_envio") or "US"}
        m = re.search(r"up to (\d+) business|(\d+) business days or less", n.get("descriptionHtml") or "")
        pv["dias_max"] = int(m.group(1) or m.group(2)) if m else None
        return hechos(n["title"], pv, (paquete_fn or paquete)(pv), n.get("descriptionHtml"))
    except Exception:
        return ""


def capturas(mp4, dur):
    from contenido import cta_video
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(mp4)
        f.flush()
        return cta_video.cuadros(f.name, dur or 15, n=6)


def promesa(mp4, producto, voz="", texto="", dur=None, ver=None, fotos=None):
    """[{pieza, es, cantidad, principal}] o None si no se pudo saber."""
    if ver is None:
        import ojos
        ver = ojos.ver
    try:
        fs = fotos if fotos is not None else capturas(mp4, dur)
        if not fs:
            return None
        o = ver(PROMPT_VIDEO.format(producto=str(producto)[:120], voz=str(voz or "(no voice)")[:1200],
                                    texto=str(texto or "")[:300]), fs, max_tokens=400)
    except Exception:
        return None
    if not isinstance(o, dict) or not isinstance(o.get("recibe"), list):
        return None
    out = []
    for x in o["recibe"][:10]:
        if not isinstance(x, dict) or not str(x.get("pieza") or "").strip():
            continue
        try:
            n = max(1, int(float(x.get("cantidad") or 1)))
        except (TypeError, ValueError):
            n = 1
        out.append({"pieza": str(x["pieza"]).strip()[:60], "es": str(x.get("es") or x["pieza"]).strip()[:60],
                    "cantidad": n, "principal": x.get("principal") is True})
    return out or None


def simple(prom):
    """Solo promete el producto, de a uno: ya se comprobó que el proveedor manda el mismo."""
    return len(prom) == 1 and prom[0]["cantidad"] == 1


def falta(prom, paq, foto=None, ver=None):
    """[lo que el video promete y el proveedor no manda] ([] = cumple) o None si no se pudo saber."""
    if prom is None:
        return None
    if simple(prom):
        return []
    if not paq and not foto:
        return None
    if ver is None:
        import ojos
        ver = ojos.ver
    try:
        o = ver(PROMPT_PAQUETE.format(paquete=paq or "?", foto=" The image is the supplier's main photo." if foto else "",
                                      lista=", ".join(f"{x['cantidad']} x {x['pieza']}" for x in prom)),
                [foto] if foto else [], max_tokens=200)
    except Exception:
        return None
    if not isinstance(o, dict) or not isinstance(o.get("faltan"), list):
        return None
    return [str(x).strip()[:60] for x in o["faltan"] if str(x).strip()]


def escoger(proveedor, promesas, paquete_fn=None, foto_fn=None, ver=None):
    """promesas: {url: lista|None}. Devuelve (proveedor elegido con sus respaldos, {url: faltan|None})."""
    paquete_fn = paquete_fn or paquete
    if foto_fn is None:
        from trabajador import coherencia
        foto_fn = coherencia._imagen
    base = {k: v for k, v in proveedor.items() if k != "respaldos"}
    revisados = []
    for pv in [base] + list(proveedor.get("respaldos") or []):
        memo, res = {}, {}
        paq = foto = None
        for url, prom in promesas.items():
            if prom is None or simple(prom):
                res[url] = falta(prom, "")
                continue
            if paq is None:
                paq, foto = paquete_fn(pv), foto_fn(pv["img"]) if pv.get("img") else None
            k = tuple(sorted((x["pieza"].lower(), x["cantidad"]) for x in prom))
            if k not in memo:
                memo[k] = falta(prom, paq, foto, ver)
            res[url] = memo[k]
        revisados.append((pv, res, sum(1 for f in res.values() if f == [])))
    elegido, res, n = max(revisados, key=lambda x: x[2])  # empate: el primero, que es el de mejor nota
    sirven = {u for u, f in res.items() if f == []}
    resp = [pv for pv, r2, _ in revisados if pv is not elegido and all(r2.get(u) == [] for u in sirven)]
    return {**{k: base[k] for k in ("ok", "coherente_ok") if k in base}, **elegido, "respaldos": resp}, res
