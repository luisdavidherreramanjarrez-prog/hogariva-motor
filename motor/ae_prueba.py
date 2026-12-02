"""Prueba qué partes de la API de AliExpress funcionan SIN iniciar sesión (solo la llave de la app).

Si la API de afiliados responde, podemos buscar productos y ver precio y envío por país sin verificación por celular.
"""
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(__file__))
import aliexpress as ae  # noqa: E402


def sin_sesion(metodo, params):
    p = {"method": metodo, "app_key": ae.APP_KEY, "sign_method": "sha256",
         "timestamp": str(int(time.time() * 1000)), "v": "2.0", "format": "json", **params}
    p["sign"] = ae._firmar(p)
    try:
        return requests.post(ae.SYNC, params=p, timeout=40).json()
    except Exception as e:
        return {"error": str(e)}


def main():
    print("Llave cargada:", bool(ae.APP_KEY), "| secreto cargado:", bool(ae.APP_SECRET))
    pruebas = [
        ("aliexpress.ds.text.search", {"keyWord": "organizer", "local": "en_US", "countryCode": "US", "currency": "USD", "pageSize": "5", "pageIndex": "1"}),
        ("aliexpress.ds.text.search", {"keyWord": "organizador baño", "local": "es_ES", "countryCode": "MX", "currency": "USD", "pageSize": "5", "pageIndex": "1"}),
        ("aliexpress.ds.text.search", {"keyWord": "lamp", "local": "en_US", "countryCode": "CO", "currency": "USD", "pageSize": "5", "pageIndex": "1", "sortBy": "orders,desc"}),
        ("aliexpress.ds.product.get", {"product_id": "1005006145925463", "ship_to_country": "MX", "target_currency": "USD", "target_language": "ES"}),
        ("aliexpress.ds.freight.query", {"queryDeliveryReq": json.dumps({"quantity": 1, "shipToCountry": "MX", "productId": "1005006145925463", "language": "es_ES", "locale": "es_ES", "currency": "USD"})}),
        ("aliexpress.ds.image.searchV2", {"param0": json.dumps({"image_url": "https://ae01.alicdn.com/kf/S0d1b2.jpg", "target_currency": "USD", "target_language": "ES", "shpt_to": "MX"})}),
    ]
    for metodo, params in pruebas:
        r = sin_sesion(metodo, params)
        print("\n==", metodo)
        print(json.dumps(r, ensure_ascii=False)[:900])


if __name__ == "__main__":
    main()
