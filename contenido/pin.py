"""Pin vertical (1000x1500) para Pinterest. 22-dic (Luis: "Pinterest es muy visual"): la foto REAL manda, de borde a borde;
arriba el título corto y abajo la tienda. Sin precio (cambia y el pin vive meses) y sin promesas."""
import io

from PIL import Image, ImageDraw, ImageFilter

from tarjeta_historia import AZUL, CREMA, GRIS, _f, _lineas

FONDOS = [CREMA, (238, 243, 238), (245, 237, 233), (235, 240, 246)]
W, H, PIE = 1000, 1500, 92


def fondo_blanco(f):
    """True si el borde de la foto es casi todo blanco (producto recortado): esa no se corta, se muestra completa."""
    m = f.convert("L").resize((60, 60))
    b = [m.getpixel((x, y)) for x in range(60) for y in (0, 1, 58, 59)] + [m.getpixel((x, y)) for y in range(60) for x in (0, 1, 58, 59)]
    return sum(v > 244 for v in b) / len(b) > 0.85


def _cubrir(f, w, h, acercar=1.0, x=0.5, y=0.5):
    """La foto llena w x h; se recorta lo que sobre. acercar > 1 = un detalle más cerca."""
    e = max(w / f.width, h / f.height) * acercar
    f = f.resize((max(w, round(f.width * e)), max(h, round(f.height * e))), Image.LANCZOS)
    x0, y0 = round((f.width - w) * x), round((f.height - h) * y)
    return f.crop((x0, y0, x0 + w, y0 + h))


def _titulo(d, titulo, y, color=AZUL):
    tam = 78 if len(titulo) <= 34 else 66
    for ln in _lineas(d, titulo, _f(tam, True), W - 150, 2):
        d.text((W // 2, y + tam // 2), ln, font=_f(tam, True), fill=color, anchor="mm")
        y += int(tam * 1.18)
    return y


def _alto(d, titulo):
    tam = 78 if len(titulo) <= 34 else 66
    return int(tam * 1.18) * len(_lineas(d, titulo, _f(tam, True), W - 150, 2))


DISENOS = 3


def crear(titulo, foto, marca, dominio, variante=0, diseno=0):
    """foto: bytes. Devuelve JPEG, o None si la foto es muy pequeña o no abre (un pin borroso no sirve).
    22-dic (Luis: "no tenemos tantas fotos… puedes reutilizar los pines ajustándoles algo"): la misma foto sale con 3
    diseños que se ven distintos: 0 = título arriba; 1 = foto completa con el título en una tarjeta; 2 = título abajo y
    la foto más cerca."""
    try:
        f = Image.open(io.BytesIO(foto)).convert("RGB")
    except Exception:
        return None
    if min(f.size) < 600:
        return None
    diseno %= DISENOS
    fondo = FONDOS[variante % len(FONDOS)]
    img = Image.new("RGB", (W, H), fondo)
    d = ImageDraw.Draw(img)
    alto, blanca, firma = _alto(d, titulo), fondo_blanco(f), f"{marca}  ·  {dominio}"

    def poner(x0, y0, w, h, acercar=1.0):
        if blanca:  # producto recortado: completo sobre blanco, nunca cortado
            d.rectangle((x0, y0, x0 + w, y0 + h), fill=(255, 255, 255))
            e = min((w - 40) / f.width, (h - 40) / f.height)
            g = f.resize((max(1, round(f.width * e)), max(1, round(f.height * e))), Image.LANCZOS)
            img.paste(g, (x0 + (w - g.width) // 2, y0 + (h - g.height) // 2))
        else:
            img.paste(_cubrir(f, w, h, acercar), (x0, y0))
    if diseno == 0:
        y = 48 + alto + 34
        poner(0, y, W, H - y - PIE)
        _titulo(d, titulo, 48)
        d.text((W // 2, H - PIE // 2), firma, font=_f(32), fill=AZUL, anchor="mm")
    elif diseno == 1:
        caja = alto + 130
        if blanca:
            poner(0, 0, W, H - caja - 90)
        else:  # la foto se ve entera arriba y su propio color, muy suave, detrás de la tarjeta
            img.paste(_cubrir(f, W, H).filter(ImageFilter.GaussianBlur(45)), (0, 0))
            poner(0, 0, W, H - caja - 20)
        y = H - caja - 60
        d.rounded_rectangle((50, y, W - 50, H - 50), 40, fill=(255, 255, 255))
        fin = _titulo(d, titulo, y + 36)
        d.text((W // 2, fin + 34), firma, font=_f(30), fill=GRIS, anchor="mm")
    else:
        d.text((W // 2, PIE // 2), firma, font=_f(32), fill=AZUL, anchor="mm")
        h = H - PIE - alto - 82
        poner(0, PIE, W, h, 1.02)
        _titulo(d, titulo, PIE + h + 38)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=92)
    return out.getvalue()
