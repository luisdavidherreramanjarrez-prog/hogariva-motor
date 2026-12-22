import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import limpieza_en as le  # noqa: E402
import preparar  # noqa: E402


def ps(frase, ini=0.0, paso=0.4):
    return [{"t": w, "ini": round(ini + i * paso, 2), "fin": round(ini + i * paso + paso - 0.05, 2)} for i, w in enumerate(frase.split())]


@pytest.mark.parametrize("frase,queda", [
    ("I got it for only $15.99 and I love it", "$15.99"),
    ("it was like twenty five dollars you guys", "twenty five dollars"),
    ("it is 40% off right now", "40% off"),
    ("grab it on TikTok Shop today", "on tiktok shop"),
    ("tap that little orange cart right there", "tap that little orange cart"),
    ("the link is in my bio", "link is in my bio"),
    ("so much better than Amazon", "amazon"),
])
def test_encuentra_precios_y_tiendas(frase, queda):
    assert [t for _, _, t in le.menciones(ps(frase))] == [queda]


@pytest.mark.parametrize("frase", ["Comment SHELF and I will send you the link", "it fits 40 towels in one drawer",
                                   "I put it in the kitchen cart with the shoes", "this shelf saved my small closet",
                                   "my basket was full of laundry"])
def test_no_toca_lo_normal(frase):
    assert le.menciones(ps(frase)) == []


def test_frase_de_la_ia_solo_si_esta_en_el_audio_y_nunca_el_comment():
    p = ps("go check Mary's Boutique now and comment SHELF")
    assert le.menciones(p, ["Mary's Boutique", "not said", "comment SHELF"])[0][2] == "mary's boutique"
    assert len(le.menciones(p, ["Mary's Boutique", "not said", "comment SHELF"])) == 1


def test_al_final_corta_la_frase_completa_y_en_el_medio_silencia():
    p = ps("this one costs ten dollars wow", 5) + ps("you can get it for only $15", 25)
    corte, sil, _ = le.plan(le.menciones(p), p, 29)
    assert corte == 24.9 and len(sil) == 1 and 6.1 < sil[0][0] < 6.2
    corte, sil, _ = le.plan(le.menciones(ps("only $15", 6)), ps("only $15", 6), 7)
    assert corte is None and len(sil) == 1  # corto: nunca queda de menos de 8 s


def test_coordenadas_segun_el_formato():
    assert le.al_reel(0, 0, 1, 1, 1080, 1920, True) == (0, 0, 1080, 1920)
    assert le.al_reel(0, 0, 1, 1, 1920, 1080, False) == (0, 656, 1080, 607)  # horizontal: centrado
    x, _, w, _ = le.al_reel(0.5, 0, 0.1, 0.1, 1080, 1440, True)  # 3:4: se recortan los lados
    assert x == 540 and w == 144


class IA:
    GEMINI_VISION = ["g"]

    def __init__(self, *resp):
        self.resp = list(resp)

    def texto(self, *a, **k):
        return {"frases": []}

    def _gemini(self, m, partes):
        return self.resp.pop(0) if self.resp else {"tapar": []}

    def limpiar_json(self, t):
        return t


def _video(tmp_path, dur=12):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=540x960:rate=30:duration={dur}",
                    "-f", "lavfi", "-i", f"sine=duration={dur}", "-shortest", "-pix_fmt", "yuv420p", str(v)], check=True)
    return v


def test_pantalla_filtra_lo_que_no_es(tmp_path):
    v = _video(tmp_path, 3)
    b = {"segundo": 1, "x": 0.1, "y": 0.1, "ancho": 0.2, "alto": 0.05}
    ia = IA({"tapar": [{**b, "texto": "$15", "tipo": "precio"}, {**b, "texto": "Comment SHELF", "tipo": "url"},
                       {**b, "texto": "Hotel", "tipo": "libro"}, {**b, "ancho": 0.9, "alto": 0.9, "texto": "SALE", "tipo": "precio"}]})
    tapas, avisos = le.pantalla(v, preparar.sonda(v), True, ia)
    assert [t[6] for t in tapas] == ["$15"] and "SALE" in avisos[0]
    assert le.pantalla(v, preparar.sonda(v), True, IA("nada"))[1] == ["la IA no pudo mirar toda la pantalla"]


def test_de_punta_a_punta(tmp_path, monkeypatch):
    """El video sale (no se descarta): cortado antes del precio final, con el precio tapado y nuestra palabra puesta."""
    import cv2
    import cta_video
    v = _video(tmp_path)
    voz = ps("this shelf saved my closet for real", 0.5) + ps("get it for only $15", 9.7)
    veces = []

    def oir(x):
        veces.append(str(x))
        return (voz if len(veces) == 1 else voz[:7]), "english"
    monkeypatch.setattr(preparar, "transcribir_con_idioma", oir)
    monkeypatch.setitem(sys.modules, "ia", IA({"tapar": [{"segundo": s, "x": 0.3, "y": 0.4, "ancho": 0.3, "alto": 0.06,
                                                             "texto": "$15", "tipo": "precio"} for s in (2, 3, 4)]}))
    monkeypatch.setattr(cta_video, "buscar", lambda *a, **k: {"palabra": "", "donde": "", "revisado": True})
    monkeypatch.setattr(preparar, "escribir_textos_en", lambda p: {"origen": "x", "portada": "Hi", "descripcion": "d", "hashtags": []})
    m = preparar.preparar(v, {"titulo": "Shelf", "idioma": "en", "leads": False, "palabra": "SHELF"}, tmp_path / "s", subtitulos=False)
    assert m["estado"] == "listo" and m["edicion"]["corte"] == 9.6 and len(veces) == 2
    r = tmp_path / "s" / "reel.mp4"
    assert abs(preparar.sonda(r)["duracion"] - 9.6) < 0.2 and preparar.sonda(r)["audio"]
    assert any("tapado" in x for x in m["edicion"]["limpieza"]) and "SHELF" in m["pasos"]["cta"]
    assert (tmp_path / "s" / "portada.jpg").exists()

    def nitidez(seg, y0, y1, x0, x1):
        c = cv2.VideoCapture(str(r))
        c.set(cv2.CAP_PROP_POS_MSEC, seg * 1000)
        f = c.read()[1][y0:y1, x0:x1]
        return cv2.Laplacian(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    zona = (790, 870, 350, 600)
    assert nitidez(3, *zona) < 0.3 * nitidez(7, *zona)  # difuminado solo mientras sale el precio


# ---------- promesas que no cumplimos ----------
@pytest.mark.parametrize("frase,nivel", [
    ("it came in two days", "R"), ("they have next day shipping", "R"), ("it has a lifetime warranty", "R"),
    ("it comes in five different colors", "R"), ("they are selling out fast", "A"), ("this is the number one best seller", "A"),
    ("a total Dyson dupe", "A"), ("I got it on Black Friday", "A"),
    ("free shipping and I love it", ""), ("it saved my kitchen in ten minutes", ""), ("I use it two days a week", ""),
    ("comment SHELF for the link", ""), ("it holds all my pans", "")])
def test_reglas_fijas_de_promesas(frase, nivel):
    r, a = le.menciones(ps(frase), (), le.ROJOS), le.menciones(ps(frase), (), le.AMARILLOS)
    assert (bool(r), bool(a)) == (nivel == "R", nivel == "A")


def test_tope_primero_las_rojas():
    r, a, fuera = le.con_tope([(0, 2, "r1"), (5, 9, "r2")], [(10, 10.9, "a1"), (12, 13, "a2")], 20)  # tope: 3 s
    assert [x[2] for x in r] == ["r1"] and [x[2] for x in a] == ["a1"] and [x[2] for x in fuera] == ["r2"]


def test_juzga_con_los_hechos_y_las_amarillas_no_cortan(monkeypatch):
    vistos = []

    class J(IA):
        def texto(self, p, *a, **k):
            vistos.append(p)
            return {"comercio": [], "rojas": ["holds three hundred pounds"], "amarillas": ["everyone is buying"], "x": 1}
    monkeypatch.setattr(le, "pantalla", lambda *a, **k: ([], []))
    p = ps("this shelf holds three hundred pounds easy", 2) + ps("wow everyone is buying", 28)
    ed = le.editar("v", {"duracion": 30, "ancho": 9, "alto": 16}, p, True, J(), hechos="max 40 lb")
    assert "max 40 lb" in vistos[0] and ed["corte"] is None and len(ed["silencios"]) == 2
    ed = le.editar("v", {"duracion": 30, "ancho": 9, "alto": 16}, p, True, None)
    assert ed["silencios"] == [] and "reglas fijas" in ed["avisos"][0]


def test_video_nuevo_con_demasiadas_promesas():
    t = "it came in two days and it has a lifetime warranty and it comes in five different colors wow"
    assert len(le.promesas_de_mas(t, "", 15, None)) >= 1
    assert le.promesas_de_mas(t, "", 90, None) == [] and le.promesas_de_mas("love it", "", 5, None) == []
