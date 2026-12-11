from trabajador import verificar_precios as vp

COP = 3700.0


def prod(p1, p2, p3=None):
    vs = [{"id": "v1", "title": "Lleva 1", "price": str(p1)}, {"id": "v2", "title": "Lleva 2", "price": str(p2)}]
    if p3:
        vs.append({"id": "v3", "title": "Lleva 3", "price": str(p3)})
    return {"id": "p", "title": "Protectores", "variants": {"nodes": vs}, "CO": True, "MX": True, "US": False}


def test_sube_si_gana_menos_de_50000():
    # Protectores: validados con precio de nuevo comprador; costo real ~18.9 USD
    r = vp.revisar(prod(78900, 108900, 236700), 18.9, {"CO": 2.0, "MX": 3.0}, COP)
    assert r["accion"] == "subir" and r["peor"] < 0
    p1, p2, p3 = r["necesario"]
    g = vp.ganancias(p1, p2, 18.9, {"CO": 2.0, "MX": 3.0}, COP)
    assert min(min(a, b) for a, b in g.values()) >= 50000 * 0.97


def test_bien_y_sugerir_bajar():
    nec = vp.calcular(2.0, {"CO": 2.0, "MX": 3.0}, COP)
    assert vp.revisar(prod(nec[0], nec[1]), 2.0, {"CO": 2.0, "MX": 3.0}, COP)["accion"] == "ok"
    assert vp.revisar(prod(nec[0] * 1.5, nec[1] * 1.5), 2.0, {"CO": 2.0, "MX": 3.0}, COP)["accion"] == "sugerir_bajar"


def test_sin_envio_o_sin_variantes_solo_avisa():
    assert vp.revisar(prod(100000, 150000), 2.0, {}, COP)["accion"] == "avisar"
    n = prod(100000, 150000)
    n["variants"]["nodes"] = n["variants"]["nodes"][:1]
    assert vp.revisar(n, 2.0, {"CO": 2.0}, COP)["accion"] == "avisar"


def test_proveedor_y_paises():
    n = {"ae": None, "cj": None, "link": {"value": "https://es.aliexpress.com/item/1005007454744612.html"}, "CO": True, "MX": False}
    assert vp.proveedor(n) == ("ae", "1005007454744612")
    assert vp.proveedor({"link": {"value": "https://cjdropshipping.com/product/x-p-1427871668268830720.html"}}) == ("cj", "1427871668268830720")
    assert vp.paises_publicados(n) == ["CO"]
