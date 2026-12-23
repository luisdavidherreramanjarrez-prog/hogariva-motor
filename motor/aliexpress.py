"""AliExpress Open Platform (Drop Shipping) — llave, búsqueda, detalle y envío por país.

Llaves: ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET (secretos de GitHub).
El token de la cuenta de Luis se guarda en n8n (tabla "AliExpress llaves").
"""
import hashlib, hmac, json, os, time, base64
import requests

APP_KEY = os.environ.get("ALIEXPRESS_APP_KEY", "").strip()
APP_SECRET = os.environ.get("ALIEXPRESS_APP_SECRET", "").strip()
import rutas  # noqa: E402
import turnos  # noqa: E402
N8N = rutas.ae_llave()
REST = "https://api-sg.aliexpress.com/rest"
SYNC = "https://api-sg.aliexpress.com/sync"
CALLBACK = rutas.BASE + "/webhook/aliexpress-callback"  # servidor propio (Render quedó apagado el 9-dic)

_TOKEN = None


def link_autorizar():
    return ("https://api-sg.aliexpress.com/oauth/authorize?response_type=code&force_auth=true"
            f"&redirect_uri={CALLBACK}&client_id={APP_KEY}")


def _firmar(params, ruta=""):
    base = ruta + "".join(k + str(v) for k, v in sorted(params.items()) if v is not None)
    return hmac.new(APP_SECRET.encode(), base.encode(), hashlib.sha256).hexdigest().upper()


def _sistema(ruta, extra):
    p = {"app_key": APP_KEY, "sign_method": "sha256", "timestamp": str(int(time.time() * 1000)), **extra}
    p["sign"] = _firmar(p, ruta)
    r = requests.post(REST + ruta, params=p, timeout=40)
    return r.json()


def _n8n_leer():
    for _ in range(3):
        try:
            return requests.get(N8N, timeout=90).json()
        except Exception:
            time.sleep(10)
    return {}


def _n8n_guardar(tipo, valor, refresh="", expira=""):
    try:
        requests.post(N8N, json={"tipo": tipo, "valor": valor, "refresh": refresh, "expira": str(expira)}, timeout=90)
    except Exception as e:
        print("   (no pude guardar el token en n8n:", e, ")")


def _guardar_resp(d):
    tok = d.get("access_token")
    if not tok:
        return None
    exp = int(time.time() * 1000) + int(d.get("expires_in", 0)) * 1000 if d.get("expires_in") else d.get("expire_time", "")
    _n8n_guardar("token", tok, d.get("refresh_token", ""), exp)
    return tok


def token():
    """Devuelve el access_token vigente; lo crea o renueva si hace falta."""
    global _TOKEN
    if _TOKEN:
        return _TOKEN
    if not (APP_KEY and APP_SECRET):
        print("AliExpress: faltan ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET")
        return None
    j = _n8n_leer()
    t, c = j.get("token"), j.get("code")
    ahora = int(time.time() * 1000)
    # code más nuevo que el token → canjear
    if c and c.get("valor") and c["valor"] != "PRUEBA" and (not t or str(c.get("fecha")) > str(t.get("fecha"))):
        d = _sistema("/auth/token/create", {"code": c["valor"]})
        tok = _guardar_resp(d)
        if tok:
            print("AliExpress: token nuevo creado ✓")
            _TOKEN = tok
            return tok
        print("AliExpress: no pude canjear el code →", json.dumps(d)[:300])
    if t and t.get("valor"):
        try:
            exp = int(float(t.get("expira") or 0))
        except Exception:
            exp = 0
        # 23-dic: el permiso dura 1 día. Renovarlo en cada proceso gastaba la renovación y chocaban entre ellos ("IllegalRefreshToken"):
        # ahora, solo si le quedan menos de 8 horas, y uno a la vez
        if exp and exp - ahora < 8 * 3600 * 1000 and t.get("refresh") and turnos.tomar("ae_renovar", 120):
            d = _sistema("/auth/token/refresh", {"refresh_token": t["refresh"]})
            tok = _guardar_resp(d)
            if tok:
                print("AliExpress: token renovado ✓")
                _TOKEN = tok
                return tok
            print("AliExpress: no pude renovar →", json.dumps(d)[:300])
            avisar_autorizar(max(0, exp - ahora) // 3600000)  # 23-dic: avisar ANTES de que se venza, no cuando ya no sirve
        _TOKEN = t["valor"]
        return _TOKEN
    print("AliExpress: falta autorizar la cuenta. Abrir:", link_autorizar())
    return None


def _vencido(d):
    t = json.dumps(d)[:2000].lower() if isinstance(d, dict) else ""
    return "illegalaccesstoken" in t or "access token is invalid or expired" in t or "invalid session" in t


def renovar():
    """14-dic: el token se venció y TODO lo de AliExpress fallaba en silencio (búsqueda y validación). Se renueva con el
    refresh_token; si tampoco sirve, se le manda a Luis el link para autorizar de nuevo (1 vez cada 6 horas)."""
    global _TOKEN
    _TOKEN = None
    t = (_n8n_leer() or {}).get("token") or {}
    if t.get("refresh"):
        d = _sistema("/auth/token/refresh", {"refresh_token": t["refresh"]})
        tok = _guardar_resp(d)
        if tok:
            print("AliExpress: token renovado ✓ (estaba vencido)")
            _TOKEN = tok
            return tok
        print("AliExpress: no pude renovar →", json.dumps(d)[:300])
    avisar_autorizar()
    return None


def avisar_autorizar(horas=0):
    marca = os.path.join(os.environ.get("MEDIOS_DIR", "/medios"), ".ae_aviso_autorizar")
    try:
        if os.path.exists(marca) and time.time() - os.path.getmtime(marca) < 6 * 3600:
            return
        tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_HOME_CHANNEL")
        if tok and chat:
            requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=20, json={
                "chat_id": chat, "disable_web_page_preview": True,
                "text": (f"🔑 AliExpress: la autorización de tu cuenta se vence en {horas} horas y no se renueva sola." if horas else
                         "🔑 AliExpress: la autorización de tu cuenta se venció y no se pudo renovar sola.") + " Sin eso no se buscan "
                        "productos ni se validan.\n\n1) Abre este link (en el navegador donde tienes AliExpress abierto):\n"
                        + link_autorizar() + "\n2) Inicia sesión y toca Autorizar.\nListo: el sistema toma el permiso solo."})
            open(marca, "w").write(str(time.time()))
    except Exception as e:
        print("no pude avisar para autorizar AliExpress:", str(e)[:80])


def _limite(d):
    t = json.dumps(d)[:1500] if isinstance(d, dict) else ""
    return "CallLimit" in t or "RATE_LIMIT" in t or "access control" in t.lower() or "ServiceTimeout" in t or "SystemError" in t


def fallo(d):
    """True si la respuesta es un error de AliExpress (no contestó), no un "no hay"."""
    return not isinstance(d, dict) or not d or "error" in d or "error_response" in d


def llamar(metodo, params, _reintento=True, archivos=None):
    tok = token()
    if not tok:
        avisar_autorizar()
        return {"error": "sin token"}
    base = {"method": metodo, "app_key": APP_KEY, "session": tok, "sign_method": "sha256", "simplify": "true", **{k: v for k, v in params.items() if v is not None}}
    d = {}
    for intento in range(5):  # 23-dic: con varias consultas seguidas deja de contestar unos segundos; antes eso se leía como "sin stock"
        turnos.esperar("aliexpress", 0.3)
        p = {**base, "timestamp": str(int(time.time() * 1000))}
        p["sign"] = _firmar(p)
        try:
            # los archivos van aparte (multipart) y sin firmar: así los pide AliExpress
            d = requests.post(SYNC, data=p, files={k: ("foto.jpg", b, "image/jpeg") for k, b in archivos.items()} if archivos else None, timeout=60).json()
        except Exception as e:
            d = {"error": str(e)[:200]}
        if not (_limite(d) or "error" in d):
            break
        if intento < 4:
            time.sleep(1.5 * (intento + 1))
    if _reintento and _vencido(d) and renovar():
        return llamar(metodo, params, _reintento=False, archivos=archivos)
    return d


def _primero(d, *llaves):
    """Busca la primera llave existente en un dict anidado."""
    if isinstance(d, dict):
        for k in llaves:
            if k in d:
                return d[k]
        for v in d.values():
            r = _primero(v, *llaves)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = _primero(v, *llaves)
            if r is not None:
                return r
    return None


def buscar_texto(palabras, pais="MX", n=20, desde=None):
    """desde="US": solo vendedores con bodega en ese país (filtro ship_from, probado el 23-dic)."""
    d = llamar("aliexpress.ds.text.search", {"keyWord": palabras, "local": "en_US" if pais == "US" else "es_ES", "countryCode": pais,
                                             "currency": "USD", "pageSize": n, "pageIndex": 1,
                                             "searchExtend": json.dumps([{"searchKey": "ship_from", "searchValue": desde}]) if desde else None})
    lista = _primero(d, "products", "selection_search_product", "product") or []
    if isinstance(lista, dict):
        lista = _primero(lista, "selection_search_product", "product", "products") or []
    return lista if isinstance(lista, list) else [], d


def _liviana(b, tope=95_000):
    """AliExpress no acepta fotos de más de ~100 KB: JPEG más chico hasta que quepa."""
    if len(b) <= tope and b[:2] == b"\xff\xd8":
        return b
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(b)).convert("RGB")
    except Exception:
        return b
    for lado, cal in ((800, 82), (640, 78), (512, 72), (400, 65)):
        c = im.copy()
        c.thumbnail((lado, lado))
        o = io.BytesIO()
        c.save(o, "JPEG", quality=cal)
        if o.tell() <= tope:
            break
    return o.getvalue()


def buscar_imagen(url_imagen, pais="MX", n=20, imagen_bytes=None):
    """Busca por imagen: por url, o directamente con los bytes de un fotograma (mejor: solo el producto)."""
    b = imagen_bytes
    if b is None:
        try:
            b = requests.get(url_imagen, timeout=30).content
        except Exception as e:
            return [], {"error": str(e)}
    # 23-dic: la foto iba como texto y AliExpress la rechazaba SIEMPRE ("image_file_bytes is not supplied"), en silencio:
    # la búsqueda por imagen nunca encontró un proveedor. Va como archivo.
    d = llamar("aliexpress.ds.image.search", {"shpt_to": pais, "target_currency": "USD", "target_language": "EN", "product_cnt": n},
               archivos={"image_file_bytes": _liviana(b)})
    lista = _primero(d, "products", "product") or []
    if isinstance(lista, dict):
        lista = _primero(lista, "traffic_image_product_d_t_o", "product", "products") or []
    if not lista:  # nunca más en silencio
        print("AliExpress, búsqueda por foto sin resultados:", json.dumps(d, ensure_ascii=False)[:200], flush=True)
    return lista if isinstance(lista, list) else [], d


def detalle(product_id, pais="MX"):
    return llamar("aliexpress.ds.product.get", {"product_id": product_id, "ship_to_country": pais,
                                                "target_currency": "USD", "target_language": "EN" if pais == "US" else "ES"})


def envio(product_id, sku_id, pais, cantidad=1, desde="CN", rapido=False):
    """Envío con seguimiento hacia un país: (usd, dias, servicio) o None. Por defecto el más barato desde China;
    18-dic: desde="US" para bodegas de EE. UU. y rapido=True para el que llega antes."""
    # Nombres actuales de aliexpress.ds.freight.query (selectedSkuId, shipToCountry, quantity) y los viejos por compatibilidad.
    dto = json.dumps({"shipToCountry": pais, "productId": int(product_id), "quantity": cantidad,
                      "selectedSkuId": str(sku_id or ""), "language": "es_ES", "currency": "USD", "locale": "es_ES",
                      "countryCode": pais, "productNum": cantidad, "skuId": str(sku_id or ""), "sendGoodsCountryCode": desde})
    for intento in range(4):
        # AliExpress limita las consultas seguidas (ApiCallLimit, y 508 DELIVERY_RATE_LIMIT por producto): esperar y repetir
        d = llamar("aliexpress.ds.freight.query", {"queryDeliveryReq": dto})
        t = json.dumps(d)
        if "ApiCallLimit" not in t and "RATE_LIMIT" not in t:
            break
        time.sleep(2 + 3 * intento)
    ops = _primero(d, "delivery_options", "deliveryOptions", "aeop_freight_calculate_result_for_buyer_dtolist") or []
    if isinstance(ops, dict):
        ops = _primero(ops, "delivery_option_d_t_o", "aeop_freight_calculate_result_for_buyer_d_t_o") or []
    if isinstance(ops, dict):
        ops = [ops]
    mejor = None
    for o in ops if isinstance(ops, list) else []:
        try:
            costo = float(_primero(o, "shipping_fee_cent", "amount", "cent") or 0)
            if "cent" in json.dumps(o) and costo > 200:  # viene en centavos
                costo = costo / 100
            dias = _primero(o, "max_delivery_days", "delivery_date_desc", "estimated_delivery_time")
            dias = int(str(dias).split("-")[-1].split()[0]) if dias else 60
            serv = _primero(o, "company", "service_name", "code") or ""
            if _primero(o, "free_shipping") in (True, "true"):
                costo = 0.0
            if mejor is None or ((dias, costo) < (mejor[1], mejor[0]) if rapido else costo < mejor[0]):
                mejor = (round(costo, 2), dias, serv)
        except Exception:
            continue
    return mejor, d


def esperar_code(minutos=45):
    """Espera a que Luis autorice (el code dura 3 min) y lo canjea al instante."""
    from datetime import datetime, timezone
    inicio = datetime.now(timezone.utc).isoformat()
    print(f"Esperando autorización hasta {minutos} min… link:", link_autorizar())
    fin = time.time() + minutos * 60
    while time.time() < fin:
        c = (_n8n_leer() or {}).get("code") or {}
        if c.get("valor") and c["valor"] != "PRUEBA" and str(c.get("fecha")) > inicio:
            d = _sistema("/auth/token/create", {"code": c["valor"]})
            tok = _guardar_resp(d)
            print("Token creado ✓" if tok else "No pude canjear → " + json.dumps(d)[:300])
            return tok
        time.sleep(8)
    print("Nadie autorizó a tiempo.")
    return None


if __name__ == "__main__":  # prueba: python motor/aliexpress.py
    print("Llave:", "OK" if APP_KEY and APP_SECRET else "FALTA")
    if os.environ.get("ESPERAR_CODE"):
        # 10 min por defecto: el code dura 3 min y GitHub cobra cada minuto de espera (antes esperaba hasta 45)
        _TOKEN = esperar_code(float(os.environ.get("ESPERAR_MIN") or 10))
    tok = token()
    print("Token:", "OK" if tok else "NO")
    if tok:
        lista, raw = buscar_texto("dish drying mat")
        print("Texto → productos:", len(lista))
        print("   crudo:", json.dumps(raw, ensure_ascii=False)[:700])
        if lista:
            p = lista[0]
            pid = _primero(p, "itemId", "product_id", "productId")
            print("   primero:", pid, _primero(p, "title", "product_title", "subject"), _primero(p, "targetSalePrice", "target_sale_price", "salePrice"))
            det = detalle(pid)
            print("Detalle crudo:", json.dumps(det, ensure_ascii=False)[:600])
            sku = _primero(det, "sku_id")
            for pais in ["MX", "CO", "CL", "EC", "PE", "US", "VE", "AR", "ES"]:
                m, raw = envio(pid, sku, pais)
                print(f"   envío {pais}:", m if m else json.dumps(raw, ensure_ascii=False)[:250])
