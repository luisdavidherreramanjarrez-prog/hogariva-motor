import datetime as dt
from trabajador import cadena, aprender, cola


def test_cadena_solo_con_video_y_link_y_sin_duplicar_clave():
    pubs = [{"video": "https://www.tiktok.com/@a/video/123", "link_tienda": "https://hogariva.shop/products/a", "producto": "A"},
            {"video": "", "link_tienda": "https://hogariva.shop/products/b"},
            {"video": "https://www.tiktok.com/@a/video/123?x=1", "link_tienda": "https://hogariva.shop/products/a"}]
    s = cadena.siguientes(pubs)
    assert len(s) == 2 and {x["clave"] for x in s} == {"cm:preparar:123"}


def test_horario_siguiente_libre():
    quince = dt.datetime(2026, 12, 9, 20, 0)  # 15:00 Bogotá
    assert cola.proximo_horario(set(), quince) == 180              # 18:00
    assert cola.proximo_horario({"2026-12-09 23"}, quince) == 360  # 18:00 ocupado → 21:00


def test_aprender_no_saca_reglas_con_pocos_casos():
    r, p = aprender.analizar([{"estado": "APROBADO", "puntaje": "90"}] * 3)
    assert p == [] and "pocas" in r["nota"]


def test_aprender_ve_patron_con_evidencia():
    filas = [{"estado": "APROBADO", "puntaje": "85"}] * 6 + [{"estado": "RECHAZADO", "puntaje": "40", "motivo_rechazo": "feo"}] * 6
    r, p = aprender.analizar(filas)
    assert r["tasa_general"] == 0.5 and any("puntaje" in x["enunciado"] for x in p)
