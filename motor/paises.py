"""Países de envío de cada producto (CJ).

Para cada producto dice a qué países CJ tiene un envío que sirve
(misma regla que el radar: el más barato cuesta 12 USD o menos y llega en 35 días o menos).
Entrada: variable PRODUCTOS = JSON [{"handle": "...", "pid": "...", "vid": "..."}]
Salida: imprime el resultado y lo deja en el servidor de n8n (id paises_out) para leerlo.
"""
import base64
import json
import os
import re
import time

import requests

CJ = "https://developers.cjdropshipping.com/api2.0/v1"
PAISES = ["CO", "MX", "CL", "EC", "PE", "VE", "US", "ES"]
TOPE_USD, TOPE_DIAS = 12, 35
SUBIR = "https://panel.hogariva.shop/webhook/hg-frame-ENGOD9gjuc-up"


def pedir(metodo, tok, ruta, **kw):
    for _ in range(3):
        try:
            r = requests.request(metodo, CJ + ruta, headers={"CJ-Access-Token": tok}, timeout=30, **kw)
            time.sleep(1.1)
            if r.status_code == 200:
                return r.json()
        except Exception:
            time.sleep(2)
    return {}


def dias_prom(s):
    m = re.search(r"(\d+)\D*(\d+)?", str(s or ""))
    return (int(m.group(1)) + int(m.group(2) or m.group(1))) / 2 if m else None


def variante(tok, p):
    """Devuelve (vid, origen) del producto."""
    vid, origen = p.get("vid"), "CN"
    if p.get("pid"):
        d = (pedir("GET", tok, "/product/query", params={"pid": p["pid"]}).get("data") or {})
        v = (d.get("variants") or [{}])[0]
        vid = vid or v.get("vid")
        inv = [i.get("countryCode") for i in v.get("inventories") or [] if i.get("countryCode")]
        origen = "CN" if not inv or "CN" in inv else inv[0]
    return vid, origen


def main():
    r = requests.post(CJ + "/authentication/getAccessToken", json={"apiKey": os.environ["CJ_API_KEY"]}, timeout=30).json()
    tok = (r.get("data") or {}).get("accessToken")
    if not tok:
        raise SystemExit("CJ no conectó: " + str(r.get("message")))
    salida = []
    for p in json.loads(os.environ.get("PRODUCTOS") or "[]"):
        vid, origen = variante(tok, p)
        fila = {"handle": p["handle"], "vid": vid, "paises": [], "detalle": {}}
        if not vid:
            fila["error"] = "CJ no devolvió la variante"
            salida.append(fila)
            print(fila)
            continue
        for cc in PAISES:
            ms = (pedir("POST", tok, "/logistic/freightCalculate",
                        json={"startCountryCode": origen, "endCountryCode": cc, "products": [{"quantity": 1, "vid": vid}]}).get("data") or [])
            ms = sorted([{"fee": float(m.get("logisticPrice") or 0), "dias": dias_prom(m.get("logisticAging")), "txt": m.get("logisticAging")}
                         for m in ms], key=lambda m: m["fee"])
            ok = [m for m in ms if (m["dias"] is None or m["dias"] <= TOPE_DIAS) and m["fee"] <= TOPE_USD]
            fila["detalle"][cc] = ok[0] if ok else (ms[0] if ms else None)
            if ok:
                fila["paises"].append(cc)
        print(p["handle"], "->", ", ".join(fila["paises"]) or "ninguno")
        salida.append(fila)
    texto = json.dumps(salida, ensure_ascii=False)
    print(texto)
    try:
        requests.post(SUBIR, json={"id": "paises_out", "b64": base64.b64encode(texto.encode()).decode()}, timeout=30)
    except Exception as e:
        print("no pude subir el resultado:", e)


if __name__ == "__main__":
    main()
