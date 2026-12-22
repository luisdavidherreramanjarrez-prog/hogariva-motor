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
"""
import base64
import re

import edicion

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

PROMPT_VOZ = """Transcript of a shopping video: "{t}".
List the EXACT phrases (max 8 words each) where the speaker: says a price or discount, gives a coupon code, names another
store, app or seller to buy from (TikTok Shop, Amazon...), points to a cart/link/bio, or asks to follow an account.
Do NOT list product descriptions, benefits, or a request to COMMENT a word. Answer ONLY JSON: {{"frases": ["..."]}}"""

PROMPT_PANTALLA = """Each numbered tile is one frame of a video (the number is the second).
Find ONLY text or graphics ADDED IN EDITING over the image, or watermarks, that show: a price or discount, a coupon code,
another seller's @username, a store or app name (TikTok Shop, Amazon), a URL, "link in bio", a cart/basket sticker or arrow
to it, a phone number, or a TikTok/account watermark. If a caption line contains a price or store name, mark that line.
NEVER mark text physically in the scene (books, boxes, packaging, decor), normal captions, benefits, the brand printed on
the product, or text asking to COMMENT a word. If unsure, do not mark it.
Answer ONLY JSON {"tapar": [{"segundo": n, "x": 0-1, "y": 0-1, "ancho": 0-1, "alto": 0-1, "texto": "...",
"tipo": "usuario|tienda|url|precio|codigo|telefono|marca_de_agua"}]} (x, y, width, height relative to that tile).
If nothing, {"tapar": []}."""


def _w(t):
    return str(t).lower().replace("’", "'").strip(" .,!?\"“”")


def menciones(palabras, frases=()):
    """[(ini, fin, texto)] de lo que no puede quedar en la voz. frases: las que marcó la IA (solo si están tal cual)."""
    texto, spans = "", []
    for p in palabras or []:
        w = _w(p.get("t"))
        if w:
            ini = len(texto) + (1 if texto else 0)
            texto = f"{texto} {w}" if texto else w
            spans.append((ini, len(texto), float(p["ini"]), float(p["fin"])))
    pats = [re.compile(p) for p in PATRONES]
    for f in frases or []:
        f = " ".join(x for x in (_w(y) for y in str(f).split()) if x)
        if f and 1 <= len(f.split()) <= MAX_PALABRAS_IA and len(f) >= 4 and not re.search(r"\bcomment\b", f):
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


def pantalla(video, info, llena, ia, margen=0.03, fin=None):
    """(tapas en píxeles del reel, avisos). Mira 1 cuadro por segundo, hasta 60 s."""
    if ia is None:
        return [], ["sin IA para mirar la pantalla"]
    dur, out, avisos = float(fin or info["duracion"]), [], []
    cada = max(1.0, dur / 60)
    jpgs = _hojas(video, dur, cada)
    if not jpgs:
        return [], ["no pude sacar cuadros del video"]
    for jpg in jpgs:
        partes = [{"text": PROMPT_PANTALLA}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}]
        o = None
        for m in getattr(ia, "GEMINI_VISION", []):
            o = ia.limpiar_json(ia._gemini(m, partes))
            if isinstance(o, dict) and "tapar" in o:
                break
        if not isinstance(o, dict) or "tapar" not in o:
            avisos.append("la IA no pudo mirar toda la pantalla")
            continue
        for t in o.get("tapar") or []:
            if not isinstance(t, dict) or str(t.get("tipo", "")).strip().lower() not in edicion.TIPOS_TAPAR:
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


def editar(original, info, palabras, llena, ia=None):
    """Plan para exportar_reel (mismo formato que edicion.editar, sin rótulos) + informe."""
    dur, frases = float(info["duracion"]), []
    if ia is not None and len(palabras or []) >= 5:
        try:
            o = ia.texto(PROMPT_VOZ.format(t=" ".join(str(p["t"]) for p in palabras)[:2500]))
            frases = [f for f in (o.get("frases") or []) if isinstance(f, str)] if isinstance(o, dict) else []
        except Exception:
            frases = []
    corte, sil, inf = plan(menciones(palabras, frases), palabras or [], dur)
    try:
        tapas, avisos = pantalla(original, info, llena, ia, fin=corte)
    except Exception as e:
        tapas, avisos = [], [f"no pude mirar la pantalla ({str(e)[:60]})"]
    inf += [f"tapado {t[0]:.1f}-{t[1]:.1f} s: '{t[6]}'" for t in tapas]
    return {"corte": corte, "silencios": sil, "tapas": tapas, "rotulos": [], "limpieza": inf, "avisos": avisos}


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
