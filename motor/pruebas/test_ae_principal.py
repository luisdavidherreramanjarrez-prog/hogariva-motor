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


def test_solo_colombia_con_la_variante_mas_cara(monkeypatch):
    # Luis, 14-dic: solo se vende en Colombia (radar.PAISES = CO salvo PAISES_VENTA en el servidor)
    assert set(ae_principal.radar.PAISES) == {"CO"} and ae_principal.MIN_PAISES == 1
    preparar(monkeypatch, {cc: (3.0, 15, "AliExpress Standard") for cc in ae_principal.radar.PAISES_TODOS})
    p, motivo = ae_principal.cotizar("100", FX)
    assert motivo is None and p["sku"] == "b" and p["costo"] == 5.0 and p["tiendas"] == 2350
    assert set(p["paises"]) == {"CO"} and p["proveedor"] == "AliExpress"
    co = p["paises"]["CO"]
    assert co["gana1"] > 0 and co["venta2"] > co["venta"]


def test_sin_envio_a_colombia_no_sirve(monkeypatch):
    preparar(monkeypatch, {"MX": (2.0, 12, "x"), "CL": (3.0, 15, "x")})
    p, motivo = ae_principal.cotizar("100", FX)
    assert p is None and "ninguno" in motivo


def test_envio_caro_a_colombia_no_sirve(monkeypatch):
    preparar(monkeypatch, {"CO": (20.0, 15, "x")})
    p, motivo = ae_principal.cotizar("100", FX)
    assert p is None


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


def test_token_vencido_se_renueva_y_reintenta(monkeypatch):
    import aliexpress as ae
    llamadas = []

    class R:
        def __init__(self, d):
            self.d = d

        def json(self):
            return self.d
    respuestas = [{"error_response": {"code": "IllegalAccessToken", "msg": "The specified access token is invalid or expired"}},
                  {"ok": True}]
    monkeypatch.setattr(ae, "token", lambda: "viejo")
    monkeypatch.setattr(ae.requests, "post", lambda *a, **k: (llamadas.append(k), R(respuestas[len(llamadas) - 1]))[1])
    monkeypatch.setattr(ae, "renovar", lambda: "nuevo")
    assert ae.llamar("aliexpress.ds.text.search", {"keyWord": "x"}) == {"ok": True} and len(llamadas) == 2
    assert ae._vencido(respuestas[0]) and not ae._vencido({"ok": True})


def test_usa_la_variante_del_video_si_la_ia_la_eligio(monkeypatch):
    # 15-dic: la "más cara" de una cinta era el paquete de 36 rollos; la IA elige la de 1 unidad como en el video
    preparar(monkeypatch, {"CO": (2.0, 15, "x")})
    p, motivo = ae_principal.cotizar("100", FX, sku_elegido="a")
    assert motivo is None and p["sku"] == "a" and p["costo"] == 4.1 and "del video" in p["rango_costo"]
    assert [v[0] for v in ae_principal.variantes(DET)] == ["a", "b"]


def test_usa_el_precio_de_hoy_cuando_es_el_descuento_permanente():
    # 15-dic: desmenuzador hoy 16,21 USD, "normal" tachado 32,43 USD: se paga 16,21
    det = {"ae_item_sku_info_dtos": {"ae_item_sku_info_d_t_o": [
        {"sku_id": "n", "offer_sale_price": "16.21", "sku_price": "32.43", "sku_available_stock": 36}]}}
    assert ae_principal._skus(det) == [("n", 16.21)]
