"""Emma sociable (22-dic). Los nombres llevan 'usa' para que corran con el mercado de Estados Unidos."""
import json
import time

import pytest

from ventas import zernio_comentarios as zc
from ventas.asistente import Asistente, Catalogo
from ventas.nucleo import Almacen, Productos, Ventas
from ventas.social import MARCA, SPAM, Social


class Sesion:
    def __init__(self, falla=""):
        self.ll, self.falla = [], falla

    def post(self, url, json=None, headers=None, timeout=None):
        self.ll.append((url.split("/api/v1")[1], json))
        mal = self.falla and self.falla in url
        return type("R", (), {"status_code": 403 if mal else 200, "content": b"{}", "json": lambda s: {"error": "no"} if mal else {}})()


@pytest.fixture
def armar(tmp_path, monkeypatch):
    monkeypatch.setenv("MERCADO", "US")
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"productos": [{"titulo": "Rolling Cart", "handle": "cart", "palabra": "CART", "precios": {"buy1": 76.99},
                                            "url": "https://hogariva.shop/products/cart", "beneficios": [{"t": "4 tiers"}]}]}))
    d = tmp_path / "medios" / "r"
    d.mkdir(parents=True)
    (d / "manifiesto.json").write_text(json.dumps({"producto": "Rolling Cart", "publicaciones": {"usa_A": {"id": "P", "id_red": "R"}}}))
    (d / "textos.json").write_text(json.dumps({"link": "https://hogariva.shop/products/cart", "palabra": "CART"}))

    def hacer(*resp, falla="", prisa=8.0):
        cola, prompts, avisos = list(resp), [], []

        def ia(p):
            prompts.append(p)
            r = cola.pop(0) if cola else None
            return r() if callable(r) else r
        s = Sesion(falla)
        v = Ventas(Almacen(), Productos(str(tmp_path / "medios")), zc.InstagramZernio(llave="k", sesion=s),
                   asistente=Asistente(Catalogo(str(f)), llamar_ia=ia, avisar=avisos.append))
        so = Social(v, dormir=lambda x: None, prisa=prisa)
        so.s, so.prompts, so.avisos = s, prompts, avisos
        return so
    return hacer


def com(so, i, t, autor="kim", red="instagram", **c):
    c = {"id": i, "text": t, "postId": "P", "platformPostId": "R", "author": {"id": "u-" + autor, "username": autor, "isOwnAccount": False}, **c}
    ev = {"event": "comment.received", "comment": c, "account": {"id": "ACC", "accountId": "ACC", "platform": red, "username": "hogariva"}}
    return so.comentario(zc.convertir(ev), c)


def test_usa_link_desde_la_cuenta_vieja_ya_recibe_el_dm(armar):
    """El caso exacto de Luis: comentó 'Link' desde @hogariva.shop en un video de @hogariva."""
    so = armar({"respuesta": "Your closet is about to be so happy, check your DMs 👀", "apertura": "That corner needs this cart!", "tipo": "compra"})
    r = com(so, "1", "Link", "hogariva.shop")
    assert r["estado"] == "enviado" and so.s.ll[0][0] == "/inbox/comments/R/1/private-reply"
    m = so.s.ll[0][1]["message"]
    assert m.startswith("That corner needs this cart!") and "/products/cart" in m and "$76.99" in m
    assert so.s.ll[1][1] == {"accountId": "ACC", "message": "Your closet is about to be so happy, check your DMs 👀", "commentId": "1"}
    assert com(so, "9", "Link", "hogariva")["accion"] == "es de la marca"
    assert com(so, "1", "Link", "hogariva.shop")["accion"] == "repetido"


def test_usa_link_llega_aunque_la_ia_falle_o_se_demore(armar):
    so = armar()
    assert com(so, "1", "LINK")["estado"] == "enviado" and "/products/cart" in so.s.ll[0][1]["message"]
    so = armar(lambda: time.sleep(1) or {"respuesta": "tarde"}, prisa=0.05)
    t = time.time()
    assert com(so, "1", "LINK")["estado"] == "enviado" and time.time() - t < 0.8


def test_usa_charla_responde_en_publico_sin_vender(armar):
    so = armar({"respuesta": "Haha the chair of clothes! Is yours winning? 😂", "tipo": "charla", "traduccion": "jaja"})
    r = com(so, "1", "my chair of clothes needs this lol")
    assert r == {"accion": "respuesta pública", "tipo": "charla", "estado": "enviado"}
    assert len(so.s.ll) == 1 and so.s.ll[0][0] == "/inbox/comments/R" and "private-reply" not in so.s.ll[0][0]
    assert so.a.historial("u-kim")[-1] == ("sale", MARCA + "Haha the chair of clothes! Is yours winning? 😂")


def test_usa_no_repite_y_no_publica_links(armar):
    so = armar({"respuesta": "So cozy!", "tipo": "charla"}, {"respuesta": "so cozy", "tipo": "charla"}, {"respuesta": "Blanket weather!"},
               {"respuesta": "go to hogariva.shop", "tipo": "charla"}, {"respuesta": "www.x.com"})
    com(so, "1", "love it", "a")
    assert com(so, "2", "love it", "b")["estado"] == "enviado" and "- So cozy!" in so.prompts[1]
    assert so.s.ll[-1][1]["message"] == "Blanket weather!"
    assert com(so, "3", "love it", "c")["estado"] == "sin texto" and len(so.s.ll) == 2


def test_usa_spam_y_ofensas_se_ignoran(armar):
    so = armar({"respuesta": "-", "tipo": "ofensivo"})
    assert "spam" in com(so, "1", "Send this post to us ❤️", "houstonexplore")["accion"] and so.prompts == []
    assert "ofensivo" in com(so, "2", "you are trash")["accion"] and so.s.ll == []
    for t in ("I will send this to my mom", "sending this to my sister", "I need to tag my husband"):
        assert not SPAM.search(t), t


def test_usa_sigue_el_hilo_pero_no_se_mete_entre_otros(armar):
    so = armar({"respuesta": "What do you keep in yours?", "tipo": "charla"}, {"respuesta": "Snacks first, always", "tipo": "charla"})
    assert "otras personas" in com(so, "5", "right??", "ana", isReply=True, parentCommentId="otro")["accion"]
    com(so, "1", "I want my pantry like this")
    assert com(so, "2", "snacks mostly haha", isReply=True, parentCommentId="1")["estado"] == "enviado"
    assert so.s.ll[-1][1]["commentId"] == "1" and "What do you keep in yours?" in so.prompts[-1]


def test_usa_queja_avisa_a_luis_y_dm_fallido_tambien(armar):
    so = armar({"respuesta": "Oh no, let's fix this", "apertura": "I'm so sorry, what's your order number and email?", "tipo": "queja",
                "traduccion": "nunca llegó"})
    com(so, "1", "never got my order, scam")
    assert "nunca llegó" in so.avisos[0] and any("private-reply" in u for u, _ in so.s.ll)
    so = armar({"respuesta": "sent!", "tipo": "compra"}, falla="private-reply")
    com(so, "1", "LINK")
    assert "no pude mandarle el DM" in so.avisos[0] and len(so.s.ll) == 1  # no dice en público que lo mandó


def dm(so, i, t, seguidor=None, **m):
    return so.mensaje({"event": "message.received", "id": "e" + i, "account": {"accountId": "ACC"},
                       "message": {"id": i, "conversationId": "C", "platform": "instagram", "direction": "incoming", "text": t,
                                   "sender": {"id": "u1", "name": "Kim Lee", "username": "kimmy", "instagramProfile": {"isFollower": seguidor}}, **m}})


def test_usa_dm_charla_con_memoria_y_bienvenida_una_vez(armar):
    so = armar({"respuesta": "Hey Kim! How's the kitchen chaos?", "tipo": "charla", "mostrar_producto": False},
               {"respuesta": "Twins?! You deserve a medal", "tipo": "charla", "mostrar_producto": False})
    assert dm(so, "1", "hi! how are you", True)["estado"] == "ok"
    assert [u for u, _ in so.s.ll] == ["/inbox/conversations/C/typing", "/inbox/conversations/C/messages"]
    assert so.s.ll[1][1]["message"] == "Hey Kim! How's the kitchen chaos?"  # sin tarjeta de venta
    assert "She follows us" in so.prompts[0]
    dm(so, "2", "messy, I have twins and I need a nap", True)
    assert "How's the kitchen chaos?" in so.prompts[1] and "She follows us" not in so.prompts[1] and "do NOT greet" in so.prompts[1]
    assert "/products/" not in so.s.ll[-1][1]["message"]
    assert dm(so, "2", "x")["accion"] == "repetido"


def test_usa_dm_junta_mensajes_seguidos(armar):
    so = armar({"respuesta": "Got it", "tipo": "charla"})
    so.dormir = lambda x: so.a.mensaje("u1", "entra", "and another thing")
    assert "siguió escribiendo" in dm(so, "1", "hello")["accion"] and so.s.ll == []
    so.dormir = lambda x: None
    dm(so, "2", "are you there?")
    assert "hello\nand another thing\nare you there?" in so.prompts[0]


def test_usa_dm_ignora_los_propios_y_spam_y_escala(armar):
    so = armar({"respuesta": "-", "tipo": "spam"}, {"respuesta": "Order number?", "tipo": "pedido", "escalar": True, "motivo": "pedido"})
    assert dm(so, "0", "hi", direction="outgoing")["accion"].startswith("no es")
    assert "spam" in dm(so, "1", "promote your page $20")["accion"] and not any("messages" in u for u, _ in so.s.ll)
    assert dm(so, "2", "where is my order")["escalar"] and "te necesita" in so.avisos[-1]
    assert dm(so, "3", "hello?")["accion"] == "lo atiende Luis"


def test_usa_webhook_contesta_rapido_en_segundo_plano(monkeypatch, tmp_path):
    import hashlib
    import hmac
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MERCADO", "US")
    monkeypatch.setenv("ZERNIO_KEY", "k")
    monkeypatch.setenv("ZERNIO_WEBHOOK_SECRET", "sec")
    monkeypatch.delenv("DOMINIO", raising=False)
    import ventas.app as va
    vistos = []
    monkeypatch.setattr(Social, "comentario", lambda s, v, c: time.sleep(0.3) or vistos.append(("c", c["text"])) or {})
    monkeypatch.setattr(Social, "mensaje", lambda s, e: vistos.append(("m", e["message"]["text"])) or {})
    c = TestClient(va.crear_app(Ventas(Almacen(), Productos(None), None, asistente=Asistente(None, llamar_ia=lambda p: None))))

    def manda(ev):
        b = json.dumps(ev).encode()
        return c.post("/zernio/webhook", content=b, headers={"x-zernio-signature": hmac.new(b"sec", b, hashlib.sha256).hexdigest()}).json()
    t = time.time()
    assert manda({"event": "comment.received", "account": {"platform": "instagram"}, "comment": {"id": "1", "text": "hi"}})["hecho"] == "atendiendo comentario"
    assert time.time() - t < 0.25
    assert manda({"event": "message.received", "message": {"text": "yo"}})["hecho"] == "atendiendo mensaje"
    time.sleep(0.5)
    assert sorted(vistos) == [("c", "hi"), ("m", "yo")]


def test_usa_ia_rapida_gana_la_primera_que_contesta(monkeypatch):
    from ventas import asistente as an
    monkeypatch.setenv("GROQ_KEY", "g")
    monkeypatch.setenv("GEMINI_KEY", "m")

    def post(url, timeout=None, headers=None, json=None):
        if "groq" in url:
            if json["model"] == an.GROQ[0]:
                time.sleep(1)
            return type("R", (), {"status_code": 429, "text": "rate limit", "json": lambda s: {}})()
        return type("R", (), {"status_code": 200, "json": lambda s: {"candidates": [{"content": {"parts": [{"text": '{"respuesta": "hey"}'}]}}]}})()
    monkeypatch.setattr(an.requests, "post", post)
    t = time.time()
    assert an.ia_rapida("x")["respuesta"] == "hey" and time.time() - t < 0.8
    monkeypatch.setenv("GEMINI_KEY", "")
    assert an.ia_rapida("x") is None and "429" in an.FALLAS[an.GROQ[1]]


def test_usa_sin_ia_saluda_variado_sin_usuario_y_avisa_una_vez(armar):
    so = armar()
    so.veloz = lambda p, l: None
    com(so, "1", "LINK", "hogariva.shop")
    com(so, "2", "LINK", "otra")
    m = so.s.ll[0][1]["message"]
    assert "Hi hogariva.shop" not in m and "Hey hogariva.shop" not in m and "/products/cart" in m
    assert len([a for a in so.avisos if "IA gratis" in a]) == 1


def test_usa_fecha_real_de_llegada():
    """22-dic: dijo que llegaba antes de Navidad con 6 días hábiles."""
    import datetime as dt
    from ventas.asistente import llegada
    t = llegada("Ships from a US warehouse · Estimated delivery: 6 business days or less.", dt.date(2026, 12, 22))
    assert "Thursday, December 31" in t and llegada("soon") == ""


def test_usa_suena_natural_y_no_ofrece_lo_que_ya_manda(armar):
    from ventas.asistente import _natural, _sin_oferta
    assert _natural("Totally get it—trust matters.") == "Totally get it, trust matters."
    assert _sin_oferta("Buy 2 saves the most. Want me to drop the product link so you can order? 👇") == "Buy 2 saves the most."
    assert _sin_oferta("¿Te gustaría que te envíe el enlace?") == "¿Te gustaría que te envíe el enlace?"  # nunca queda vacío
    so = armar({"respuesta": "Twins, wow! It fits a corner.", "mostrar_producto": True, "tipo": "venta"})
    dm(so, "1", "I have twins, the cart?")
    ms = [j["message"] for u, j in so.s.ll if u.endswith("/messages")]
    assert ms[0] == "Twins, wow! It fits a corner." and "/products/cart" in ms[1] and len(ms) == 2
    assert "- Rolling Cart: 4 tiers ($76.99)" in so.prompts[0] and "TODAY:" in so.prompts[0]


def test_usa_la_cuenta_de_prueba_no_queda_en_pausa(armar):
    so = armar({"respuesta": "Your order number?", "tipo": "pedido", "escalar": True}, {"respuesta": "hey", "tipo": "charla"})
    s = {"id": "u9", "username": "hogariva.shop"}
    dm(so, "1", "where is my order", sender=s)
    assert dm(so, "2", "hi", sender=s)["estado"] == "ok"


def test_usa_cierra_solo_cuando_ella_esta_lista(armar):
    """22-dic (Luis): a la gente no le gusta que le vendan; "¿dónde están ubicados?" es interés: se responde eso primero."""
    so = armar({"respuesta": "We're online only.", "etapa": "interesada", "tipo": "venta", "mostrar_producto": False},
               {"respuesta": "Cute, right? Want me to drop the link for it?", "etapa": "curiosa", "tipo": "venta", "mostrar_producto": True},
               {"respuesta": "It takes a minute", "etapa": "lista", "tipo": "venta", "mostrar_producto": False})
    ms = lambda: [j["message"] for u, j in so.s.ll if u.endswith("/messages")]
    dm(so, "1", "that cart, where are you located?")
    assert ms() == ["We're online only."]
    for x in ("small team in Colombia", "Never dodge that question", "BUYING SIGNALS", "no physical shop"):
        assert x in so.prompts[0]
    dm(so, "2", "the cart looks cute")
    assert ms()[1:] == ["Cute, right?"]  # curiosa: sin tarjeta aunque la IA la pida
    dm(so, "3", "ok I want the cart")
    assert len(ms()) == 4 and "/products/cart" in ms()[-1]


def test_usa_emma_usa_lo_aprendido_y_marca_las_pruebas(armar):
    from ventas import aprender
    so = armar({"respuesta": "Hey", "tipo": "charla", "etapa": "charla"}, {"respuesta": "Ha", "tipo": "charla"})
    aprender.guardar(so.a, [{"cuando": "she jokes", "hacer": "joke back", "es": "Seguirle el chiste", "conversaciones": [1, 2]}], 2)
    dm(so, "1", "lol", sender={"id": "u9", "username": "hogariva.shop"})
    com(so, "2", "haha same")
    assert all("When she jokes: joke back" in p for p in so.prompts)
    assert so.a.db.execute("SELECT usuario FROM de_prueba").fetchall() == [("u9",)]
    assert so.a.db.execute("SELECT etapa FROM etapas").fetchall() == [("charla",)]


def test_usa_lo_privado_nunca_sale_en_un_comentario(armar):
    """22-dic: en la prueba real contestó en público "Do your twins have one?" y lo de los gemelos se lo dijeron por DM."""
    so = armar({"respuesta": "Oh no", "tipo": "charla"}, {"respuesta": "Ha, same", "tipo": "charla"}, {"respuesta": "Yes", "tipo": "charla"})
    dm(so, "1", "my dad is in the hospital and I have twins", sender={"id": "u-kim", "username": "kim"})
    com(so, "2", "love this closet")
    assert "hospital" not in so.prompts[1] and "twins" not in so.prompts[1]
    com(so, "3", "me again")
    assert "love this closet" in so.prompts[2]  # lo público sí lo recuerda


def test_usa_links_con_marca_y_leads_con_su_via(armar):
    """22-dic (Luis): saber de dónde viene cada lead y cada compra."""
    from ventas.nucleo import medible
    assert medible("Here: https://hogariva.shop/products/cart?x=1.", "facebook") == "Here: https://hogariva.shop/products/cart?utm_source=emma-fb."
    assert medible("See https://hogariva.shop 😊", "instagram") == "See https://hogariva.shop?utm_source=emma-ig 😊"
    assert medible("contacto@hogariva.shop https://otra.com/a", "instagram") == "contacto@hogariva.shop https://otra.com/a"
    so = armar()
    com(so, "1", "LINK")
    m = so.a.marca("u-kim")
    assert len(m) == 9 and f"https://hogariva.shop/products/cart?utm_source=emma-ig&utm_campaign={m}" in so.s.ll[0][1]["message"]
    assert so.a.marca("u-kim") == m != so.a.marca("u-otra") and so.a.marca("") == ""
    so.a.contacto("u9", "facebook", "Ana")
    so.a.mensaje("solo-comento", "entra", "cute!")
    ps = {p["usuario"]: p for p in so.a.personas()}
    assert set(ps) == {"u-kim", "u9"} and ps["u-kim"]["estado"] == "pidió el link" and ps["u-kim"]["red"] == "instagram"
    assert ps["u-kim"]["enviado"] and ps["u-kim"]["marcas"] == [m] and not ps["u-kim"]["fallo"]
    assert ps["u9"]["red"] == "facebook" and ps["u9"]["estado"] == "conversando"
    so.a.contacto("dm-kim", "instagram", "Kim")  # la misma clienta, con el número de sus mensajes privados
    m2 = so.a.marca("dm-kim")
    kim = [p for p in so.a.personas() if p["nombre"].lower() == "kim"]
    assert len(kim) == 1 and set(kim[0]["marcas"]) == {m, m2} and kim[0]["enviado"] and kim[0]["estado"] == "pidió el link"
    mal = armar(falla="private-reply")
    com(mal, "1", "LINK")
    assert mal.a.personas()[0]["fallo"] and not mal.a.personas()[0]["enviado"]
    so.a.mensaje("u9", "entra", "do you ship to Texas?")  # escribió y aún no tiene link: igual se sabe qué la frena
    assert next(p for p in so.a.personas() if p["usuario"] == "u9")["tema"] == "ship"
    so.a.pasar_a_persona("u9", "queja")
    assert next(p for p in so.a.personas() if p["usuario"] == "u9")["estado"] == "espera tu respuesta"


def test_usa_dos_tipos_de_persona_la_lista_y_la_que_duda():
    """22-dic (Luis): el link le dice a la página qué la frena."""
    from ventas.nucleo import medible, tema_de
    casos = {"is this legit?": "trust", "where are you located?": "trust", "can I return it if I hate it": "returns", "will it fit a 12 inch gap?": "size",
             "how long is it?": "size", "how long does it take to get here": "ship", "do you ship to Texas?": "ship", "how much is it": "price", "too expensive": "price",
             "is it safe to order here?": "trust", "can't afford it": "price", "is it real wood?": "", "love this!": ""}
    assert {t: tema_de([t]) for t in casos} == casos
    assert tema_de(["do you ship to Texas?", "ok I want it"], lista=True) == "ship" and tema_de(["I want it"], lista=True) == "ready"
    assert medible("https://hogariva.shop/products/cart", "instagram", "p1", "size").endswith("?utm_source=emma-ig&utm_campaign=p1&utm_content=size")


def test_usa_el_tema_llega_en_el_link_y_al_panel(armar):
    so = armar()
    com(so, "1", "LINK")
    assert "&utm_content=ready" in so.s.ll[0][1]["message"] and so.a.personas()[0]["tema"] == "ready"
    so = armar({"respuesta": "Yes, we ship to Texas", "etapa": "interesada", "mostrar_producto": True, "tipo": "venta"})
    dm(so, "1", "CART do you ship to Texas?")
    links = [c["message"] for _, c in so.s.ll if "/products/cart?" in str(c.get("message"))]
    assert links and "&utm_content=ship" in links[0] and so.a.personas()[0]["tema"] == "ship"
