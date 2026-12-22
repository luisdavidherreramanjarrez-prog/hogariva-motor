"""Pin vertical (1000x1500) para Pinterest: título grande arriba, foto REAL del producto y la tienda abajo. Sin precio (el
precio cambia y el pin vive meses) y sin promesas: el título viene revisado."""
import io

from PIL import Image, ImageDraw

from tarjeta_historia import AZUL, CREMA, GRIS, _f, _lineas

FONDOS = [CREMA, (238, 243, 238), (245, 237, 233), (235, 240, 246)]
W, H = 1000, 1500


def crear(titulo, foto, marca, dominio, variante=0):
    """foto: bytes. Devuelve JPEG, o None si la foto es muy pequeña o no abre (un pin borroso no sirve)."""
    try:
        f = Image.open(io.BytesIO(foto)).convert("RGB")
    except Exception:
        return None
    if min(f.size) < 500:
        return None
    img = Image.new("RGB", (W, H), FONDOS[variante % len(FONDOS)])
    d = ImageDraw.Draw(img)
    tam = 74 if len(titulo) <= 38 else 62
    ls = _lineas(d, titulo, _f(tam, True), W - 130, 3)
    y = 110
    for ln in ls:
        d.text((W // 2, y), ln, font=_f(tam, True), fill=AZUL, anchor="mm")
        y += int(tam * 1.22)
    caja = (50, y - 5, W - 50, H - 150)
    d.rounded_rectangle(caja, 36, fill=(255, 255, 255))
    an, al = caja[2] - caja[0] - 40, caja[3] - caja[1] - 40
    e = min(an / f.width, al / f.height)
    f = f.resize((max(1, int(f.width * e)), max(1, int(f.height * e))), Image.LANCZOS)
    img.paste(f, ((W - f.width) // 2, caja[1] + 20 + (al - f.height) // 2))
    d.text((W // 2, H - 95), marca, font=_f(44, True), fill=AZUL, anchor="mm")
    d.text((W // 2, H - 48), dominio, font=_f(26), fill=GRIS, anchor="mm")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()
