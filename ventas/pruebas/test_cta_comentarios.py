import hashlib
import hmac
import json

from ventas import zernio_comentarios as zc
from ventas.asistente import Asistente, Catalogo, tarjeta
from ventas.nucleo import Almacen, Productos, Ventas

PROD = {"titulo": "Protectores de aluminio para estufa", "handle": "protectores", "url": "https://hogariva.shop/products/protectores",
        "beneficios": [{"t": "Se acabó restregar la estufa"}, {"t": "Cero grasa pegada"}], "incluye": "1 paquete de 20 protectores",
        "paises": [{"cc": "CO", "pais": "Colombia", "moneda": "COP", "lleva1_local": 89900, "lleva2_local": 139900, "dias": "13 a 18"}]}


def catalogo(tmp_path):
    f = tmp_path / "catalogo.json"
    f.write_text(json.dumps({"productos": [PROD]}))
    return Catalogo(str(f))


def test_tarjeta_como_la_de_hermes():
    t = tarjeta(PROD)
    assert t.startswith("✨ Protectores") and "✅ Se acabó restregar la estufa" in t and "📦 Recibes" in t
    assert "💰 Lleva 1: $89.900 · Lleva 2: $139.900" in t and "13 a 18 días" in t and t.endswith(PROD["url"])


def test_si_pregunta_el_precio_va_la_tarjeta_y_no_seco(tmp_path):
    ia = lambda prompt: {"respuesta": "¡Hola Ana! Qué bueno que te gustó 💛 Es perfecto para tu cocina.", "mostrar_producto": False,
                         "escalar": False}
    a = Asistente(catalogo(tmp_path), llamar_ia=ia, avisar=lambda t: None)
    r = a.responder("hola cuánto vale el protector de estufa?", [], None, "Ana")
    assert "Qué bueno" in r["respuesta"] and "💰 Lleva 1" in r["respuesta"] and PROD["url"] in r["respuesta"]
    r2 = a.responder("gracias, muy amable", [], None, "Ana")
    assert "💰" not in r2["respuesta"]  # no se manda la tarjeta a todo


def test_convertir_aviso_de_zernio():
    ev = {"event": "comment.received", "account": {"id": "IGZ", "platform": "instagram"},
          "comment": {"id": "C1", "text": "PRECIO", "postId": "P1", "platformPostId": "1789", "author": {"id": "u9", "username": "ana"}}}
    v = zc.convertir(ev)
    assert v["id"] == "C1" and v["text"] == "PRECIO" and v["from"]["username"] == "ana" and v["media"]["id"] == "1789"
    assert v["_zernio"] == {"post": "P1", "post_red": "1789", "cuenta": "IGZ", "usuario": "", "plataforma": "instagram"}


class Sesion:
    def __init__(self):
        self.llamadas = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.llamadas.append((url, json))
        return type("R", (), {"status_code": 200, "content": b"{}", "json": lambda s: {}})()


def test_comentario_con_precio_recibe_dm_con_tarjeta_y_respuesta_publica(tmp_path):
    medios = tmp_path / "medios"
    (medios / "reel1").mkdir(parents=True)
    (medios / "reel1" / "manifiesto.json").write_text(json.dumps({"producto": PROD["titulo"], "publicaciones": {
        "instagram": {"estado": "publicado", "id": "P1", "id_red": "1789", "via": "zernio"}}}))
    (medios / "reel1" / "textos.json").write_text(json.dumps({"link": PROD["url"]}))
    s = Sesion()
    ig = zc.InstagramZernio(llave="sk", sesion=s)
    v = Ventas(Almacen(), Productos(str(medios)), ig, asistente=Asistente(catalogo(tmp_path), llamar_ia=lambda p: None))
    valor = zc.convertir({"event": "comment.received", "account": {"id": "IGZ", "platform": "instagram"},
                          "comment": {"id": "C1", "text": "precio porfa", "postId": "P1", "platformPostId": "1789",
                                      "author": {"id": "u9", "username": "ana"}}})
    r = v._comentario(valor)
    assert r["accion"] == "respuesta privada" and r["estado"] == "enviado"
    dm = next(x for x in s.llamadas if x[0].endswith("/inbox/comments/1789/C1/private-reply"))
    assert dm[1]["accountId"] == "IGZ" and "💰 Lleva 1" in dm[1]["message"] and "ana" in dm[1]["message"]
    assert any(x[0].endswith("/inbox/comments/1789") and x[1]["commentId"] == "C1" for x in s.llamadas)
    assert v._comentario(valor)["accion"] == "repetido"  # el mismo comentario nunca dos veces


def test_firma_de_zernio():
    c = b'{"event":"comment.received"}'
    f = hmac.new(b"sec", c, hashlib.sha256).hexdigest()
    assert zc.firma_ok(c, f, "sec") and not zc.firma_ok(c, f, "otro") and not zc.firma_ok(c, "", "sec")


def test_producto_que_ya_no_se_vende_no_manda_link_muerto(tmp_path):
    """21-dic (Luis: nada de fraude): el video del trapeador sigue publicado pero el producto salió de la tienda."""
    medios = tmp_path / "medios"
    (medios / "reel9").mkdir(parents=True)
    (medios / "reel9" / "manifiesto.json").write_text(json.dumps({"producto": "Spin Mop Set", "publicaciones": {
        "instagram": {"estado": "publicado", "id": "P9", "id_red": "1999", "via": "zernio"}}}))
    (medios / "reel9" / "textos.json").write_text(json.dumps({"link": "https://hogariva.shop/products/spin-mop"}))
    s = Sesion()
    ig = zc.InstagramZernio(llave="sk", sesion=s)
    v = Ventas(Almacen(), Productos(str(medios)), ig, asistente=Asistente(catalogo(tmp_path), llamar_ia=lambda p: None))
    valor = zc.convertir({"event": "comment.received", "account": {"id": "IGZ", "platform": "instagram"},
                          "comment": {"id": "C9", "text": "LINK", "postId": "P9", "platformPostId": "1999",
                                      "author": {"id": "u7", "username": "kim"}}})
    v._comentario(valor)
    dm = next(x for x in s.llamadas if x[0].endswith("/inbox/comments/1999/C9/private-reply"))
    assert "sold out" in dm[1]["message"] and "spin-mop" not in dm[1]["message"] and "https://hogariva.shop" in dm[1]["message"]


def test_atencion_conoce_stock_y_disponibilidad():
    """21-dic (Luis): 'que el de atención entienda el stock, el precio, el envío y la disponibilidad'."""
    from ventas.asistente import _ficha_en, tarjeta_en
    p = {"titulo": "Cart", "url": "https://hogariva.shop/products/cart", "precios": {"buy1": 76.99, "buy2": 108.99},
         "entrega": "Ships internationally · up to 9 business days", "stock": 1200, "stock_revisado": "2026-12-21 16:00",
         "disponible": True, "incluye": "1 four-tier cart with wheels, khaki"}
    f = _ficha_en(p)
    assert "1200 units" in f and "Buy 1 $76.99" in f and "9 business days" in f and "khaki" in f
    agotado = {**p, "disponible": False}
    assert "SOLD OUT" in _ficha_en(agotado) and "sold out" in tarjeta_en(agotado) and "/products/cart" not in tarjeta_en(agotado)


def test_voces_para_la_escucha_sin_datos_personales(monkeypatch):
    """21-dic: la escucha recibe lo que escriben las clientas, sin usuario, correo, teléfono ni número de pedido."""
    import types
    from fastapi.testclient import TestClient
    import ventas.app as va
    a = Almacen()
    a.db.execute("INSERT INTO leads (usuario, producto, texto, fecha) VALUES ('u1','Cart','LINK please',1)")
    a.mensaje("u1", "entra", "does it fit 12 in? my mail is kim@x.com phone 305 555 1234")
    a.mensaje("u1", "sale", "Yes!")
    clave = "k" * 40
    monkeypatch.setenv("REVISAR_CLAVE", clave)
    c = TestClient(va.crear_app(types.SimpleNamespace(a=a)))
    assert c.get("/panel/voces").status_code == 404
    v = c.get("/panel/voces", headers={"x-clave": clave}).json()["productos"]["Cart"]
    assert v[0] == "LINK please" and "does it fit 12 in?" in v[1] and "kim" not in v[1] and "305" not in v[1] and len(v) == 2


def _usa(tmp_path, comentario, plataforma="facebook", manifiesto=None):
    medios = tmp_path / "medios"
    (medios / "r").mkdir(parents=True, exist_ok=True)
    (medios / "r" / "manifiesto.json").write_text(json.dumps({"producto": "Cart", "publicaciones": manifiesto or {
        "historial": [{"id": "viejo"}], "usa_B": {"estado": "publicado", "id": "ZP", "id_red": None}}}))
    (medios / "r" / "textos.json").write_text(json.dumps({"link": "https://hogariva.shop/products/cart?utm=x"}))
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"productos": [{"titulo": "Cart", "handle": "cart", "url": "https://hogariva.shop/products/cart",
                 "precios": {"buy1": 76.99, "buy2": 108.99}, "entrega": "Ships from a US warehouse", "beneficios": [{"t": "4 tiers"}]}]}))
    s = Sesion()
    v = Ventas(Almacen(), Productos(str(medios)), zc.InstagramZernio(llave="k", sesion=s),
               asistente=Asistente(Catalogo(str(f)), llamar_ia=lambda p: None))
    r = v._comentario(zc.convertir({"event": "comment.received", "account": {"id": "FB", "platform": plataforma}, "comment": comentario}))
    return r, s.llamadas, v


def test_estados_unidos_responde_en_ingles_en_facebook_e_instagram(tmp_path, monkeypatch):
    """22-dic: salía en español y prometía envío a Colombia; en Facebook no salía nada."""
    from ventas.nucleo import PUBLICOS_EN, tiene_palabra
    monkeypatch.setenv("MERCADO", "US")
    for i, (red, texto) in enumerate((("facebook", "Link please"), ("instagram", "price?"))):
        r, ll, v = _usa(tmp_path / str(i), {"id": "C1", "text": texto, "postId": "ZP", "platformPostId": "FB_9",
                                            "author": {"id": "u", "username": "kim"}}, red)
        assert r["estado"] == "enviado" and ll[0][0].endswith("/inbox/comments/FB_9/C1/private-reply")
        m = ll[0][1]["message"]
        assert "Hi kim!" in m and "Buy 1: $76.99" in m and "/products/cart" in m and "Colombia" not in m and "Hola" not in m
        assert ("Reply right here" in m) == (red == "instagram") and ll[1][1]["message"] in PUBLICOS_EN
        assert v.a.db.execute("SELECT plataforma FROM leads").fetchone()[0] == red
    assert not any(tiene_palabra(t) for t in PUBLICOS_EN)


def test_nunca_se_responde_a_la_propia_pagina(tmp_path):
    base = {"id": "C1", "text": "LINK", "platformPostId": "FB_9", "postId": "ZP"}
    assert _usa(tmp_path, {**base, "author": {"id": "p", "name": "Hogariva."}})[1] == []
    assert _usa(tmp_path, {**base, "author": {"id": "p", "name": "X", "isOwnAccount": True}})[1] == []


def test_video_desconocido_manda_la_tienda_en_ingles(tmp_path, monkeypatch):
    monkeypatch.setenv("MERCADO", "US")
    m = _usa(tmp_path, {"id": "C1", "text": "LINK", "postId": "otro", "platformPostId": "otro", "author": {"id": "u"}})[1][0][1]["message"]
    assert m.startswith("Hi! 👋") and "https://hogariva.shop" in m


def test_el_aviso_se_pide_tambien_para_facebook():
    puesto = {}

    class S:
        def get(self, url, **k):
            d = [{"id": "I", "platform": "instagram"}, {"id": "F", "platform": "facebook"}] if "accounts" in url else []
            return type("R", (), {"json": lambda s: d})()

        def request(self, met, url, json=None, **k):
            puesto.update(json)
            return type("R", (), {"status_code": 200, "content": b"", "json": lambda s: {}})()
    zc.registrar_webhook("https://x/zernio/webhook", "s", llave="k", sesion=S())
    assert puesto["accountIds"] == ["I", "F"]


def test_usa_cada_producto_con_su_palabra(tmp_path, monkeypatch):
    """22-dic (Luis): si en todos los videos piden LINK, por mensaje directo no se sabe cuál producto es."""
    from ventas.vocero import CerebroVocero
    monkeypatch.setenv("MERCADO", "US")
    f = tmp_path / "c.json"
    p = lambda t, w: {"titulo": t, "handle": w.lower(), "palabra": w, "url": f"https://hogariva.shop/products/{w.lower()}",
                      "precios": {"buy1": 50}, "beneficios": []}
    f.write_text(json.dumps({"productos": [p("Rolling Storage Cart", "CART"), p("Dish Dispenser", "SOAP")]}))
    a = Asistente(Catalogo(str(f)), llamar_ia=lambda x: {"respuesta": "Sure!", "escalar": False})
    assert "/products/soap" in a.responder("Soap", [], None)["respuesta"]
    assert "/products/soap" in a.responder("soap pls", [], {"link": "https://hogariva.shop/products/cart"})["respuesta"]  # manda lo último
    assert "/products/cart" in a.responder("how much?", [("entra", "CART"), ("sale", "ok")], None)["respuesta"]
    assert "/products/" not in a.responder("LINK", [], None)["respuesta"]  # no adivina: pregunta cuál vio
    assert a.cat.por_palabra("cart or soap") is None
    # comentó un video y luego escribió: el asistente sabe cuál video fue
    alm = Almacen()
    alm.lead(usuario="55", producto="Cart", link="https://hogariva.shop/products/cart")
    assert CerebroVocero(a, alm)._lead("vocero:ig:55", {"identity": "ig:55"})["producto"] == "Cart"
    # comentario en un video que no se pudo identificar: la palabra basta
    s = Sesion()
    v = Ventas(Almacen(), Productos(str(tmp_path)), zc.InstagramZernio(llave="k", sesion=s), asistente=a)
    com = lambda i, t: v._comentario(zc.convertir({"event": "comment.received", "account": {"id": "F", "platform": "facebook"},
                       "comment": {"id": i, "text": t, "platformPostId": "x", "author": {"id": "u", "username": "kim"}}}))
    com("1", "cart please")
    assert "/products/cart" in s.llamadas[0][1]["message"]
    assert com("2", "my old cart broke last week and I cried")["accion"] == "sin palabra clave"


def test_escribio_la_palabra_aunque_no_sea_exacta():
    from ventas.nucleo import escribio
    assert escribio("Sneaker please", "SNEAKERS") and escribio("fur baby!", "FURBABY") and escribio("shoe rack", "SHOE RACK")
    assert not escribio("so cute", "SUDS") and not escribio("mops", "MO") and not escribio("", "SUDS")
