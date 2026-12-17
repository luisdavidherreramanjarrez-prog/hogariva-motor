"""17-dic: el simulacro de una semana. Simulados: AliExpress (ojos.encontrar), la revisión de Instagram y lo que
responde la IA al calificar. La base de datos es PostgreSQL de verdad."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import simulacro  # noqa: E402


def _r(nombre, n, pide=10, m=1):
    return {"producto": nombre, "grupo": {"producto": "modelo " + nombre, "n": n, "de_1_millon": m,
                                          "comentarios": {"pide_pct": pide},
                                          "videos": [{"url": f"https://t/{nombre}/{i}", "vistas": 500_000, "texto": "x"} for i in range(n)]}}


def test_ranking_minimo_3_y_orden():
    rs = [_r("a", 2), _r("b", 5), _r("c", 9), _r("d", 5, pide=30)]
    assert [x["producto"] for x in simulacro.ranking(rs)] == ["c", "d", "b"]   # 'a' tiene menos de 3


def test_calendario_alterna_productos_y_llena_la_semana():
    el = [{"producto": "A", "libres": [{"url": f"a{i}", "nota": 9 - i} for i in range(20)]},
          {"producto": "B", "libres": [{"url": f"b{i}", "nota": 5} for i in range(4)]}]
    cal = simulacro.calendario(el)
    assert len(cal) == 24 and [x["producto"] for x in cal[:4]] == ["A", "B", "A", "B"]
    assert cal[0]["dia"] == "Lunes" and cal[0]["url"] == "a0" and cal[-1]["dia"] == "Sábado" and cal[-1]["turno"] == 4


def test_pagina_escapa_y_muestra():
    d = {"__resumen__": {"reels": 1, "meta": 24, "elegidos": ["<x>"], "calendario": [
        {"dia": "Lunes", "turno": 1, "producto": "<x>", "url": "https://t/1", "nota": 8, "formato": "ugc"}]},
         "<x>": {"producto": "<x>", "libres": [{"url": "https://t/1", "vistas": 2e6, "instagram": "libre", "nota": 8,
                                                "notas": {"icp": 8, "intencion": 7, "calidad": 9, "gancho": 8}, "formato": "ugc"}]}}
    h = simulacro.pagina(d)
    assert "&lt;x&gt;" in h
    assert "Lunes" in h and "nota <b>8</b>" in h


pg = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita PostgreSQL local (PRUEBA_PG=1)")


@pg
def test_semana_completa(monkeypatch):
    import psycopg
    from trabajador import semana
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute("DROP TABLE IF EXISTS bm.simulacro")
    monkeypatch.setattr(simulacro, "conectar", lambda: (c.execute(simulacro.SQL), c)[1])
    # sin proveedor → descartado; con muchos en Instagram → descartado; los demás cubren la semana
    monkeypatch.setattr(simulacro, "paso_proveedor", lambda g, fx: {"encontrado": g["producto"] != "modelo sinprov",
                                                                    "motivo": "ninguno es el mismo modelo", "venta": 89900})
    monkeypatch.setattr(semana, "en_instagram", lambda url, t="", p="": "en_instagram" if "/quemado/" in url and not url.endswith("/0") else "libre")
    monkeypatch.setattr(simulacro, "_hoja", lambda url: b"jpg")
    import ojos
    monkeypatch.setattr(ojos, "ver", lambda p, b, **k: {"videos": [{"n": j, "icp": 8, "intencion": 7, "calidad": 9, "gancho": 6,
                                                                    "formato": "ugc", "por_que": "ok"} for j in range(1, 7)]})
    rs = [_r("sinprov", 20), _r("quemado", 15), _r("uno", 12), _r("dos", 10), _r("tres", 8), _r("cuatro", 6)]
    res = simulacro.correr(c, rs, {})
    assert res["elegidos"] == ["uno", "dos", "tres"] and res["reels"] == 24          # 12 + 10 + 8 ≥ 24: no revisa 'cuatro'
    assert [p for p, _ in res["descartados"]] == ["sinprov", "quemado"]
    assert "sin proveedor" in res["descartados"][0][1] and "1 videos libres" in res["descartados"][1][1]
    d = simulacro.leer(c)
    assert d["uno"]["nota_promedio"] == 7.5 and d["uno"]["libres"][0]["notas"]["gancho"] == 6
    # retoma sin repetir: si se corta y vuelve a correr, no vuelve a pedir proveedor
    monkeypatch.setattr(simulacro, "paso_proveedor", lambda g, fx: (_ for _ in ()).throw(AssertionError("repitió")))
    assert simulacro.correr(c, rs, {})["elegidos"] == ["uno", "dos", "tres"]
    c.close()
