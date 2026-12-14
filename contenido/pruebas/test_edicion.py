import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edicion  # noqa: E402


def P(txt, t0=0.0, paso=0.5):
    return [{"t": w, "ini": t0 + i * paso, "fin": t0 + i * paso + 0.4} for i, w in enumerate(txt.split())]


def test_menciones_exactas_y_plan():
    pal = P("mira este organizador sígueme para más trucos", 0) + P("consíguelo en mi tienda", 15)
    ts = edicion.menciones_audio(pal)
    assert [t[2] for t in ts] == ["sigueme", "consiguelo en mi tienda"]
    corte, silencios, inf = edicion.plan_audio(ts, 20)
    assert corte == round(15 - 0.15, 2) and len(silencios) == 1 and "corte final" in inf[1]


def test_corte_nunca_deja_menos_de_8_segundos():
    ts = edicion.menciones_audio(P("link en mi perfil", 6))
    corte, silencios, _ = edicion.plan_audio(ts, 9)
    assert corte is None and silencios  # al principio: se silencia, no se corta


def test_palabra_del_audio_y_descuento():
    assert edicion.palabra_del_audio(P("comenta QUIERO y te lo mando")) == "QUIERO"
    assert edicion.palabra_del_audio(P("qué lindo")) is None
    assert edicion.descuento_bienvenida({1: 59900, 2: 89900}) == round((1 - 89900 * 0.92 / (2 * 59900)) * 100)
    assert edicion.descuento_bienvenida({1: 59900}) is None
    assert edicion.handle_de("https://hogariva.shop/products/bolsas-de-compresion?utm=x") == "bolsas-de-compresion"


def test_linea_de_tiempo_del_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(edicion, "banderas", lambda paises, c: [])
    rs = {r[5]: r for r in edicion.rotulos(20, "Mira lo que pasó", ["MX", "CO"], 31, "BOLSA", tmp_path)}
    assert rs["gancho"][3:5] == (0, 3.0)
    assert rs["envio"][3:5] == (11.0, 16.0)          # 55 % a 80 %
    assert rs["bienvenida"][3:5] == (15.0, 20)       # 75 % al final
    assert rs["cta"][3:5] == (16.5, 20)              # últimos 3,5 s (dos tarjetas)
    assert rs["cta_perfil"][3:5] == (17.1, 20)       # la del perfil entra 0,6 s después
    assert all(Path(r[0]).exists() for r in rs.values())
    assert rs["cta"][1] + 10 < 1080 * 0.85           # fuera de la zona de botones de la derecha


def test_video_corto_usa_tarjeta_combinada(tmp_path, monkeypatch):
    monkeypatch.setattr(edicion, "banderas", lambda paises, c: [])
    rs = {r[5]: r for r in edicion.rotulos(10, "", ["MX"], 20, "LUZ", tmp_path)}
    assert "envio" not in rs and rs["bienvenida"][3] == 6.0


def test_dm_y_filtro():
    t = edicion.textos_dm("Bolsas", "BOLSA", 31, "https://hogariva.shop/products/x")
    assert t["cta"].startswith("Comenta BOLSA") and "−31 %" in t["dm"] and "hogariva.shop" in t["dm"]
    extra, ultimo, af = edicion.filtro([(1, 2)], [(3, 4, 10, 20, 100, 50, "x")], [("r.png", 5, 6, 0, 3, "gancho")], None)
    assert "boxblur" in extra and "overlay=5:6" in extra and ultimo == "[rv0]" and "volume" in af


def test_fotograma_con_respaldo_ffmpeg(tmp_path):
    import shutil, subprocess, sys, pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("sin ffmpeg")
    pytest.importorskip("cv2")
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "3", str(v)], check=True)
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import preparar
    img = preparar._fotograma_ffmpeg(v, 1.0)
    assert img is not None and img.shape[0] == 240
    img2, seg = preparar.elegir_fotograma(v, 3.0, muestras=3)
    assert img2 is not None


def test_tapas_ignora_texto_de_la_escena(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import edicion
    monkeypatch.setattr(edicion, "cuadricula", lambda v, d: (b"jpg", [0, 1]))

    class IA:
        GEMINI_VISION = ["g"]
        def _gemini(self, m, partes):
            return "x"
        def limpiar_json(self, t):
            return {"tapar": [
                {"segundo": 1, "x": 0.1, "y": 0.1, "ancho": 0.2, "alto": 0.1, "texto": "Hotels Phuket"},  # libro de fondo, sin tipo
                {"segundo": 2, "x": 0.1, "y": 0.8, "ancho": 0.3, "alto": 0.05, "texto": "@mimu_ags", "tipo": "usuario"}]}
    tapas, aviso = edicion.tapas_pantalla("v.mp4", 5, IA())
    assert aviso is None and [t[6] for t in tapas] == ["@mimu_ags"]
