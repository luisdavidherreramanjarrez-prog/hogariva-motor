"""Nuestros videos (22-dic): subir, publicar en su espacio, medir y comparar solo entre ellos."""
import datetime as dt
import json
import os
import subprocess

import pytest

from trabajador import propios

pg = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")


def v(i, formato="queja", gancho="dolor", nota=None, dur=17, estado="publicado"):
    return {"id": i, "formato": formato, "gancho": gancho, "nota": nota, "duracion": dur, "estado": estado}


def test_nota():
    assert propios.nota({"alcance": 1000, "compartidos": 5, "guardados": 3, "piden": 2}) == 20
    assert propios.nota({"alcance": 20, "compartidos": 5}) is None
    assert propios.nota({"alcance": 0, "vistas": 500, "piden": 1}) == 2


def test_aprende_por_etapas_y_no_exagera():
    a = propios.aprendido([v(1, nota=10)])
    assert a["etapa"] == "formato" and "inusual" in a["sigue"] and a["grupos"]["formato"][0][3] is False
    vs = [v(i, list(propios.FORMATOS)[i % 4], nota=5 + (i % 4 == 1) * 9) for i in range(20)]
    a = propios.aprendido(vs)
    assert a["etapa"] == "gancho" and a["grupos"]["formato"][0][0].startswith("Meme") and "Meme" in a["sigue"]
    assert propios.aprendido([v(i, nota=5) for i in range(29)])["etapa"] == "duracion"
    a = propios.aprendido([v(i, nota=5) for i in range(40)])
    assert a["etapa"] == "mejorar" and a["grupos"]["formato"][0][3] is True


def test_ruta_ordena_varia_y_no_fuerza():
    ps = [{"producto": k, "titulo": t, "agotado": a} for k, t, a in (("A", "5-Drawer Fabric Dresser", False), ("B", "Rotating Floor Scrub Brush with Squeegee", False),
          ("C", "Artificial Olive Tree", False), ("D", "Paper Towel Holder", True), ("E", "Narrow Bookshelf", False), ("F", "Pet Hair Remover Glove", False))]
    e = {"B": {"estado": "listo", "utiles": 90, "deseos": [{"es": "no agacharse", "n": 7, "cita": "my back thanks me"}]}, "E": {"utiles": 10}}
    r = propios.ruta(ps, [{**v(1), "producto": "A"}, {**v(2, "meme", estado="retirado"), "producto": "C"}], e)
    assert [x["producto"] for x in r] == ["B", "E", "C", "F", "A", "D"] and [x["estado"] for x in r][-2:] == ["hecho", "agotado"]
    fs = {x["producto"]: x["formato"] for x in r}
    assert fs["D"] == "" and fs["A"] != "queja" and len({f for f in fs.values() if f}) == 5            # todos distintos
    assert fs["B"] == "inusual" and all(f in propios.quedan_bien(t["titulo"]) for t in ps for f in [fs[t["producto"]]] if f)
    assert "asmr" not in propios.quedan_bien("Dresser") and "queja" not in propios.quedan_bien("Toilet Brush Set") and "usos" not in propios.quedan_bien("Olive Tree")
    t = propios.ficha(r[0], propios.aprendido([v(1, nota=8)]))
    assert "no agacharse (7)" in t and "my back thanks me" in t and "solo una pista" in t and "no hay comentarios suficientes" in propios.ficha(r[1])
    assert len(propios.FORMATOS) == 10


@pytest.fixture
def db():
    import psycopg
    from trabajador import usa
    x = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    x.execute(usa.SQL), x.execute(propios.SQL)
    x.execute("DELETE FROM bm.propios; DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos; DELETE FROM tareas WHERE tipo IN ('publicar_video','preparar_video')")
    x.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES ('P1','p1','https://hogariva.shop/products/p1','Dresser','{}')")
    yield x
    x.execute("DELETE FROM bm.propios; DELETE FROM bm.usa_videos; DELETE FROM bm.usa_productos")


@pytest.fixture(scope="module")
def mp4(tmp_path_factory):
    f = tmp_path_factory.mktemp("v") / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=720x1280:d=6:r=24", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    return f.read_bytes()


def subir(db, mp4, titulo="Silla"):
    pid = propios.crear(db, "P1", titulo, "queja", "identificacion", "Every bedroom has one.", 17)
    for n in range(0, len(mp4), 30000):
        propios.guardar_parte(db, pid, n // 30000, mp4[n:n + 30000])
    propios.terminar(db, pid)
    db.execute("UPDATE bm.propios SET igual='si' WHERE id=%s", (pid,))  # 23-dic: ya comprobado que muestra lo que vendemos
    return pid


@pytest.fixture(autouse=True)
def tienda_igual(monkeypatch):
    from trabajador import video_igual
    monkeypatch.setattr(video_igual, "vigente", lambda *a, **k: True)


TEXTOS = lambda p: {"portada": "x", "descripcion": "auto", "cta": "link in bio", "hashtags": ["#home"]}


@pg
def test_subir_rechaza_lo_que_no_es_un_video(db):
    for mal in (dict(formato="ugc"), dict(producto="NO"), dict(duracion=200)):
        with pytest.raises(ValueError):
            propios.crear(db, **{**dict(producto="P1", titulo="a", formato="queja", gancho="dolor", duracion=17), **mal})
    pid = propios.crear(db, "P1", "a", "queja", "dolor", "", 17)
    propios.guardar_parte(db, pid, 0, b"x" * 90000)
    with pytest.raises(ValueError):
        propios.terminar(db, pid)
    assert db.execute("SELECT count(*) FROM bm.propios").fetchone()[0] == 0


@pg
def test_sale_en_su_espacio_y_deja_la_carpeta_lista(db, mp4, tmp_path):
    pid = subir(db, mp4)
    p = lambda marca, stock=None: propios.publicar(db, marca, "AB", stock, {}, tmp_path, TEXTOS)
    assert p("2026-12-23:08") is None                                  # a las 8 sale uno normal
    assert p("2026-12-23:14", lambda d, x: False) is None              # sin stock no se anuncia
    assert p("2026-12-23:14")["id"] == pid
    c = tmp_path / f"propio-{propios.clave_video(pid)[-6:]}"
    assert (c / "reel.mp4").read_bytes() == mp4 and (c / "portada.jpg").stat().st_size > 500
    m, t = json.loads((c / "manifiesto.json").read_text()), json.loads((c / "textos.json").read_text())
    assert m["tiene_ia"] is True and m["propio"] == pid and t["descripcion"] == "Every bedroom has one." and "Comment LINK" in t["cta"]
    d = db.execute("SELECT datos FROM tareas WHERE tipo='publicar_video'").fetchone()[0]
    d = d if isinstance(d, dict) else json.loads(d)
    assert d == {"carpeta": c.name, "semana": True, "usa": True, "cuenta": "AB"}
    assert db.execute("SELECT franja FROM bm.usa_videos").fetchone()[0] == "2026-12-23:14"
    assert p("2026-12-23:19") is None                                  # ya no hay más: sale uno normal


@pg
def test_el_nuestro_tambien_se_comprueba(db, mp4, tmp_path):
    pid = subir(db, mp4)
    for x in (None, "no"):
        db.execute("UPDATE bm.propios SET igual=%s WHERE id=%s", (x, pid))
        assert propios.siguiente(db) is None


@pg
def test_retirado_no_sale(db, mp4, tmp_path):
    pid = subir(db, mp4)
    assert propios.retirar(db, pid) and not propios.retirar(db, pid)
    assert propios.siguiente(db) is None


@pg
def test_mide_a_las_48_horas_y_a_los_7_dias_una_sola_vez(db, mp4, tmp_path):
    ids = [subir(db, mp4, "Uno"), subir(db, mp4, "Dos")]
    for i, h in zip(ids, ("14", "19")):
        propios.publicar(db, f"2026-12-23:{h}", "AB", None, {}, tmp_path, TEXTOS)
        f = tmp_path / f"propio-{propios.clave_video(i)[-6:]}" / "manifiesto.json"
        m = json.loads(f.read_text())
        m["publicaciones"] = {"usa_A": {"estado": "publicado", "id": f"A{i}", "id_red": f"ig{i}"}, "usa_B": {"estado": "publicado", "id": f"B{i}", "id_red": f"fb{i}"}}
        f.write_text(json.dumps(m))
    ahora, av = dt.datetime.now(dt.timezone.utc), []
    met = lambda pid: {"views": 900, "reach": 500, "shares": 4, "saved": 1, "comments": 3, "likes": 9}
    medir = lambda horas: propios.medir(db, tmp_path, met, {f"ig{ids[0]}": 5}, av.append, ahora + dt.timedelta(hours=horas))
    assert medir(20) == [] and medir(49) == ids and medir(60) == []
    assert "Nota viral: 31.0" in av[0] and "primero que medimos" in av[0] and "por debajo de 31" in av[1]
    assert medir(24 * 7 + 1) == ids and "7 días" in av[-1]
    assert [float(x["nota"]) for x in propios.lista(db)] == [31, 26]
    dom = dt.datetime(2026, 12, 27, 23, 30, tzinfo=dt.timezone.utc)
    assert propios.resumen_semanal(db, av.append, dom) and "El mejor: «Uno»" in av[-1]
    assert not propios.resumen_semanal(db, av.append, dom)
    db.execute("DELETE FROM bm.semana_marcas WHERE clave LIKE 'propios:%'")


@pg
def test_panel_sube_muestra_y_quita(db, mp4, monkeypatch, tmp_path):
    from herramientas import panel_usa
    from trabajador import ensayo_usa
    monkeypatch.setattr(ensayo_usa, "leer_todo", lambda db=None: {})
    subir(db, mp4, "La silla <b>")
    from zoneinfo import ZoneInfo
    d = panel_usa.leer(db, medios=str(tmp_path), ahora=dt.datetime(2026, 12, 23, 9, 0, tzinfo=ZoneInfo("America/New_York")), conversaciones=[])
    h = panel_usa.pagina(d, base="/x/", t="nuestros")
    assert "La ruta: qué video sigue" in h and "0 productos sin video nuestro" in h and "Copiar para Claude" in h
    assert "La silla &lt;b&gt;" in h and "Quitar de la fila" in h and "/x/propios?" in h and "Dresser" in h
    s = {x["t"].hour: x["v"] for x in d["semana"][0]["slots"]}
    assert "La silla" in s[14]["producto"] and s[19] is None and s[11] is None
