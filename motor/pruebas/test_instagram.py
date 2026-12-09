"""Pruebas de la huella de Instagram: un cuadro plano no puede acusar 'ya está en Instagram'."""
import io, os, random, sys
os.environ.setdefault("HG_CLAVE", "prueba")
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tiktok


def jpg(im):
    b = io.BytesIO(); im.save(b, "JPEG", quality=80); return b.getvalue()


def escena(semilla, w=360, h=640):
    r = random.Random(semilla)
    im = Image.new("RGB", (w, h), (r.randint(0, 255),) * 3)
    d = ImageDraw.Draw(im)
    for _ in range(40):
        x, y = r.randint(0, w), r.randint(0, h)
        d.ellipse((x, y, x + r.randint(20, 120), y + r.randint(20, 120)), fill=tuple(r.randint(0, 255) for _ in range(3)))
    return im


def test_cuadros_planos_no_cuentan():
    plano = jpg(Image.new("RGB", (360, 640), (10, 10, 10)))
    borroso = jpg(Image.new("RGB", (360, 640), (200, 180, 160)).filter(ImageFilter.GaussianBlur(8)))
    assert tiktok.huellas_cuadros([plano, borroso]) == []
    # miniatura de IG plana: no se puede medir, pasa a la IA en vez de acusar
    assert tiktok.coincidencia(plano, tiktok.huellas_cuadros([jpg(escena(1))])) == (None, None)


def test_mismo_video_coincide_y_devuelve_el_cuadro():
    cuadros_video = [jpg(escena(k)) for k in range(30)]
    reel = jpg(escena(7).resize((540, 960)))           # mismo cuadro, otro tamaño y compresión
    dist, cuadro = tiktok.coincidencia(reel, tiktok.huellas_cuadros(cuadros_video))
    assert dist <= tiktok.HUELLA_MISMO and cuadro == cuadros_video[7]


def test_otro_video_queda_lejos():
    cuadros_video = [jpg(escena(k)) for k in range(30)]
    otro = jpg(escena(999))
    dist, _ = tiktok.coincidencia(otro, tiktok.huellas_cuadros(cuadros_video))
    assert dist > tiktok.HUELLA_MISMO


def test_acusar_exige_ia(monkeypatch):
    """Aunque la huella coincida, si la IA dice que es otro video, no se rechaza."""
    src = Path(tiktok.__file__).read_text()
    bloque = src[src.index("if dist is not None and dist <= HUELLA_MISMO"):src.index("elif dist is not None and dist >= HUELLA_OTRO")]
    assert "ia.mismo_video" in bloque and "si, por_que = True" not in bloque
