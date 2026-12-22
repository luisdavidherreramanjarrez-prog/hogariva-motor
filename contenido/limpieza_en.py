"""Limpieza de los videos de EE. UU. (22-dic, Luis: el "blanqueamiento" del sistema anterior). La limpieza de edicion.py
solo corría en los videos en español; en EE. UU. salían tal cual, con precios de otra vendedora ("only $15"), "TikTok
Shop", "orange cart" o "link in my bio".

El video NO se bota ni cambia de lugar en el calendario: se limpia y sale. Edición sutil:
  - Voz, al final (último 20 %): se corta desde el comienzo de esa frase, si quedan 8 s o más.
  - Voz, en el medio: se silencian solo esas palabras.
  - Pantalla: se difumina el precio, código, @usuario, tienda, URL o marca de agua, solo los segundos en que sale. Una
    caja de más de 1/4 de la pantalla no se pone (dañaría el video): se avisa.
  - Después de editar se vuelve a escuchar y a mirar; si algo quedó, una segunda pasada.
"Comment SHELF" no se toca: es la palabra clave. Solo IA gratis (Groq para oír, Gemini para mirar).

También las PROMESAS que nosotros no cumplimos (22-dic, Luis: "qué otra limpieza se puede hacer si atenta contra nuestra
coherencia"), comparadas con los hechos del producto (página, ficha del proveedor, entrega y políticas):
  - ROJAS (traen reclamos): entrega más rápida, garantías, colores o tallas a escoger, medidas o materiales que la ficha no
    dice, piezas o líquidos que no van (no vendemos químicos).
  - AMARILLAS (quitan confianza): urgencia falsa, fama ajena, ofertas de fechas viejas, marcas famosas. Solo si son cortas.
  Entre las dos no se silencia más del 15 % del video (primero las rojas): un video lleno de huecos no lo ve nadie.
"""
import base64
import re

try:
    import edicion
except ImportError:  # importado como contenido.limpieza_en desde el trabajador
    from contenido import edicion

FINAL = 0.80
MAX_AREA = 0.25
MAX_PALABRAS_IA = 8

_N = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
      r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)")
_CARRO = r"(?:orange|yellow|little|shopping)(?: (?:orange|yellow|little|shopping))*"
PATRONES = [
    r"\$ ?\d[\d.,]*", rf"\b(?:\d[\d.,]*|{_N}(?:[ -]{_N})*) (?:dollars?|bucks|cents)\b",
    rf"\b(?:\d+ ?%|(?:\d+|{_N}(?:[ -]{_N})*) percent)(?: off)?", r"\bhalf off\b", r"\b(?:flash|black friday) (?:sale|deal)\b",
    r"\b(?:is |are |it's |its |they're )?on sale\b", r"\b(?:promo|discount|coupon) codes?\b", r"\bcoupons?\b",
    r"\b(?:on |in |from )?(?:the |my )?tik ?tok shop\b", rf"\b(?:tap|click|hit|press)?(?: on)? ?(?:the |that |this )?{_CARRO} (?:cart|basket|bag)\b",
    r"\blink(?:'s| is|ed)? (?:down )?(?:in (?:my|the) (?:bio|profile)|below)\b", r"\bin my bio\b", r"\bmy (?:shop|store|showcase)\b",
    r"\bfollow me\b", r"\b(?:on|from|at) (?:amazon|temu|shein|walmart|target|aliexpress|etsy)\b", r"\b(?:amazon|temu|shein|aliexpress)\b",
    r"\b\w+(?:\.| dot )com\b", r"@\w+",
]

ROJOS = [
    r"\b(?:next|same)[ -]day (?:delivery|shipping)\b", rf"\b(?:\d+|{_N})[ -]day (?:delivery|shipping)\b",
    rf"\b(?:came|arrived|got here|gets here|shipped|delivered) (?:in|within) (?:like |just |only )?(?:\d+|{_N}|a|a couple(?: of)?|a few) days?\b",
    r"\blifetime (?:warranty|guarantee)\b", rf"\b(?:\d+|{_N})[ -](?:day|year|month) (?:warranty|guarantee|returns?)\b",
    rf"\b(?:comes|available) in (?:so many|a lot of|lots of|tons of|multiple|different|several|all these|\d+|{_N}) (?:different )?(?:colors?|sizes?|styles?)\b",
]
AMARILLOS = [
    r"\b(?:almost |nearly |about to |going to )?sell(?:ing)? out(?: fast| soon)?\b", r"\balmost (?:sold out|gone)\b", r"\bback in stock\b",
    r"\blast (?:day|chance)\b", r"\bwhile supplies last\b", r"\b(?:number one |#1 ?|no\. ?1 )?best ?sellers?\b",
    r"\b[\d,.]+ ?k? (?:plus )?(?:sold|reviews|five[ -]star reviews)\b", r"\b(?:black friday|cyber monday|prime day)\b", r"\b\w+ dupe\b",
]
TOPE = 0.15           # parte del video que se puede silenciar por promesas (los precios y tiendas van aparte)
LARGO = {"comercio": MAX_PALABRAS_IA, "rojas": 12, "amarillas": 6}
SEG_PALABRA = 0.35    # duración promedio de una palabra hablada
TIPOS = edicion.TIPOS_TAPAR | {"promesa", "urgencia", "fama", "fecha", "respuesta"}

PROMPT_VOZ = """Transcript of a shopping video that OUR store will repost: "{t}".
FACTS about our store and this product: {hechos}
Copy EXACT phrases from the transcript (short, only the words that make the claim), in 3 lists:
"comercio" (max 8 words): a price or discount, a coupon code, another store, app or seller to buy from (TikTok Shop,
  Amazon...), pointing to a cart/link/bio, asking to follow an account.
"rojas" (max 12 words): promises our store would NOT keep according to the FACTS: faster delivery, warranties or return
  terms we don't give, choosing colors or sizes, exact measures, weight capacity or materials that CONTRADICT the facts or
  that the facts do not support, extra pieces or liquids that are not included, medical or germ-killing results.
"amarillas" (max 6 words): fake urgency (selling out, last day), popularity that is not ours (best seller, units sold, star
  ratings), sales of a past date (Black Friday, Prime Day), comparison with a famous brand.
Do NOT list: opinions ("I love it", "it saved my kitchen"), what the video clearly shows the product doing, "free shipping",
anything the FACTS support, or a request to COMMENT a word. If unsure, leave it out. Lists can be empty.
Answer ONLY JSON: {{"comercio": [], "rojas": [], "amarillas": []}}"""

PROMPT_PANTALLA = """Each numbered tile is one frame of a video (the number is the second).
Find ONLY text or graphics ADDED IN EDITING over the image, or watermarks, that show: a price or discount, a coupon code,
another seller's @username, a store or app name (TikTok Shop, Amazon), a URL, "link in bio", a cart/basket sticker or arrow
to it, a phone number, or a TikTok/account watermark. If a caption line contains a price or store name, mark that line.
Also mark, with these types: "promesa" = delivery time, warranty, choice of colors/sizes, or a measure/capacity/material
that contradicts our FACTS; "urgencia" = selling out, last day; "fama" = best seller, units sold, star ratings;
"fecha" = Black Friday, Prime Day; "respuesta" = the TikTok "Reply to ..." comment bubble.
FACTS: __HECHOS__
NEVER mark text physically in the scene (books, boxes, packaging, decor), normal captions, benefits, the brand printed on
the product, or text asking to COMMENT a word. If unsure, do not mark it.
Answer ONLY JSON {"tapar": [{"segundo": n, "x": 0-1, "y": 0-1, "ancho": 0-1, "alto": 0-1, "texto": "...",
"tipo": "usuario|tienda|url|precio|codigo|telefono|marca_de_agua|promesa|urgencia|fama|fecha|respuesta"}]} (x, y, width, height relative to that tile).
If nothing, {"tapar": []}."""


def _w(t):
    return str(t).lower().replace("’", "'").strip(" .,!?\"“”")


def menciones(palabras, frases=(), patrones=None, largo=MAX_PALABRAS_IA):
    """[(ini, fin, texto)] de lo que no puede quedar en la voz. frases: las que marcó la IA (solo si están tal cual)."""
    texto, spans = "", []
    for p in palabras or []:
        w = _w(p.get("t"))
        if w:
            ini = len(texto) + (1 if texto else 0)
            texto = f"{texto} {w}" if texto else w
            spans.append((ini, len(texto), float(p["ini"]), float(p["fin"])))
    pats = [re.compile(p) for p in (PATRONES if patrones is None else patrones)]
    for f in frases or []:
        f = " ".join(x for x in (_w(y) for y in str(f).split()) if x)
        if f and 1 <= len(f.split()) <= largo and len(f) >= 4 and not re.search(r"\bcomment\b", f):
            pats.append(re.compile(r"(?<!\w)" + re.escape(f) + r"(?!\w)"))
    tr = []
    for pat in pats:
        for m in pat.finditer(texto):
            if not m.group(0).strip():
                continue
            ws = [s for s in spans if s[0] < m.end() and s[1] > m.start()]
            if ws:
                tr.append((ws[0][2], ws[-1][3], ""))
    return [(a, b, " ".join(texto[x:y] for x, y, i, f in spans if i >= a - 1e-6 and f <= b + 1e-6))
            for a, b, _ in edicion._juntar(tr)]


def inicio_frase(palabras, t, atras=3.0):
    """Dónde empieza la frase que contiene el segundo t (para no cortar en 'you can get it for only…')."""
    ps = [p for p in palabras if float(p["ini"]) <= t + 1e-6]
    for k in range(len(ps) - 1, 0, -1):
        if t - float(ps[k]["ini"]) > atras:
            break
        if float(ps[k]["ini"]) - float(ps[k - 1]["fin"]) >= 0.3 or str(ps[k - 1]["t"]).strip()[-1:] in ".!?":
            return float(ps[k]["ini"])
    return t


def plan(tramos, palabras, dur):
    """(corte, silencios, informe)."""
    corte, sil, inf = None, [], []
    for a, b, t in tramos:
        if a >= dur * FINAL:
            c = round(inicio_frase(palabras, a) - 0.1, 2)
            if c >= edicion.MIN_DURACION:
                corte = c
                inf.append(f"corte final desde {c} s: '{t}'")
                break
        sil.append((round(max(0, a - 0.05), 2), round(b + 0.05, 2)))
        inf.append(f"silencio {a:.1f}-{b:.1f} s: '{t}'")
    if corte:
        sil = [s for s in sil if s[0] < corte]
    return corte, sil, inf


def al_reel(x, y, w, h, ancho, alto, llena):
    """De fracciones del original a píxeles del reel 1080x1920 (recortado si llena la pantalla, centrado si no)."""
    e = (max if llena else min)(edicion.ANCHO / ancho, edicion.ALTO / alto)
    ox, oy = (edicion.ANCHO - ancho * e) / 2, (edicion.ALTO - alto * e) / 2
    x0, y0 = max(0, ox + x * ancho * e), max(0, oy + y * alto * e)
    x1, y1 = min(edicion.ANCHO, ox + (x + w) * ancho * e), min(edicion.ALTO, oy + (y + h) * alto * e)
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


def pantalla(video, info, llena, ia, margen=0.03, fin=None, hechos=""):
    """(tapas en píxeles del reel, avisos). Mira 1 cuadro por segundo, hasta 60 s."""
    if ia is None:
        return [], ["sin IA para mirar la pantalla"]
    dur, out, avisos = float(fin or info["duracion"]), [], []
    cada = max(1.0, dur / 60)
    jpgs = _hojas(video, dur, cada)
    if not jpgs:
        return [], ["no pude sacar cuadros del video"]
    for jpg in jpgs:
        partes = [{"text": PROMPT_PANTALLA.replace("__HECHOS__", hechos or "(unknown: do not mark measures or materials)")}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}]
        o = None
        for m in getattr(ia, "GEMINI_VISION", []):
            o = ia.limpiar_json(ia._gemini(m, partes))
            if isinstance(o, dict) and "tapar" in o:
                break
        if not isinstance(o, dict) or "tapar" not in o:
            avisos.append("la IA no pudo mirar toda la pantalla")
            continue
        for t in o.get("tapar") or []:
            if not isinstance(t, dict) or str(t.get("tipo", "")).strip().lower() not in TIPOS:
                continue
            if re.search(r"\bcomment\b", str(t.get("texto") or ""), re.I):
                continue
            try:
                s = float(t["segundo"])
                x, y, w, h = (float(t[k]) for k in ("x", "y", "ancho", "alto"))
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1 and 0 <= s <= dur + 1):
                continue
            nombre = str(t.get("texto") or "")[:40]
            if w * h > MAX_AREA:
                avisos.append(f"no tapé '{nombre}' ({s:.0f} s): ocupa demasiado de la pantalla")
                continue
            caja = al_reel(max(0, x - margen), max(0, y - margen), min(1, w + 2 * margen), min(1, h + 2 * margen),
                           info["ancho"], info["alto"], llena)
            if caja[2] >= 16 and caja[3] >= 16:
                out.append((max(0, s - 0.6 * cada), min(dur, s + 0.6 * cada), *caja, nombre))
    return edicion._unir_tapas(out), list(dict.fromkeys(avisos))


def _hojas(video, dur, cada):
    """Cuadrículas de 30 cuadros (máximo 2), cada cuadro con su segundo escrito."""
    import io
    import subprocess
    import tempfile
    from pathlib import Path
    from PIL import Image, ImageDraw, ImageFont
    segs = [round(i * cada, 2) for i in range(int(dur / cada) + 1) if i * cada < dur - 0.05][:60]
    ims = []
    with tempfile.TemporaryDirectory() as d:
        for i, s in enumerate(segs):
            f = Path(d) / f"{i}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(s), "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=300:-2", str(f)], capture_output=True)
            if f.exists():
                ims.append((s, Image.open(f).convert("RGB")))
    try:
        letra = ImageFont.truetype(str(edicion.FUENTE), 20)
    except OSError:
        letra = ImageFont.load_default()
    out = []
    for k in range(0, len(ims), 30):
        lote = ims[k:k + 30]
        w, h = lote[0][1].size
        # el número va en una franja aparte: encima del cuadro taparía un precio de la esquina
        g = Image.new("RGB", (w * 6, (h + 26) * ((len(lote) + 5) // 6)), "black")
        dr = ImageDraw.Draw(g)
        for j, (s, im) in enumerate(lote):
            x, y = (j % 6) * w, (j // 6) * (h + 26)
            dr.text((x + 6, y + 2), f"{s:g}", fill="yellow", font=letra)
            g.paste(im.resize((w, h)), (x, y + 26))
        b = io.BytesIO()
        g.save(b, "JPEG", quality=82)
        out.append(b.getvalue())
    return out


def juzgar(texto, hechos="", ia=None):
    """{"comercio", "rojas", "amarillas"} según la IA, o None si no respondió (quedan las reglas fijas)."""
    if ia is None:
        return None
    try:
        o = ia.texto(PROMPT_VOZ.format(t=str(texto)[:2500], hechos=str(hechos or "(unknown: do not judge measures or materials)")[:1800]))
    except Exception:
        return None
    if not isinstance(o, dict):
        return None
    return {k: [f for f in (o.get(k) if isinstance(o.get(k), list) else []) if isinstance(f, str) and f.strip()] for k in LARGO}


def promesas_de_mas(texto, hechos, dur, ia):
    """Para videos NUEVOS: las promesas rojas si limpiarlas dejaría el video lleno de huecos (más del 15 %); si no, []."""
    ps = [{"t": w, "ini": i * SEG_PALABRA, "fin": (i + 0.9) * SEG_PALABRA} for i, w in enumerate(str(texto or "").split())]
    j = juzgar(texto, hechos, ia) if len(ps) >= 5 else None
    tr = menciones(ps, (j or {}).get("rojas") or (), ROJOS, LARGO["rojas"])
    return [t for _, _, t in tr] if sum(b - a for a, b, _ in tr) > TOPE * float(dur or 30) else []


def con_tope(rojas, amarillas, dur):
    """(rojas que caben, amarillas que caben, las que no). Las rojas van primero."""
    usado, r, a, fuera = 0.0, [], [], []
    for lista, sale in ((rojas, r), (amarillas, a)):
        for t in lista:
            if usado + t[1] - t[0] <= TOPE * dur:
                usado += t[1] - t[0]
                sale.append(t)
            elif sale is r:
                fuera.append(t)
    return r, a, fuera


def editar(original, info, palabras, llena, ia=None, hechos=""):
    """Plan para exportar_reel (mismo formato que edicion.editar, sin rótulos) + informe."""
    dur, j, notas = float(info["duracion"]), {}, []
    if len(palabras or []) >= 5:
        j = juzgar(" ".join(str(p["t"]) for p in palabras), hechos, ia)
        if j is None:
            j, notas = {}, ["la IA no pudo juzgar las promesas de la voz: solo usé las reglas fijas"]
    duras = menciones(palabras, j.get("comercio") or ())
    rojas = menciones(palabras, j.get("rojas") or (), ROJOS, LARGO["rojas"])
    amarillas = menciones(palabras, j.get("amarillas") or (), AMARILLOS, LARGO["amarillas"])
    rojas, amarillas, fuera = con_tope(rojas, amarillas, dur)
    notas += [f"no silencié '{t}' ({a:.0f} s): serían demasiados huecos" for a, _, t in fuera]
    corte, sil, inf = plan(edicion._juntar(duras + rojas), palabras or [], dur)
    for a, b, t in amarillas:  # las amarillas nunca cortan el video, solo se silencian
        if corte is None or a < corte:
            sil.append((round(max(0, a - 0.05), 2), round(b + 0.05, 2)))
            inf.append(f"silencio {a:.1f}-{b:.1f} s: '{t}'")
    try:
        tapas, avisos = pantalla(original, info, llena, ia, fin=corte, hechos=hechos)
    except Exception as e:
        tapas, avisos = [], [f"no pude mirar la pantalla ({str(e)[:60]})"]
    inf += [f"tapado {t[0]:.1f}-{t[1]:.1f} s: '{t[6]}'" for t in tapas]
    return {"corte": corte, "silencios": sil, "tapas": tapas, "rotulos": [], "limpieza": inf, "avisos": notas + avisos}


def segunda_pasada(reel, ed, palabras, info_reel, ia=None):
    """Escucha y mira el reel ya hecho. True si agregó algo a ed (hay que exportar otra vez)."""
    mas = [(round(max(0, a - 0.1), 2), round(b + 0.1, 2), t) for a, b, t in menciones(palabras)]
    try:
        tapas, _ = pantalla(reel, info_reel, True, ia, margen=0.05) if ed["tapas"] else ([], [])
    except Exception:
        tapas = []
    ed["silencios"] = ed["silencios"] + [m[:2] for m in mas]
    ed["tapas"] = ed["tapas"] + tapas
    ed["limpieza"] += [f"segunda pasada, silencio {a:.1f}-{b:.1f} s: '{t}'" for a, b, t in mas]
    ed["limpieza"] += [f"segunda pasada, tapado {t[0]:.1f}-{t[1]:.1f} s: '{t[6]}'" for t in tapas]
    return bool(mas or tapas)
