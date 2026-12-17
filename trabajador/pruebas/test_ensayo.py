"""17-dic: el ensayo de validación. Lo único simulado: TikTok/Apify (videos) y lo que responde la IA al mirar."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import ensayo  # noqa: E402


def _v(i, vistas, modelo, texto="rodillo quita pelos"):
    return {"video_id": str(i), "url": f"https://t/{modelo}/{i}", "play_count": vistas, "digg_count": vistas // 30,
            "comment_count": 10, "create_time": 1_780_000_000, "title": texto, "author": {"unique_id": f"a{i}"}, "modelo": modelo}


def _falsos(monkeypatch, videos, negocio=()):
    import apify_tiktok
    import ojos
    import tiktok
    monkeypatch.setattr(apify_tiktok, "buscar", lambda q, n=30, dias=180: [dict(v) for v in videos])
    monkeypatch.setattr(apify_tiktok, "comentarios", lambda url, n=40: ["dónde lo compro"] * 3 + ["yo lo tengo y me encanta"] + ["jaja"] * 6)
    monkeypatch.setattr(tiktok, "bajar_mp4", lambda url: url.encode())
    monkeypatch.setattr(tiktok, "fotogramas", lambda mp4, n=4: [mp4])
    monkeypatch.setattr(ojos, "cuadricula", lambda fs, cols=2, lado=256: fs[0])
    modelo_de = lambda b: b.decode().split("/")[3]
    monkeypatch.setattr(ojos, "identificar", lambda mp4, t="": {"producto": "modelo " + modelo_de(mp4), "rasgos": "x",
                                                                "recortes": [mp4]})

    def ver(prompt, bloques, **k):
        ref = modelo_de(bloques[1])
        hojas = [b for b in bloques[2:] if isinstance(b, bytes)]
        return {"videos": [{"n": j, "es": "mismo" if modelo_de(h) == ref else "otro",
                            "negocio": h.decode().endswith(tuple(negocio))} for j, h in enumerate(hojas, 1)]}
    monkeypatch.setattr(ojos, "ver", ver)


def test_agrupa_por_modelo_y_cuenta_solo_el_mismo(monkeypatch):
    vids = ([_v(i, 2_000_000 if i == 0 else 300_000, "mini") for i in range(9)] +
            [_v(100 + i, 900_000, "grande") for i in range(4)] + [_v(200, 50_000, "mini")])  # 50 mil: no es ganador
    _falsos(monkeypatch, vids, negocio=("/mini/8",))
    r = ensayo.probar({"producto": "Rodillo", "busquedas": ["a", "b", "c"]})
    assert r["ganadores"] == 13
    g = r["grupo"]
    assert g["producto"] == "modelo mini" and g["n"] == 8          # 9 del mini, 1 descartado por negocio
    assert g["descartados"][0]["por"] == "negocio"
    assert r["modelos_distintos_en_la_busqueda"] == 2               # el sistema viejo habría contado 13
    assert r["pasa"] == {"5": True, "8": True, "10": False, "15": False}
    assert g["comentarios"]["pide_pct"] == 30 and g["comentarios"]["ya_lo_tienen"] == 3  # 1 por cada uno de los 3 mejores videos


def test_sin_video_de_un_millon_no_pasa(monkeypatch):
    _falsos(monkeypatch, [_v(i, 400_000, "mini") for i in range(12)])
    assert ensayo.probar({"producto": "X", "busquedas": ["a"]})["pasa"]["10"] is False


def test_sin_ganadores(monkeypatch):
    _falsos(monkeypatch, [_v(1, 1000, "mini")])
    r = ensayo.probar({"producto": "X", "busquedas": ["a"]})
    assert r["ganadores"] == 0 and not any(r["pasa"].values())


def test_pagina_y_resumen():
    rs = [{"producto": "Rodillo", "fuente": "IA", "pasa": {"5": True, "8": True, "10": False, "15": False}, "ganadores": 13,
           "grupo": {"producto": "mini", "n": 8, "de_1_millon": 1, "videos": [{"url": "https://t/1", "vistas": 2e6, "fecha": "2026-01-01",
                                                                             "espanol": True, "autor": "a", "texto": "<b>x</b>"}]}}]
    h = ensayo.pagina(rs)
    assert "Rodillo" in h and "&lt;b&gt;" in h and "2.0 M" in h
    s = ensayo.resumen(rs)
    assert "Con 8 videos del mismo modelo (y 1 de 1 M): pasan 1" in s and "Con 10" in s


pg = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita PostgreSQL local (PRUEBA_PG=1)")


@pg
def test_main_corre_una_sola_vez_y_retoma(monkeypatch):
    import psycopg
    from trabajador import semana
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute("DROP TABLE IF EXISTS bm.ensayo_validacion")
    c.execute(semana.SQL)
    c.execute("DELETE FROM bm.semana_marcas WHERE clave LIKE 'ensayo_%'")
    monkeypatch.setattr(ensayo, "conectar", lambda: (c.execute(ensayo.SQL), c)[1])
    monkeypatch.setattr(semana, "conectar", lambda: c)
    avisos = []
    monkeypatch.setattr(semana, "avisar", avisos.append)
    monkeypatch.setattr(ensayo, "candidatos", lambda n_ia=15: [{"producto": "A", "busquedas": ["a"]}, {"producto": "B", "busquedas": ["b"]}])
    probados = []

    def probar(cand):
        probados.append(cand["producto"])
        if cand["producto"] == "B" and probados.count("B") == 1:
            raise RuntimeError("se cayó a la mitad")
        return {"producto": cand["producto"], "pasa": {"5": True, "8": False, "10": False, "15": False}}
    monkeypatch.setattr(ensayo, "probar", probar)
    ensayo.main()
    rs = ensayo.resultados(c)
    assert [x["producto"] for x in rs] == ["A", "B"] and "error" in rs[1]   # un error no frena la prueba
    assert "pasan 1" in avisos[-1]
    assert ensayo.main()["nota"] == "el ensayo ya se hizo"                  # nunca se repite sola
    assert probados == ["A", "B"]
    c.close()


@pg
def test_lanzar_no_frena_la_cola(monkeypatch):
    """La tarea solo lanza el proceso aparte y termina; si ya corre o ya se hizo, no lanza otro."""
    import psycopg
    import subprocess
    from trabajador import semana
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute(semana.SQL)
    c.execute("DELETE FROM bm.semana_marcas WHERE clave LIKE 'ensayo_%'")
    monkeypatch.setattr(ensayo, "conectar", lambda: (c.execute(ensayo.SQL), c)[1])
    lanzados = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **k: lanzados.append(args))
    assert "lanzado" in ensayo.lanzar()["nota"] and lanzados[0][-1] == "--fondo"
    otro = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True)
    otro.execute("SELECT pg_advisory_lock(771717)")          # el proceso de fondo tiene el candado
    assert "ya está corriendo" in ensayo.lanzar()["nota"] and len(lanzados) == 1
    otro.close()
    semana.marcar(c, "ensayo_v1_hecho")
    assert ensayo.lanzar()["nota"] == "el ensayo ya se hizo" and len(lanzados) == 1
    c.close()
