"""Edición para leads (plan de Luis, 2 dic): el video llega LIMPIO (sin otra tienda ni marca) y con los rótulos que
convierten, sin quitarle retención al gancho. Mismo estilo que el video de ejemplo de los labiales.

1. Limpieza del audio: mención AL FINAL → se corta desde ahí; en el MEDIO → se silencian esas palabras.
2. Limpieza en pantalla: textos de otra tienda, @usuarios, URLs, precios, códigos → caja difuminada solo esos segundos.
   Si hay que tapar más del 30 % del video, se descarta.
3. Rótulos (tiempos en % de la duración final):
   gancho 0-3 s arriba · "Envío gratis a" + banderas 55-80 % · precio de bienvenida 75 %-final · CTA últimos 3 s.
4. Palabra clave: si el audio ya pide comentar una palabra, se usa esa; si no, una del producto. La misma en el
   rótulo, el caption y el DM.
5. Datos de Shopify: países donde está publicado (catálogos) y % de bienvenida = 1 − (Lleva 2 × 0,92) / (2 × Lleva 1).
Cada decisión queda en el informe con su segundo exacto. Nada se decide con un "posiblemente".
"""
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FUENTE = RAIZ / "fuentes" / "DMSans-Bold.ttf"
ANCHO, ALTO = 1080, 1920
NARANJA = (196, 81, 46)          # color de la marca para el CTA
OSCURO = (24, 24, 24)
MIN_DURACION = 8.0
MAX_TAPADO = 0.30
TIPOS_TAPAR = {"usuario", "tienda", "url", "precio", "codigo", "telefono", "marca_de_agua"}

# Publicaciones (catálogos) de Shopify por país: las mismas que usa n8n al publicar
CATALOGOS = {"CO": "237837353123", "MX": "237512523939", "CL": "237512556707", "EC": "237512589475",
             "PE": "237512622243", "US": "237512655011", "ES": "237512687779", "VE": "237512917155",
             "AR": "240393552035"}

# ---------- 1. Limpieza del audio ----------

PATRONES = [
    r"link en (mi|el) perfil", r"s[ií]gueme", r"carrito naranja", r"tiktok shop", r"en mi tienda", r"mi tienda",
    r"punto com\b", r"\.com\b", r"@\w+", r"c[oó]digo de descuento", r"cup[oó]n", r"\$ ?\d", r"\d+ ?(pesos|d[oó]lares|soles)",
    r"(consiguelo|pidelo|compralo|encuentralo|lo consigues|lo encuentras) (en|por|aqui|ya)", r"temu", r"amazon", r"shein", r"aliexpress", r"mercado libre", r"en la bio", r"escr[ií]beme al (dm|privado)",
]


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t).lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def palabra_del_audio(palabras):
    """'comenta QUIERO' en la voz del video → QUIERO (así la voz y el rótulo dicen lo mismo)."""
    txt = " ".join(p["t"] for p in palabras)
    m = re.search(r"coment(a|en|ame)\s+(la palabra\s+)?[\"'«]?([a-záéíóúñ]{3,12})", txt, re.I)
    return _norm(m.group(3)).upper() if m else None


def menciones_audio(palabras, extra_ia=None):
    """Tramos (ini, fin, texto) donde se nombra otra tienda/marca, se pide seguir o se da precio/código.
    extra_ia: frases que la IA marcó en la transcripción (solo cuentan si están tal cual en el audio)."""
    texto, spans = "", []
    for p in palabras:
        w = _norm(p["t"]).strip(".,!?¿¡")
        if not w:
            continue
        ini = len(texto) + (1 if texto else 0)
        texto = (texto + " " + w) if texto else w
        spans.append((ini, len(texto), p["ini"], p["fin"]))
    pats = [re.compile(p) for p in PATRONES] + [re.compile(re.escape(_norm(f).strip(".,!?¿¡ ")))
                                                for f in (extra_ia or []) if len(str(f).strip()) >= 4]
    tramos = []
    for pat in pats:
        for mt in pat.finditer(texto):
            ws = [sp for sp in spans if sp[0] < mt.end() and sp[1] > mt.start()]
            if ws:
                tramos.append((ws[0][2], ws[-1][3], texto[ws[0][0]:ws[-1][1]]))
    # el texto de cada tramo unido sale de las palabras reales que cubre (sin repetir)
    return [(a, b, " ".join(texto[x:y] for x, y, i, f in spans if i >= a - 1e-6 and f <= b + 1e-6)) for a, b, _t in _juntar(tramos)]


def _juntar(tramos, hueco=0.4):
    out = []
    for a, b, t in sorted(tramos):
        if out and a <= out[-1][1] + hueco:
            out[-1] = (out[-1][0], max(out[-1][1], b), out[-1][2] if t in out[-1][2] else out[-1][2] + " " + t)
        else:
            out.append((a, b, t))
    return out


def plan_audio(tramos, duracion):
    """Al final (desde el 65 %) → se corta desde ahí, si quedan ≥ 8 s. En el medio → se silencia."""
    corte, silencios, informe = None, [], []
    for a, b, t in tramos:
        if a >= duracion * 0.65 and a >= MIN_DURACION and corte is None:
            corte = round(max(MIN_DURACION, a - 0.15), 2)
            informe.append(f"corte final desde {corte} s: '{t}'")
        elif corte is None or a < corte:
            silencios.append((round(max(0, a - 0.05), 2), round(b + 0.05, 2)))
            informe.append(f"silencio {a:.1f}-{b:.1f} s: '{t}'")
    return corte, silencios, informe


# ---------- 2. Limpieza en pantalla (una sola llamada a la IA gratis con una cuadrícula de cuadros) ----------

PROMPT_PANTALLA = """Cada recuadro numerado es un cuadro de un video (1 por segundo, el número es el segundo).
Busca SOLO texto AGREGADO EN LA EDICIÓN del video (letras sobrepuestas encima de la imagen) o marcas de agua, y solo si
promociona a OTRO vendedor: @usuario, nombre de tienda, URL o página web, precio, código de descuento, "link en mi perfil",
número de teléfono, logo o marca de agua de una cuenta o de TikTok.
NUNCA marques texto que es parte de la escena real: títulos de libros, revistas, cuadros, carteles, cajas, envases,
decoración o cualquier objeto que está ahí físicamente. Tampoco subtítulos normales, frases que describen el producto,
ni la marca impresa en el propio producto. Si dudas, NO lo marques.
Responde SOLO JSON {"tapar": [{"segundo": n, "x": 0-1, "y": 0-1, "ancho": 0-1, "alto": 0-1, "texto": "...",
"tipo": "usuario|tienda|url|precio|codigo|telefono|marca_de_agua"}]} (x, y, ancho, alto relativos al recuadro).
Si no hay nada, {"tapar": []}."""


def cuadricula(video, duracion, cada=1.0, max_cuadros=30, lado=240):
    """JPG con un cuadro por segundo, numerados, en filas de 6."""
    from PIL import Image, ImageDraw, ImageFont
    import io
    import tempfile
    segs = [round(i * cada, 1) for i in range(int(duracion / cada) + 1)][:max_cuadros]
    imgs = []
    with tempfile.TemporaryDirectory() as d:
        for s in segs:
            f = Path(d) / f"{s}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(s), "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={lado}:-2", str(f)], capture_output=True)
            if f.exists():
                imgs.append((s, Image.open(f).convert("RGB")))
    if not imgs:
        return None, []
    w, h = imgs[0][1].size
    cols = 6
    filas = (len(imgs) + cols - 1) // cols
    g = Image.new("RGB", (w * cols, h * filas), "white")
    dr = ImageDraw.Draw(g)
    try:
        f = ImageFont.truetype(str(FUENTE), 22)
    except OSError:
        f = ImageFont.load_default()
    for k, (s, im) in enumerate(imgs):
        x, y = (k % cols) * w, (k // cols) * h
        g.paste(im.resize((w, h)), (x, y))
        dr.rectangle([x, y, x + 46, y + 28], fill="black")
        dr.text((x + 4, y + 2), f"{int(s)}", fill="yellow", font=f)
    b = io.BytesIO()
    g.save(b, "JPEG", quality=80)
    return b.getvalue(), [s for s, _ in imgs]


def tapas_pantalla(video, duracion, ia=None):
    """[(ini, fin, x, y, w, h)] en píxeles del reel 1080x1920. Sin IA o si falla → [] y se avisa en el informe."""
    if ia is None:
        return [], "sin IA para leer la pantalla: míralo tú"
    import base64
    jpg, segs = cuadricula(video, duracion)
    if not jpg:
        return [], "no pude sacar cuadros del video"
    partes = [{"text": PROMPT_PANTALLA}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}]
    o = None
    for m in getattr(ia, "GEMINI_VISION", []):
        o = ia.limpiar_json(ia._gemini(m, partes))
        if isinstance(o, dict) and "tapar" in o:
            break
    if not isinstance(o, dict) or "tapar" not in o:
        return [], "la IA no pudo leer la pantalla: míralo tú antes de publicar"
    out = []
    for t in o.get("tapar") or []:
        if str(t.get("tipo", "")).strip().lower() not in TIPOS_TAPAR:  # sin tipo promocional = decoración de la escena
            continue
        try:
            s = float(t["segundo"])
            x, y, w, h = (float(t[k]) for k in ("x", "y", "ancho", "alto"))
        except (KeyError, TypeError, ValueError):
            continue
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1):
            continue
        m = 0.03  # margen para que no se asome el borde del texto
        out.append((max(0, s - 0.5), min(duracion, s + 0.5), int(max(0, x - m) * ANCHO), int(max(0, y - m) * ALTO),
                    int(min(1, w + 2 * m) * ANCHO), int(min(1, h + 2 * m) * ALTO), str(t.get("texto", ""))[:40]))
    return _unir_tapas(out), None


def _unir_tapas(ts):
    ts = sorted(ts)
    out = []
    for t in ts:
        if out and abs(out[-1][2] - t[2]) < 60 and abs(out[-1][3] - t[3]) < 60 and t[0] <= out[-1][1] + 0.1:
            p = out[-1]
            out[-1] = (p[0], t[1], min(p[2], t[2]), min(p[3], t[3]), max(p[4], t[4]), max(p[5], t[5]), p[6])
        else:
            out.append(t)
    return out


def fraccion_tapada(tapas, duracion):
    seg = set()
    for a, b, *_ in tapas:
        seg.update(range(int(a * 2), int(b * 2) + 1))
    return len(seg) / max(1, duracion * 2)


# ---------- 3. Datos de la tienda ----------

def datos_shopify(handle, gql=None, tok=None):
    """Países donde se vende (catálogos publicados) y precios Lleva 1/2/3 desde Shopify."""
    if gql is None:
        import sys
        sys.path.insert(0, str(RAIZ.parent))
        from trabajador import finanzas
        gql, tok = finanzas.gql, finanzas.token()
    campos = " ".join(f'{cc}: publishedOnPublication(publicationId: "gid://shopify/Publication/{pid}")'
                      for cc, pid in CATALOGOS.items())
    q = "query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id title " + campos + \
        " variants(first: 10) { nodes { title price } } } }"
    p = (gql(tok, q, {"h": handle}) or {}).get("productByIdentifier")
    if not p:
        return None
    precios = {}
    for v in p["variants"]["nodes"]:
        m = re.search(r"lleva\s*(\d)", v["title"], re.I)
        if m:
            precios[int(m.group(1))] = float(v["price"])
    return {"titulo": p["title"], "paises": [cc for cc in CATALOGOS if p.get(cc)], "precios": precios}


def descuento_bienvenida(precios):
    """El mismo cálculo de la tienda: 1 − (Lleva 2 × 0,92) / (2 × Lleva 1), redondeado."""
    p1, p2 = precios.get(1), precios.get(2)
    if not (p1 and p2):
        return None
    return round((1 - (p2 * 0.92) / (2 * p1)) * 100)


def handle_de(link):
    m = re.search(r"/products/([a-z0-9\-]+)", str(link or ""))
    return m.group(1) if m else None


def palabra_del_producto(titulo, ia=None):
    """Una palabra corta en mayúsculas, fácil de escribir (DUCHA, LUZ, FRESCO)."""
    if ia is not None:
        o = ia.texto('Producto: "' + str(titulo) + '". Dame UNA palabra en español, de 3 a 8 letras, sin tildes, fácil de '
                     'escribir, que una clienta comentaría para pedir el link (ej. DUCHA, LUZ, FRESCO, BOLSA). '
                     'Responde SOLO JSON {"palabra": "..."}')
        p = _norm((o or {}).get("palabra", "") if isinstance(o, dict) else "").upper()
        if re.fullmatch(r"[A-Z]{3,8}", p):
            return p
    ws = [w for w in re.findall(r"[a-z]{3,8}", _norm(titulo)) if w not in {"para", "con", "de", "del", "las", "los"}]
    return (ws[0] if ws else "PRECIO").upper()


# ---------- 4. Rótulos (PNG transparentes, estilo del video de ejemplo) ----------

def _fuente(tam):
    from PIL import ImageFont
    return ImageFont.truetype(str(FUENTE), tam)


def _chip(lineas, fondo, ruta, iconos=None, ancho_min=0):
    """Chip redondeado: lineas = [(texto, tamaño, color)]; iconos = imágenes PIL en una fila bajo el texto."""
    from PIL import Image, ImageDraw
    pad, sep = 34, 10
    medidas = [_fuente(t).getbbox(s) for s, t, _ in lineas]
    anchos = [b[2] - b[0] for b in medidas]
    altos = [b[3] - b[1] for b in medidas]
    fila_iconos = 0
    if iconos:
        fila_iconos = max(i.height for i in iconos) + sep
        anchos.append(sum(i.width for i in iconos) + sep * (len(iconos) - 1))
    w = max(anchos + [ancho_min]) + 2 * pad
    h = sum(altos) + sep * (len(lineas) - 1) + fila_iconos + 2 * pad
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=28, fill=fondo)
    y = pad
    for (s, t, c), b, ah in zip(lineas, medidas, altos):
        tw = b[2] - b[0]
        d.text(((w - tw) / 2 - b[0], y - b[1]), s, font=_fuente(t), fill=c)
        y += ah + sep
    if iconos:
        x = (w - (sum(i.width for i in iconos) + sep * (len(iconos) - 1))) / 2
        for i in iconos:
            img.paste(i, (int(x), int(y)), i if i.mode == "RGBA" else None)
            x += i.width + sep
    img.save(ruta)
    return img.size


CREMA_C, CARBON_C, TERRACOTA_C = (247, 241, 232), (46, 39, 36), (180, 88, 59)


def _icono(tipo, d, cx, cy, r, color_circulo, color_trazo, k):
    """Íconos dibujados (la fuente no trae emojis): burbuja de comentario o flecha hacia el perfil."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color_circulo)
    if tipo == "comentario":
        w, h = r * 1.05, r * 0.78
        d.rounded_rectangle([cx - w / 2, cy - h / 2 - r * 0.08, cx + w / 2, cy + h / 2 - r * 0.08], radius=int(h * 0.35),
                            fill=color_trazo)
        d.polygon([(cx - w * 0.18, cy + h / 2 - r * 0.12), (cx - w * 0.36, cy + h / 2 + r * 0.22),
                   (cx + w * 0.02, cy + h / 2 - r * 0.12)], fill=color_trazo)
        for i in (-1, 0, 1):  # los tres puntitos
            px, py, pr = cx + i * w * 0.26, cy - r * 0.08, max(2, int(r * 0.07))
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=color_circulo)
    else:  # flecha hacia arriba: "el link está en mi perfil"
        a = r * 0.42
        g = max(3, int(r * 0.13))
        d.polygon([(cx, cy - a), (cx - a * 0.85, cy - a * 0.05), (cx + a * 0.85, cy - a * 0.05)], fill=color_trazo)
        d.rounded_rectangle([cx - g, cy - a * 0.2, cx + g, cy + a], radius=g, fill=color_trazo)


def tarjeta_cta(tipo, palabra, ruta, ancho=760):
    """Tarjeta CTA moderna (14-dic): 'comentario' (terracota) o 'perfil' (crema). Se dibuja al doble y se reduce
    para bordes suaves, con sombra."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    k = 2
    W = ancho * k
    fb = lambda t: ImageFont.truetype(str(FUENTE), t * k)
    if tipo == "comentario":
        fondo, texto, sub, circ, trazo = TERRACOTA_C, (255, 255, 255), (250, 226, 214), CREMA_C, TERRACOTA_C
        lineas = [("COMENTA", fb(26), sub, 6 * k), (palabra.upper(), fb(66), texto, 0), ("y te envío el link por DM", fb(28), sub, 0)]
    else:
        fondo, texto, sub, circ, trazo = CREMA_C, CARBON_C, (110, 98, 92), TERRACOTA_C, CREMA_C
        lineas = [("O PÍDELO YA", fb(24), TERRACOTA_C, 6 * k), ("Link en mi perfil", fb(46), texto, 0),
                  ("compra directo en hogariva.shop", fb(26), sub, 0)]
    pad, r_ic, sep = 34 * k, 46 * k, 11 * k
    x_texto = (34 + 92 + 28) * k
    for i, (t, f, c, esp) in enumerate(lineas):  # palabra larga: se achica para que no se salga de la tarjeta
        tam = f.size
        while f.getlength(t) + esp * len(t) > W - x_texto - pad and tam > 20 * k:
            tam -= 2 * k
            f = ImageFont.truetype(str(FUENTE), tam)
        lineas[i] = (t, f, c, esp)
    altos = [f.getbbox(t)[3] - f.getbbox(t)[1] for t, f, _, _ in lineas]
    H = max(sum(altos) + sep * (len(lineas) - 1) + 2 * pad, 2 * r_ic + 2 * pad)
    sombra = 18 * k
    img = Image.new("RGBA", (W + 2 * sombra, H + 2 * sombra), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([sombra, sombra + 6 * k, sombra + W, sombra + H + 6 * k], radius=36 * k, fill=(0, 0, 0, 90))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(10 * k)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([sombra, sombra, sombra + W, sombra + H], radius=36 * k, fill=fondo + (250,))
    cx, cy = sombra + pad + r_ic, sombra + H / 2
    _icono(tipo, d, cx, cy, r_ic, circ, trazo, k)
    x0 = cx + r_ic + 28 * k
    y = sombra + (H - (sum(altos) + sep * (len(lineas) - 1))) / 2
    for (t, f, c, esp), a in zip(lineas, altos):
        b = f.getbbox(t)
        if esp:  # etiqueta con letras separadas
            x = x0
            for ch in t:
                d.text((x, y - b[1]), ch, font=f, fill=c)
                x += f.getlength(ch) + esp
        else:
            d.text((x0, y - b[1]), t, font=f, fill=c)
        y += a + sep
    img = img.resize((img.width // k, img.height // k), Image.LANCZOS)
    img.save(ruta)
    return img.size


def banderas(paises, carpeta):
    """PNG de flagcdn (gratis): ffmpeg no dibuja bien los emojis de banderas."""
    import requests
    from PIL import Image
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    out = []
    for cc in paises:
        f = carpeta / f"{cc.lower()}.png"
        if not f.exists():
            try:
                r = requests.get(f"https://flagcdn.com/w80/{cc.lower()}.png", timeout=20)
                if r.status_code == 200:
                    f.write_bytes(r.content)
            except Exception:
                pass
        if f.exists():
            im = Image.open(f).convert("RGBA")
            out.append(im.resize((72, int(72 * im.height / im.width))))
    return out


def rotulos(duracion, gancho, paises, descuento, palabra, carpeta):
    """[(png, x, y, ini, fin, nombre)] con la línea de tiempo del plan. Máximo 2 rótulos a la vez al final."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    blanco = (255, 255, 255, 255)
    out = []
    cx = int(ANCHO * 0.43)  # centrados un poco a la izquierda: los botones de la app están a la derecha (15 %)

    def poner(nombre, size, y, a, b):
        out.append((str(carpeta / f"{nombre}.png"), int(cx - size[0] / 2), int(ALTO * y), round(a, 2), round(b, 2), nombre))
    corto = duracion < 12
    if gancho:
        g = gancho.strip()
        partes = [g] if len(g) <= 26 else [g[:len(g) // 2].rsplit(" ", 1)[0], g[len(g[:len(g) // 2].rsplit(" ", 1)[0]):].strip()]
        s = _chip([(p, 54, blanco) for p in partes], OSCURO + (225,), carpeta / "gancho.png")
        poner("gancho", s, 0.09, 0, min(3.0, duracion * 0.3))
    flags = banderas(paises, carpeta / "banderas") if paises else []
    if paises and not corto:
        s = _chip([("🚚 Envío gratis a".replace("🚚 ", ""), 44, blanco)], OSCURO + (225,), carpeta / "envio.png",
                  iconos=flags or None) if flags else \
            _chip([("Envío gratis a " + ", ".join(paises), 40, blanco)], OSCURO + (225,), carpeta / "envio.png")
        poner("envio", s, 0.21, duracion * 0.55, duracion * 0.80)
    if descuento and descuento > 0:
        lineas = [(f"Precio de bienvenida −{descuento} %", 46, blanco), ("llevando 2 · dura 30 min", 32, (220, 220, 220, 255))]
        if corto and paises:  # video corto: una tarjeta combinada desde el 60 %
            lineas.insert(0, ("Envío gratis a " + ", ".join(paises), 36, blanco))
        s = _chip(lineas, OSCURO + (225,), carpeta / "bienvenida.png")
        poner("bienvenida", s, 0.32, duracion * (0.60 if corto else 0.75), duracion)
    if palabra:
        # Luis (14-dic): dos caminos para comprar, en dos tarjetas separadas: comentar y el link del perfil
        ini = max(0, duracion - max(2.5, min(3.5, duracion * 0.22)))
        s1 = tarjeta_cta("comentario", palabra, carpeta / "cta.png")
        poner("cta", s1, 0.42, ini, duracion)
        s2 = tarjeta_cta("perfil", palabra, carpeta / "cta_perfil.png")
        poner("cta_perfil", s2, 0.42 + (s1[1] + 6) / ALTO, min(duracion, ini + 0.6), duracion)
    return out


# ---------- 5. Filtro de ffmpeg ----------

def filtro(silencios, tapas, rots, corte):
    """Partes de la cadena: tapas (difuminado) y rótulos encima del video [v0]; silencios en el audio."""
    v, pasos = "[v0]", []
    for k, (a, b, x, y, w, h, *_ ) in enumerate(tapas):
        x, y = max(0, min(x, ANCHO - 16)), max(0, min(y, ALTO - 16))
        w, h = max(16, min(w, ANCHO - x)), max(16, min(h, ALTO - y))
        pasos.append(f"{v}split[tb{k}][tc{k}];[tc{k}]crop={w}:{h}:{x}:{y},boxblur=26:4[tt{k}];"
                     f"[tb{k}][tt{k}]overlay={x}:{y}:enable='between(t,{a:.2f},{b:.2f})'[tv{k}]")
        v = f"[tv{k}]"
    for k, (png, x, y, a, b, _n) in enumerate(rots):
        pasos.append(f"{v}[{k + 1}:v]overlay={x}:{y}:enable='between(t,{a:.2f},{b:.2f})'[rv{k}]")
        v = f"[rv{k}]"
    audio = ",".join(f"volume=enable='between(t,{a:.2f},{b:.2f})':volume=0" for a, b in silencios)
    return ";".join(pasos), v, audio


def editar(original, info, palabras, producto, carpeta, ia=None, shop=None):
    """Plan completo de edición + informe. No renderiza: devuelve lo que exportar_reel tiene que aplicar."""
    dur = float(info["duracion"])
    inf = {"avisos": [], "limpieza": []}
    extra = None
    if ia is not None and palabras:
        o = ia.texto("Transcripción de un video de TikTok: \"" + " ".join(p["t"] for p in palabras)[:1500] + "\". "
                     "Lista las frases EXACTAS donde se nombra otra tienda o marca vendedora, se pide seguir a alguien, "
                     "se da un precio, un código o se manda a un perfil/link. NO incluyas descripciones del producto. "
                     'Responde SOLO JSON {"frases": ["..."]}')
        extra = (o or {}).get("frases") if isinstance(o, dict) else None
    corte, silencios, inf_audio = plan_audio(menciones_audio(palabras, extra), dur)
    inf["limpieza"] += inf_audio
    fin = corte or dur
    tapas, aviso = tapas_pantalla(original, dur, ia)
    tapas = [t for t in tapas if t[0] < fin]
    if aviso:
        inf["avisos"].append(aviso)
    frac = fraccion_tapada(tapas, fin)
    if frac > MAX_TAPADO:
        textos = sorted({str(t[6]) for t in tapas if t[6]})[:6]
        return {"descartar": f"habría que tapar el {frac:.0%} del video (máximo {MAX_TAPADO:.0%}): ya no es la pieza ganadora. "
                             f"La IA quería tapar: {', '.join(repr(x) for x in textos) or 'sin texto leído'}. "
                             "Si eso no es de otra tienda, dile a Hermes que lo reintente", **inf}
    inf["limpieza"] += [f"tapado {a:.1f}-{b:.1f} s: '{t}'" for a, b, *_r, t in tapas]
    if fin < MIN_DURACION:
        return {"descartar": f"limpio quedaría de {fin:.1f} s (mínimo {MIN_DURACION:.0f} s)", **inf}
    datos = shop or {}
    if not shop and handle_de(producto.get("url")):
        try:
            datos = datos_shopify(handle_de(producto["url"])) or {}
        except Exception as e:
            inf["avisos"].append(f"no pude leer Shopify ({str(e)[:80]}): sin banderas ni % de bienvenida")
    paises = datos.get("paises") or producto.get("paises") or []
    desc = descuento_bienvenida(datos.get("precios") or {})
    palabra = palabra_del_audio(palabras) or producto.get("palabra") or palabra_del_producto(producto.get("titulo", ""), ia)
    gancho = producto.get("gancho") or ""
    rots = rotulos(fin, gancho, paises, desc, palabra, Path(carpeta) / "rotulos")
    return {"corte": corte, "silencios": silencios, "tapas": tapas, "rotulos": rots, "palabra": palabra,
            "paises": paises, "descuento": desc, "gancho": gancho, **inf}


def verificar(reel, transcribir):
    """Se vuelve a transcribir el video editado: cero menciones = aprobado."""
    try:
        quedan = menciones_audio(transcribir(reel))
    except Exception as e:
        return None, f"no pude verificar el audio ({str(e)[:60]})"
    return (not quedan), ("cero menciones en el audio final" if not quedan else
                          "quedan menciones: " + "; ".join(f"{a:.1f}s '{t}'" for a, _, t in quedan[:3]))


def textos_dm(producto, palabra, descuento, url):
    """Caption + texto exacto del DM para la automatización comentario → DM de Meta."""
    oferta = f" Si llevas 2 tienes precio de bienvenida −{descuento} % durante 30 minutos desde que entras." if descuento else ""
    return {"cta": f"Comenta {palabra} y te mando el link 👇 o pídelo en el link de mi perfil 🛒",
            "dm": f"¡Hola! 😊 Aquí tienes el link de {producto}: {url}{oferta} Envío gratis.",
            "palabra": palabra}
