import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motor"))
import ia  # noqa: E402


def test_portada_webp_se_vuelve_jpeg_y_lo_que_no_es_foto_se_descarta():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (50, 40), (200, 10, 10)).save(b, "WEBP")
    assert ia.a_jpeg(b.getvalue())[:3] == b"\xff\xd8\xff"
    assert ia.a_jpeg(b"<html>error 403</html>") is None
