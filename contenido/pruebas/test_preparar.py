"""Pruebas rápidas del módulo de contenido: python -m pytest contenido/pruebas -q"""
from contenido import preparar as P


def _p(t, ini, fin):
    return {"t": t, "ini": ini, "fin": fin}


def test_frases_cortas_y_sin_palabra_huerfana():
    palabras = [_p(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate(
        "Mira este organizador de baño, tiene tres niveles y comenta precio y te mando el link.".split())]
    frases = P.agrupar(palabras)
    assert all(len(f["texto"]) <= 38 for f in frases)
    assert len(frases[-1]["texto"].split()) > 1  # "link." no queda sola
    texto = " ".join(w["t"] for w in palabras)
    assert " ".join(f["texto"] for f in frases) == texto  # no se pierde ni se repite ninguna palabra


def test_bloquea_promesas_que_no_estan_en_el_producto():
    prod = {"titulo": "Torre Slim", "beneficios": ["Tres niveles"]}
    assert P._seguro("Organiza tu baño con tres niveles", prod)
    assert not P._seguro("Hoy con 30% de descuento", prod)
    assert not P._seguro("Envío gratis y garantía de por vida", prod)
    assert P._seguro("Envío gratis", {"titulo": "X", "envio": "gratis"})


def test_portada_nunca_corta_el_texto():
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (1080, 1920)))
    f, lineas = P._ajustar(d, "Tu baño ordenado en dos minutos", P.FUENTES / "Fraunces-SemiBold.ttf", 860)
    assert len(lineas) <= 3 and all(d.textlength(l, font=f) <= 860 for l in lineas)


def test_textos_de_respaldo_sin_ia():
    t = P.textos_de_respaldo({"titulo": "Torre Slim organizador de baño de 3 niveles", "beneficios": ["Tres niveles"]})
    assert t["cta"].startswith("Comenta PRECIO") and len(t["portada"].split()) <= 5


def test_portada_no_tapa_el_texto_del_video():
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1080, 1920), (120, 90, 80))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(P.FUENTES / "DMSans-Bold.ttf"), 80)
    d.text((140, 180), "Labial de calidad", font=f, fill="white", stroke_width=6, stroke_fill="black")
    d.text((140, 280), "nunca se desgasta", font=f, fill="white", stroke_width=6, stroke_fill="black")
    franja = P._texto_del_video(img)
    assert franja and franja[0] < 220 and franja[1] > 330
    assert P._lugar_libre(img, 300) > franja[1]
    assert P._lugar_libre(Image.new("RGB", (1080, 1920), (120, 90, 80)), 300) == 230


def test_audio_en_otro_idioma():
    import preparar as P
    ingles = [{"t": w} for w in "look at this under sink organizer it is so good for your kitchen".split()]
    espanol = [{"t": w} for w in "mira este organizador para debajo del fregadero es lo mejor".split()]
    assert P.es_extranjero(ingles, "english")
    assert not P.es_extranjero(espanol, "english")   # Whisper se equivocó: el texto manda
    assert not P.es_extranjero(ingles[:3], "english")  # muy poca voz: no se toca
    assert not P.es_extranjero(ingles, "spanish")


def test_elegir_musica(tmp_path, monkeypatch):
    import preparar as P
    monkeypatch.setattr(P, "MUSICA_DIR", tmp_path)
    assert P.elegir_musica("reel-1") is None
    for n in ("a.mp3", "b.mp3", "nota.txt"):
        (tmp_path / n).write_bytes(b"x")
    assert P.elegir_musica("reel-1").suffix == ".mp3"
