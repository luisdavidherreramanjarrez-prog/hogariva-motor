"""22-dic (Luis): si el video ya pide comentar una palabra, se deja esa; si no, se pone la del producto."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cta_video  # noqa: E402


def test_lee_la_palabra_que_pide():
    t = cta_video.en_texto
    assert t('Comment "SHELF" for the link') == "SHELF" and t("comment the word cozy and I'll send it") == "COZY"
    assert t("Comment LINK below") == "LINK" and t("drop SHOES in the comments") == "SHOES"
    assert t("Comment below if you want one") == "" and t("comment what you think") == "" and t("drop the kids off") == ""
    voz = lambda s: cta_video.en_voz([{"t": w} for w in s.split()])
    assert voz("comment shelf and I'll send you the link") == "SHELF" and voz("I saw a comment yesterday about shelves") == ""


def _video(tmp_path):
    f = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=360x640:d=5:r=24", "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")
def test_el_video_manda_y_no_se_pone_otra(tmp_path, monkeypatch):
    import preparar
    v = _video(tmp_path)
    puestas = []
    real = preparar.cta_sutil_png
    monkeypatch.setattr(preparar, "cta_sutil_png", lambda p, r: puestas.append(p) or real(p, r))
    prod = {"titulo": "Cart", "idioma": "en", "leads": False, "palabra": "PANTRY", "url": "https://hogariva.shop/products/cart"}

    def hacer(nombre, r):
        import ia
        monkeypatch.setattr(ia, "ver_json", lambda *a, **k: r)
        monkeypatch.setattr(ia, "texto", lambda *a, **k: None)
        m = preparar.preparar(v, prod, tmp_path / nombre, subtitulos=False)
        return m, json.loads((tmp_path / nombre / "textos.json").read_text())
    m, t = hacer("a", {"texto": 'Comment "SHELF" for the link', "palabra": "SHELF"})
    assert t["palabra"] == "SHELF" and "Comment SHELF" in t["cta"] and puestas == [] and "se deja igual" in m["pasos"]["cta"]
    m, t = hacer("b", {"texto": "", "palabra": ""})
    assert t["palabra"] == "PANTRY" and puestas == ["PANTRY"]
    m, t = hacer("c", None)  # no se pudo mirar: no se arriesga a poner dos palabras en el video
    assert t["palabra"] == "PANTRY" and puestas == ["PANTRY"] and "solo en el texto" in m["pasos"]["cta"]
    m, t = hacer("d", {"texto": "Look at this shelf", "palabra": "SHELF"})  # la IA inventó el CTA
    assert t["palabra"] == "PANTRY" and puestas == ["PANTRY", "PANTRY"]
    assert len(cta_video.cuadros(v, 5)) >= 6
