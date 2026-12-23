"""Tarjeta de producto para historias (21-dic, Luis: "historias con sus fotos de producto y precio… verse más
profesional"). 1080x1920, foto real del producto, nombre, precios REALES de la tienda (Buy 1 y Buy 2), envío honesto
y una llamada a la acción. Sin emojis (la fuente no los tiene) y sin inventar nada: todo sale de Shopify al momento."""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FUENTES = Path(__file__).resolve().parent / "fuentes"
AZUL, CORAL, CREMA, GRIS = (15, 30, 58), (222, 113, 118), (250, 246, 241), (95, 105, 125)


def _f(n, serif=False):
    return ImageFont.truetype(str(FUENTES / ("Fraunces-SemiBold.ttf" if serif else "DMSans-Bold.ttf")), n)


def _lineas(d, texto, fuente, ancho, maximo=3):
    palabras, out, linea = str(texto).split(), [], ""
    for p in palabras:
        prueba = (linea + " " + p).strip()
        if d.textlength(prueba, font=fuente) <= ancho:
            linea = prueba
        else:
            out.append(linea)
            linea = p
    out.append(linea)
    if len(out) > maximo:
        out = out[:maximo]
        out[-1] = out[-1].rstrip(" ,.-") + "…"
    return out


def _base(seccion="", bajo=""):
    """Fondo con la marca y, si hay, la sección de la tienda (la misma que lleva la destacada del perfil)."""
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), CREMA)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 120), "Hogariva", font=_f(64, True), fill=AZUL, anchor="mm")
    if seccion:
        t = seccion.upper()
        tw = d.textlength(t, font=_f(30)) + 64
        d.rounded_rectangle(((W - tw) // 2, 172, (W + tw) // 2, 224), 26, fill=CORAL)
        d.text((W // 2, 198), t, font=_f(30), fill=(255, 255, 255), anchor="mm")
    else:
        d.text((W // 2, 185), bajo or "HOME FINDS THAT MAKE LIFE EASIER", font=_f(26), fill=GRIS, anchor="mm")
    return img, d


def _foto(img, d, foto, caja, margen=60):
    d.rounded_rectangle(caja, 40, fill=(255, 255, 255))
    f = Image.open(io.BytesIO(foto)).convert("RGB")
    an, al = caja[2] - caja[0] - margen, caja[3] - caja[1] - margen
    k = min(an / f.width, al / f.height, 2.0)  # una foto pequeña se agranda hasta el doble; más se vería borrosa
    f = f.resize((max(1, round(f.width * k)), max(1, round(f.height * k))), Image.LANCZOS)
    img.paste(f, (caja[0] + (caja[2] - caja[0] - f.width) // 2, caja[1] + (caja[3] - caja[1] - f.height) // 2))


def _pie(img, d):
    d.rounded_rectangle((140, 1760, 940, 1860), 50, fill=AZUL)
    d.text((540, 1810), "Shop it: link in our bio", font=_f(42), fill=(255, 255, 255), anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()


def crear_foto(titulo, foto, texto, seccion=""):
    """23-dic (Luis): otra foto buena del MISMO producto, grande, con un dato real (una medida o un beneficio)."""
    img, d = _base(seccion)
    _foto(img, d, foto, (60, 270, 1020, 1330), 40)
    y = 1415
    for ln in _lineas(d, texto, _f(54, True), 900, 3):
        d.text((540, y), ln, font=_f(54, True), fill=AZUL, anchor="mm")
        y += 68
    d.text((540, 1690), _lineas(d, titulo, _f(34), 900, 1)[0], font=_f(34), fill=GRIS, anchor="mm")
    return _pie(img, d)


def crear_caja(titulo, foto, si, no=(), seccion=""):
    """Qué trae la caja y qué no: los mismos datos del botón de la tienda."""
    img, d = _base(seccion)
    _foto(img, d, foto, (190, 270, 890, 900), 40)
    d.text((540, 985), "What's in the box?", font=_f(64, True), fill=AZUL, anchor="mm")
    y = 1080
    for grupo, marca, color in ((si, True, AZUL), (no, False, GRIS)):
        for x in list(grupo)[:4]:
            lns = _lineas(d, x if marca else f"Not included: {x[:1].lower() + x[1:]}", _f(38), 760, 2)
            if y + 50 * len(lns) > 1640:
                break
            if marca:
                d.line([(130, y), (144, y + 14), (170, y - 16)], fill=CORAL, width=8, joint="curve")
            else:
                d.line([(132, y - 13), (160, y + 13)], fill=GRIS, width=6)
                d.line([(160, y - 13), (132, y + 13)], fill=GRIS, width=6)
            for ln in lns:
                d.text((200, y), ln, font=_f(38), fill=color, anchor="lm")
                y += 50
            y += 22
    d.text((540, 1700), _lineas(d, titulo, _f(34), 900, 1)[0], font=_f(34), fill=GRIS, anchor="mm")
    return _pie(img, d)


def portada_destacada(seccion, dibujo):
    """Portada redonda de una destacada: fondo azul y un dibujo sencillo en el centro (Instagram solo muestra el círculo)."""
    img = Image.new("RGB", (1080, 1920), AZUL)
    d = ImageDraw.Draw(img)
    dibujo(d, 540, 960, CREMA, CORAL)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=92)
    return out.getvalue()


def crear(titulo, foto, buy1, buy2=None, us=True, dias=None, duda=None, seccion=""):
    """foto: bytes de la foto principal. duda: {"q", "a"} → tarjeta que responde esa duda con un dato de la página.
    Devuelve bytes JPEG."""
    if duda:
        return _crear_duda(titulo, foto, buy1, duda, seccion)
    W = 1080
    img, d = _base(seccion)
    _foto(img, d, foto, (90, 260, W - 90, 1150))
    y = 1210
    for ln in _lineas(d, titulo, _f(58, True), W - 160, 2):
        d.text((W // 2, y), ln, font=_f(58, True), fill=AZUL, anchor="mm")
        y += 72
    y += 30
    d.text((W // 2, y), f"${buy1:.2f}", font=_f(96), fill=AZUL, anchor="mm")
    y += 95
    if buy2:
        ahorro = round(100 * (1 - buy2 / (2 * buy1))) if buy1 else 0
        txt = f"Buy 2 for ${buy2:.2f}" + (f"  ·  save {ahorro}%" if ahorro > 0 else "")
        tw = d.textlength(txt, font=_f(40)) + 70
        d.rounded_rectangle(((W - tw) // 2, y - 40, (W + tw) // 2, y + 40), 40, fill=CORAL)
        d.text((W // 2, y), txt, font=_f(40), fill=(255, 255, 255), anchor="mm")
        y += 100
    envio = ("Free shipping · ships from a US warehouse" if us else "Free shipping in the US · tracked")
    if dias:
        envio += f" · {dias} business days or less" if us else f" · up to {dias} business days"
    for ln in _lineas(d, envio, _f(32), W - 160, 2):
        d.text((W // 2, y), ln, font=_f(32), fill=GRIS, anchor="mm")
        y += 44
    return _pie(img, d)


def _crear_duda(titulo, foto, buy1, duda, seccion=""):
    W = 1080
    img, d = _base(seccion, "GOOD TO KNOW")
    y = 300
    for ln in _lineas(d, duda["q"], _f(66, True), W - 160, 3):
        d.text((W // 2, y), ln, font=_f(66, True), fill=AZUL, anchor="mm")
        y += 82
    resp = _lineas(d, duda["a"], _f(42), W - 260, 5)
    alto = 58 * len(resp) + 70
    d.rounded_rectangle((90, y + 10, W - 90, y + 10 + alto), 36, fill=AZUL)
    y += 75
    for ln in resp:
        d.text((W // 2, y), ln, font=_f(42), fill=(255, 255, 255), anchor="mm")
        y += 58
    y += 40
    caja = (90, y, W - 90, 1560)
    _foto(img, d, foto, caja, 50)
    d.text((W // 2, 1625), _lineas(d, titulo, _f(38), W - 160, 1)[0], font=_f(38), fill=AZUL, anchor="mm")
    d.text((W // 2, 1690), f"${buy1:.2f} · free shipping in the US", font=_f(36), fill=GRIS, anchor="mm")
    return _pie(img, d)
