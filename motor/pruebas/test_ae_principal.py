import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os
os.environ.setdefault("HG_CLAVE", "x")
import ae_principal  # noqa: E402

FX = {"MXN": 18.0, "COP": 4000, "CLP": 950, "PEN": 3.7, "EUR": 0.92}
DET = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
    {"sku_id": "a", "offer_sale_price": "4.10", "sku_available_stock": 50},
    {"sku_id": "b", "offer_sale_price": "5.00", "sku_available_stock": 9},
    {"sku_id": "c", "offer_sale_price": "1.00", "sku_available_stock": 0}]}, "order_count": "2350"}


def preparar(monkeypatch, envios):
    monkeypatch.setattr(ae_principal.aliexpress, "detalle", lambda pid, pais="MX": DET)
    monkeypatch.setattr(ae_principal.aliexpress, "envio", lambda pid, sku, cc, cantidad=1: (envios.get(cc), {}))
    monkeypatch.setattr(ae_principal.time, "sleep", lambda s: None)


def test_cotiza_9_paises_con_la_variante_mas_cara(monkeypatch):
    preparar(monkeypatch, {cc: (3.0, 15, "AliExpress Standard") for cc in ae_principal.radar.PAISES})
    p, motivo = ae_principal.cotizar("100", FX)
    assert motivo is None and p["sku"] == "b" and p["costo"] == 5.0 and p["tiendas"] == 2350
    assert set(p["paises"]) == set(ae_principal.radar.PAISES) and p["proveedor"] == "AliExpress"
    mx = p["paises"]["MX"]
    assert mx["gana1"] > 0 and mx["venta2"] > mx["venta"]


def test_menos_de_3_paises_no_sirve(monkeypatch):
    preparar(monkeypatch, {"CO": (2.0, 12, "x")})
    p, motivo = ae_principal.cotizar("100", FX)
    assert p is None and "1 país" in motivo and "mínimo es 3" in motivo


def test_sin_mexico_pero_con_3_paises_si_sirve(monkeypatch):
    preparar(monkeypatch, {"CO": (2.0, 12, "x"), "CL": (3.0, 15, "x"), "PE": (3.0, 15, "x")})
    p, motivo = ae_principal.cotizar("100", FX)
    assert motivo is None and "MX" not in p["paises"] and len(p["paises"]) == 3


def test_pais_caro_se_marca_sin_tumbar(monkeypatch):
    e = {cc: (3.0, 15, "x") for cc in ae_principal.radar.PAISES}
    e["ES"] = (20.0, 15, "x")
    e["VE"] = None
    preparar(monkeypatch, e)
    p, _ = ae_principal.cotizar("100", FX)
    assert sorted(p["sin_envio"]) == ["ES", "VE"] and "MX" in p["paises"]


def test_usa_el_precio_normal_no_el_de_promocion(monkeypatch):
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
        {"sku_id": "x", "offer_sale_price": "0.96", "sku_price": "17.10", "sku_available_stock": 50}]}}
    assert ae_principal._skus(det) == [("x", 17.1)]  # promo de nuevo comprador 0,96 USD; normal 17,10 USD


def test_recorte_del_producto(monkeypatch):
    import cv2, numpy as np, ia
    img = np.zeros((400, 300, 3), np.uint8)
    img[100:300, 80:220] = 255
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    monkeypatch.setattr(ia, "_gemini", lambda m, partes: '{"x": 0.27, "y": 0.25, "ancho": 0.46, "alto": 0.5}')
    r = ia.recortar_producto(jpg, "termo")
    a = cv2.imdecode(np.frombuffer(r, np.uint8), cv2.IMREAD_COLOR)
    assert 150 < a.shape[0] < 260 and 120 < a.shape[1] < 200
    monkeypatch.setattr(ia, "_gemini", lambda m, partes: '{"x": null}')
    assert ia.recortar_producto(jpg, "termo") is None


def test_candidatos_buscan_primero_el_recorte(monkeypatch):
    import ae_principal
    usados = []
    monkeypatch.setattr(ae_principal.aliexpress, "buscar_imagen", lambda u, p, n, imagen_bytes=None: (usados.append(imagen_bytes) or [], None))
    monkeypatch.setattr(ae_principal.aliexpress, "buscar_texto", lambda q, p, n: ([], None))
    info = {"es": "termo", "recortes": [b"R1"]}
    ae_principal.candidatos([b"c0", b"c1", b"c2"], None, info)
    assert usados[0] == b"R1" and b"c1" in usados


def test_yandex_se_queda_con_fichas_de_aliexpress(monkeypatch):
    import sys, types, ae_principal

    class It:
        def __init__(s, url, th, t=""):
            s.url, s.thumbnail, s.title = url, th, t

    class R:
        raw = [It("https://es.aliexpress.com/item/1005006123456789.html?x=1", "//ae01/a.jpg", "Rack"),
               It("https://www.pinterest.com/pin/1", "https://p/x.jpg"),
               It("https://aliexpress.us/item/3256805555555555.html", "https://ae/b.jpg"),
               It("https://es.aliexpress.com/item/1005006123456789.html", "https://dup.jpg")]

    class Y:
        def __init__(s, client=None): pass
        async def search(s, file=None): return R()

    class Net:
        def __init__(s, timeout=40): pass
        async def __aenter__(s): return s
        async def __aexit__(s, *a): return False
    monkeypatch.setitem(sys.modules, "PicImageSearch", types.SimpleNamespace(Network=Net, Yandex=Y))
    out = ae_principal.por_imagen_web(b"img")
    assert [o["itemId"] for o in out] == ["1005006123456789", "3256805555555555"]
    assert out[0]["itemMainPic"] == "https://ae01/a.jpg"


def test_busquedas_desde_foto(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "_gemini", lambda m, p: '{"busquedas": ["foldable dish rack", "silicone drain rack"]}')
    assert ia.busquedas_desde_foto(b"x", "escurridor") == ["foldable dish rack", "silicone drain rack"]
