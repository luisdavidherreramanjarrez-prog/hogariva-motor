import json
import io
import os

import pytest

from trabajador import busqueda_exacta as be

@pytest.fixture(autouse=True)
def _parametros_de_antes(monkeypatch):
    """Estas pruebas cuidan la LÓGICA con los parámetros con que se escribieron; los de hoy se prueban en test_estrategia_cj.py."""
    from trabajador import nota_video as nv, proveedores
    monkeypatch.setattr(nv, "MIN_GANADORES", 3)
    monkeypatch.setattr(nv, "PISO_VISTAS", 100_000)
    monkeypatch.setattr(proveedores, "MAX_DIAS_US", 14)
    monkeypatch.setattr(be, "REVISION", "x20261221000000b")
    monkeypatch.setattr(be, "PRECIO_MIN", 15.0)
    monkeypatch.setattr(be, "COMPARAR_COSTO", True)
    monkeypatch.setattr(be, "NO_ANTES", be.dt.datetime(2026, 1, 1, tzinfo=be.dt.timezone.utc))


def _jpg(u=""):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 40)).save(b, "JPEG")
    return b.getvalue()


VS = [{"vid": "k4", "variantKey": "4layer Khaki", "variantImage": "k4", "variantSellPrice": 4}, {"vid": "w5", "variantKey": "5layer White", "variantImage": "w5", "variantSellPrice": 6}]
P = {"id": "1", "nombre": "carrito", "titulo": "Rolling Cart", "en": "rolling cart", "url": "shop", "img": "ref", "vendidos": 900, "precio": 39.99}


def _vid(i, muestra, nota=90, ganador=True):
    return {"url": f"https://t/{i}", "play_count": 100000, "ganador": ganador, "motivo": None if ganador else "nota 40", "medidas": {"nota": nota}, "muestra": muestra, "title": "cart"}


def _op(fuente="AliExpress", origen="US", pid="P", vs=VS, **k):
    return {"fuente": fuente, "origen": origen, "pid": pid, "vs": [dict(v) for v in vs], "dias": "3-5", "dias_max": 5, "envio": 2.0, "nota": 50,
            "nombre": "Cart", "nombre_cj": "Cart", "link": "l", "pedidos": 9, **k}


def _probar(monkeypatch, vids, ops=None, juez=None, p=P, promesas=None, falla=None, mas=(), mas_vids=(), frase=(), del_video=()):
    from trabajador import proveedores
    por_url = {v["url"]: v["muestra"] for v in list(vids) + list(mas_vids) + list(frase)}
    monkeypatch.setattr(be, "variante_del_video", lambda mp4, variantes, imgs, ver=None: next(
        ((i, "") for i, v in enumerate(variantes) if v["vid"] == mp4), (None, "el proveedor no tiene ese color")))
    monkeypatch.setattr(be, "variante_de_foto", lambda foto, vs, imgs, ver=None: 0)
    llamadas = {"medir": 0, "mas": 0}

    def medir(p, r, vids=None, minimo=0, portada=True, _v=vids):
        llamadas["medir"] += 1
        assert portada is False
        return [dict(v) for v in (_v if vids is None else vids)], ["love it"] * 5

    def cerrar(o, v):
        if falla:
            return None, falla
        return proveedores.cerrar(o, {**v, "stock": 500}, p, "t", None, None, envio=lambda *a: ({"envio": 2.0, "dias": "3-5", "dias_max": 5}, o["origen"])) \
            if o["fuente"] == "AliExpress" else proveedores.cerrar(o, v, p, "t", None, lambda *a: {"data": [{"logisticPrice": 0, "logisticAging": "3-5"}]}, unidades=lambda m: 500)

    def otras(p):
        llamadas["mas"] += 1
        return list(mas)
    r = be.probar(p, "t", f={
        "opciones": lambda p: ([_op()], "") if ops is None else (list(ops), "sin stock suficiente"), "medir": medir, "bajar": _jpg, "mp4": lambda u: por_url[u],
        "cerrar": cerrar, "mas": otras, "frase": lambda p: list(frase),
        "recorte": lambda mp4, n: _jpg(), "desde_foto": lambda p, foto, ya: [o for o in del_video if o["pid"] not in ya], "videos_de": lambda u, reg: [dict(v) for v in mas_vids], "promesas": promesas or (lambda p, r, v: None),
        "prueba": lambda *a: "busqueda/x.jpg",
        "juzgar": juez or (lambda mp4, fotos, t, va, ver, miradas: ("si", "es el mismo") if mp4 == "w5" else ("no", "otro color"))})
    return r, llamadas


def test_los_videos_eligen_la_variante(monkeypatch):
    """El carrito: los videos muestran el blanco de 5; antes se tomaba otra variante y se corregía la página."""
    r, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)] + [_vid(9, "k4")])
    assert r["valido"] and r["sirven"] == 4 and r["proveedor"]["vid"] == "w5" and r["proveedor"]["variante_img"] == "w5"
    assert next(v for v in r["videos"] if v["url"].endswith("/9"))["motivo"].startswith("no es exactamente lo que manda el proveedor: muestra otra")
    assert 25 <= r["proveedor"]["ganancia"] < 26.5   # Orden 2: el precio de otras tiendas no cuenta


@pytest.mark.parametrize("caso,paso", [
    (dict(vids=[_vid(i, "w5") for i in range(4)], ops=()), "proveedor"),
    (dict(vids=[_vid(i, "w5") for i in range(2)]), "videos"),
    (dict(vids=[_vid(i, "rojo") for i in range(5)]), "variante"),
    (dict(vids=[_vid(0, "w5"), _vid(1, "w5"), _vid(2, "k4"), _vid(3, "k4")]), "variante"),
    (dict(vids=[_vid(i, "w5") for i in range(4)], falla="sin stock suficiente"), "cuentas"),
    (dict(vids=[_vid(i, "w5") for i in range(4)], juez=lambda *a: (None, "la IA no respondió")), "final"),
])
def test_trampas_ninguna_entra(monkeypatch, caso, paso):
    r, ll = _probar(monkeypatch, **caso)
    assert not r["valido"] and r["sirven"] == 0 and r["paso"] == paso and r["motivo"]
    if paso == "proveedor":
        assert ll["medir"] == 0  # sin proveedor no se gasta ni un crédito


def test_si_el_primer_proveedor_no_lo_tiene_sirve_el_siguiente(monkeypatch):
    """Luis: "hay demasiados proveedores, eso no debe ser un problema"."""
    ops = [_op(pid="A", vs=VS[:1]), _op("CJ", pid="B"), _op(origen="CN", pid="C")]
    r, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)], ops=ops)
    assert r["valido"] and r["proveedor"]["pid"] == "B" and r["proveedor"]["fuente"] == "CJ"
    assert [x["pid"] for x in r["proveedor"]["respaldos"]] == ["A", "C"]


def test_si_faltan_videos_busca_en_otras_tiendas(monkeypatch):
    vids = [_vid(0, "w5"), {**_vid(1, "w5", ganador=False), "motivo": "no se gastó más: solo 1 con números para ganar"}]
    r, ll = _probar(monkeypatch, vids, mas=[{"url": "otra", "id": "9"}], mas_vids=[_vid(7, "w5"), _vid(8, "w5")])
    assert ll == {"medir": 2, "mas": 1} and r["valido"] and r["sirven"] == 3
    r, ll = _probar(monkeypatch, [_vid(i, "w5") for i in range(be.QUIERO_VIDEOS)])
    assert ll["mas"] == 0 and r["valido"]  # con 12 no se gasta en buscar más
    r, _ = _probar(monkeypatch, [_vid(0, "w5")], frase=[_vid(5, "w5"), _vid(6, "w5"), _vid(7, "k4")])
    assert r["valido"] and r["sirven"] == 3  # los de la búsqueda de TikTok también pasan por el juez


def test_busca_videos_a_fondo_sin_repetir():
    pedidos = []

    def pedir(ruta, **k):
        pedidos.append((k["query"], k["sort_by"]))
        if len(pedidos) == 2:
            raise RuntimeError("caído")
        a = lambda i, n: {"aweme_info": {"aweme_id": str(i), "desc": "love", "author": {"unique_id": "ana"}, "statistics": {"play_count": n}, "video": {"cover": {"url_list": ["c"]}}}}
        return {"search_item_list": [a(1, 900_000), a(2, 5_000)] + ([a(3, 300_000)] if len(pedidos) == 3 else [])}
    vs = be.videos_por_frase({**P, "en": "laundry hamper"}, pedir, lambda ref, imgs, que: {i: "igual" for i in range(len(imgs))}, lambda u: b"x")
    assert len(pedidos) == 3 and sorted(v["id"] for v in vs) == ["1", "3"]


def test_promesa_que_no_se_cumple(monkeypatch):
    def promesas(p, r, vids):
        for v in vids[:2]:
            v["ganador"], v["motivo"] = False, "promete algo que el proveedor no manda: mopa"
    r, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)], promesas=promesas)
    assert not r["valido"] and r["ganadores"] == 2


def test_variante_del_video(monkeypatch):
    from trabajador import video_igual
    monkeypatch.setattr(video_igual, "hojas", lambda m: [_jpg()])
    imgs = [_jpg(), _jpg()]
    assert be.variante_del_video(b"v", VS, imgs, lambda p, b: {"n": 2, "motivo": "5 niveles"}) == (1, "5 niveles")
    assert be.variante_del_video(b"v", VS, imgs, lambda p, b: {"n": None, "motivo": "otro color"}) == (None, "otro color")
    assert be.variante_del_video(b"v", VS, imgs, lambda p, b: {"n": 7})[0] is None
    assert be.variante_del_video(b"v", VS, imgs, lambda p, b: None)[0] is None
    assert be.variante_del_video(b"v", VS, imgs, lambda p, b: None) == (None, be.SIN_VER)      # sin IA no es "no es"
    m = lambda k: be._modelo({"variantKey": k})
    assert m("450g Queen 60x80in") == m("450g California King 72x84in") == m("450g Twin XL 39x80in") and m("30cm40cm") == m("40CM60CM")
    assert m("White-Q-Queen") != m("Pink-Q-Queen") and m("Black-3PCS") != m("Black") and m("Gray-King") != m("White-King") and m("4 layer white") != m("5 layer white") and m("White-Q") == m("White-K")
    assert be._unidades({"variantKey": "Black-3PCS"}) == 3 and be._unidades({"variantKey": "4layer"}) == 1


def test_limite_por_minuto_no_mata_la_ia(monkeypatch):
    import ia
    assert ia._limite_429('{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}')[0] == "dia"
    assert ia._limite_429('{"quotaId":"GenerateRequestsPerMinute","retryDelay":"17s"}') == ("minuto", 18)
    monkeypatch.setitem(ia.ESPERA, "m", ia.time.time() + 40)
    dormido = []
    monkeypatch.setattr(ia.time, "sleep", dormido.append)
    assert not ia.libre("m")
    monkeypatch.setattr(ia, "AGUANTE", [70])
    assert ia.libre("m") and dormido


def _db():
    import psycopg
    from trabajador import ensayo_usa as eu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    be.pendiente(db)
    db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%' OR version LIKE 'ux20%'")
    db.execute("DELETE FROM bm.semana_marcas WHERE clave = %s", (be.AUTO,))
    return db


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_corrida_completa(monkeypatch):
    """Reinicio a mitad, un error suelto, nada entra a la tienda sin aprobación, y se relanza sola hasta la meta."""
    from trabajador import ensayo_usa as eu
    db = _db()
    monkeypatch.setattr(eu, "VERSION", "u1")
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "META_DIAS", 99)
    base = be.videos_por_delante(db)
    v, _ = be.pendiente(db)
    ps = [{**P, "id": str(i), "nombre": f"p{i}", "consulta": "cart", "ops": [1]} for i in range(4)]
    r1, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)], p={**P, "consulta": "cart"})
    av, hechos, pedidas = [], [], []

    def uno(p, tok, ver):
        hechos.append(p["nombre"])
        if p["nombre"] == "p1":
            raise RuntimeError("CJ caído")
        if p["nombre"] == "p2" and len(hechos) == 3:
            raise KeyboardInterrupt  # el servidor se reinicia a mitad
        return {**r1, "producto": p["nombre"], "creditos": 5}
    with pytest.raises(KeyboardInterrupt):
        be.correr(db, v, lambda ya, qs: pedidas.append(qs) or ps, "t", uno, av.append)
    assert be.pendiente(db) == (v, None)  # sigue la misma, sin repetir lo hecho
    r = be.correr(db, v, lambda ya, qs: 1 / 0, "t", uno, av.append)
    assert r["validos"] == 3 and hechos == ["p0", "p1", "p2", "p2", "p3"] and r["por_delante"] == base + 12
    assert "Aprobar" in av[-1] and "error: 1" in av[-1] and sum("Producto validado" in x for x in av) == 3
    assert not [k for k in eu.leer_todo(db) if k in ("p0", "p3")]
    h = be.pagina(db, "https://m", "/a")
    assert "LO QUE MANDA EL PROVEEDOR" in h and "https://m/busqueda/x.jpg" in h and "5layer White" in h and "Dejarla en automático" in h and "aprendiendo" in h
    # faltan videos para dos semanas: sigue sola con otras búsquedas
    v2, _ = be.pendiente(db)
    assert v2 and be.terminada(db, v)
    assert be.lecciones(db)["cart"] == {"vistos": 4, "proveedor": 3, "validados": 3, "videos": 12, "motivos": {"error": 1}}
    assert not set(be.consultas_nuevas(db)) & set(pedidas[0])
    monkeypatch.setattr(be, "META_DIAS", (base + 12) // 4)
    assert be.pendiente(db)[0] is None  # meta cumplida: no gasta
    # al encender el automático, lo que esperaba entra de una vez
    assert len(be.encender(db)) == 3 and be.activa(db) and len([k for k in eu.leer_todo(db) if k.startswith("p")]) == 3
    be.encender(db, False)
    assert not be.activa(db)
    _db()


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_para_sola_si_una_pieza_se_dana(monkeypatch):
    """Lo del 23-dic: 300 videos descartados porque no se leían los seguidores. Ahora para, avisa y no relanza enseguida."""
    from trabajador import ensayo_usa as eu
    db = _db()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "META_DIAS", 99)
    ps = [{**P, "id": str(i), "nombre": f"q{i}"} for i in range(20)]
    malo = {"titulo": "x", "valido": False, "paso": "videos", "motivo": "solo 0", "creditos": 1, "proveedor": {"ok": False},
            "videos": [{"url": "u", "medidas": {"vistas": 900_000, "seguidores": None, "compartidos": 900}} for _ in range(10)]}
    av = []
    v, _ = be.pendiente(db)
    r = be.correr(db, v, lambda ya, qs: ps, "t", lambda p, t, w: {**malo, "producto": p["nombre"]}, av.append)
    assert r["vistos"] == 3 and r["alto"] and "seguidores" in r["por_que"] and "Paré sola" in av[-1]
    assert be.pendiente(db)[0] is None
    _db()


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_varios_obreros_no_se_pisan(monkeypatch):
    db = _db()
    db.execute("CREATE TABLE IF NOT EXISTS bm.busqueda_turnos (version text, producto text, hasta timestamptz NOT NULL, PRIMARY KEY (version, producto))")
    db.execute("DELETE FROM bm.busqueda_turnos")
    assert be.tomar(db, "x", "a") and not be.tomar(db, "x", "a") and be.tomar(db, "x", "b")
    db.execute("UPDATE bm.busqueda_turnos SET hasta = now() - interval '1 minute' WHERE producto='a'")
    assert be.tomar(db, "x", "a")  # el que lo tenía se cayó


def test_aprende_de_lo_que_valido(monkeypatch):
    filas = [("x2099", "__consultas__", ["mop"])] + [("v", f"p{i}", {"consulta": "shoe rack", "paso": "final", "valido": True, "sirven": 4}) for i in range(20)]
    monkeypatch.setattr(be, "resultados", lambda db: filas)
    monkeypatch.setattr(be, "_propios", lambda db: ["Rolling Cart"])
    visto = []
    qs = be.consultas_nuevas(None, lambda t: visto.append(t) or '{"frases": ["Boot Rack", "mop", "bench with storage"]}')
    assert qs[:2] == ["boot rack", "bench with storage"] and "mop" not in qs and len(qs) == be.POR_TANDA
    assert "shoe rack: 20 / 20 / 20" in visto[0] and "Rolling Cart" in visto[0]
    assert len(be.consultas_nuevas(None, lambda t: "nada")) == be.POR_TANDA  # si la IA falla, sigue con la lista


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_aprobar_un_producto_lo_pasa_a_la_tienda(monkeypatch):
    """Luis aprueba uno mientras la búsqueda sigue: entran solo ese producto y sus videos exactos, una sola vez."""
    import psycopg
    from trabajador import ensayo_usa as eu, usa
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    db.execute(usa.SQL)

    def limpiar():
        db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%' OR version LIKE 'ux20%'")
        db.execute("DELETE FROM bm.usa_videos WHERE video LIKE 'https://t/_'")
        db.execute("DELETE FROM bm.usa_productos WHERE producto = 'carrito'")
    limpiar()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(eu, "VERSION", "x20301223b")
    r, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)] + [_vid(9, "k4")])
    eu.guardar(db, "__productos__", -1, [P])
    eu.guardar(db, "carrito", 0, r)
    eu.guardar(db, "malo", 1, {**r, "producto": "malo", "valido": False})
    # el nombre ya lo usó un producto viejo, y un video estaba en la fila con el equivocado
    db.execute("INSERT INTO bm.usa_productos (producto, handle) VALUES ('carrito', 'viejo')")
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, estado, igual) VALUES (1,'A','carrito','https://t/0','pendiente','no')")
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, estado, publicado) VALUES (2,'A','carrito','https://t/1','publicado',now())")
    assert "Aprobar" in be.pagina(db, "https://m", "/a") and "Aprobar" not in be.pagina(db, "https://m")
    assert be.activar(db, "x20301223b", "malo")[0] is False
    assert be.activar(db, "x20301223b", "__productos__")[0] is False
    assert be.activar(db, "x20301223b", "carrito") == (True, "carrito 2")
    assert be.activar(db, "x20301223b", "carrito") == (True, "carrito 2")  # doble toque
    todo = eu.leer_todo(db)
    assert todo["carrito 2"]["sirven"] == 4 and todo["carrito 2"]["proveedor"]["vid"] == "w5" and "malo" not in todo
    urls = [c["url"] for c in todo["__calendarios__"] if c["producto"] == "carrito 2"]
    assert sorted(urls) == [f"https://t/{i}" for i in range(4)]
    usa.cargar(db)
    filas = dict(db.execute("SELECT video, producto FROM bm.usa_videos WHERE video LIKE 'https://t/_'").fetchall())
    assert filas == {"https://t/0": "carrito 2", "https://t/1": "carrito", "https://t/2": "carrito 2", "https://t/3": "carrito 2"}
    assert db.execute("SELECT igual FROM bm.usa_videos WHERE video='https://t/0'").fetchone()[0] is None  # el juez lo mira otra vez
    from trabajador import especialistas
    ok, det, _ = especialistas.buscador(db)
    assert ok and "en curso: 2 productos" in det
    db.execute("UPDATE bm.ensayo_shop SET creado = now() - interval '3 hours' WHERE version = 'x20301223b'")
    assert especialistas.buscador(db)[0] is False  # parada a mitad: avisa
    assert "Aprobado" in be.pagina(db, "https://m", "/a") and "Aprobar:" not in be.pagina(db, "https://m", "/a")
    limpiar()


def test_los_videos_mandan_si_ningun_proveedor_coincide(monkeypatch):
    """Los ganadores muestran el blanco de 5 y los proveedores tienen el caqui: se recorta del video y se busca ese."""
    vids = [_vid(i, "w5") for i in range(4)]
    r, _ = _probar(monkeypatch, vids, ops=[_op(pid="A", vs=VS[:1])])
    assert not r["valido"] and r["paso"] == "variante"
    r, _ = _probar(monkeypatch, vids, ops=[_op(pid="A", vs=VS[:1])], del_video=[_op(pid="Z", vs=VS[1:])])
    assert r["valido"] and r["proveedor"]["pid"] == "Z" and r["sirven"] == 4


def test_segunda_puerta_del_proveedor_al_video(monkeypatch):
    fijo = {**P, "id": "cj:9", "precio": 0.0, "fijo": {"fuente": "CJ", "pid": "9"}}
    vids = [_vid(i, "w5") for i in range(4)]
    r, _ = _probar(monkeypatch, [], p=fijo, mas=[{"url": "s1", "id": "1", "precio": 39.99, "vendidos": 800}], mas_vids=vids)
    assert r["valido"] and r["precio"] == 39.99 and r["url"] == "s1" and r["proveedor"]["ganancia"] >= 20
    r, ll = _probar(monkeypatch, [], p=fijo)
    assert r["paso"] == "videos" and "nadie vende" in r["motivo"] and ll["medir"] == 0
    cerca = {**fijo, "parecidos": [{"url": "s2", "id": "2", "precio": 41.0}]}
    r, _ = _probar(monkeypatch, [], p=cerca, frase=vids)
    assert r["valido"] and r["precio"] == 41.0  # sin publicación idéntica, valen los videos exactos que salen por la frase


def test_no_poder_mirar_no_es_descartar(monkeypatch):
    sin = [{**_vid(i, "w5", ganador=False), "motivo": "calidad visual sin revisar: la IA no pudo mirarlo"} for i in range(3)]
    r, _ = _probar(monkeypatch, sin)
    assert not r["valido"] and "no se pudieron revisar" in r["reintentar"] and not r["casi"]
    r, _ = _probar(monkeypatch, [_vid(0, "w5"), _vid(1, "w5")])
    assert r["casi"] and not r.get("reintentar")
    r, _ = _probar(monkeypatch, [_vid(i, "w5", ganador=False) for i in range(5)])
    assert not r["casi"] and not r.get("reintentar")  # se vieron y no sirven


def test_lo_pendiente_vuelve_primero(monkeypatch):
    p = lambda i, **k: {**P, "id": str(i), "nombre": f"n{i}", **k}
    v0, v1 = "x20261220000000b", "x29990101000000b"
    filas = [(v0, "__productos__", [p(1), p(2), p(3), p(4), p(5, intento=3)]), (v0, "n1", {"paso": "proveedor", "motivo": "sin stock"}), (v0, "n2", {"paso": "videos", "reintentar": "x"}),
             (v0, "n3", {"valido": True}), (v0, "n4", {"paso": "videos"}), (v0, "n5", {"reintentar": "x"}), (v1, "__productos__", [p(6)]), (v1, "n6", {"paso": "proveedor"}), (v1, "__productos__", [p(6), p(11)])]
    monkeypatch.setattr(be, "resultados", lambda db: filas)
    assert [(x["id"], x["intento"]) for x in be.de_antes(None)] == [("2", 2)]  # el 5 ya gastó sus 3 intentos
    assert be.ya_vistos(None) == {"2", "3", "4", "5", "6"}  # el 11 quedó sin revisar; el 1 se cayó antes de la corrección: se vuelve a mirar
    gira = [False]
    monkeypatch.setattr(be, "giro", lambda db: gira[0])
    monkeypatch.setattr(be, "de_la_tienda", lambda db: [p(20), p(3)])
    lista = lambda: be.armar_lista(None, [], lambda ya, qs: [p(12, precio=15, vendidos=9000), p(7, precio=45), p(8, precio=9)], lambda ya, qs: [p(9), {**p(10), "nombre": "n7"}], 11)
    xs = lista()
    assert [x["id"] for x in xs] == ["20", "7", "9", "12", "10", "2"] and xs[4]["nombre"] == "n7 bis"  # lo de la casa y lo de precio cómodo primero; lo pendiente al final
    gira[0] = True
    assert [x["id"] for x in lista()] == ["20", "9", "10", "7", "12", "2"]  # cambio de rumbo: primero los que ya tienen proveedor


def test_sin_cupo_de_cj_la_busqueda_sigue(monkeypatch):
    """23-dic, 13:50: CJ (el auxiliar) sin cupo paraba toda la búsqueda aunque AliExpress respondiera."""
    from trabajador import proveedores as pr
    import radar
    monkeypatch.setattr(radar, "cj_sin_cupo", lambda: True)
    ops, por = pr.opciones({**P}, "t", None, None, None, bajar=lambda u: b"x", ae=lambda p, r: ([], ["sin stock suficiente"] * 3))
    assert not ops and por.startswith("sin stock suficiente") and "cupo de CJ" in por
    xs = {f"p{i}": {"paso": "proveedor", "motivo": "sin proveedor: " + por} for i in range(12)}
    assert be.salud(xs) == ""
    r, _ = _probar(monkeypatch, [])
    ops, por = pr.opciones({**P}, "t", None, None, None, bajar=lambda u: b"x", ae=lambda p, r: ([_op()], []))
    assert ops and not por


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_tercera_puerta_lo_que_ya_tuvo_la_tienda():
    db = _db()
    d = {"producto": "carrito", "titulo": "Rolling Cart 3 Tier", "url": "https://www.tiktok.com/shop/pdp/1729384756102938475", "img": "i", "precio": 39.0, "valido": True}
    for v, x in (("u9prueba", d), ("u209901020000", {**d, "url": "https://x/1729384756102938999", "valido": False})):
        db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,'carrito',1,%s) ON CONFLICT (version, clave) DO UPDATE SET datos=EXCLUDED.datos", (v, json.dumps(x)))
    try:
        ids = [x["id"] for x in be.de_la_tienda(db)]
        assert "1729384756102938475" in ids and "1729384756102938999" not in ids and be.giro(db) is False
    finally:
        db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'u2099%' OR version = 'u9prueba'")


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_cambia_de_rumbo_en_vez_de_terminar_una_lista_mala(monkeypatch):
    from trabajador import ensayo_usa as eu
    db = _db()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "META_DIAS", 99)
    malo = {"titulo": "x", "valido": False, "paso": "proveedor", "motivo": "sin stock suficiente", "videos": [], "proveedor": {"ok": False}}
    ps = [{**P, "id": f"r{i}", "nombre": f"r{i}"} for i in range(40)]
    av = []
    uno = lambda p, t, w: {**malo, "producto": p["nombre"]}
    v, _ = be.pendiente(db)
    r = be.correr(db, v, lambda ya, qs: ps, "t", uno, av.append)
    assert r["vistos"] == 18 and not r["alto"] and "Cambié de rumbo" in av[-1]
    assert be.pendiente(db)[0]  # la siguiente arranca enseguida
    assert "r30" not in be.ya_vistos(db)  # y lo que no alcanzó a revisar no se pierde
    _db()
    v = be.pendiente(db)[0]
    r = be.correr(db, v, lambda ya, qs: ps[:20], "t", uno, av.append, buscar_catalogo=lambda ya, qs: [{**ps[30], "fijo": {"pid": "1"}}])
    assert r["vistos"] == 21  # si la lista ya trae la segunda puerta, se termina
    _db()


def _ops(n, **k):
    return [_op("CJ", "CN", pid=f"S{i}", puesto=17.0, stock=400, **k) for i in range(n)]


def test_fase1_solo_proveedor_y_su_respaldo(monkeypatch):
    f1 = lambda ops, por="", p=None, mas=(): be.fase1(p or {**P, "precio": 49.0}, "t", f={"opciones": lambda q: (ops, por), "mas": lambda q, qs=None: list(mas), "frase": lambda q: [], "frases": lambda q: ([], "")})
    r = f1(_ops(3))
    assert r["paso"] == "con_proveedor" and len(r["ops"]) == 3 and r["resumen1"]["respaldos"] == 2 and not r["valido"]
    assert f1(_ops(2))["paso"] == "con_proveedor" and f1(_ops(1))["paso"] == "con_proveedor"  # el respaldo se busca, no se exige
    assert f1(_ops(4, igual=False))["paso"] == "respaldos"  # "parecido" no es respaldo
    r = f1([], "sin stock suficiente · falta mirar en CJ (sin cupo de CJ hoy)")
    assert r["paso"] == "proveedor" and r["reintentar"]
    assert f1(_ops(3), p={**P, "precio": 9.0})["paso"] == "ticket"
    caro = [{**x, "puesto": 204.18} for x in _ops(2)]
    r = f1(caro)
    assert r["paso"] == "caro" and "204.18" in r["motivo"]  # las cajas Lifewit: 204 USD contra 34 en otras tiendas
    r = f1(caro + [_op("CJ", "US", pid="B", puesto=20.0)])
    assert [x["pid"] for x in r["ops"]] == ["B"] and r["resumen1"]["respaldos"] == 0
    fijo = {**P, "precio": 0.0, "fijo": {"fuente": "CJ", "pid": "S0"}}
    r = f1(_ops(3), p=fijo, mas=[{"url": "s1", "id": "1", "precio": 52.0}])
    assert r["paso"] == "con_proveedor" and r["p"]["hermanos"] == [{"url": "s1"}] and r["precio"] == 52.0
    assert f1(_ops(3), p=fijo)["paso"] == "videos"


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_orden5_dos_fases(monkeypatch):
    """Primero N productos con proveedor, en las corridas que hagan falta; solo entonces los videos. Lo que ya pasó no se pierde."""
    from trabajador import ensayo_usa as eu
    db = _db()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "META_DIAS", 99)
    monkeypatch.setattr(be, "FASE1", 3)
    ps = [{**P, "id": f"f{i}", "nombre": f"f{i}", "precio": 49.0} for i in range(6)]
    av, vistos = [], []

    def uno(p, t, w):
        vistos.append((p["nombre"], bool(p.get("ops"))))
        if p.get("ops"):
            return {"producto": p["nombre"], "titulo": "x", "valido": False, "paso": "videos", "motivo": "solo 1", "videos": [], "proveedor": {"ok": False}}
        r = be.fase1(p, t, w, f={"opciones": lambda q: (_ops(3), "") if p["nombre"] != "f1" else ([], "sin stock suficiente")})
        return r
    v = be.pendiente(db)[0]
    r = be.correr(db, v, lambda ya, qs: ps[:2], "t", uno, av.append)
    assert r["fase"] == 1 and r["con_proveedor"] == 1 and "1 de 3" in av[-1] and "sin stock" in av[-1]
    assert "Fase 1: 1 de 3" in be.pagina(db, "", "/a")
    be.time.sleep(1.1)  # la versión lleva la hora con segundos
    v = be.pendiente(db)[0]
    assert v  # sigue enseguida
    r = be.correr(db, v, lambda ya, qs: ps[2:], "t", uno, av.append)
    assert r["con_proveedor"] == 3 and r["vistos"] == 2 and "fase 1 lista" in r["por_que"]  # al llegar a 3 para
    be.time.sleep(1.1)
    v = be.pendiente(db)[0]
    r = be.correr(db, v, lambda ya, qs: 1 / 0, "t", uno, av.append)
    assert r["fase"] == 2 and r["vistos"] == 3 and any("Fase 2" in x for x in av)
    assert [x for x in vistos if x[1]] == [("f0", True), ("f2", True), ("f3", True)] and not be.con_proveedor(db)
    _db()


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_sigue_la_misma_lista_sin_volver_a_pagarla(monkeypatch):
    """3 con proveedor, sus videos, y sigue con lo que faltaba de la lista sin volver a pagarla ni repetir."""
    from trabajador import ensayo_usa as eu
    db = _db()
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    monkeypatch.setattr(be, "META_DIAS", 99)
    monkeypatch.setattr(be, "REVISION", "x20000101000000b")
    monkeypatch.setattr(be, "FASE1", 3)
    ps = [{**P, "id": f"s{i}", "nombre": f"s{i}", "precio": 49.0} for i in range(30)]
    vistos, pagadas = [], []

    def uno(p, t, w):
        vistos.append((p["nombre"], bool(p.get("ops"))))
        if p.get("ops"):
            return {"producto": p["nombre"], "titulo": "x", "valido": False, "paso": "videos", "motivo": "solo 1", "videos": [], "proveedor": {"ok": False}}
        return be.fase1(p, t, w, f={"opciones": lambda q: (_ops(3), "")})
    for n in range(4):
        v = f"x2099010100000{n}b"
        be.correr(db, v, lambda ya, qs: pagadas.append(1) or ps, "t", uno, lambda x: None)
    assert [x for x, f2 in vistos if not f2] == [f"s{i}" for i in range(6)] and len([x for x in vistos if x[1]]) == 6 and len(pagadas) == 1
    _db()


def test_silencio_de_la_ia_y_tallas(monkeypatch):
    tallas = [{**VS[0], "vid": "q", "variantKey": "450g Queen 60x80in"}, {**VS[0], "vid": "k", "variantKey": "450g King 78x80in"}]
    cerrar = lambda o, v: ({"vid": v["vid"]}, "")
    mira = lambda votos: monkeypatch.setattr(be, "variante_del_video", lambda mp4, vs, imgs, ver=None: votos[mp4])
    vids = lambda: [{"url": u} for u in "abc"]
    mira({"a": (0, ""), "b": (1, ""), "c": (1, "")})
    e, _ = be.elegir_con_videos([{"vs": tallas}], vids(), {}, "t", lambda u: u, lambda u: u, cerrar, minimo=3)
    assert e["variante"]["vid"] == "k" and len(e["videos"]) == 3
    mira({"a": (None, be.SIN_VER), "b": (None, "otro color"), "c": (None, "otro color")})
    assert be.elegir_con_videos([{"vs": tallas}], vids(), {}, "t", lambda u: u, lambda u: u, cerrar, minimo=1) == (None, be.SIN_VER)
    mira({x: (None, "otro color") for x in "abc"})
    assert be.elegir_con_videos([{"vs": tallas}], vids(), {}, "t", lambda u: u, lambda u: u, cerrar, minimo=1)[1].startswith("ningún")
