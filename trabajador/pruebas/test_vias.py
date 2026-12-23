"""22-dic: de dónde vienen visitas, leads y compras."""
import datetime as dt
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import vias  # noqa: E402

AHORA = dt.datetime(2026, 12, 27, 23, 30, tzinfo=dt.timezone.utc)  # domingo, 6:30 p. m. en Colombia


def test_cada_visita_en_su_via():
    """Filas reales del informe de la tienda (22-dic) y las marcas nuevas."""
    casos = [(("ig", "social", "instagram", "social"), "instagram"), (("ig", "social", None, "direct"), "instagram"),
             ((None, None, None, "direct"), "directo"), ((None, None, "google", "search"), "buscador"), ((None, None, "yahoo!", "search"), "buscador"),
             ((None, None, "facebook", "social"), "facebook"), ((None, None, None, None), "nada"), (("emma-ig", None, "instagram", "social"), "emma_ig"),
             (("emma-fb", None, None, "direct"), "emma_fb"), (("pinterest", "organic", "pinterest", "social"), "pinterest"),
             (("shopify_email", "email", None, "direct"), "correo"), ((None, None, "youtube", "social"), "otra"),
             (("", "", "an unknown source", ""), "nada"), (("", "", "direct", ""), "directo")]
    assert [vias.via(*a) for a, _ in casos] == [b for _, b in casos]
    assert {b for _, b in casos} <= set(vias.NOMBRES)


def _gql(tok, q, v):
    if "GROUP BY utm_campaign" in q:
        f = lambda m, v, c, p: {"utm_campaign": m, "sessions": v, "sessions_with_cart_additions": c, "sessions_that_reached_checkout": p}
        return {"shopifyqlQuery": {"parseErrors": [], "tableData": {"rows": [f("pkim", "3", "1", "0"), f("pana", "1", "0", "0"), f(None, "9", "0", "0")]}}}
    if "/pages/videos" in q:
        f = lambda n, u: {"utm_source": u, "sessions": str(n), "sessions_with_cart_additions": "1", "sessions_that_reached_checkout": "0"}
        return {"shopifyqlQuery": {"parseErrors": [], "tableData": {"rows": [f(2, "instagram")] if "United States" in q else [f(5, "instagram"), f(3, "facebook")]}}}
    if "landing_page_path" in q:
        f = lambda h, n, u: {"landing_page_path": h, "sessions": str(n), "utm_source": u, "sessions_with_cart_additions": "1", "sessions_that_reached_checkout": "0"}
        return {"shopifyqlQuery": {"parseErrors": [], "tableData": {"rows": [f("/products/cart", 2, "pinterest")] if "United States" in q
                else [f("/products/cart", 5, "pinterest"), f("/products/cart", 3, "emma-ig"), f("/collections/x/products/otto", 1, "ig")]}}}
    if "shopifyql" in q:
        f = lambda n, *a: dict(zip(("referrer_source", "referrer_name", "utm_source", "utm_medium"), a), sessions=str(n),
                               sessions_with_cart_additions="1", sessions_that_reached_checkout="0")
        return {"shopifyqlQuery": {"parseErrors": [], "tableData": {"rows": [f(4, "social", "pinterest", "pinterest", "organic")] if "United States" in q
                else [f(10, "social", "pinterest", "pinterest", "organic"), f(6, "direct", None, "emma-ig", None)]}}}
    if "customers(" in q:
        c = lambda t, n, d="2026-12-26T00:00:00Z": {"id": "gid://shopify/Customer/77", "amountSpent": {"amount": "50.1"}, "createdAt": d, "numberOfOrders": n, "tags": t, "defaultEmailAddress": {"marketingState": "SUBSCRIBED"}}
        return {"customers": {"nodes": [c(["guia-closet", "via-pinterest"], "1"), c(["guia-closet"], "0"), c(["guia-closet", "via-pinterest"], "0", "2026-12-10T00:00:00Z")],
                              "pageInfo": {"hasNextPage": False}}}
    o = lambda src, usd, i=1, **k: {"createdAt": "2026-12-26T00:00:00Z", "displayFinancialStatus": "PAID", "totalPriceSet": {"shopMoney": {"amount": usd}},
                                    "lineItems": {"nodes": [{"quantity": 2, "product": {"handle": "cart"}, "discountedTotalSet": {"shopMoney": {"amount": usd}}}, {"quantity": 1, "product": None}]},
                                    "customerJourneySummary": {"customerOrderIndex": i, "firstVisit": {"source": "Instagram"},
                                                               "lastVisit": {"source": "x", "utmParameters": {"source": src, "campaign": "pkim" if src == "emma-ig" else "pin4"}}}, **k}
    return {"orders": {"nodes": [o("pinterest", "50.10"), o("emma-ig", "20", 2), o("emma-ig", "99", cancelledAt="2026-12-26"), o("emma-ig", "99", test=True),
                                 o("emma-ig", "99", displayFinancialStatus="PENDING")], "pageInfo": {"hasNextPage": False}}}


EMMA = [{"red": "instagram", "fecha": AHORA.timestamp() - 90, "prueba": False}, {"red": "instagram", "fecha": AHORA.timestamp() - 90, "prueba": True},
        {"red": "facebook", "fecha": AHORA.timestamp() - 9 * 86400, "prueba": False}]


def test_medir_solo_cuenta_lo_real():
    x = vias.medir(7, _gql, "t", EMMA, AHORA)
    p, e = x["vias"]["pinterest"], x["vias"]["emma_ig"]
    assert x["perfil"] == {"visitas": 8, "usa": 2, "carrito": 2, "pago": 0}
    assert (p["visitas"], p["usa"], p["leads"], p["compras"], p["ingresos"]) == (10, 4, 1, 1, 50.1)
    assert (e["visitas"], e["usa"], e["leads"], e["compras"], e["ingresos"]) == (6, 0, 1, 1, 20.0)
    assert x["vias"]["nada"]["leads"] == 1 and "emma_fb" not in x["vias"] and x["recompras"] == 1
    assert [c["via"] for c in x["correos"].pop("lista")] == ["pinterest", "nada"]
    assert x["marcas"] == {"pkim": {"visitas": 3, "carrito": 1, "pago": 0, "compras": 1, "ingresos": 20.0},
                           "pana": {"visitas": 1, "carrito": 0, "pago": 0, "compras": 0, "ingresos": 0.0}}
    paso = lambda **p: vias.camino(p, x["marcas"])["paso"]
    assert [paso(), paso(enviado=1, marcas=["pz"]), paso(enviado=1, marcas=["pana"]), paso(marcas=["pana", "pkim"])] == [0, 1, 2, 5]
    assert vias.camino({"enviado": 1}, {})["sin_rastro"]
    assert x["correos"] == {"total": 2, "compraron": 1, "suscritas": 2} and x["faltan"] == []
    c = vias.conclusion(x)
    assert "Pinterest (1 compras, $50.10)" in c and "4 de 16 (25 %)" in c and "Son pocas visitas" in c
    c, o = x["productos"]["cart"], x["productos"]["otto"]
    assert (c["visitas"], c["usa"], c["vias"], c["compras"], c["unidades"], c["ingresos"]) == (8, 2, {"pinterest": 5, "emma_ig": 3}, 2, 4, 70.1)
    assert o["visitas"] == 1 and o["compras"] == 0
    from herramientas import panel_usa
    h = panel_usa._tienda({**c, "falla": []})
    assert "8 visitas · 2 de EE. UU." in h and "2 ventas · $70.10 · compra 1 de cada 4 visitas" in h and "Pinterest 5 · Emma en Instagram 3" in h
    assert "próximas 3 horas" in panel_usa._tienda(None) and "No pude leer" in panel_usa._tienda({**c, "falla": ["entradas por producto (X)"]})
    assert vias.medir(30, _gql, "t", EMMA, AHORA)["vias"]["emma_fb"]["leads"] == 1


def test_si_algo_falla_se_dice_y_no_se_concluye():
    def roto(tok, q, v):
        raise RuntimeError("403")
    x = vias.medir(7, roto, "t", None, AHORA)
    assert len(x["faltan"]) == 7 and x["vias"] == {} and "Faltan datos" in vias.conclusion(x)


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_ronda_guarda_y_avisa_una_vez_el_domingo():
    import psycopg
    db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True, options="-c search_path=bm,public")
    db.execute(vias.SQL)
    db.execute("DELETE FROM bm.vias")
    ll = []
    for _ in range(2):
        vias.correr(db, _gql, "t", EMMA, ll.append, AHORA)
    assert len(ll) == 1 and "Pinterest: 10 visitas, 1 leads, 1 compras" in ll[0]
    d = vias.leer(db)
    assert set(d) == {7, 30} and d[7]["medido"]
    from herramientas import panel_usa
    h = panel_usa._vias({"vias": d, "personas": [{"nombre": "<b>Kim", "red": "instagram", "estado": "lista para comprar", "ultima": AHORA.timestamp(), "marcas": ["pana"], "enviado": 1}]})
    assert "Emma en Instagram" in h and "&lt;b&gt;Kim" in h and "lista para comprar" in h and "$50.10" in h and "Ha entrado 1 vez" in h and "customers/77" in h
    assert "primera medición" in panel_usa._vias({"vias": {}})
    db.execute("DELETE FROM bm.vias; DELETE FROM bm.semana_marcas WHERE clave LIKE 'vias:%'")


def test_tipos_de_persona_y_que_frena():
    mk = {"a": {"visitas": 2, "carrito": 1, "pago": 0, "compras": 0, "ingresos": 0.0}, "b": {"visitas": 1, "carrito": 0, "pago": 0, "compras": 1, "ingresos": 91.99}}
    ps = [{"tema": "size", "producto": "Ottoman", "marcas": ["a"], "enviado": 1}, {"tema": "ready", "marcas": ["b"], "enviado": 1}, {"tema": "size", "prueba": True},
          {"tema": "<x>", "marcas": []}]
    t = vias.tipos(ps, mk)
    assert t["size"] == {"personas": 1, "entraron": 1, "carrito": 1, "pago": 0, "compraron": 0, "ingresos": 0.0, "productos": {"Ottoman": 1}}
    assert t["ready"]["compraron"] == t["ready"]["carrito"] == 1 and t["ready"]["ingresos"] == 91.99 and t[""]["personas"] == 1
    assert "Van 1 personas" in vias.que_frena(t) or "Va 1 persona" in vias.que_frena(t)
    muchas = vias.tipos([{"tema": "size", "producto": "Ottoman"}] * 7 + [{"tema": "ship"}] * 4 + [{"tema": "ready"}] * 20, {})
    assert "duda de la medida (7 de 11" in vias.que_frena(muchas) and "empezando por Ottoman" in vias.que_frena(muchas)
    from herramientas import panel_usa
    h = panel_usa._tipos(ps, mk)
    assert "Duda de la medida" in h and "Ottoman (1)" in h and "<x>" not in h and "Todavía ninguna" in panel_usa._tipos([], {})
    assert set(panel_usa.TIPO_INFO) == set(vias.TIPO_ES) == {*vias.TIPOS, ""}
