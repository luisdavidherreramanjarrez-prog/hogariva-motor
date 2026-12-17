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
    rs = [_r("a", 4), _r("b", 5), _r("c", 9), _r("d", 5, pide=30)]
    assert [x["producto"] for x in simulacro.ranking(rs)] == ["c", "d", "b"]   # "a" tiene menos de 5


def test_calendario_alterna_productos_y_llena_la_semana():
    el = [{"producto": "A", "libres": [{"url": f"a{i}", "nota": 9 - i} for i in range(30)]},
          {"producto": "B", "libres": [{"url": f"b{i}", "nota": 5} for i in range(4)]}]
    cal = simulacro.calendario(el)
    assert len(cal) == 30 and [x["producto"] for x in cal[:4]] == ["A", "B", "A", "B"]
    assert cal[0]["dia"] == "Lunes" and cal[0]["url"] == "a0" and cal[-1]["dia"] == "Sábado" and cal[-1]["turno"] == 5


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
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute("DROP TABLE IF EXISTS bm.simulacro")
    monkeypatch.setattr(simulacro, "conectar", lambda: (c.execute(simulacro.SQL), c)[1])
    monkeypatch.setattr(simulacro, "_mp4", lambda url: url.encode())
    # 'ingles': todos sus videos en inglés; 'mitad': 3 en inglés de 8 → 5 sirven
    monkeypatch.setattr(simulacro, "idioma_de", lambda mp4: "otro" if b"/ingles/" in mp4 or (b"/mitad/" in mp4 and mp4[-1:] in b"012")
                        else ("sin_voz" if mp4.endswith(b"/1") else "espanol"))
    monkeypatch.setattr(simulacro, "paso_proveedor", lambda g, fx: {"encontrado": g["producto"] != "modelo sinprov",
                                                                    "motivo": "ninguno es el mismo modelo", "venta": 89900})
    monkeypatch.setattr(simulacro, "_hoja", lambda url: b"jpg")
    import ojos

    def ver(p, b, **k):  # el producto 'feo' saca nota baja; el resto 8/7/9/6 → 7.5
        feo = "feo" in p
        return {"videos": [{"n": j, "icp": 3 if feo else 8, "intencion": 3 if feo else 7, "calidad": 4 if feo else 9,
                            "gancho": 3 if feo else 6, "formato": "rechazado" if (j == 2 and not feo) else "ugc", "por_que": "ok"}
                           for j in range(1, 7)]}
    monkeypatch.setattr(ojos, "ver", ver)
    rs = [_r("sinprov", 20), _r("ingles", 19), _r("nopiden", 18, pide=0), _r("sinmillon", 17, m=0), _r("feo", 16),
          _r("uno", 12), _r("mitad", 8), _r("dos", 10), _r("tres", 9), _r("cuatro", 7)]
    res = simulacro.correr(c, rs, {})
    d = simulacro.leer(c)
    motivos = dict(res["descartados"])
    assert "sin proveedor" in motivos["sinprov"] and "0 videos en español" in motivos["ingles"]
    assert "0 %" in motivos["nopiden"] and "1 millón" in motivos["sinmillon"] and "nota 6+" in motivos["feo"]
    assert d["mitad"]["en_otro_idioma"] == 3 and len(d["mitad"]["libres"]) == 4      # 5 sirven, 1 con formato rechazado
    assert res["reels"] >= 30 and res["elegidos"][:2] == ["uno", "dos"]
    assert all(x["formato"] != "rechazado" for x in res["calendario"])
    cal = res["calendario"]
    assert len(cal) == 30 and cal[4]["dia"] == "Lunes" and cal[5]["dia"] == "Martes" and cal[0]["producto"] != cal[1]["producto"]
    # retoma sin repetir
    monkeypatch.setattr(simulacro, "paso_proveedor", lambda g, fx: (_ for _ in ()).throw(AssertionError("repitió")))
    assert simulacro.correr(c, rs, {})["elegidos"] == res["elegidos"]
    c.close()


@pg
def test_aliexpress_caido_detiene(monkeypatch):
    import psycopg
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute("DROP TABLE IF EXISTS bm.simulacro")
    monkeypatch.setattr(simulacro, "_mp4", lambda url: url.encode())
    monkeypatch.setattr(simulacro, "idioma_de", lambda mp4: "espanol")
    monkeypatch.setattr(simulacro, "paso_proveedor", lambda g, fx: {"encontrado": False, "motivo": "AliExpress no devolvió nada"})
    with pytest.raises(simulacro.AliExpressCaido):
        simulacro.correr(c, [_r(f"p{i}", 10) for i in range(6)], {})
    assert len(simulacro.leer(c)) == 2      # se detuvo al tercero; no marcó todo como 'sin proveedor'
    c.close()


def test_idioma_de(monkeypatch):
    from contenido import preparar
    casos = {b"es": ([{"t": w} for w in "mira que bueno es esto para la casa".split()], "spanish"),
             b"en": ([{"t": w} for w in "this is the best thing for your home".split()], "english"),
             b"mu": ([{"t": "la"}], "english"), b"xx": (None, None)}

    def groq(path, detectar=False):
        p, idi = casos[open(path, "rb").read()]
        preparar.IDIOMA["ultimo"] = idi
        return p
    monkeypatch.setattr(preparar, "transcribir_groq", groq)
    assert [simulacro.idioma_de(k) for k in (b"es", b"en", b"mu", b"xx")] == ["espanol", "otro", "sin_voz", None]
