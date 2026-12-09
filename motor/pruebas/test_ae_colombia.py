import os, sys
from pathlib import Path
os.environ.setdefault("HG_CLAVE", "prueba")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ae_colombia, aliexpress


class IA:
    def __init__(self, k, ok): self.k, self.ok = k, ok
    def bajar_imagen(self, u): return b"img"
    def elegir_igual_al_video(self, mp4, imgs, r=""): return self.k, "x"
    def mismo_producto(self, caps, img): return self.ok, "6 detalles iguales"


def preparar(monkeypatch, envio=((1.99, 19, "AliExpress Standard"), {}), stock="10"):
    monkeypatch.setattr(aliexpress, "APP_KEY", "k"); monkeypatch.setattr(aliexpress, "APP_SECRET", "s")
    monkeypatch.setattr(aliexpress, "buscar_imagen", lambda u, p, n: ([{"itemId": "1", "itemMainPic": "//a/1.jpg", "title": "Estera"}], {}))
    monkeypatch.setattr(aliexpress, "buscar_texto", lambda q, p, n: ([{"itemId": "2", "itemMainPic": "https://a/2.jpg", "title": "Otra"}], {}))
    monkeypatch.setattr(aliexpress, "detalle", lambda pid, p: {"ae_item_sku_info_d_t_o": [
        {"sku_id": "9", "offer_sale_price": "5.00", "sku_available_stock": "0"},
        {"sku_id": "8", "offer_sale_price": "3.61", "sku_available_stock": stock}]})
    monkeypatch.setattr(aliexpress, "envio", lambda pid, sku, p: envio)


def corre(ia):
    return ae_colombia.buscar(b"mp4", [b"c"], "https://p", {"en": ["mat"]}, 4000, ia, log=lambda *a: None)


def test_confirmado_calcula_precio(monkeypatch):
    preparar(monkeypatch)
    r, _ = corre(IA(0, True))
    assert r["pid"] == "1" and r["sku"] == "8" and r["precio_cop"] == 75900 and r["dias"] == 19


def test_parecido_no_confirmado_no_se_acepta(monkeypatch):
    preparar(monkeypatch)
    r, por = corre(IA(0, None))
    assert r is None and "exactamente" in por


def test_no_envia_a_colombia(monkeypatch):
    preparar(monkeypatch, envio=(None, {"msg": "DELIVERY_NOT_AVAILABLE_TO_YOUR_ADDRESS"}))
    r, por = corre(IA(0, True))
    assert r is None and "no envía a Colombia" in por


def test_muy_lento(monkeypatch):
    preparar(monkeypatch, envio=((1.0, 45, "x"), {}))
    r, por = corre(IA(0, True))
    assert r is None and "45 días" in por


def test_sin_llaves(monkeypatch):
    monkeypatch.setattr(aliexpress, "APP_KEY", "")
    r, por = ae_colombia.buscar(b"mp4", [], "", {}, 4000, IA(0, True), log=lambda *a: None)
    assert r is None and "llaves" in por
