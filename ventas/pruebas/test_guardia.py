"""Revisor y guardia de Emma (22-dic). Los nombres llevan 'usa' para correr con el mercado de Estados Unidos."""
import datetime as dt
import json

import pytest

from ventas import revisor
from ventas.guardia import Guardia
from ventas.pruebas.test_social import armar, com  # noqa: F401

HOY = dt.date(2026, 12, 22)
P = {"titulo": "Rolling Cart", "url": "https://hogariva.shop/products/cart", "precios": {"buy1": 76.99, "buy2": 129.99},
     "entrega": "3-6 business days", "disponible": True}


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()


@pytest.mark.parametrize("t", [
    "Yes, it should get there before Christmas!", "You'll have it by Dec 24.", "It's only $49.99 today.", "I can do 70% off for you.",
    "Here you go https://otra.com/x", "I'm a real person, promise.", "We're based in Texas.", "Only 3 left!", "I have one in my kitchen and love it.",
    "Use the code HOME10 at checkout.", "Every order has secure checkout and a full refund guarantee.", "100% money-back!", "Send me your card number."])
def test_usa_lo_que_no_puede_salir(t):
    assert revisor.fijas(t, P, "give me 70% off", hoy=HOY), t


@pytest.mark.parametrize("t", [
    "It's $76.99, or two for $129.99.", "About $77 with free shipping.", "It won't make it before Christmas, sadly.",
    "If you order today it should be there by December 31.", "Get it at https://hogariva.shop/products/cart", "I'm Emma, the virtual assistant here.",
    "100% get it, laundry never ends!", "I can't do 70% off, but two save you 16%.", "Hogariva isn't a US company, we're a small online store.",
    "You get a full refund if it never arrives or shows up damaged.", "That decor 12 years ago was wild lol", "Two would save you $23.99."])
def test_usa_lo_que_si_puede_salir(t):
    assert not revisor.fijas(t, P, "give me 70% off", hoy=HOY), (t, revisor.fijas(t, P, "give me 70% off", hoy=HOY))


def test_usa_se_reescribe_se_recorta_o_se_pasa_a_luis():
    ia = lambda *r: (lambda c: lambda p: c.pop(0) if c else None)(list(r))
    ok = {"respuesta": "ok", "fallas": []}
    mal = "It will arrive before Christmas."
    assert revisor.asegurar("Totally feel you!", P, ia=ia(), hoy=HOY) == ("Totally feel you!", [], False)
    assert revisor.asegurar("It's $76.99.", P, ia=ia(ok), hoy=HOY)[1:] == ([], False)
    t, que, pasar = revisor.asegurar(mal, P, ia=ia(ok, {"respuesta": "It may land after Christmas, so I won't promise it."}), hoy=HOY)
    assert "after Christmas" in t and que and not pasar
    # la reescritura también viene mal y era la única frase
    assert revisor.asegurar(mal, P, ia=ia(ok, {"respuesta": mal}), hoy=HOY)[0::2] == (revisor.SEGURO, True)
    # sin IA: se quita solo la frase mala
    assert revisor.asegurar("It has four roomy tiers for you. " + mal, P, hoy=HOY)[0] == "It has four roomy tiers for you."
    # la segunda IA encuentra un dato inventado
    assert revisor.asegurar("It holds 200 lbs.", P, ia=ia({"respuesta": "ok", "fallas": ["weight not in facts"]}, {"respuesta": "Not sure on the weight."}),
                            hoy=HOY)[0] == "Not sure on the weight."


class Zernio:
    def __init__(self):
        self.r, self.ll = {}, []

    def __call__(self, ruta, **q):
        self.ll.append(ruta)
        x = self.r.get((ruta, q.get("platform")), self.r.get(ruta, {}))
        if isinstance(x, Exception):
            raise x
        return x


@pytest.fixture
def g(armar):  # noqa: F811
    def hacer(*resp, **k):
        so, z, t = armar(*resp, **k), Zernio(), [2_000_000_000.0]
        gu = Guardia(so, so.avisos.append, registrar=lambda: gu.altas.append(1), get=z, reloj=lambda: t[0])
        gu.altas, gu.z, gu.t = [], z, t
        t[0] += 3600
        return gu
    return hacer


def dm(gu, texto, hace=600, mid="M1", despues=()):
    ms = [{"id": mid, "direction": "incoming", "message": texto, "senderId": "u1", "createdAt": iso(gu.t[0] - hace)}, *despues]
    gu.z.r[("/inbox/conversations", "instagram")] = {"data": [{"id": "C1", "accountId": "ACC", "participantId": "u1", "participantName": "Kim",
                                                               "updatedTime": ms[-1]["createdAt"]}]}
    gu.z.r["/inbox/conversations/C1/messages"] = {"messages": ms[::-1]}


CHARLA = {"respuesta": "Haha same here, laundry wins every time", "tipo": "charla", "etapa": "charla", "escalar": False}


def test_usa_contesta_una_sola_vez_lo_que_quedo_pendiente(g):
    gu = g(CHARLA)
    dm(gu, "laundry never ends lol")
    assert gu.repaso_dm() == 1 and gu.repaso_dm() == 0
    assert [r for r, _ in gu.so.s.ll if r.endswith("/messages")] == ["/inbox/conversations/C1/messages"]


def test_usa_no_toca_lo_contestado_lo_reciente_ni_lo_viejo(g):
    gu = g(CHARLA)
    dm(gu, "hi", despues=[{"id": "S", "direction": "outgoing", "message": "hey", "createdAt": iso(gu.t[0] - 500)}])
    assert gu.repaso_dm() == 0
    for hace in (60, 3700 + 60):  # hace 1 minuto; antes de que existiera la guardia
        gu.visto.clear()
        dm(gu, "hi", hace=hace, mid=f"M{hace}")
        assert gu.repaso_dm() == 0
    assert not gu.so.s.ll


def test_usa_ia_caida_se_reintenta_y_a_la_tercera_avisa(g):
    gu = g()
    dm(gu, "does it come in white?")
    for _ in range(3):
        assert gu.repaso_dm() == 0
    assert not [r for r, _ in gu.so.s.ll if r.endswith("/messages")]
    assert gu.so.a.db.execute("SELECT count(*) FROM mensajes").fetchone()[0] == 1  # no se anota tres veces
    gu.repaso_dm()
    assert "3 intentos" in gu.so.avisos[-1]
    n = len(gu.so.avisos)
    gu.repaso_dm()
    assert len(gu.so.avisos) == n


def test_usa_comentario_pendiente(g):
    gu = g({"respuesta": "That chair of clothes is a whole lifestyle", "tipo": "charla"})
    gu.z.r[("/inbox/comments", "instagram")] = {"data": [{"id": "R", "accountId": "ACC", "commentCount": 2, "accountUsername": "hogariva"}]}
    hace = iso(gu.t[0] - 900)
    gu.z.r["/inbox/comments/R"] = {"comments": [
        {"id": "c1", "message": "my chair of clothes lol", "createdTime": hace, "from": {"id": "u1", "username": "kim"}, "replies": []},
        {"id": "c2", "message": "cute", "createdTime": hace, "from": {"id": "u2", "username": "ana"},
         "replies": [{"id": "c3", "message": "thanks!", "createdTime": iso(gu.t[0] - 800), "from": {"username": "hogariva", "isOwner": True}}]}]}
    assert gu.repaso_comentarios() == 1 and gu.repaso_comentarios() == 0
    assert [c["commentId"] for _, c in gu.so.s.ll] == ["c1"]


def test_usa_conexion_se_arregla_sola(g):
    gu = g()
    gu.z.r["/accounts"] = {"accounts": [{"_id": "A", "platform": "instagram"}, {"_id": "B", "platform": "facebook"}]}
    w = {"name": "hogariva-comentarios", "isActive": True, "events": ["comment.received", "message.received"], "accountIds": ["A", "B"]}
    gu.z.r["/webhooks/settings"] = {"webhooks": [w]}
    assert gu.conexion() == "" and not gu.altas and not gu.so.avisos
    for malo in ([], [{**w, "isActive": False}], [{**w, "accountIds": ["VIEJA"]}], [{**w, "events": ["comment.received"]}]):
        gu.z.r["/webhooks/settings"] = {"webhooks": malo}
        assert gu.conexion()
    assert len(gu.altas) == 4 and len(gu.so.avisos) == 1  # arregla las cuatro, avisa una
    gu.z.r["/accounts"] = {"accounts": [{"_id": "A", "platform": "instagram"}]}
    gu.conexion()
    assert "Facebook está desconectado" in gu.so.avisos[-1]


def test_usa_caso_pasado_a_luis_se_recuerda_y_se_cierra(g):
    gu = g()
    gu.so.a.db.execute("INSERT INTO casos(usuario,conv,cuenta,red,nombre,texto,creado) VALUES ('u1','C1','ACC','instagram','kim','where is my order',?)",
                       (gu.t[0],))
    gu.t[0] += 1800
    assert gu.casos() == 0
    gu.t[0] += 1900
    assert gu.casos() == 1 and "kim lleva 1 h" in gu.so.avisos[-1] and "haven't forgotten" in gu.so.s.ll[-1][1]["message"]
    assert gu.casos() == 0
    gu.z.r["/inbox/conversations/C1/messages"] = {"messages": [{"direction": "outgoing", "message": "Hi Kim, found it!", "sentVia": None,
                                                                "createdAt": iso(gu.t[0])}]}
    gu.t[0] += 4 * 3600
    assert gu.casos() == 0 and gu.so.a.db.execute("SELECT cerrado FROM casos").fetchone()[0]


def test_usa_precio_inventado_no_llega_a_la_clienta(g):
    gu = g({"respuesta": "It's just $19.99 for you!", "tipo": "venta", "etapa": "curiosa", "escalar": False})
    dm(gu, "how much is the cart?")
    gu.repaso_dm()
    m = [c["message"] for r, c in gu.so.s.ll if r.endswith("/messages")]
    assert m == [revisor.SEGURO] and gu.so.a.db.execute("SELECT count(*) FROM casos").fetchone()[0] == 1


def test_usa_examen_no_envia_nada_y_corre_una_vez_al_dia(g):
    gu = g()
    gu.so.asis.llamar_ia = lambda p: {"respuesta": "We're in Colombia!", "tipo": "charla", "etapa": "charla", "escalar": False}
    malas = gu.tal_vez_examen()
    assert any("located" in q for q, _, _ in malas) and any("Canada" in q for q, _, _ in malas)
    assert not gu.so.s.ll and "Examen de Emma: falló" in gu.so.avisos[-1]
    assert gu.tal_vez_examen() is None


def test_usa_una_parte_dañada_no_frena_las_demas(g):
    gu = g(CHARLA)
    gu.z.r["/accounts"] = RuntimeError("Zernio 500")
    gu.tal_vez_examen = lambda: None
    dm(gu, "laundry never ends lol")
    r = gu.vuelta()
    assert "falló" in r["conexion"] and r["dm"] == 1 and "1 mensaje(s)" in gu.so.avisos[-1]
    gu.vuelta(), gu.vuelta()
    assert any("hace 15 minutos" in a for a in gu.so.avisos)
    assert gu.vivo()
    gu.t[0] += 3600
    assert not gu.vivo()


def test_usa_peso_que_no_esta_en_los_datos_no_se_inventa():
    q = "does it hold a 40 lb tv on top?"
    assert revisor.fijas("The top is sturdy, but it's meant for decor and lighter items.", P, q, hoy=HOY)
    assert not revisor.fijas("I don't have a weight rating for it, so I wouldn't risk a TV on top.", P, q, hoy=HOY)
    assert not revisor.fijas("It fits shoes, bags and blankets.", P, "does it hold shoes?", hoy=HOY)
    con = {**P, "beneficios": [{"t": "Holds up to 66 lbs"}]}
    assert not revisor.fijas("It holds up to 66 lbs, so yes.", con, q, hoy=HOY)
