"""Pin vertical (1000x1500) para Pinterest. 22-dic (Luis: "Pinterest es muy visual"): la foto REAL manda, de borde a borde;
arriba el título corto y abajo la tienda. Sin precio (cambia y el pin vive meses) y sin promesas."""
import io

from PIL import Image, ImageDraw

from tarjeta_historia import AZUL, CREMA, GRIS, _f, _lineas

FONDOS = [CREMA, (238, 243, 238), (245, 237, 233), (235, 240, 246)]
W, H, PIE = 1000, 1500, 92


def fondo_blanco(f):
    """True si el borde de la foto es casi todo blanco (producto recortado): esa no se corta, se muestra completa."""
    m = f.convert("L").resize((60, 60))
    b = [m.getpixel((x, y)) for x in range(60) for y in (0, 1, 58, 59)] + [m.getpixel((x, y)) for y in range(60) for x in (0, 1, 58, 59)]
    return sum(v > 244 for v in b) / len(b) > 0.85


def crear(titulo, foto, marca, dominio, variante=0):
    """foto: bytes. Devuelve JPEG, o None si la foto es muy pequeña o no abre (un pin borroso no sirve)."""
    try:
        f = Image.open(io.BytesIO(foto)).convert("RGB")
    except Exception:
        return None
    if min(f.size) < 600:
        return None
    img = Image.new("RGB", (W, H), FONDOS[variante % len(FONDOS)])
    d = ImageDraw.Draw(img)
    tam = 78 if len(titulo) <= 34 else 66
    ls = _lineas(d, titulo, _f(tam, True), W - 110, 2)
    alto = 70 + int(tam * 1.18) * len(ls) + 24
    y = 70 + tam // 2 - 8
    for ln in ls:
        d.text((W // 2, y), ln, font=_f(tam, True), fill=AZUL, anchor="mm")
        y += int(tam * 1.18)
    al = H - alto - PIE
    if fondo_blanco(f):
        d.rectangle((0, alto, W, alto + al), fill=(255, 255, 255))
        e = min((W - 40) / f.width, (al - 40) / f.height)
    else:  # llena todo el ancho y el alto; se recorta parejo lo que sobre
        e = max(W / f.width, al / f.height)
    f = f.resize((max(1, round(f.width * e)), max(1, round(f.height * e))), Image.LANCZOS)
    if f.width > W or f.height > al:
        x0, y0 = max(0, (f.width - W) // 2), max(0, (f.height - al) // 2)
        f = f.crop((x0, y0, x0 + min(W, f.width), y0 + min(al, f.height)))
    img.paste(f, ((W - f.width) // 2, alto + (al - f.height) // 2))
    d.text((W // 2, H - PIE // 2), f"{marca}  ·  {dominio}", font=_f(32), fill=AZUL, anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=92)
    return out.getvalue()
