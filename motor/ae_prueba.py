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
        ("aliexpress.affiliate.product.query", {"keywords": "organizador de baño", "target_currency": "USD",
                                                "target_language": "ES", "ship_to_country": "MX", "page_size": "3"}),
        ("aliexpress.affiliate.productdetail.get", {"product_ids": "1005006145925463", "target_currency": "USD",
                                                    "target_language": "ES", "country": "MX"}),
        ("aliexpress.affiliate.hotproduct.query", {"keywords": "cocina", "target_currency": "USD", "target_language": "ES",
                                                   "ship_to_country": "CO", "page_size": "3"}),
        ("aliexpress.ds.text.search", {"keyWord": "organizador", "local": "es_ES", "countryCode": "MX", "currency": "USD"}),
    ]
    for metodo, params in pruebas:
        r = sin_sesion(metodo, params)
        print("\n==", metodo)
        print(json.dumps(r, ensure_ascii=False)[:1500])


if __name__ == "__main__":
    main()
