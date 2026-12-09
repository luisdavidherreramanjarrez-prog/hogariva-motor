from trabajador import descubrir

AHORA = 1_800_000_000


def v(i, vistas, comp, dias, titulo="mira esto para la cocina de la casa", autor="a"):
    return {"video_id": str(i), "play_count": vistas, "share_count": comp, "create_time": AHORA - dias * 86400,
            "title": titulo, "author": {"unique_id": autor}}


def test_prefiere_lo_que_crece_rapido_sobre_lo_grande_y_viejo():
    nuevo = v(1, 80_000, 400, 3)            # 80 mil en 3 días, lo comparten
    viejo = v(2, 2_000_000, 8_000, 29)      # 2 millones en 29 días
    elegidos = descubrir.elegir([viejo, nuevo], set(), ahora=AHORA)
    assert [x[1]["video_id"] for x in elegidos] == ["1", "2"]


def test_filtra_viejos_ingles_repetidos_y_sin_compartidos():
    vs = [v(1, 90_000, 500, 40), v(2, 90_000, 500, 5, titulo="must have kitchen gadget for your home"),
          v(3, 90_000, 500, 5), v(4, 90_000, 10, 5), v(5, 5_000, 50, 2)]
    elegidos = descubrir.elegir(vs, {"3"}, ahora=AHORA)
    assert elegidos == []


def test_url():
    assert descubrir.url_de(v(9, 1, 1, 1, autor="hogar.tips")) == "https://www.tiktok.com/@hogar.tips/video/9"


def test_si_tikwm_esta_bloqueado_usa_google(monkeypatch):
    import sys
    import types
    monkeypatch.setenv("SERPER_KEY", "k")

    class R:
        def __init__(self, j): self._j = j
        def json(self): return self._j

    def post(url, **kw):
        if "tikwm" in url:
            raise ValueError("Just a moment...")
        if url.endswith("/videos"):
            return R({"videos": [{"link": "https://www.tiktok.com/@ana/video/111"}, {"link": "https://youtube.com/x"}]})
        return R({"organic": [{"link": "https://www.tiktok.com/@ana/video/111"}, {"link": "https://www.tiktok.com/@bea/video/222?x=1"}]})

    monkeypatch.setattr(descubrir.requests, "post", post)
    falso = types.SimpleNamespace(tikwm_video=lambda u: {"id": u.rsplit("/", 1)[-1], "play_count": 1000,
                                                         "author": {"unique_id": u.split("@")[1].split("/")[0]}})
    monkeypatch.setitem(sys.modules, "tiktok", falso)
    vs = descubrir.buscar("organizador cocina")
    assert [v["video_id"] for v in vs] == ["111", "222"]
    assert descubrir.url_de(vs[1]) == "https://www.tiktok.com/@bea/video/222"
