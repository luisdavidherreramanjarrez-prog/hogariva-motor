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
