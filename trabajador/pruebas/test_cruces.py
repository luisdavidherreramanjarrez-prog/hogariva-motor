"""24-dic: el especialista en cruces. Cada pareja se mira una vez, se guarda, se detiene al llegar a la meta y suma videos nuevos."""
import io
import os
import time

import pytest

from trabajador import busqueda_exacta as be, cruces as cr

pytestmark = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")


def _jpg(n):
    from PIL import Image
    o = io.BytesIO()
    Image.new("RGB", (40, 40), (n * 20 % 255, 10, 10)).save(o, "JPEG")
    return o.getvalue()


FOTO = {f"cj{i}": _jpg(i) for i in range(12)}
FOTO.update({f"cov{i}": _jpg(i) for i in range(12)}, pub2=_jpg(2))
EJE = lambda n: [1.0 if k == n else 0.0 for k in range(512)]
P = lambda i, q="shoe rack": {"id": f"cj:{i}", "titulo": f"Rack {i}", "img": f"cj{i}", "url": "u", "precio": 0.0, "vendidos": i, "consulta": q, "fijo": {"fuente": "CJ", "pid": str(i), "pais": "US", "costo_lista": 10.0 + i}}
V = lambda i, foto=None: {"id": str(i), "url": f"https://t/v{i}", "cover": f"cov{foto if foto is not None else i}", "play_count": 600_000 + i, "share_count": 900, "author": {"unique_id": "a"}, "title": "x"}
IGUAL = lambda ps: {j: "igual" for j in range(len(ps))}


@pytest.fixture
def db(monkeypatch):
    import psycopg
    from trabajador import ensayo_usa as eu, usa
    d = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    d.execute(eu.SQL), d.execute(usa.SQL), d.execute(cr.SQL)

    def limpiar():
        d.execute("TRUNCATE bm.album_cj, bm.album_tt, bm.album_avance, bm.cruces")
        d.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%' OR version LIKE 'ux20%'")
        d.execute("DELETE FROM bm.usa_videos WHERE video LIKE 'https://t/v%'")
        d.execute("DELETE FROM bm.usa_productos WHERE producto = 'rack en venta'")
    limpiar()
    monkeypatch.setattr("ia.sin_vista", lambda: False)
    monkeypatch.setattr(cr, "tipos", lambda: ["shoe rack"])
    yield d
    limpiar()
    for t in ("album_cj", "album_tt", "album_avance", "cruces"):
        d.execute(f"DROP TABLE bm.{t}")


def _huellas(fotos):
    return [EJE(next(int("".join(c for c in k if c.isdigit())) for k, b in FOTO.items() if len(b) == len(f) and b == f)) for f in fotos]


def _cj(db, ps):
    return cr.llenar_cj(db, time.time() + 60, catalogo=lambda q, pag: ps if pag == 1 else [], huellas=_huellas, bajar=FOTO.get, libres=lambda: None)


def _tt(db, pubs, vids):
    db.execute("UPDATE bm.album_avance SET visto = now() - interval '9 days', creditos = 0 WHERE lado='tt'")
    return cr.llenar_tt(db, time.time() + 60, traer=lambda q: (pubs, vids), huellas=_huellas, bajar=FOTO.get)


def CRUZAR(db, m=IGUAL, dias="3-5"):
    r = cr.cruzar(db, time.time() + 60, mismos=m, bajar=FOTO.get, pausa=0)
    cr.comprobar_envio(db, time.time() + 60, llega=lambda pid: dias)
    return r


def test_cruza_guarda_y_no_repite(db):
    assert _cj(db, [P(i) for i in range(6)]) == 6
    pub = {"id": "s2", "url": "s2", "img": "pub2", "vendidos": 900, "precio": 20.0}
    assert _tt(db, [pub], [V(1), V(3, 3), V(4, 3), V(9)]) == 5
    assert CRUZAR(db) == (1, 4)          # 4 parejas en una sola pregunta; el 9 no se parece a nada: ni se le pregunta a la IA
    assert CRUZAR(db, lambda *a: 1 / 0) == (0, 0)   # nada nuevo: no se mira otra vez
    assert cr.cuantos(db) == 2           # con un video exacto basta (Luis, 24-dic); la publicación igual todavía no dice si sus videos tienen vistas
    pedidas = []
    de_tienda = [{**V(50), "share_count": 0}, {**V(51), "play_count": 900, "share_count": 0}]
    assert cr.expandir(db, time.time() + 60, videos_de=lambda u, reg: pedidas.append(u) or [{**x, "cover": "cov2"} for x in de_tienda], bajar=FOTO.get, huellas=_huellas) == 1   # solo entra el que tiene vistas
    assert cr.cuantos(db) == 2           # "relacionado" no es "el mismo": entra como duda hasta que se compara con la foto de CJ
    assert cr.aclarar(db, time.time() + 60, mirar=lambda ps: {0: "igual"}, bajar=FOTO.get) == (1, 1)
    assert cr.expandir(db, time.time() + 60, videos_de=lambda u, reg: 1 / 0) == 0 and pedidas == ["s2"]      # y se paga una sola vez
    assert cr.cuantos(db) == 3
    ps = cr.listos(db, filtrar=lambda xs: [{**x, "nombre": "rack", "en": "rack"} for x in xs])
    assert [(p["id"], p["nombre"], len(p["hermanos_tipo"]), len(p["videos_tipo"])) for p in ps] == [("cj:2", "rack", 0, 1), ("cj:1", "rack bis", 0, 1), ("cj:3", "rack bis bis", 0, 2)]
    assert cr.cuantos(db) == 0           # ya se entregaron: no vuelven…
    assert _tt(db, [], [V(5, 3), V(6, 1)]) == 2 and CRUZAR(db)[1] == 2
    assert cr.cuantos(db) == 2           # …hasta que aparecen con OTRO video
    assert not be.tipos_de(db, "x", {"__productos__": [{**ps[0], "intento": 1}]})   # ya trae sus videos: no se paga otra búsqueda


def test_no_importa_cual_aparecio_primero(db):
    _cj(db, [P(i) for i in range(4)])
    _tt(db, [], [V(7), V(8, 7)])
    assert CRUZAR(db) == (0, 0)
    db.execute("DELETE FROM bm.album_avance WHERE lado='cj'")
    assert _cj(db, [P(7)]) == 1          # el producto llegó después que sus videos
    assert CRUZAR(db)[1] == 2 and cr.cuantos(db) == 1


def test_sin_ia_no_inventa_cruces_y_los_deja_para_despues(db):
    _cj(db, [P(i) for i in range(4)])
    _tt(db, [], [V(1), V(2)])
    assert CRUZAR(db, lambda ps: None) == (0, 0) and cr.estado(db)["parejas_miradas"] == 0
    assert CRUZAR(db)[1] == 2


def test_cuadros_cuando_la_portada_no_muestra_el_producto(db):
    _cj(db, [P(i) for i in range(4)])
    _tt(db, [], [V(1, 11)])
    assert CRUZAR(db) == (0, 0)
    assert cr.mas_cuadros(db, time.time() + 60, cuadros=lambda u: [FOTO["cj2"]] * 4, huellas=_huellas) == 1
    assert CRUZAR(db)[1] == 1
    assert cr.mas_cuadros(db, time.time() + 60, cuadros=lambda u: 1 / 0, huellas=_huellas) == 0


def test_se_detiene_en_la_meta_y_la_busqueda_usa_los_cruces(db, monkeypatch):
    from trabajador import ensayo_usa as eu
    monkeypatch.setattr(be, "videos_por_delante", lambda db: 0)
    monkeypatch.setattr(cr, "sumar_videos", lambda db: 0)
    monkeypatch.setattr(cr, "llenar_cj", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(cr, "META_CRUCES", 1)
    _cj2 = lambda: [db.execute("INSERT INTO bm.album_cj (id, tipo, img, datos, vec) VALUES (%s,'t','i',%s,%s)", (p["id"], __import__("json").dumps(p), EJE(i))) for i, p in enumerate(P(i) for i in range(3))]
    _cj2()
    _tt(db, [], [])
    for i in range(3):
        for k in (0, 1):
            db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos) VALUES (%s,'v',%s,9,%s)", (f"v:{i}{k}", f"https://t/v{i}{k}", __import__("json").dumps(V(i * 10 + k))))
            db.execute("INSERT INTO bm.cruces (cj, tt, igual) VALUES (%s,%s,'igual')", (f"cj:{i}", f"v:{i}{k}"))
    cr.comprobar_envio(db, time.time() + 60, llega=lambda pid: "2-7")
    assert cr._alto(db) == ""     # tres listos sin publicación propia no detienen la búsqueda directa
    db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos) VALUES ('p:0','p','s0',900,'{}')")
    db.execute("INSERT INTO bm.cruces (cj, tt, igual) VALUES ('cj:0','p:0','igual')")
    assert "me detengo" in cr.vuelta(db)["nota"]
    assert not cr.manda(db)   # con pocos productos en el álbum, la búsqueda sigue como antes
    monkeypatch.setattr(cr, "manda", lambda db: True)
    monkeypatch.setattr(be, "hay_cupo_cj", lambda: True)
    monkeypatch.setattr(be, "armar_lista", lambda *a: 1 / 0)
    monkeypatch.setattr(eu, "_filtrar", lambda ojos, xs: [{**x, "nombre": x["titulo"], "en": x["titulo"]} for x in xs])
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    vistos = []
    r = be.correr(db, "x20990303000000b", probar_fn=lambda p, t, v: vistos.append(len(p["videos_tipo"])) or {"producto": p["nombre"], "titulo": p["titulo"], "paso": "final", "valido": False, "videos": [], "creditos": 0},
                  tok="t", enviar=lambda m: None)
    assert vistos == [2, 2, 2] and r["vistos"] == 3
    assert "esperando cruces" in be.correr(db, "x20990303000001b", tok="t", enviar=lambda m: None)["nota"]


def test_suma_el_video_nuevo_al_producto_que_ya_se_vende(db):
    import json
    _cj(db, [P(i) for i in range(4)])
    db.execute("UPDATE bm.album_cj SET enviado = now() - interval '1 day' WHERE id='cj:1'")
    db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES ('ux20990101-rack','rack en venta',0,%s)",
               (json.dumps({"producto": "rack en venta", "titulo": "Rack", "proveedor": {"pid": "1", "img": "cj1"}}),))
    db.execute("INSERT INTO bm.usa_productos (producto, handle, datos) VALUES ('rack en venta','rack','{}')")
    _tt(db, [], [V(1), V(2, 1)])
    CRUZAR(db)
    medidos = []
    medir = lambda p, r, vids, minimo, portada: medidos.append(len(vids)) or ([{**v, "ganador": v["id"] == "1"} for v in vids], [])
    assert cr.sumar_videos(db, medir) == 1 and medidos == [2]
    assert db.execute("SELECT producto, estado, igual FROM bm.usa_videos WHERE video='https://t/v1'").fetchone() == ("rack en venta", "pendiente", None)   # el juez lo mira antes de publicar
    assert cr.sumar_videos(db, medir) == 0 and medidos == [2]


def test_hermes_ve_los_cruces(db):
    from herramientas import estado_usa
    _cj(db, [P(i) for i in range(4)])
    assert estado_usa.album(db)["productos_cj_guardados"] == 4


def test_solo_trabaja_encima_de_los_parametros(db):
    """Luis: envío de 7 días o menos y video con buenos números; lo demás ni entra ni cuenta."""
    _cj(db, [P(i) for i in range(4)])
    flojo, sin_compartir = {**V(1), "play_count": 20_000}, {**V(2), "share_count": 3}
    assert _tt(db, [], [flojo, sin_compartir, V(3), V(5, 3)]) == 2
    assert CRUZAR(db, dias="8-15")[1] == 2 and cr.cuantos(db) == 0   # hay cruce, pero llega tarde: no cuenta
    db.execute("UPDATE bm.album_cj SET envio = NULL")
    cr.comprobar_envio(db, time.time() + 60, llega=lambda pid: None)
    assert cr.cuantos(db) == 0                                        # CJ no contestó: todavía no cuenta
    cr.comprobar_envio(db, time.time() + 60, llega=lambda pid: "2-5")
    assert cr.cuantos(db) == 1


def test_un_tropiezo_de_la_ia_no_frena_los_cruces(db):
    _cj(db, [P(i) for i in range(6)])
    _tt(db, [], [V(1), V(2), V(3)])
    n = []

    def a_ratos(ps):
        n.append(1)
        return None if len(n) < 3 else IGUAL(ps)   # dos fallas seguidas y luego contesta
    assert CRUZAR(db, a_ratos) == (1, 3) and len(n) == 3


def test_guarda_cupo_para_el_juez(db, monkeypatch):
    monkeypatch.setattr(cr, "MIRADAS_DIA", 2)
    monkeypatch.setattr(cr, "POR_PREGUNTA", 1)
    _cj(db, [P(i) for i in range(6)])
    _tt(db, [], [V(1), V(2), V(3)])
    assert CRUZAR(db)[0] == 2 and cr.miradas_hoy(db) == 2
    assert CRUZAR(db)[0] == 0
    monkeypatch.setattr(cr, "_dia_ia", lambda: "2099-01-01")   # a las 3 a. m. se renueva
    assert CRUZAR(db)[0] == 1


def test_la_misma_foto_del_fabricante_no_gasta_ia(db):
    import io as _io
    import random
    from PIL import Image
    random.seed(3)
    im = Image.new("L", (12, 12))
    im.putdata([random.randrange(256) for _ in range(144)])
    grande, chica = _io.BytesIO(), _io.BytesIO()
    im.resize((600, 600)).convert("RGB").save(grande, "JPEG", quality=95)
    im.resize((300, 300)).convert("RGB").save(chica, "JPEG", quality=60)
    a, b = grande.getvalue(), chica.getvalue()
    assert cr.misma_foto(a, b) and not cr.misma_foto(a, FOTO["cj1"]) and not cr.misma_foto(FOTO["cj1"], FOTO["cj2"])
    _cj(db, [P(i) for i in range(1, 5)])
    pub = {"id": "s1", "url": "s1", "img": "cov1", "vendidos": 900, "precio": 20.0}
    _tt(db, [pub], [])
    db.execute("UPDATE bm.album_tt SET foto=%s", (b,))
    assert cr.cruzar(db, time.time() + 60, mismos=lambda ps: 1 / 0, bajar=lambda u: a, pausa=0) == (0, 1)


def test_una_pregunta_revisa_ocho_parejas(monkeypatch):
    import ia
    vistas = []
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, timeout=0: vistas.append(len(partes)) or '{"same": [2, 99], "unsure": [1]}')
    assert cr.parejas([(FOTO["cj1"], FOTO["cj2"])] * 8) == {0: "probable", 1: "igual"} and vistas == [9]
    monkeypatch.setattr(ia, "_gemini", lambda *a, **k: None)
    assert cr.parejas([(FOTO["cj1"], FOTO["cj2"])]) is None


def test_mas_temas_para_la_misma_clienta():
    qs = list(dict.fromkeys(be.CONSULTAS_MAS + be.CONSULTAS_35 + be.CONSULTAS_CERCA))
    assert len(qs) >= 160 and not any(w in q for q in be.CONSULTAS_CERCA for w in ("baby", "kids", "toy", "electric", "cream", "serum"))


@pytest.mark.parametrize("parecido,clase", [(0.99, "p"), (0.80, "v")])
def test_primero_la_publicacion_casi_identica_y_luego_los_videos(db, parecido, clase):
    _cj(db, [P(i) for i in range(6)])
    _tt(db, [{"id": "s2", "url": "s2", "img": "pub2", "vendidos": 900, "precio": 20.0}, {"id": "s3", "url": "s3", "img": "cov3", "vendidos": 4, "precio": 20.0}], [V(1)])
    db.execute("UPDATE bm.album_tt SET vecs = %s WHERE id='p:s2'", ([x * parecido for x in EJE(2)],))
    vistas = []
    CRUZAR(db, lambda ps: vistas.extend(a for a, _ in ps) or {})
    assert len(vistas) == 2                      # la que casi no vende ni se mira
    primero = db.execute("SELECT foto FROM bm.album_tt WHERE clase=%s AND vistas >= 200", (clase,)).fetchone()[0]
    assert vistas[0] == bytes(primero)


def test_cj_que_no_contesta_no_es_que_no_lo_tenga():
    from trabajador import proveedores as pr
    p = {**P(1), "nombre": "rack"}
    ops, por = pr.opciones(p, "t", lambda *a: [], lambda *a, **k: {"code": 1, "message": "x", "data": None}, lambda *a: {}, bajar=lambda u: b"x")
    assert not ops and pr.NO_CONTESTA in por


def test_cj_saturado_espera_y_vuelve(monkeypatch):
    import radar
    n = []

    class R:
        status_code = 200

        def json(self):
            n.append(1)
            return {"message": "Too Many Requests, QPS limit", "data": None} if len(n) < 2 else {"data": {"ok": 1}}
    monkeypatch.setattr(radar.requests, "request", lambda *a, **k: R())
    monkeypatch.setattr(radar.time, "sleep", lambda s: None)
    monkeypatch.setattr(radar, "cj_sin_cupo", lambda: False)
    monkeypatch.setattr(radar.turnos, "esperar", lambda *a: None)
    assert radar._cj("GET", "t", "/otra", {})["data"] == {"ok": 1}


def test_una_duda_se_aclara_antes_de_llegar_al_examen(db):
    """Un mismo video salía "dudoso" con ganchos, sábanas y edredones, y gastaba el examen de los tres."""
    _cj(db, [P(i) for i in range(1, 6)])
    _tt(db, [], [V(1), V(2)])
    CRUZAR(db, lambda ps: {j: "probable" for j in range(len(ps))})
    assert cr.cuantos(db) == 0
    assert cr.aclarar(db, time.time() + 60, mirar=lambda ps: None, bajar=FOTO.get) == (0, 0)      # sin IA la duda sigue
    assert db.execute("SELECT count(*) FROM bm.cruces WHERE igual='probable'").fetchone()[0] == 2
    r = iter([{0: "igual"}, {}])
    assert cr.aclarar(db, time.time() + 60, mirar=lambda ps: next(r), bajar=FOTO.get) == (2, 1)
    assert cr.cuantos(db) == 1 and not db.execute("SELECT 1 FROM bm.cruces WHERE igual='probable'").fetchone()


def test_vuelven_una_vez_los_que_cayeron_por_errores_ya_corregidos(db):
    import json
    _cj(db, [P(i) for i in range(1, 5)])
    db.execute("UPDATE bm.album_cj SET enviado=now()")
    pon = lambda c, d: db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES ('x20990606000000b',%s,0,%s)", (c, json.dumps(d)))
    pon("__album__", {}), pon("__productos__", [{"id": f"cj:{i}", "nombre": f"r{i}"} for i in range(1, 5)])
    pon("r1", {"motivo": "sin proveedor: nadie tiene este producto"})
    pon("r2", {"motivo": "solo 0 video(s) con nota de ganador; hacen falta 1", "videos": [{"motivo": "no se gastó más: solo 1 con números para ganar"}]})
    pon("r3", {"motivo": "ningún proveedor tiene exactamente el de los videos"})
    pon("r4", {"valido": True, "motivo": ""})
    assert cr.soltar(db) == 3 and cr.soltar(db) == 0
    assert {r[0] for r in db.execute("SELECT id FROM bm.album_cj WHERE enviado IS NULL").fetchall()} == {"cj:1", "cj:2", "cj:3"}


def test_seis_preguntas_a_la_vez_y_lo_que_no_contesta_vuelve(db, monkeypatch):
    import threading
    monkeypatch.setattr("ia.buenos_agotados", lambda: True)
    monkeypatch.setattr("ia.puede_pagar", lambda: True)
    monkeypatch.setattr(cr, "POR_PREGUNTA", 1)
    _cj(db, [P(i) for i in range(1, 9)])
    _tt(db, [], [V(i) for i in range(1, 9)])
    hilos, n = set(), [0]

    def mira(ps):
        hilos.add(threading.get_ident())
        n[0] += 1
        time.sleep(0.05)
        return None if n[0] == 2 else {0: "igual"}
    a, b = cr.cruzar(db, time.time() + 60, mismos=mira, bajar=FOTO.get, pausa=10**6)
    assert len(hilos) > 1 and a == b == 8                       # la que no contestó se preguntó otra vez en la tanda siguiente
    assert db.execute("SELECT count(*) FROM bm.album_tt WHERE mirado IS NULL").fetchone()[0] == 0


def test_calidad_6_solo_con_mas_de_un_millon():
    from trabajador import nota_video as nv
    assert nv.piso_calidad(2_915_294) == 6 and nv.piso_calidad(900_000) == 7 and nv.piso_calidad(None) == 7


def test_directo_guarda_solo_lo_que_se_parece_y_vende(db, monkeypatch):
    _cj(db, [P(1), P(2)])
    pub = lambda i, img, n: {"id": i, "url": i, "img": img, "vendidos": n, "titulo": "x"}
    pedidas = []

    def buscar(q, region):
        pedidas.append(q)
        return [pub("a" + q[-1], "cj" + q[-1], 900), pub("b" + q[-1], "cj" + q[-1], 5), pub("c" + q[-1], "cj9", 900)]
    assert cr.directo(db, time.time() + 60, buscar=buscar, huellas=_huellas, bajar=FOTO.get) == (2, 2)
    assert sorted(pedidas) == ["Rack 1", "Rack 2"]
    assert cr.directo(db, time.time() + 60, buscar=lambda *a: 1 / 0) == (0, 0)      # cada producto se busca una sola vez
    assert cr.frase_directa("Black Quilted Mattress Pad, Deep Pocket Up To 21 Inches (new)") == "Black Quilted Mattress Pad"
    monkeypatch.setattr(cr, "DIRECTO_DIA", 2)
    _cj2 = db.execute("INSERT INTO bm.album_cj (id, tipo, img, datos, vec) VALUES ('cj:7','t','i','{\"titulo\": \"Rack 7\"}',%s)", (EJE(7),))
    assert cr.directo(db, time.time() + 60, buscar=lambda *a: 1 / 0) == (0, 0)      # tope del día


def test_rescata_los_que_cayeron_por_pedir_mas_videos(db):
    import json
    pon = lambda c, d: db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES ('x20261224000000b',%s,0,%s)", (c, json.dumps(d)))
    db.execute("DELETE FROM bm.ensayo_shop WHERE version='x20261224000000b'")
    pon("__productos__", [{**P(i), "nombre": f"r{i}"} for i in range(1, 6)])
    v = lambda i, **k: {"url": f"https://t/v/{i}", "vistas": 90_000, "autor": "a", "medidas": {"nota": 80, "dias": 5}, **k}
    pon("r1", {"valido": False, "videos": [v(1, ganador=True, igual="si")]})
    pon("r2", {"valido": False, "videos": [v(2, motivo="calidad visual 6: x", vistas=2_000_000, medidas={"calidad_visual": 6})]})
    pon("r3", {"valido": False, "videos": [v(3, motivo="calidad visual 6: x", medidas={"calidad_visual": 6})]})
    pon("r4", {"valido": False, "videos": [v(4, ganador=False, igual="no", motivo="no es exactamente")]})
    pon("r5", {"valido": True, "videos": [v(5, ganador=True, igual="si")]})
    assert cr.rescatar(db) == 2 and cr.rescatar(db) == 0
    cr.comprobar_envio(db, time.time() + 60, llega=lambda pid: "3-5")
    assert cr.cuantos(db) == 2
    ps = cr.listos(db, filtrar=lambda xs: [{**x, "nombre": x["titulo"], "en": x["titulo"]} for x in xs])
    assert {p["id"] for p in ps} == {"cj:1", "cj:2"} and all(p["videos_tipo"][0]["play_count"] >= 90_000 for p in ps)
    db.execute("DELETE FROM bm.ensayo_shop WHERE version='x20261224000000b'")


def test_musica_no_es_otro_idioma(db, monkeypatch):
    import json
    from contenido import preparar
    from trabajador import ensayo_usa as eu, simulacro
    seg = lambda *xs: [{"no_speech_prob": a, "avg_logprob": b} for a, b in xs]
    assert preparar.hay_voz(seg((0.16, -0.44))) and preparar.hay_voz(seg((0.02, -0.35))) and preparar.hay_voz([]) is None
    assert not preparar.hay_voz(seg((0.35, -1.67))) and not preparar.hay_voz(seg((0.76, -0.9)))
    monkeypatch.setattr(simulacro, "_mp4", lambda u: b"v")
    for voz, idioma, espera in ((False, "javanese", "sin_voz"), (True, "hindi", "otro"), (None, "hindi", "otro"), (False, "english", "ingles")):
        def oye(f, detectar=False, voz=voz, idioma=idioma):
            preparar.IDIOMA.update(ultimo=idioma, voz=voz)
            return [{"t": "x"}] * 9
        monkeypatch.setattr(preparar, "transcribir_groq", oye)
        monkeypatch.setattr(preparar, "transcribir", oye)
        assert eu.idioma_audio({"url": "u"}) == espera
    _cj(db, [P(1), P(2)])
    db.execute("UPDATE bm.album_cj SET enviado=now()")
    pon = lambda c, d: db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES ('x20990707000000b',%s,0,%s)", (c, json.dumps(d)))
    pon("__album__", {}), pon("__productos__", [{"id": "cj:1", "nombre": "a"}, {"id": "cj:2", "nombre": "b"}])
    pon("a", {"videos": [{"motivo": "habla en otro idioma"}]}), pon("b", {"videos": [{"motivo": "nota 50"}]})
    assert cr.soltar_idioma(db) == 1 and cr.soltar_idioma(db) == 0


def test_van_primero_los_que_tienen_su_publicacion_en_tiktok_shop(db):
    import json
    for i in (1, 2, 3):
        db.execute("INSERT INTO bm.album_cj (id, tipo, img, datos, envio) VALUES (%s,'t','i',%s,true)", (f"cj:{i}", json.dumps(P(i))))
        db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos) VALUES (%s,'v',%s,90000,%s)", (f"v:{i}", f"https://t/v{i}", json.dumps(V(i))))
        db.execute("INSERT INTO bm.cruces (cj, tt, igual) VALUES (%s,%s,'igual')", (f"cj:{i}", f"v:{i}"))
    db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos) VALUES ('p:3','p','s3',900,'{}')")
    db.execute("INSERT INTO bm.cruces (cj, tt, igual) VALUES ('cj:3','p:3','igual')")
    assert [p["id"] for p in cr.listos(db, filtrar=lambda xs: [{**x, "nombre": x["titulo"]} for x in xs], maximo=2)][0] == "cj:3"
