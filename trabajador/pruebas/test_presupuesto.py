"""24-dic: cada recurso con cupo se reparte antes de gastarlo."""
import glob
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motor"))
import presupuesto as pp  # noqa: E402


def test_ningun_candado_se_repite():
    """El juez de videos y los cruces compartían número: mientras uno trabajaba, el otro no podía."""
    vistos = {}
    for f in glob.glob(str(Path(__file__).resolve().parents[1] / "*.py")):
        for n in re.findall(r"^CANDADO *= *(\d+)", open(f).read(), re.M):
            assert n not in vistos, f"{f} y {vistos[n]} usan el mismo candado"
            vistos[n] = f


def test_el_reparto_cabe_en_lo_gratis():
    assert pp.TOTAL <= 1000


def test_sin_base_no_frena_nada(monkeypatch):
    monkeypatch.setattr(pp, "_db", lambda: None)
    pp._cache.clear()
    assert pp.puede() and pp.quedan("cruces") is None
    pp.anota("x"), pp.queda("cj", 5)


pg = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")


@pytest.fixture
def base(monkeypatch):
    import psycopg
    con = lambda: psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    from trabajador import cola
    monkeypatch.setattr(cola, "conectar", con)
    pp._cache.clear()
    d = con()
    pp._db()
    d.execute("DELETE FROM bm.gasto_gratis"), d.execute("DELETE FROM bm.recursos")
    yield d
    d.execute("DROP TABLE bm.gasto_gratis, bm.recursos")
    pp._cache.clear()


@pg
def test_una_parte_no_deja_sin_nada_a_las_demas(base, monkeypatch):
    import ia
    monkeypatch.setattr(ia, "GEMINI_KEY", "k")
    monkeypatch.setitem(pp.REPARTO, "cruces", 2)
    monkeypatch.setenv("TIPO_TAREA", "cruces")
    llamadas = []

    class R:
        status_code, text = 200, ""
        json = staticmethod(lambda: {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: llamadas.append(1) or R())
    for _ in range(4):
        pp._cache.clear()
        ia._gemini("gemini-3.1-flash-lite", [])
    assert len(llamadas) == 2 and ia.sin_vista()      # cruces ya usó lo suyo
    ia._gemini("gemma-4-31b-it", [])
    assert len(llamadas) == 3                         # gemma no sale de ese cupo
    monkeypatch.setenv("TIPO_TAREA", "video_igual")
    pp._cache.clear()
    assert ia._gemini("gemini-3.1-flash-lite", []) == "{}"   # el juez sigue teniendo el suyo
    from herramientas import estado_usa
    assert estado_usa.recursos(base)["ia_que_mira_fotos_hoy"]["cruces"] == "2 de 300"


@pg
def test_avisa_una_vez_si_los_creditos_no_alcanzan(base):
    for v in (900, 700):
        pp._cache.clear()
        pp.queda("scrapecreators", v)
    av = []
    assert pp.avisar_si_no_alcanza(base, av.append) and "3.5 días" in av[0]
    assert not pp.avisar_si_no_alcanza(base, av.append)
    from herramientas import estado_usa
    assert estado_usa.recursos(base)["creditos_para_buscar_videos"]["alcanzan_para_dias"] == 3.5


@pg
def test_el_cruce_que_no_se_pudo_examinar_vuelve(base):
    from trabajador import cruces as cr, ensayo_usa as eu
    base.execute(eu.SQL), base.execute(cr.SQL)
    v = "x20990404000000b"
    base.execute("DELETE FROM bm.ensayo_shop WHERE version=%s", (v,))
    ps = [{"id": f"cj:{i}", "nombre": f"p{i}"} for i in range(3)]
    for p in ps:
        base.execute("INSERT INTO bm.album_cj (id, datos, enviado) VALUES (%s,'{}',now())", (p["id"],))
    pon = lambda c, d: base.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,0,%s)", (v, c, json.dumps(d)))
    pon("__album__", {}), pon("__productos__", ps), pon("p0", {"paso": "final"}), pon("p1", {"paso": "videos", "reintentar": "2 videos no se pudieron revisar"})
    assert cr.devolver(base) == 0            # todavía va por la mitad
    pon("__fin__", {})
    assert cr.devolver(base) == 2 and cr.devolver(base) == 0   # el que falló y el que no alcanzó a mirarse, una sola vez
    assert [r[0] for r in base.execute("SELECT id FROM bm.album_cj WHERE enviado IS NOT NULL")] == ["cj:0"]
    base.execute("DELETE FROM bm.ensayo_shop WHERE version=%s", (v,))
    for t in ("album_cj", "album_tt", "album_avance", "cruces"):
        base.execute(f"DROP TABLE bm.{t}")


def test_el_resumen_dice_por_que_caen_los_videos():
    from trabajador import busqueda_exacta as be
    v = lambda mot, nota=None: {"url": "u", "motivo": mot, "medidas": {"nota": nota}, "ganador": False}
    d = {"a": {"titulo": "A", "paso": "videos", "videos": [v("no puede llegar a ganador (máximo 64)"), v("nota 61 (ganador desde 70)", 61), v("menos de 50 mil vistas")]},
         "b": {"titulo": "B", "paso": "videos", "reintentar": "2 videos no se pudieron revisar", "videos": [v("calidad visual sin revisar: la IA no pudo mirarlo", 80)]}}
    m, vara = be.por_que_caen(d)
    assert vara == {70: 1, 65: 1, 60: 2, 55: 2, 50: 2} and dict(m)["menos de 50 mil vistas"] == 1
    t = be.resumen(d, {"validos": 0, "vistos": 2, "usados": 9})
    assert "ningún video ganador: 1" in t and "1 no se pudieron revisar completos" in t and "nota 60" in t


@pg
def test_la_bolsa_entra_solo_cuando_lo_gratis_no_contesta_y_respeta_los_topes(base, monkeypatch):
    import ia
    ia._gasto_db().close()
    base.execute("DELETE FROM bm.gasto_ia WHERE origen='cruces'")
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "GEMINI_KEY", "k")
    monkeypatch.setattr(ia, "OPENROUTER_KEY", "")
    monkeypatch.setattr(ia, "_SIN_SALDO", ["cruces_solo_gratis"])
    monkeypatch.setattr(ia, "_cache", lambda *a: None)
    monkeypatch.setattr(ia, "AGUANTE", [0])
    monkeypatch.setenv("TIPO_TAREA", "cruces")
    monkeypatch.setattr(pp, "BOLSA_DESDE", "2020-01-01")
    monkeypatch.setattr(ia, "TOPE_MES_USD", 0.0)   # el tope del mes, lleno, no deja muda a la bolsa
    dia_real = pp.dia
    assert pp.EMPUJON[1] < pp.BOLSA_USD                                       # el empujón tiene fecha de fin y nunca pasa de la bolsa
    monkeypatch.setattr(pp, "dia", lambda: "2026-12-25")
    assert pp.tope_dia() == 1.50
    monkeypatch.setattr(pp, "dia", lambda: "2026-12-27")
    assert pp.tope_dia() == 0.50
    monkeypatch.setattr(pp, "EMPUJON", ("2020-01-01", 0))
    monkeypatch.setattr(pp, "dia", dia_real)
    pagadas = []

    class R:
        status_code, text = 200, ""
        json = staticmethod(lambda: {"usage": {"input_tokens": 1_000_000, "output_tokens": 0}, "content": [{"type": "text", "text": '{"same": [1]}'}]})
    monkeypatch.setattr(ia.requests, "post", lambda url, **k: pagadas.append(url) or R())
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: '{"same": [2]}')
    assert ia.ver_json("x", [b"f"]) == {"same": [2]} and not pagadas          # lo gratis contestó: no se paga
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    pp._cache.clear()
    assert ia.ver_json("x", [b"f"]) == {"same": [1]} and len(pagadas) == 1    # 0,10 USD según el precio
    assert ia._claude(ia.CLAUDE_BARATO[0], "otra cosa") is None               # lo que no es de la bolsa sigue sin gastar
    for _ in range(5):
        pp._cache.clear()
        ia.ver_json("x", [b"f"])
    assert len(pagadas) == 3                                                  # tope del día: 0,25 USD
    base.execute("UPDATE bm.gasto_ia SET fecha = now() - interval '3 days' WHERE origen='cruces'")
    pp._cache.clear()
    assert ia.puede_pagar()                                                   # al otro día vuelve
    monkeypatch.setattr(pp, "BOLSA_USD", 0.2)
    pp._cache.clear()
    assert not ia.puede_pagar()                                               # se acabó la bolsa
    monkeypatch.setenv("TIPO_TAREA", "pinterest")
    monkeypatch.setattr(pp, "BOLSA_USD", 5)
    pp._cache.clear()
    assert not ia.puede_pagar()                                               # las demás partes no la usan
    base.execute("DELETE FROM bm.gasto_ia WHERE origen='cruces'")
