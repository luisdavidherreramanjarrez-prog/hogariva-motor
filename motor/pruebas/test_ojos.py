import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motor"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ojos  # noqa: E402


def _foto(color=(200, 10, 10), tam=(400, 700)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", tam, color).save(b, "JPEG")
    return b.getvalue()


def test_cuadricula_y_recorte():
    hoja = ojos.cuadricula([_foto() for _ in range(8)])
    assert hoja[:3] == b"\xff\xd8\xff"
    r = ojos.recortar(_foto(), {"x": 0.2, "y": 0.2, "ancho": 0.5, "alto": 0.4})
    assert r and r[:3] == b"\xff\xd8\xff"
    assert ojos.recortar(_foto(), {"x": 0.2, "y": 0.2, "ancho": 0.01, "alto": 0.4}) is None


def test_encontrar_acepta_otro_color_y_elige_el_de_mas_pedidos(monkeypatch):
    monkeypatch.setattr(ojos, "frames", lambda mp4: [_foto() for _ in range(5)])
    respuestas = iter([
        {"producto": "dispensador de aceite", "es_producto": True, "frames": [2, 4], "rasgos": "vidrio, spray",
         "busquedas_en": ["oil sprayer bottle glass"], "busquedas_es": ["dispensador aceite"]},
        {"cajas": [{"foto": 1, "x": 0.1, "y": 0.1, "ancho": 0.6, "alto": 0.6}]},
        {"veredictos": [{"n": 1, "es": "distinto"}, {"n": 2, "es": "mismo", "por_que": "mismo, otro color"},
                        {"n": 3, "es": "mismo", "por_que": "igual"}]},
    ])
    monkeypatch.setattr(ojos, "TRIAJE", False)
    monkeypatch.setattr(ojos, "ver", lambda prompt, bloques, max_tokens=2000, modelo=None: next(respuestas))
    fichas = [{"pid": str(i), "img": f"u{i}", "nombre": f"p{i}", "link": f"l{i}", "pedidos": p}
              for i, p in ((1, 9000), (2, 50), (3, 700))]
    monkeypatch.setattr(ojos, "_fichas", lambda o: fichas)
    monkeypatch.setattr(ojos.ia, "bajar_imagen", lambda u: _foto())
    r = ojos.encontrar(b"mp4", "", cotizar=False)
    assert r["encontrado"] and r["link"] == "l3" and r["recorte"]


def test_sin_mismo_modelo_dice_por_que(monkeypatch):
    monkeypatch.setattr(ojos, "frames", lambda mp4: [_foto()])
    respuestas = iter([{"producto": "x", "frames": [1]}, {"cajas": []},
                       {"veredictos": [{"n": 1, "es": "parecido"}]}])
    monkeypatch.setattr(ojos, "TRIAJE", False)
    monkeypatch.setattr(ojos, "ver", lambda prompt, bloques, max_tokens=2000, modelo=None: next(respuestas))
    monkeypatch.setattr(ojos, "_fichas", lambda o: [{"pid": "1", "img": "u", "nombre": "n", "link": "l"}])
    monkeypatch.setattr(ojos.ia, "bajar_imagen", lambda u: _foto())
    r = ojos.encontrar(b"mp4", "", cotizar=False)
    assert not r["encontrado"] and "1 parecidos" in r["motivo"]


def test_mismos_videos_de_a_diez(monkeypatch):
    llamadas = []

    def ver(prompt, bloques, max_tokens=800, modelo=None):
        n = sum(1 for b in bloques if isinstance(b, bytes)) - 1
        llamadas.append(n)
        return {"veredictos": [{"n": i, "es": "mismo" if i % 2 else "distinto"} for i in range(1, n + 1)]}

    monkeypatch.setattr(ojos, "TRIAJE", False)
    monkeypatch.setattr(ojos, "ver", ver)
    r = ojos.mismos_videos(_foto(), "x", "", [_foto() for _ in range(13)] + [None])
    assert llamadas == [10, 3] and r[0] == "mismo" and r[1] == "distinto" and r[13] == "no_se_ve"


def test_prefiere_el_que_tiene_stock_y_guarda_respaldo(monkeypatch):
    import ae_principal
    import aliexpress
    monkeypatch.setattr(ojos, "frames", lambda mp4: [_foto()])
    respuestas = iter([{"producto": "x", "frames": [1]}, {"cajas": []},
                       {"veredictos": [{"n": 1, "es": "mismo"}, {"n": 2, "es": "mismo"}]}])
    monkeypatch.setattr(ojos, "TRIAJE", False)
    monkeypatch.setattr(ojos, "ver", lambda prompt, bloques, max_tokens=2000, modelo=None: next(respuestas))
    monkeypatch.setattr(ojos, "_fichas", lambda o: [{"pid": "a", "img": "u", "nombre": "barato", "link": "la", "pedidos": 55},
                                                   {"pid": "b", "img": "u", "nombre": "con stock", "link": "lb", "pedidos": 900}])
    monkeypatch.setattr(ojos.ia, "bajar_imagen", lambda u: _foto())
    monkeypatch.setattr(aliexpress, "detalle", lambda pid, pais: {})
    monkeypatch.setattr(ojos, "elegir_variante", lambda o, vs: None)
    datos = {"a": (12.7, 5, 104900), "b": (14.0, 300, 112900)}

    def cotizar(pid, fx, img, nombre, sku_elegido=None, det=None):
        c, st, v = datos[pid]
        return {"costo": c, "stock": st, "sku": "s" + pid,
                "paises": {"CO": {"envio": 2, "dias": "11-16", "venta": v, "gana1": 50000, "venta2": 2 * v, "gana2": 1}}}, None

    monkeypatch.setattr(ae_principal, "cotizar", cotizar)
    r = ojos.encontrar(b"mp4", "", {})
    assert r["link"] == "lb" and r["stock"] == 300 and r["respaldo"][0]["link"] == "la" and r["pid"] == "b"


def test_triaje_haiku_descarta_y_sonnet_confirma(monkeypatch):
    """16-dic: Haiku quita lo obvio; solo Sonnet puede decir "mismo"."""
    import ojos
    llamadas = []

    def ver(prompt, bloques, max_tokens=2000, modelo=None):
        n = sum(1 for b in bloques if isinstance(b, bytes)) - 1
        llamadas.append((modelo, n))
        if modelo:  # Haiku: el 1 es claramente otro, el 2 y 3 quizás
            return {"veredictos": [{"n": 1, "es": "distinto"}, {"n": 2, "es": "mismo"}, {"n": 3, "es": "no_se_ve"}]}
        return {"veredictos": [{"n": 1, "es": "mismo"}, {"n": 2, "es": "distinto"}]}
    monkeypatch.setattr(ojos, "TRIAJE", True)
    monkeypatch.setattr(ojos, "ver", ver)
    monkeypatch.setattr(ojos, "_jpg", lambda im, lado=None: b"j")
    monkeypatch.setattr(ojos, "_img", lambda b: b)
    r = ojos.mismos_videos(b"ref", "x", "", [b"a", b"b", b"c"])
    assert r == ["distinto", "mismo", "distinto"]
    assert llamadas == [(ojos.ia.CLAUDE_BARATO[0], 3), (None, 2)]  # Sonnet solo vio 2 de 3


def test_ig_busqueda_usa_apify_si_instagram_devuelve_vacio(monkeypatch):
    import ig_busqueda as g

    class C:
        def fbsearch_reels_v2(self, q):
            return {"reels_serp_modules": [], "status": "ok"}

        def hashtag_medias_reels_v1(self, h, amount=30):
            return []
    monkeypatch.setattr(g, "cliente", lambda: C())
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    monkeypatch.setattr(g, "apify_hashtags", lambda hs, n=30: [{"link": "https://www.instagram.com/reel/x/", "thumbnailUrl": "", "title": ""}] if hs else [])
    r = g.buscar(["organizador cocina"], [])
    assert len(r) == 1 and g.ESTADO["nota"].startswith("1 reels revisados dentro de Instagram")
