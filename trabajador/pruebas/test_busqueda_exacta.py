import io
import os

import pytest

from trabajador import busqueda_exacta as be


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


def _probar(monkeypatch, vids, ops=None, juez=None, p=P, promesas=None, falla=None, mas=(), mas_vids=()):
    from trabajador import proveedores
    por_url = {v["url"]: v["muestra"] for v in list(vids) + list(mas_vids)}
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
        "cerrar": cerrar, "mas": otras, "videos_de": lambda u, reg: [dict(v) for v in mas_vids], "promesas": promesas or (lambda p, r, v: None),
        "prueba": lambda *a: "busqueda/x.jpg",
        "juzgar": juez or (lambda mp4, fotos, t, va, ver, miradas: ("si", "es el mismo") if mp4 == "w5" else ("no", "otro color"))})
    return r, llamadas


def test_los_videos_eligen_la_variante(monkeypatch):
    """El carrito: los videos muestran el blanco de 5; antes se tomaba otra variante y se corregía la página."""
    r, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)] + [_vid(9, "k4")])
    assert r["valido"] and r["sirven"] == 4 and r["proveedor"]["vid"] == "w5" and r["proveedor"]["variante_img"] == "w5"
    assert next(v for v in r["videos"] if v["url"].endswith("/9"))["motivo"].startswith("no es exactamente lo que manda el proveedor: muestra otra")
    assert r["proveedor"]["ganancia"] >= 20 and r["proveedor"]["venta"] >= 39.99


@pytest.mark.parametrize("caso,paso", [
    (dict(vids=[_vid(i, "w5") for i in range(4)], ops=()), "proveedor"),
    (dict(vids=[_vid(i, "w5") for i in range(2)]), "videos"),
    (dict(vids=[_vid(i, "rojo") for i in range(5)]), "variante"),
    (dict(vids=[_vid(0, "w5"), _vid(1, "w5"), _vid(2, "k4"), _vid(3, "k4")]), "variante"),
    (dict(vids=[_vid(i, "w5") for i in range(4)], falla="sin stock suficiente"), "cuentas"),
    (dict(vids=[_vid(i, "w5") for i in range(4)], p={**P, "precio": 6.0}), "cuentas"),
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
    r, ll = _probar(monkeypatch, [_vid(i, "w5") for i in range(3)])
    assert ll["mas"] == 0 and r["valido"]  # con 3 no se gasta en buscar más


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


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_corrida_de_ensayo_no_toca_la_tienda(monkeypatch):
    import psycopg
    from trabajador import ensayo_usa as eu
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(eu.SQL)
    db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")
    monkeypatch.setattr(eu, "VERSION", "u1")
    monkeypatch.setattr(eu, "_EN_CORRIDA", [False])
    v, _ = be.pendiente(db)
    ps = [{**P, "id": str(i), "nombre": f"p{i}"} for i in range(4)]
    r1, _ = _probar(monkeypatch, [_vid(i, "w5") for i in range(4)])
    av, hechos = [], []

    def uno(p, tok, ver):
        hechos.append(p["nombre"])
        if p["nombre"] == "p1":
            raise RuntimeError("CJ caído")
        if p["nombre"] == "p2" and len(hechos) == 3:
            raise KeyboardInterrupt  # el servidor se reinicia a mitad
        return {**r1, "producto": p["nombre"]}
    with pytest.raises(KeyboardInterrupt):
        be.correr(db, v, lambda ya: ps, "t", uno, av.append)
    assert be.pendiente(db) == (v, None)  # sigue la misma, sin repetir lo hecho
    r = be.correr(db, v, lambda ya: 1 / 0, "t", uno, av.append)
    assert r["validos"] == 3 and hechos == ["p0", "p1", "p2", "p2", "p3"]
    assert "No publiqué nada" in av[-1] and "error: 1" in av[-1]
    assert not [k for k in eu.leer_todo(db) if k in ("p0", "p3")]  # la tienda y la fila no ven los ensayos
    h = be.pagina(db, "https://m")
    assert "LO QUE MANDA EL PROVEEDOR" in h and "https://m/busqueda/x.jpg" in h and "5layer White" in h
    db.execute("UPDATE bm.ensayo_shop SET version='x20200101b' WHERE version=%s", (v,))
    v2, _ = be.pendiente(db)
    assert v2.startswith("x20")  # una sola terminada: falta el segundo ensayo
    eu.VERSION = v2
    eu.guardar(db, "__fin__", 1, {})
    assert be.pendiente(db)[0] is None  # dos ensayos y para: espera revisión
    db.execute("DELETE FROM bm.ensayo_shop WHERE version LIKE 'x20%'")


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
    assert "Aprobado" in be.pagina(db, "https://m", "/a") and "<button" not in be.pagina(db, "https://m", "/a")
    limpiar()
