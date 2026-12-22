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


def crear(titulo, foto, buy1, buy2=None, us=True, dias=None, duda=None):
    """foto: bytes de la foto principal. duda: {"q", "a"} → tarjeta que responde esa duda con un dato de la página.
    Devuelve bytes JPEG."""
    if duda:
        return _crear_duda(titulo, foto, buy1, duda)
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), CREMA)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 120), "Hogariva", font=_f(64, True), fill=AZUL, anchor="mm")
    d.text((W // 2, 185), "HOME FINDS THAT MAKE LIFE EASIER", font=_f(26), fill=GRIS, anchor="mm")
    # foto en tarjeta blanca
    caja = (90, 250, W - 90, 1150)
    d.rounded_rectangle(caja, 40, fill=(255, 255, 255))
    try:
        f = Image.open(io.BytesIO(foto)).convert("RGB")
        f.thumbnail((caja[2] - caja[0] - 60, caja[3] - caja[1] - 60))
        img.paste(f, ((W - f.width) // 2, caja[1] + (caja[3] - caja[1] - f.height) // 2))
    except Exception:
        pass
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
    d.rounded_rectangle((140, 1760, W - 140, 1860), 50, fill=AZUL)
    d.text((W // 2, 1810), "Shop it: link in our bio", font=_f(42), fill=(255, 255, 255), anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()


def _crear_duda(titulo, foto, buy1, duda):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), CREMA)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 120), "Hogariva", font=_f(64, True), fill=AZUL, anchor="mm")
    d.text((W // 2, 185), "GOOD TO KNOW", font=_f(28), fill=CORAL, anchor="mm")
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
    d.rounded_rectangle(caja, 40, fill=(255, 255, 255))
    try:
        f = Image.open(io.BytesIO(foto)).convert("RGB")
        f.thumbnail((caja[2] - caja[0] - 50, caja[3] - caja[1] - 50))
        img.paste(f, ((W - f.width) // 2, caja[1] + (caja[3] - caja[1] - f.height) // 2))
    except Exception:
        pass
    d.text((W // 2, 1625), _lineas(d, titulo, _f(38), W - 160, 1)[0], font=_f(38), fill=AZUL, anchor="mm")
    d.text((W // 2, 1690), f"${buy1:.2f} · free shipping in the US", font=_f(36), fill=GRIS, anchor="mm")
    d.rounded_rectangle((140, 1760, W - 140, 1860), 50, fill=AZUL)
    d.text((W // 2, 1810), "Shop it: link in our bio", font=_f(42), fill=(255, 255, 255), anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()
