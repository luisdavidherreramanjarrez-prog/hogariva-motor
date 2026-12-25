"""Coherencia del catálogo (21-dic, Luis): "lo que hay que corregir es que todo genere confianza y mantenga firmemente
la coherencia… que no vuelva a pasar… necesitamos buenos supervisores en varios campos".

Pasó: "Durable Spin Mop & Bucket Set" se publicó con fotos y proveedor de UN ENGRANAJE de repuesto de $0,50 (la página
prometía el set completo), y el guante quitapelos tenía collages del proveedor con OTROS productos y fotos de "3PCS".

Este módulo revisa, con las IA gratis (sin Claude):
  1. FOTOS: de las fotos del proveedor solo quedan las que muestran el MISMO producto que se vende, de a UNA unidad,
     sin otros productos al lado ni collages de variantes, y sin "x2 / x3 / 3PCS".
  2. PRODUCTO: que lo que vende el proveedor sea lo que promete la página (no un repuesto, recambio, accesorio o una
     pieza suelta de un set; no otro producto).
  3. PROMESAS (sin IA): la entrega que dice la página coincide con de dónde sale; los precios tachados son el precio
     real de comprarlas sueltas; el Buy 2 ahorra de verdad.
Si la IA no responde, se queda del lado seguro: solo la foto principal del proveedor y el producto NO se da por bueno.
"""
import html as _h
import json
import re

PROMPT_FOTOS = """We sell ONE product: "{titulo}".{modelo}
Image R is the reference photo of that product. Then come numbered candidate photos from the supplier.
For EACH candidate decide if it is GOOD for the product page:
- good = it shows the SAME product as R (same type, shape and function; color may differ), alone or in use;
- bad  = it shows a DIFFERENT product or several different products (collage of other items, accessories, "you may
         also like"), OR it shows a multi-pack ("x2", "x3", "2PCS", "3PCS", several units for sale), OR it shows
         MORE THAN ONE unit of this product even as decoration (two or three trees in a room, several shelves stacked
         or installed one above another) because the customer buys ONE — but ONE product made of joined parts (a
         double-compartment bag, a set sold together) is fine, OR it has a black/broken background or a watermark of
         another brand, OR it is a
         different design/model than R, OR it is mostly a size chart / text with no product, OR an unrelated close-up.
Answer ONLY JSON: {{"fotos": [{{"n": number, "ok": true/false, "por_que": "max 8 words"}}]}}"""

PROMPT_PRODUCTO = """A US store page sells: "{titulo}".
Page promises: "{promesa}".
What the supplier actually ships (supplier data): "{proveedor}".
{foto_txt}
Is the supplier shipping the SAME COMPLETE product the page promises? It is NOT the same if the supplier ships a spare
part, replacement piece, refill, accessory, a single piece of a set the page sells as complete, or a different item.
KITS: look at every separate piece the TITLE names (e.g. "brush and plunger set"). In "faltan" put each of those pieces
the supplier does NOT ship; then it is NOT the same. Extra items seen only in image B may be another seller's bundle:
never put them in "faltan" and do not reject because of them.
Answer ONLY JSON: {{"coherente": true/false, "faltan": ["missing piece in Spanish"], "motivo": "short reason in Spanish (max 20 words)"}}"""


def _imagen(url):
    try:
        import ia
        return ia.bajar_imagen(url)
    except Exception:
        return None


def revisar_fotos(urls, ref_url, titulo, ver=None, bajar=None, modelo=""):
    """(buenas, malas). malas = [(url, por qué)]. Si la IA no responde: solo la primera (la principal del proveedor)."""
    bajar = bajar or _imagen
    if ver is None:
        import ojos
        ver = ojos.ver
    urls = [u for u in dict.fromkeys(urls or []) if u]
    if not urls:
        return [], []
    ref = bajar(ref_url) if ref_url else None
    ref = ref or bajar(urls[0])
    imgs = [(u, bajar(u)) for u in urls]
    imgs = [(u, b) for u, b in imgs if b]
    if not ref or not imgs:
        return urls[:1], [(u, "no se pudo revisar") for u in urls[1:]]
    bloques = ["Image R (reference):", ref]
    for i, (_, b) in enumerate(imgs, 1):
        bloques += [f"Candidate {i}:", b]
    try:
        extra = (f"\nThe customer gets ONE exact model: \"{modelo}\". Photos of a DIFFERENT model (other size, other "
                 "number of tiers/layers, other color) are BAD, including diagrams, close-ups and infographics drawn in another color." if modelo else "")
        o = ver(PROMPT_FOTOS.format(titulo=str(titulo)[:120], modelo=extra), bloques, max_tokens=900)
    except Exception:
        o = None
    if not isinstance(o, dict) or not isinstance(o.get("fotos"), list):
        return urls[:1], [(u, "la IA no respondió: se deja solo la principal") for u in urls[1:]]
    veredicto = {}
    for f in o["fotos"]:
        try:
            veredicto[int(f.get("n"))] = (bool(f.get("ok")), str(f.get("por_que") or "")[:80])
        except (TypeError, ValueError):
            continue
    buenas, malas = [], []
    for i, (u, _) in enumerate(imgs, 1):
        ok, pq = veredicto.get(i, (False, "sin respuesta para esta foto"))
        (buenas if ok else malas).append(u if ok else (u, pq))
    return buenas, malas


def revisar_producto(titulo, promesa, proveedor, foto_proveedor=None, foto_ref=None, ver=None, texto=None):
    """{'coherente': bool|None, 'motivo': str}. None = no se pudo revisar (se trata como NO coherente al subir)."""
    if not (proveedor or foto_proveedor):
        return {"coherente": None, "motivo": "sin datos del proveedor"}
    con_fotos = bool(foto_proveedor and foto_ref)
    p = PROMPT_PRODUCTO.format(titulo=str(titulo)[:120], promesa=str(promesa)[:400], proveedor=str(proveedor or "?")[:300],
                               foto_txt=("Image A is the supplier's main photo; image B is the product we promote."
                                         if con_fotos else ""))
    try:
        if con_fotos:
            if ver is None:
                import ojos
                ver = ojos.ver
            o = ver(p, ["Image A:", foto_proveedor, "Image B:", foto_ref], max_tokens=300)
        else:
            if texto is None:
                import ia
                texto = ia.texto
            o = texto(p, json_mode=True)
    except Exception:
        o = None
    if not isinstance(o, dict) or "coherente" not in o:
        return {"coherente": None, "motivo": "la IA no pudo revisarlo"}
    faltan = [str(x).strip() for x in (o.get("faltan") if isinstance(o.get("faltan"), list) else []) if str(x).strip()]
    if faltan:  # 22-dic (Luis: "que no vuelva a pasar"): el kit de baño mostraba destapador y el proveedor no lo manda
        return {"coherente": False, "motivo": ("el proveedor no manda: " + ", ".join(faltan[:4]))[:160]}
    return {"coherente": bool(o.get("coherente")), "motivo": str(o.get("motivo") or "")[:160]}


def sin_repetidas(urls, huella=None, parecidas=None, bajar=None):
    """21-dic (Luis): fotos casi iguales (la misma foto dos veces) → queda una."""
    if huella is None or parecidas is None:
        from trabajador import usa
        huella, parecidas = huella or usa.huella, parecidas or usa.parecidas
    out, hs = [], []
    for u in urls:
        try:
            h = huella(u)
        except Exception:
            h = None
        if h is not None and any(parecidas(h, x) for x in hs):
            continue
        out.append(u)
        if h is not None:
            hs.append(h)
    return out


PROMPT_TITULO = """A US store sells this product with the title: "{titulo}".
Supplier data: "{proveedor}". The images are the product photos the customer will see.
Check every NUMBER or QUANTITY claim in the title (tiers, layers, shelves, cubes, pieces, pack size, inches, gallons,
etc.) against what the photos clearly show and the supplier data. The customer receives ONE unit.
If every claim is correct (or the title has no number), answer ok=true and repeat the title.
If any claim is wrong or not supported, answer ok=false and write a corrected title (max 60 characters, American
English, no hype) that only states what is clearly true.
Answer ONLY JSON: {{"ok": true/false, "titulo": "...", "motivo": "short reason in Spanish (max 15 words)"}}"""


PROMPT_TEXTOS = """A US store page sells ONE unit of a product. Title: "{titulo}".
Bullet points on the page:
{bullets}
Supplier data: "{proveedor}". The images are the product photos.
Check EVERY claim (numbers, sizes, materials, what is included, features) against the photos and supplier data.
Keep claims that are clearly supported. Rewrite or drop any claim that is wrong or not supported (no guessing about
materials, sizes, washing, warranties). Same number of bullets, plain American English, max 12 words each.
Answer ONLY JSON: {{"ok": true/false, "bullets": ["..."], "motivo": "short reason in Spanish (max 15 words)"}}"""


def revisar_bullets(titulo, bullets, proveedor, fotos, ver=None):
    """21-dic (Luis: "perdimos conversión por credibilidad"): ninguna promesa del texto sin respaldo (pasó: '35 gallon'
    cuando era de 200, 'up to 8 feet' en un árbol de 5 pies, 'machine washable' sin saberlo). {'ok', 'bullets', 'motivo'}."""
    bullets = [str(b).strip() for b in bullets or [] if str(b).strip()]
    fotos = [f for f in fotos or [] if f][:3]
    if not bullets or not fotos:
        return {"ok": None, "bullets": bullets, "motivo": "sin datos"}
    if ver is None:
        import ojos
        ver = ojos.ver
    bloques = []
    for i, f in enumerate(fotos, 1):
        bloques += [f"Photo {i}:", f]
    try:
        o = ver(PROMPT_TEXTOS.format(titulo=str(titulo)[:120], bullets="\n".join(f"- {b}" for b in bullets),
                                     proveedor=str(proveedor or "?")[:300]), bloques, max_tokens=400)
    except Exception:
        o = None
    if not isinstance(o, dict) or "ok" not in o:
        return {"ok": None, "bullets": bullets, "motivo": "la IA no pudo revisarlo"}
    nuevos = [re.sub(r"\s+", " ", str(b)).strip()[:110] for b in o.get("bullets") or [] if str(b).strip()]
    if o.get("ok") or not nuevos:
        return {"ok": bool(o.get("ok")) if (o.get("ok") or nuevos) else None, "bullets": bullets, "motivo": str(o.get("motivo") or "")[:120]}
    return {"ok": False, "bullets": nuevos[:max(len(bullets), 3)], "motivo": str(o.get("motivo") or "")[:120]}


def bullets_de(html):
    return [re.sub(r"<[^>]+>", "", b).strip() for b in re.findall(r"<li>(.*?)</li>", str(html or ""), flags=re.S)]


def cambiar_bullets(html, bullets):
    ul = "<ul>\n" + "\n".join(f"<li>{_h.escape(b)}</li>" for b in bullets) + "\n</ul>"
    return re.sub(r"<ul>.*?</ul>", ul, html, count=1, flags=re.S) if "<ul>" in str(html) else ul + str(html or "")


def con_medida(bullets, medida):
    """22-dic: la medida comprobada (metacampo `medidas`) nunca se pierde en una corrección de la IA: va de primera, sin
    otra línea de medidas que la contradiga."""
    medida = str(medida or "").strip()
    if not medida:
        return list(bullets or [])
    otra = re.compile(r"\d\s*(in|inch|inches|ft|cm)\b.*\b(wide|deep|tall|long|high)\b", re.I)
    return [medida] + [b for b in bullets or [] if b != medida and not otra.search(str(b))]


def sin_medida(html, medida):
    """Al cambiar de proveedor la medida vieja deja de estar comprobada: se quita esa línea y nada más."""
    bs = [_h.unescape(b) for b in bullets_de(html)]
    if not medida or medida not in bs or len(bs) < 2:
        return html
    return cambiar_bullets(html, [b for b in bs if b != medida])


def revisar_titulo(titulo, proveedor, fotos, ver=None):
    """21-dic (Luis: "cosas verídicas"): {'ok': bool|None, 'titulo': str, 'motivo': str}. fotos = bytes (máx. 3)."""
    fotos = [f for f in fotos or [] if f][:3]
    if not fotos:
        return {"ok": None, "titulo": titulo, "motivo": "sin fotos"}
    if ver is None:
        import ojos
        ver = ojos.ver
    bloques = []
    for i, f in enumerate(fotos, 1):
        bloques += [f"Photo {i}:", f]
    try:
        o = ver(PROMPT_TITULO.format(titulo=str(titulo)[:120], proveedor=str(proveedor or "?")[:300]), bloques, max_tokens=250)
    except Exception:
        o = None
    if not isinstance(o, dict) or "ok" not in o:
        return {"ok": None, "titulo": titulo, "motivo": "la IA no pudo revisarlo"}
    nuevo = re.sub(r"\s+", " ", str(o.get("titulo") or "")).strip().strip('"')[:70]
    if o.get("ok") or not nuevo:
        return {"ok": bool(o.get("ok")) if nuevo or o.get("ok") else None, "titulo": titulo, "motivo": str(o.get("motivo") or "")[:120]}
    return {"ok": False, "titulo": nuevo, "motivo": str(o.get("motivo") or "")[:120]}


# ---------- promesas (sin IA) ----------
def _txt(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(html or ""))).strip()


def promesas(descripcion_html, origen, variantes, min_ahorro2=1):   # Orden 2: el ahorro es el que resulte, y se muestra el real
    """Problemas de promesas: entrega, precios tachados y ahorro real. variantes: [(titulo, precio, tachado)]."""
    probs = []
    t = _txt(descripcion_html).lower()
    if origen == "US" and "ships internationally" in t:
        probs.append("la página dice que sale del extranjero, pero el proveedor tiene bodega en EE. UU.")
    if origen and origen != "US" and "us warehouse" in t:
        probs.append("la página promete bodega en EE. UU., pero sale desde China")
    precios = {}
    for titulo, precio, tachado in variantes or []:
        m = re.match(r"Buy (\d+)", str(titulo or ""))
        if m:
            precios[int(m.group(1))] = (float(precio or 0), float(tachado) if tachado else None)
    p1 = (precios.get(1) or (0, None))[0]
    for n in (2, 3):
        if n in precios and p1:
            precio, tachado = precios[n]
            if tachado and abs(tachado - round(n * p1, 2)) > 0.02:
                probs.append(f"el precio tachado del Buy {n} (${tachado:.2f}) no es el real de {n} sueltos (${n * p1:.2f})")
            if n == 2 and precio and 100 * (1 - precio / (2 * p1)) < min_ahorro2:
                probs.append(f"el Buy 2 ahorra menos de {min_ahorro2}%: no es la ganga que promete")
    return probs


def resumen_promesa(titulo, descripcion_html):
    return (str(titulo) + ". " + _txt(descripcion_html).split("🚚")[0])[:400]


def proveedor_desde_metacampos(mf):
    """Lo que el sistema sabe de lo que manda el proveedor (en español, del análisis al subirlo)."""
    partes = [mf.get("incluye") or "", f"unidad: {mf['unidad']}" if mf.get("unidad") else "",
              mf.get("producto_ensayo") and f"producto investigado: {mf['producto_ensayo']}" or ""]
    return " · ".join(p for p in partes if p)


def a_json(x):
    return json.dumps(x, ensure_ascii=False)
