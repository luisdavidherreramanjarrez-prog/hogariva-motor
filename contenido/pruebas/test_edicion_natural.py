"""21-dic (Luis): en EE. UU. la edición es sutil: sin cajas ni marca en la portada, color corregido solo si hace falta,
y 3:4 / 4:5 a pantalla completa (el fondo desenfocado se nota editado)."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import preparar  # noqa: E402


def test_ajuste_eq_suave():
    assert preparar.ajuste_eq(0.55, 0.35) == "eq=gamma=1.0:saturation=1.0:contrast=1.03"
    f = preparar.ajuste_eq(0.25, 0.10)
    g = float(f.split("gamma=")[1].split(":")[0]); s = float(f.split("saturation=")[1].split(":")[0])
    assert 1.0 < g <= 1.18 and 1.0 < s <= 1.15
    assert preparar.ajuste_eq(0.9, 0.7).startswith("eq=gamma=0.9")
    assert preparar.ajuste_eq(0.77, 0.3) == ""


def test_llena_pantalla():
    assert preparar.llena_pantalla(1080, 1920)
    assert preparar.llena_pantalla(1080, 1440, natural=True) and not preparar.llena_pantalla(1080, 1440)
    assert not preparar.llena_pantalla(1920, 1080, natural=True)


def test_reel_y_portada_naturales(tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=720x960:rate=30:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=2", "-shortest", "-pix_fmt", "yuv420p", str(v)], check=True)
    info = preparar.sonda(v)
    c = preparar.color_natural(v, info["duracion"])
    preparar.exportar_reel(v, tmp_path / "r.mp4", info, natural=True, color=c or "eq=gamma=1.05")
    r = preparar.sonda(tmp_path / "r.mp4")
    assert (r["ancho"], r["alto"]) == (1080, 1920)
    import cv2
    img = cv2.imread(str(tmp_path / "r.jpg")) if False else cv2.VideoCapture(str(v)).read()[1]
    preparar.componer_portada_natural(img, "This fixed my messy sink", tmp_path / "p.jpg")
    assert Path(tmp_path / "p.jpg").stat().st_size > 10000


def test_cta_sutil_al_final(tmp_path):
    """21-dic: 'Comment LINK and I'll send it to you' pequeño, blanco con sombra, solo en el último tramo del video."""
    import cv2
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x334455:size=1080x1920:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=duration=6", "-shortest", "-pix_fmt", "yuv420p", str(v)], check=True)
    info = preparar.sonda(v)
    cta = preparar.cta_sutil_png("LINK", tmp_path / "cta.png")
    preparar.exportar_reel(v, tmp_path / "r.mp4", info, natural=True, cta=cta)
    cap = cv2.VideoCapture(str(tmp_path / "r.mp4"))

    def blanco(seg):
        cap.set(cv2.CAP_PROP_POS_MSEC, seg * 1000)
        ok, f = cap.read()
        return int((f[1300:1400, :, :].min(axis=2) > 230).sum())
    assert blanco(0.5) == 0 and blanco(5.5) > 500
    assert preparar.sonda(tmp_path / "r.mp4")["audio"]


def test_llave_de_zernio_cambia_con_la_cuenta(monkeypatch):
    """21-dic: el reel de las 2 p. m. falló en Instagram con 'idempotency_key_reused' porque ya había salido en la
    cuenta vieja con la misma llave."""
    import zernio
    llaves = []
    monkeypatch.setattr(zernio, "_pedir", lambda m, u, s, json=None, headers=None: llaves.append(headers["Idempotency-Key"]) or {"post": {"_id": "p"}})
    monkeypatch.setattr(zernio, "_resultado", lambda d, plat: {"id": "p"})
    zernio.publicar("instagram", "VIEJA", "https://m/v.mp4", "t", clave="c:A")
    zernio.publicar("instagram", "NUEVA", "https://m/v.mp4", "t", clave="c:A")
    zernio.publicar("instagram", "NUEVA", "https://m/v.mp4", "t", clave="c:A")
    assert llaves[0] != llaves[1] and llaves[1] == llaves[2]  # otra cuenta, otra llave; misma cuenta, la misma (no duplica)
