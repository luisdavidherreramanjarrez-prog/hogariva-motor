"""22-dic: aprendizaje de EE. UU. (medir, decidir por producto, comparar, cuello de botella, fila con pesos)."""
import datetime as dt
import json
import os
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import aprendizaje_usa as A  # noqa: E402


def _p(pub, alcance, acciones, pedidos=0, titulo="X"):
    return {"titulo": titulo, "pub": pub, "alcance": alcance, "acciones": acciones, "comentarios": acciones, "pedidos": pedidos,
            "usd": 30.0 * pedidos, "interes": round(acciones * 1000 / alcance, 2) if alcance else 0.0,
            "alcance_prom": alcance // pub if pub else 0}


def test_decidir_premia_lo_que_funciona_y_pausa_lo_que_no():
    prods = {"vende": _p(5, 2000, 10, pedidos=1), "nuevo": _p(2, 500, 5), "fuego": _p(6, 3000, 90),
             "malo": _p(10, 5000, 2), "normal": _p(6, 3000, 30), "nadie_lo_vio": _p(10, 500, 0)}
    dec, prom = A.decidir(prods)
    assert dec["vende"][0] == "ganador" and dec["nuevo"][0] == "nuevo" and dec["fuego"][0] == "ganador"
    assert dec["malo"][0] == "pausado" and "0 ventas" in dec["malo"][1]
    assert dec["normal"][0] == "en prueba"
    assert dec["nadie_lo_vio"][0] == "en prueba"  # si nadie lo vio, la culpa no es del producto


def test_nunca_se_pausa_todo():
    prods = {f"p{i}": _p(10, 5000, 1 if i < 3 else 60) for i in range(4)}
    dec, _ = A.decidir(prods)
    assert sum(1 for e, _ in dec.values() if e != "pausado") >= A.MIN_ACTIVOS


def test_estilo_primero_parejo_luego_el_mejor():
    assert A.elegir_estilo([]) == "pregunta"
    regs = [{"atributos": {"estilo": e}, "resultados": {"alcance": 1000, "interes": 20 if e == "dolor" else 4}}
            for e in A.ESTILOS for _ in range(A.MIN_COMPARAR)]
    elegidos = [A.elegir_estilo(regs, random.Random(i)) for i in range(200)]
    assert 0.6 < elegidos.count("dolor") / 200 < 0.85 and len(set(elegidos)) == 4  # 70 % el mejor, sigue probando


def test_comparar_con_casos_suficientes():
    regs = [{"atributos": {"hora": "19 h"}, "resultados": {"alcance": 1000, "interes": 30}} for _ in range(6)]
    regs += [{"atributos": {"hora": "08 h"}, "resultados": {"alcance": 1000, "interes": 5}} for _ in range(6)]
    hs = A.comparar(regs)
    assert any(h["valor"] == "19 h" and h["mejor"] and h["tipo"] == "observacion" for h in hs)
    assert A.comparar(regs[:5] + regs[6:11]) == []  # pocos casos: no se concluye nada
    assert "MEJOR" in A.enunciado(hs[0]) or "PEOR" in A.enunciado(hs[0])


def test_cuellos_en_orden():
    e = {"fila": 2, "dias_fila": 0.5, "salieron_3d": 10, "medidas": 20, "alcance": 1000, "acciones": 3, "comentarios": 0,
         "pedidos": 0, "usd": 0}
    cs = A.cuellos(e, 10, 0, {})
    assert cs[0]["paso"] == "videos en fila" and cs[0]["grave"]
    assert any(c["paso"] == "alcance" for c in cs) and any(c["paso"] == "interés" for c in cs)


def test_toca_medir():
    t0 = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    assert not A.toca_medir(t0, 0, None, t0 + dt.timedelta(hours=47))
    assert A.toca_medir(t0, 0, None, t0 + dt.timedelta(hours=49))
    assert not A.toca_medir(t0, 1, t0 + dt.timedelta(hours=49), t0 + dt.timedelta(days=5))
    assert A.toca_medir(t0, 1, t0 + dt.timedelta(hours=49), t0 + dt.timedelta(days=8))
    assert not A.toca_medir(t0, 2, t0, t0 + dt.timedelta(days=30))


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_correr_completo_y_fila_con_pesos(tmp_path, monkeypatch):
    import psycopg
    from trabajador import avisar, semana, usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                         options="-c search_path=bm,public")
    db.execute(usa.SQL)
    A.preparar_db(db)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM bm.usa_medidas; "
               "DELETE FROM bm.usa_decisiones; DELETE FROM bm.conocimiento WHERE ambito='usa'")
    for k, t in (("P1", "Good Rack"), ("P2", "Bad Caddy"), ("P3", "Ok Hook"), ("P4", "Fine Bin")):
        db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s)",
                   (k, k.lower(), "https://h/" + k, t, json.dumps({"precios": {"buy1": 30, "buy2": 45}})))
    hace = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S%z")
    n = 0
    for titulo, veces in (("Good Rack", 8), ("Bad Caddy", 10), ("Ok Hook", 8), ("Fine Bin", 8)):
        for i in range(veces):
            n += 1
            c = tmp_path / f"v-{n:06d}"
            c.mkdir()
            (c / "manifiesto.json").write_text(json.dumps({"producto": titulo, "publicaciones": {
                "usa_A": {"estado": "publicado", "red": "instagram", "id": f"z{n}", "fecha": hace}}}))
            (c / "textos.json").write_text(json.dumps({"estilo": "dolor"}))
    acc = {"Good Rack": 60, "Bad Caddy": 2, "Ok Hook": 25, "Fine Bin": 25}
    por_id = {}
    for mf in tmp_path.glob("*/manifiesto.json"):
        m = json.loads(mf.read_text())
        por_id[m["publicaciones"]["usa_A"]["id"]] = m["producto"]
    met = lambda pid: {"reach": 1000, "views": 1500, "comments": acc[por_id[pid]], "saved": 0, "shares": 0}
    avisos = []
    monkeypatch.setattr(avisar, "enviar", lambda m: avisos.append(m))
    monkeypatch.setattr(semana, "marcar", lambda db, k: True)
    r = A.correr(db, medios=str(tmp_path), metricas=met, vts={"Ok Hook": {"pedidos": 1, "unidades": 2, "usd": 45.0}})
    assert r["medidos"] == 34
    dec = dict(db.execute("SELECT producto, estado FROM bm.usa_decisiones").fetchall())
    assert dec == {"P1": "ganador", "P2": "pausado", "P3": "ganador", "P4": "en prueba"}
    assert any("Pausado" in a and "Bad Caddy" in a for a in avisos)
    # la fila: el pausado no sale; entre los demás, el ganador primero aunque esté más abajo en la lista
    for i, (k, url) in enumerate((("P2", "u1"), ("P4", "u2"), ("P1", "u3"))):
        db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video) VALUES (%s,'A',%s,%s)", (i, k, url))
    assert usa.siguiente(db)[2] == "P1"
    db.execute("UPDATE bm.usa_videos SET estado='en_cola', publicado=now() WHERE video='u3'")
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video) VALUES (9,'A','P1','u4')")
    assert usa.siguiente(db)[2] == "P1"  # peso 3: con 1 salida reciente (2/3) le sigue ganando a P4 (1/1)
    db.execute("UPDATE bm.usa_videos SET estado='en_cola', publicado=now() WHERE video='u4'")
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video) VALUES (10,'A','P1','u5')")
    assert usa.siguiente(db)[2] == "P4"  # 3/3 contra 1/1: empate → el de antes en la lista
    # el panel lo muestra
    from herramientas import panel_usa
    d = panel_usa.leer(db, medios=str(tmp_path), conversaciones=[])
    html = panel_usa.pagina(d, base="/r/", t="aprendizaje")
    assert "Decisión por producto" in html and "pausado · ya no sale" in html and "Bad Caddy" in html
