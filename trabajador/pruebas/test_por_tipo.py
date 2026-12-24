"""24-dic: una búsqueda por tipo de producto se compara contra todos los productos de CJ de ese tipo."""
import os

import pytest

from trabajador import busqueda_exacta as be, por_tipo as pt


def _p(i):
    return {"id": f"cj:{i}", "nombre": f"p{i}", "titulo": f"Rack {i}", "img": f"mia{i}", "url": "u", "consulta": "shoe rack", "fijo": {"fuente": "CJ", "pid": str(i), "pais": "US"}}


VID = lambda i: {"id": str(i), "url": f"v{i}", "cover": f"cov{i}", "play_count": 90_000}
PUB = lambda i: {"id": f"s{i}", "url": f"s{i}", "img": f"pub{i}", "vendidos": i, "precio": 20.0}


def test_solo_quedan_los_que_aparecen_y_no_gasta_ia_en_lo_que_no_se_parece():
    miradas = []

    def mismos(foto, otras, que):
        miradas.append((foto, len(otras)))
        return {0: "igual", 1: "probable"} if foto == b"mia1" else {}
    # p0 no se parece a nada; p1 es igual a la publicación y sale en un video; p2 se parece pero la IA dice que no; p3 no tiene foto
    m = [[.4, .4, .3, .3], [.9, .5, .7, .3], [.8, .5, .5, .3]]
    h = pt.comparar("shoe rack", [_p(0), _p(1), _p(2), _p(3)], ([PUB(1), PUB(2)], [VID(1), VID(2)]), bajar=lambda u: None if u == "mia3" else u.encode(), matriz=lambda a, b: m, mismos=mismos)
    assert miradas == [(b"mia1", 2), (b"mia2", 1)]
    assert set(h) == {"cj:1", "cj:3"} and h["cj:3"] is None   # sin foto no se sabe: se revisa como antes
    assert [x["url"] for x in h["cj:1"]["hermanos"]] == ["s1"] and [v["url"] for v in h["cj:1"]["videos"]] == ["v1"]


def test_si_no_se_pudo_mirar_no_descarta():
    b = lambda u: b"x"
    assert pt.comparar("q", [_p(1)], ([], []), bajar=b) is None
    assert pt.comparar("q", [_p(1)], ([PUB(1)], []), bajar=b, matriz=lambda a, b: None) is None
    assert pt.redada("q", [_p(1)], tienda=lambda q, r: 1 / 0)["ciego"] is True


def test_traer_pide_cuatro_veces_y_filtra_vistas(monkeypatch):
    from trabajador import descubrir, semana
    pedidos = []
    monkeypatch.setattr(descubrir, "_aweme", lambda x: x)
    monkeypatch.setattr(semana, "url_de", lambda v: v["url"])
    vs = [VID(1), {**VID(2), "play_count": 900}, VID(1)]
    pubs, vids = pt.traer("shoe rack", pedir=lambda ruta, **k: pedidos.append(k["sort_by"]) or {"search_item_list": vs}, tienda=lambda q, r: [PUB(1)])
    assert len(pedidos) == 3 and [v["url"] for v in vids] == ["v1"] and len(pubs) == 1


def test_fase1_usa_lo_que_ya_encontro_el_tipo(monkeypatch):
    op = {"fuente": "CJ", "pid": "9", "origen": "US", "img": "i", "envio": 0.0, "dias": "3-5", "dias_max": 5, "stock": 300, "puesto": 13.5, "nota": 60, "vs": []}
    f = lambda frase=1 / 1: {"opciones": lambda p: ([op], ""), "mas": lambda p, qs=None: 1 / 0, "frase": lambda p: 1 / 0, "frases": lambda p: (["shoe rack"], "")}
    r = be.fase1({**_p(1), "precio": 0.0, "hermanos_tipo": [PUB(1)], "videos_tipo": []}, "t", f=f())
    assert r["paso"] == "con_proveedor" and r["p"]["hermanos"] == [{"url": "s1"}]
    r = be.fase1({**_p(1), "precio": 0.0, "videos_tipo": [VID(1), VID(2)]}, "t", f=f())
    assert r["paso"] == "con_proveedor" and len(r["p"]["videos_tipo"]) == 2
    monkeypatch.setattr("trabajador.nota_video.MIN_GANADORES", 2)
    # con un solo video sí busca más, y el mismo video no cuenta dos veces
    g = {**f(), "mas": lambda p, qs=None: [], "frase": lambda p: [VID(1)]}
    assert be.fase1({**_p(1), "precio": 0.0, "videos_tipo": [VID(1)]}, "t", f=g)["paso"] == "videos"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_tipos_en_la_corrida(monkeypatch):
    import psycopg
    from trabajador import ensayo_usa as eu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    be.pendiente(db)
    db.execute("CREATE TABLE IF NOT EXISTS bm.busqueda_turnos (version text, producto text, hasta timestamptz NOT NULL, PRIMARY KEY (version, producto))")
    v = "x20990202000000b"

    def borrar():
        db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")
        db.execute("DELETE FROM bm.busqueda_turnos")
    borrar()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [True])
    monkeypatch.setattr(eu, "VERSION", v)
    monkeypatch.setattr(be, "por_que_parar", lambda db, d: "")
    otro = {**_p(8), "consulta": "mop"}
    eu.guardar(db, "__productos__", -1, [_p(i) for i in range(5)] + [otro, {**_p(9), "intento": 2}])
    eu.guardar(db, "p0", 0, {"paso": "videos", "titulo": "x"})   # ya mirado
    llamadas = []
    red = lambda q, ps: llamadas.append((q, [p["nombre"] for p in ps])) or {"q": q, "ciego": False, "creditos": 4, "vistos": len(ps), "hallados": {"cj:2": {"hermanos": [PUB(1)], "videos": [VID(1)]}}}
    be.mirar_tipos(db, v, red)
    be.mirar_tipos(db, v, red)   # si el servidor se reinicia no se vuelve a pagar
    assert llamadas == [("shoe rack", ["p1", "p2", "p3", "p4"])]   # uno solo de "mop" sale mejor individual
    d = eu.leer_version(db, v)
    assert {k for k in d if not k.startswith("__")} == {"p0", "p1", "p3", "p4"} and sum(d[k].get("creditos") or 0 for k in ("p1", "p3", "p4")) == 4
    assert be.con_tipo(_p(2), d)["videos_tipo"][0]["url"] == "v1" and be.con_tipo(otro, d) == otro
    from herramientas import estado_usa
    x = estado_usa.busqueda(db)[0]
    assert x["productos_que_aparecen_en_tiktok"] == 1 and x["descartados"]["no aparece en los videos virales de su tipo"] == 3
    borrar()


def test_matriz_del_comparador(monkeypatch):
    pytest.importorskip("fastapi")
    from memoria import servidor as ms
    monkeypatch.setattr(ms, "bajar", lambda u: u)
    monkeypatch.setattr(ms, "huella_de_bytes", lambda u: {"a": [1, 0], "b": [0, 1]}[u])
    assert ms.matriz(ms.Matriz(a=["a", "malo"], b=["a", "b"]))["matriz"] == [[1, 0], [None, None]]
