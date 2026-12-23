"""22-dic: el fabricante de 3D entiende el producto, lo arma a tamaño real y descarta lo que no es igual."""
import io
import json
import struct

import numpy as np
from PIL import Image

from trabajador import tres_d as d

COMODA = ({"w": 39.5, "d": 11.75, "h": 21.25}, {"molde": "cajonera", "filas": [3, 2], "color": (168, 167, 170), "material": "tela", "color_marco": (236, 236, 244),
                                              "color_tapa": (206, 186, 168), "material_tapa": "madera"})
CASOS = [COMODA, ({"w": 12, "d": 9, "h": 71}, {"molde": "estante", "niveles": 8, "columnas": 1, "color": (240, 240, 238), "material": "plastico"}),
         ({"w": 48, "d": 12, "h": 36}, {"molde": "estante", "niveles": 3, "columnas": 4, "color": (120, 90, 60), "material": "madera", "fondo": False}),
         ({"w": 54.3, "d": 29.2, "h": 33.1}, {"molde": "baul", "color": (74, 77, 82), "material": "metal", "tapa": .1, "franjas": 9}),
         ({"w": 15, "d": 15, "h": 15}, {"molde": "baul", "color": (200, 30, 30), "material": "tela", "tapa": .2, "cols": 2, "filas": 2}),
         ({"w": 60, "d": 14, "h": 12}, {"molde": "baul", "color": (0, 0, 0), "material": "tela", "tapa": .9, "cols": 7, "filas": 1})]


def test_moldes_a_tamano_real_y_archivo_valido():
    for t, f in CASOS:
        o = d.armar(t, f)
        assert np.allclose(o.medidas(), [t["w"], t["h"], t["d"]], atol=.15), f["molde"]
        g = d.glb(o, "x")
        magia, v, largo = struct.unpack("<III", g[:12])
        n = struct.unpack("<I", g[12:16])[0]
        j = json.loads(g[20:20 + n])
        assert (magia, v, largo) == (0x46546C67, 2, len(g)) and len(g) < 2_500_000 and j["buffers"][0]["byteLength"] == len(g) - 28 - n
        assert all(b["byteOffset"] + b["byteLength"] <= j["buffers"][0]["byteLength"] for b in j["bufferViews"])
        for p, nn, u, tr, m, l in o.mallas:  # triángulos válidos, normales de largo 1 y mirando hacia afuera de su cara
            assert tr.max() < len(p) and np.isfinite(p).all() and np.allclose(np.linalg.norm(nn, axis=1), 1, atol=1e-3)
            c = np.cross(p[tr[:, 1]] - p[tr[:, 0]], p[tr[:, 2]] - p[tr[:, 0]])
            buenos = np.linalg.norm(c, axis=1) > 1e-10
            assert ((c * nn[tr[:, 0]]).sum(1)[buenos] > 0).mean() > .97
        im = np.asarray(Image.open(io.BytesIO(d.dibujo(o, 200))))
        assert (im.min(2) < 235).mean() > .05
    assert d.armar({"w": 13}, {"molde": "baul"}) is None and d.armar(COMODA[0], {"molde": "otro"}) is None


def _foto(c=(168, 167, 170)):
    b = io.BytesIO()
    im = Image.new("RGB", (200, 200), c)
    im.paste((236, 236, 244), (0, 0, 200, 40))
    im.paste((206, 186, 168), (0, 160, 200, 200))
    im.save(b, "PNG")
    return b.getvalue()


PUNTO = lambda y, m: {"foto": 1, "x": .5, "y": y, "material": m}
IA = {"molde": "cajonera", "filas_cajones": [3, 2], "diferencias": [], "colores": {"principal": PUNTO(.5, "tela"), "marco": PUNTO(.1, "metal"), "tapa": PUNTO(.9, "madera")}}
P = {"titulo": "5-Drawer Fabric Dresser", "mf": {}}


def _ver(*rs):
    c = iter(rs)
    return lambda *a, **k: next(c)


def test_entiende_o_no_lo_fuerza():
    t, f = COMODA[0], [_foto()]
    assert d.entender(P, t, f, _ver(IA, IA)) == {**COMODA[1], "material_marco": "metal"}
    assert d.entender(P, t, f, _ver({"molde": "otro"})) == {}                                   # guante, bolsa, carrito…
    assert d.entender(P, t, f, _ver({**IA, "diferencias": ["wheels"]})) == {}                   # tiene algo que el molde no
    assert d.entender(P, t, f, _ver(IA, {**IA, "filas_cajones": [3, 3]})) == {}                 # contó distinto
    assert d.entender(P, t, f, _ver(IA, {**IA, "colores": {**IA["colores"], "principal": PUNTO(.1, "tela")}})) == {}  # otro color
    assert d.entender(P, t, f, _ver({**IA, "colores": {**IA["colores"], "principal": PUNTO(.2, "tela")}})) == {}      # punto en un borde
    assert d.entender(P, t, f, _ver(None)) is None and d.entender(P, t, f, _ver(IA, None)) is None
    for malo in ({**IA, "filas_cajones": []}, {**IA, "filas_cajones": [99]}, {**IA, "colores": {}}, {**IA, "filas_cajones": "x"}):
        assert d.entender(P, t, f, _ver(malo)) == {}


def test_examen_dos_veces():
    si, no = {"igual": True, "diferencias": []}, {"igual": False, "diferencias": ["has wheels"]}
    assert d.examen("x", b"a", b"b", _ver(si, si)) == (True, "") and d.examen("x", b"a", b"b", _ver(si, no)) == (False, "has wheels")
    assert d.examen("x", b"a", b"b", _ver(si, None))[0] is None and d.examen("x", b"a", b"b", _ver({"igual": "true"}, si))[0] is False


q_ = lambda x0, x1, y0, y1, z0, z1, forma="caja", eje="y", y=.5: {"nombre": "p", "forma": forma, "eje": eje, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "z0": z0, "z1": z1, "foto": 1,
                                                                 "x": .5, "y": y, "material": "plastico"}
CARRO = [q_(a, a + .06, .08, 1, b, b + .08) for a in (0, .94) for b in (0, .92)] + [q_(0, 1, y, y + .02, 0, 1) for y in (.1, .4, .7)] + \
    [q_(a, a + .06, 0, .08, b, b + .08, "cilindro", "x", .1) for a in (0, .94) for b in (0, .92)]


def test_pieza_por_pieza():
    t, f, si, no = {"w": 13, "d": 10.6, "h": 39}, [_foto()], {"igual": True}, {"igual": False, "diferencias": ["the wheels are missing"]}
    x, nota = d.leer_piezas({"posible": True, "piezas": CARRO}, t, f)
    o = d.armar(t, x)
    assert not nota and len(x["piezas"]) == 11 and np.allclose(o.medidas(), [13, 39, 10.6], atol=.1) and d.glb(o)[:4] == b"glTF"
    for p, nn, u, tr, m, l in o.mallas:  # los cilindros también miran hacia afuera
        c = np.cross(p[tr[:, 1]] - p[tr[:, 0]], p[tr[:, 2]] - p[tr[:, 0]])
        b = np.linalg.norm(c, axis=1) > 1e-10
        assert ((c * nn[tr[:, 0]]).sum(1)[b] > 0).mean() > .97
    mal = lambda ps, **k: d.leer_piezas({"posible": True, "piezas": ps, **k}, t, f)
    assert mal(CARRO, posible=False)[0] == {} and mal([])[0] == {} and "whole height" in mal(CARRO[4:])[1] and "outside" in mal(CARRO + [q_(0, 1.5, 0, 1, 0, 1)])[1]
    assert "floating" in mal([q_(0, 1, 0, .1, 0, 1), q_(0, 1, .9, 1, 0, 1)])[1] and "spot" in mal(CARRO + [q_(0, 1, 0, 1, 0, 1, y=.2)])[1] and "incomplete" in mal(CARRO + [{}])[1]
    P2, bien, pedido = {"titulo": "Cart", "mf": {}}, {"posible": True, "piezas": CARRO}, []

    def ver(*rs):
        c = iter(rs)
        return lambda pr, bl, max_tokens=0: pedido.append(pr) or next(c)
    assert d.libre(P2, t, f, ver(bien, si, si))[0] is not None
    pedido.clear()  # el examen lo rechaza: se corrige con lo que dijo
    assert d.libre(P2, t, f, ver(bien, no, bien, si, si))[0] is not None and "the wheels are missing" in pedido[2]
    assert d.libre(P2, t, f, ver(bien, no, bien, no, bien, no))[0] is None and d.libre(P2, t, f, ver({"posible": False}))[0] is None
    assert d.libre(P2, t, f, ver(None)) is None and d.libre(P2, t, f, ver(bien, None)) is None


def _gql(ps, ll):
    def f(tok, q, v):
        if "metafieldsSet" in q:
            ll.append({x["key"]: x["value"] for x in v["m"]})
            return {"data": {"metafieldsSet": {"userErrors": []}}}
        return {"data": {"products": {"nodes": [{"id": h, "handle": h, "title": "Dresser", "descriptionHtml": "", "media": {"nodes": [{"id": "1", "image": {"url": "u"}}]},
                "variants": {"nodes": []}, "metafields": {"nodes": [{"key": k, "value": x} for k, x in {"mercado": "US", "cj_pid": "9", **mf}.items()]}} for h, mf in ps],
                "pageInfo": {"hasNextPage": False}}}}
    return f


def test_corre_completo():
    T, si = json.dumps(COMODA[0]), {"igual": True, "diferencias": []}
    ps = [("guante", {}), ("ancho-solo", {"talla": '{"w": 13}'}), ("ya", {"talla": T, "tres_d": "x"}), ("visto", {"talla": T, "tres_d_rev": "9|2"}), ("nuevo", {"talla": T})]
    ll, av, sub = [], [], []
    sf = lambda gql, tok, pid, nom, tit, datos: sub.append((pid, nom, datos[:4])) or "gid://m/1"
    c = lambda ver, s=sf: d.correr(None, _gql(ps, ll), "t", av.append, ver, lambda u: _foto(), s)
    assert c(_ver(IA, IA, si, si)) == {"revisados": 1, "puestos": 1} and ll == [{"tres_d_rev": "9|2", "tres_d": "gid://m/1"}]
    assert sub == [("nuevo", "hogariva-nuevo-3d.glb", b"glTF")] and "3D" in av[0]
    ll.clear()
    no = {"igual": False, "diferencias": ["x"]}
    assert c(_ver(IA, IA, no, {"posible": False}))["puestos"] == 0 and ll == [{"tres_d_rev": "9|2"}]  # no quedó igual: no se publica ni se repite
    assert "sin 3D" in av.pop()
    ll.clear()  # no entra en un molde: pieza por pieza
    assert c(_ver({"molde": "otro"}, {"posible": True, "piezas": CARRO}, si, si))["puestos"] == 1 and ll == [{"tres_d_rev": "9|2", "tres_d": "gid://m/1"}]
    sub.pop(), av.pop()
    ll.clear()

    def falla(*a):
        raise RuntimeError("sin red")
    for v, s in ((_ver(None), sf), (_ver(IA, IA, None), sf), (_ver(IA, IA, si, si), falla)):  # sin IA o sin red: se intenta después
        assert c(v, s)["puestos"] == 0 and not ll
    assert len(av) == 1


def test_subir():
    pasos = []

    def gql(tok, q, v):
        pasos.append(q)
        if "stagedUploads" in q:
            return {"data": {"stagedUploadsCreate": {"stagedTargets": [{"url": "https://s/threed-models/models/a/x.glb?e=1", "resourceUrl": "R", "parameters": [{"name": "key", "value": "k"}]}], "userErrors": []}}}
        if "fileCreate" in q:
            assert v["f"][0]["originalSource"] == "R"
            return {"data": {"fileCreate": {"files": [{"id": "F"}], "userErrors": []}}}
        return {"data": {"node": {"fileStatus": "READY" if len(pasos) > 3 else "UPLOADED", "sources": [{"url": "x"}] if len(pasos) > 3 else []}}}
    http = []
    r = type("R", (), {"status_code": 204})()
    assert d.subir(gql, "t", "P", "x.glb", "X", b"123", lambda u, **k: http.append((u, k["data"])) or r, 0) == "F" and http == [("https://s/threed-models/", {"key": "k"})]
    r.status_code = 403
    try:
        d.subir(gql, "t", "P", "x.glb", "X", b"123", lambda u, **k: r, 0)
        raise AssertionError
    except RuntimeError as e:
        assert "403" in str(e)
