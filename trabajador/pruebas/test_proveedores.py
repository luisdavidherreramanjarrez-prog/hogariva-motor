import io

import pytest

from trabajador import proveedores as pr

P = {"id": "1", "nombre": "estante", "titulo": "Shower Caddy Shelf", "en": "shower caddy", "img": "ref", "precio": 29.99}

@pytest.fixture(autouse=True)
def _parametros_de_antes(monkeypatch):
    """Estas pruebas cuidan la LÓGICA con los parámetros con que se escribieron; los de hoy se prueban en test_estrategia_cj.py."""
    from trabajador import nota_video as nv, proveedores
    monkeypatch.setattr(nv, "MIN_GANADORES", 3)
    monkeypatch.setattr(nv, "PISO_VISTAS", 100_000)
    monkeypatch.setattr(proveedores, "MAX_DIAS_US", 14)


def _sku(sid, precio, stock, sale=None, color="Black"):
    ps = [{"sku_property_id": 14, "sku_property_name": "Color", "sku_property_value": color, "sku_image": f"foto-{color}"}]
    if sale:
        ps.append({"sku_property_id": 200007763, "sku_property_name": "Ships From", "sku_property_value": sale})
    return {"sku_id": sid, "offer_sale_price": str(precio), "sku_price": str(precio * 2), "sku_available_stock": stock,
            "ae_sku_property_dtos": {"ae_sku_property_d_t_o": ps}}


def _det(*skus):
    return {"r": {"result": {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": list(skus)}}}}


def test_variantes_por_bodega():
    d = _det(_sku("1", 9, 499, "United States"), _sku("2", 8, 900, "China Mainland"), _sku("3", 8, 9, "Italia"), _sku("4", 7, 0, "Estados Unidos", "White"))
    v = pr.variantes_ae(d)
    assert set(v) == {"US", "CN"} and [x["vid"] for x in v["US"]] == ["1", "4"] and v["US"][0]["variantKey"] == "Black"
    assert v["US"][0]["variantImage"] == "foto-Black" and v["US"][0]["stock"] == 499
    assert set(pr.variantes_ae(_det(_sku("1", 9, 5)))) == {"?"}


def _ae(det, envio):
    c = [{"pid": "77", "img": "i", "nombre": "Caddy", "tiendas": 300, "resenas": 96}]
    return pr.de_aliexpress(P, b"x", lambda p, r: c, lambda pid: det, envio)


def test_eeuu_primero_y_china_solo_en_7_dias(monkeypatch):
    from trabajador import ensayo_usa as eu
    monkeypatch.setattr(pr, "AE_CN_MINIMO", 5)
    d = _det(_sku("1", 9, 499, "United States"), _sku("2", 8, 900, "China"))
    e = lambda dias_cn: lambda pid, vid, o: ({"envio": 5.0, "dias": "x", "dias_max": 13 if o == "US" else dias_cn}, o)
    ops, _ = _ae(d, e(7))
    assert [o["origen"] for o in sorted(ops, key=pr.orden)] == ["US", "CN"]
    ops, porque = _ae(d, e(16))
    assert [o["origen"] for o in ops] == ["US"] and any("China" in x for x in porque)
    ops, _ = _ae(_det(_sku("1", 9, 499)), lambda pid, vid, o: ({"envio": 5.0, "dias": "x", "dias_max": 9}, "US"))
    assert ops[0]["origen"] == "US"  # la publicación no lo dice, pero el envío sí


@pytest.mark.parametrize("det,envio,dice", [
    (_det(_sku("1", 9, 12, "United States")), 5.0, "stock"),
    (_det(_sku("1", 9, 0, "United States")), 5.0, "stock"),
    (_det(_sku("1", 9, 499, "United States")), None, "no envía"),
])
def test_lo_que_no_cumple_no_pasa(det, envio, dice):
    ops, porque = _ae(det, lambda *a: (None, "") if envio is None else ({"envio": envio, "dias": "5", "dias_max": 5}, "US"))
    assert ops == [] and dice in pr.motivo_corto(porque)


def test_aliexpress_principal_cj_auxiliar_y_uno_caido_no_frena():
    o = lambda f, w, n=0: {"fuente": f, "origen": w, "nota": n}
    xs = [o("CJ", "CN"), o("AliExpress", "CN"), o("CJ", "US", 90), o("AliExpress", "US", 10), o("AliExpress", "US", 60)]
    assert [(x["fuente"], x["origen"], x["nota"]) for x in sorted(xs, key=pr.orden)] == [
        ("AliExpress", "US", 60), ("AliExpress", "US", 10), ("CJ", "US", 90), ("AliExpress", "CN", 0), ("CJ", "CN", 0)]

    def caido(p, ref):
        raise RuntimeError("AliExpress caído")
    vs = [{"vid": "v", "variantKey": "Black", "variantImage": "f", "variantSellPrice": 6}]

    def cj_get(tok, ruta, **k):
        return {"data": {"variants": vs}} if ruta == "/product/query" else {"data": [{"countryCode": "US", "storageNum": 300}, {"countryCode": "CN", "storageNum": 10}]}
    ops, _ = pr.opciones(P, "t", lambda p, t: [{"pid": "C", "img": "x", "tiendas": 4}], cj_get,
                         lambda *a: {"data": [{"logisticPrice": 4, "logisticAging": "3-6"}]}, bajar=lambda u: b"x", ae=caido)
    assert [(x["fuente"], x["origen"]) for x in ops] == [("CJ", "US")]


def test_ruta_de_la_orden_5():
    """EE. UU. a buen costo total; si sale caro, el que llega de China en 7 días; de último, EE. UU. caro. El precio ajeno no descarta."""
    o = lambda f, w, p: {"fuente": f, "origen": w, "nota": 50, "puesto": p}
    xs = sorted([o("AliExpress", "US", 48), o("CJ", "CN", 17), o("AliExpress", "US", 21)], key=pr.orden)
    assert [x["puesto"] for x in xs] == [21, 17, 48]
    pv, m = pr.cuentas({"fuente": "AliExpress", "origen": "US", "costo": 60, "envio": 5.0, "dias_max": 13, "stock": 400}, P)
    assert pv and not m and pv["puesto"] == 65 and pv["ganancia"] >= 20
    llamadas = []
    d = _det(_sku("2", 8, 900, "China"))
    ops, por = pr.de_aliexpress(P, b"x", lambda p, r: [{"pid": "77", "img": "i", "nombre": "C", "tiendas": 3, "resenas": 9}], lambda pid: d, lambda *a: llamadas.append(a))
    assert not ops and not llamadas and "7 días" in por[0]  # no gasta la consulta de envío


def test_cerrar_deja_la_variante_exacta():
    o = {"fuente": "AliExpress", "pid": "77", "origen": "US", "nombre_cj": "Caddy", "vs": [], "nota": 1}
    v = {"vid": "1", "variantKey": "Black", "variantImage": "f", "variantSellPrice": 9, "stock": 400}
    pv, m = pr.cerrar(o, v, P, "t", None, None, envio=lambda *a: ({"envio": 5.0, "dias": "6-13", "dias_max": 13}, "US"))
    assert pv["ok"] and pv["vid"] == "1" and pv["variante"] == "Black" and pv["ganancia"] >= 20 and pv["stock"] == 400 and not m
    assert pr.cerrar(o, {**v, "stock": 3}, P, "t", None, None, envio=lambda *a: ({"envio": 5.0, "dias": "9", "dias_max": 9}, "US"))[0] is None


def test_foto_como_archivo_y_liviana(monkeypatch):
    """La causa de que AliExpress nunca encontrara nada: la foto iba como texto y pesada."""
    import os
    import aliexpress
    from PIL import Image
    b = io.BytesIO()
    Image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3)).save(b, "JPEG", quality=95)
    visto = {}

    class R:
        def json(self):
            return {"x": {"data": {"products": {"traffic_image_product_d_t_o": [{"product_id": "5", "product_main_image_url": "u"}]}}}}

    def post(url, data=None, files=None, timeout=None, **k):
        visto.update(data=data, files=files)
        return R()
    monkeypatch.setattr(aliexpress, "token", lambda: "t")
    monkeypatch.setattr(aliexpress.requests, "post", post)
    lista, _ = aliexpress.buscar_imagen(None, "US", 20, imagen_bytes=b.getvalue())
    foto = visto["files"]["image_file_bytes"][1]
    assert foto[:2] == b"\xff\xd8" and len(foto) <= 100_000 and "image_file_bytes" not in visto["data"]
    assert lista[0]["product_id"] == "5"


def test_piso_y_calidad(monkeypatch):
    from trabajador import nota_video as nv, video_igual
    bien = {"vistas": 500_000, "seguidores": 9000, "compartidos": 4000, "guardados": 5000, "duracion": 20}
    assert nv.piso(bien) is None
    assert "mil vistas" in nv.piso({**bien, "vistas": 60_000})
    assert "medir" in nv.piso({**bien, "seguidores": None, "compartidos": None})
    assert "comparte" in nv.piso({**bien, "compartidos": 20})
    monkeypatch.setattr(video_igual, "hojas", lambda m: [b"h"])
    monkeypatch.setattr(nv, "fotogramas", lambda m: [b"a", b"b"])
    assert nv.mirar(b"v", b"r", "x", lambda p, b: {"demo": True, "calidad": 9, "se_entiende": True, "motivo": "bien"}) == (True, 9, "bien")
    assert nv.mirar(b"v", b"r", "x", lambda p, b: {"demo": True, "calidad": 9, "se_entiende": False})[1] == 5
    assert nv.mirar(b"v", b"r", "x", lambda p, b: None)[1] is None  # sin respuesta no entra


def test_de_vecino_en_vecino_encuentra_mas_vendedores(monkeypatch):
    """La API da 10 por foto: con la foto del más parecido salen otros. La comparadora propia ordena y la IA solo confirma."""
    import ae_principal
    import aliexpress
    from trabajador import proveedores as pr
    x = lambda i: {"product_id": str(i), "product_main_image_url": f"http://f/{i}.jpg", "product_title": f"rack {i}", "target_sale_price": "9.9"}
    por_foto = {b"ref": [x(1), x(2)], b"http://f/1.jpg": [x(1), x(3)], b"http://f/3.jpg": [x(4)], b"http://f/4.jpg": []}
    fotos = []
    monkeypatch.setattr(aliexpress, "buscar_texto", lambda q, *a, **k: ([x(9)], {}))
    monkeypatch.setattr(aliexpress, "buscar_imagen", lambda u, pais, n, imagen_bytes=None: fotos.append(imagen_bytes) or (por_foto[imagen_bytes], {}))
    monkeypatch.setattr(aliexpress, "fallo", lambda d: False)
    clip = {"1": .95, "2": .3, "3": .9, "4": .85, "9": .7}
    monkeypatch.setattr(ae_principal, "ordenar_por_parecido", lambda caps, cs, url=None: [c.__setitem__("clip", clip[c["pid"]]) for c in cs])
    mis = lambda ref, imgs, que: {i: "igual" for i, b in enumerate(imgs) if b != b"http://f/2.jpg"}
    r = pr.candidatos_ae({"titulo": "rack", "en": "rack"}, b"ref", mismos=mis, bajar=lambda u: u.encode())
    assert [c["pid"] for c in r][0] == "9" and {c["pid"] for c in r} == {"1", "3", "4", "9"} and len(fotos) == 4  # el de EE. UU., primero
    monkeypatch.setattr(ae_principal, "ordenar_por_parecido", lambda caps, cs, url=None: cs)  # la comparadora no contesta: como antes
    assert {c["pid"] for c in pr.candidatos_ae({"titulo": "rack", "en": "rack"}, b"ref", mismos=mis, bajar=lambda u: u.encode())} == {"1", "9"}


def test_ia_ocupada_pasa_a_otra(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "ESPERA", {"a": ia.time.time() + 60})
    assert list(ia.turno(["a", "b", "c"])) == ["b", "c", "a"]
