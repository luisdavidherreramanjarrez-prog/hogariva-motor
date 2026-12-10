import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import finanzas as f  # noqa: E402

FX = {"USD": 1, "COP": 4000}


def pedido(estado="PAID", cancelado=None, monto="89900", moneda="COP", titulo="Organizador especias", qty=1):
    return {"id": "gid://shopify/Order/1", "createdAt": "2026-12-10T10:00:00Z", "displayFinancialStatus": estado,
            "cancelledAt": cancelado, "shippingAddress": {"countryCodeV2": "CO"},
            "lineItems": {"nodes": [{"quantity": qty, "product": {"id": "gid://shopify/Product/9", "title": titulo},
                                     "originalTotalSet": {"shopMoney": {"amount": monto, "currencyCode": moneda}}}]}}


def test_cancelado_o_sin_pagar_no_cuenta():
    assert f.movimientos_de(pedido(cancelado="2026-12-10T11:00:00Z"), {}, FX) == []
    assert f.movimientos_de(pedido(estado="PENDING"), {}, FX) == []


def test_venta_con_costo_conocido():
    costos = f.costos_conocidos([{"producto": "Organizador especias", "estado": "PUBLICADO", "costo_usd": "4.5", "envio_usd": "3.0"}])
    ms = {m["tipo"]: m for m in f.movimientos_de(pedido(qty=2), costos, FX)}
    assert ms["venta"]["monto_cop"] == 89900 and ms["comision_pago"]["monto_cop"] == -3596
    assert ms["costo_producto"]["monto_cop"] == -60000  # (4.5 + 3) × 2 × 4000


def test_costo_desconocido_queda_marcado():
    ms = {m["tipo"]: m for m in f.movimientos_de(pedido(), {}, FX)}
    assert ms["costo_producto"]["monto_cop"] is None and ms["costo_producto"]["monto"] == 0


def test_dolares_sin_tasa_no_se_adivina():
    ms = {m["tipo"]: m for m in f.movimientos_de(pedido(monto="44.9", moneda="USD"), {}, {})}
    assert ms["venta"]["monto_cop"] is None
