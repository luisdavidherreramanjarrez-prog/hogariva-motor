import hashlib
import hmac
import json

from ventas.nucleo import Almacen
from ventas.vocero import CerebroVocero, firma_ok, texto_del_turno


class Sesion:
    def __init__(self):
        self.llamadas = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.llamadas.append((url, json, headers))
        return type("R", (), {"status_code": 200})()


class Asis:
    def __init__(self, escalar=False):
        self.escalar = escalar

    def responder(self, texto, historial, lead=None, nombre=""):
        return {"respuesta": f"Hola {nombre}, sí lo tenemos 💛", "escalar": self.escalar, "motivo": "pregunta rara"}


def turno(dsp="dsp_1", texto="¿cuánto vale?"):
    return {"dispatchId": dsp, "conversation": {"id": "cv_1", "channel": "instagram", "windowOpen": True},
            "contact": {"id": "ct_1", "displayName": "Ana", "identity": "ig:55"},
            "messages": [{"id": "m1", "type": "text", "text": texto}, {"id": "m2", "type": "image", "text": None}]}


def test_firma():
    cuerpo = b'{"a":1}'
    f = "sha256=" + hmac.new(b"llave", cuerpo, hashlib.sha256).hexdigest()
    assert firma_ok(cuerpo, f, "llave") and not firma_ok(cuerpo, f, "otra") and not firma_ok(cuerpo, "", "llave")


def test_texto_del_turno_nombra_los_adjuntos():
    assert texto_del_turno(turno()) == "¿cuánto vale?\n[mandó una foto]"


def test_contesta_una_vez_por_despacho_y_con_la_llave():
    s = Sesion()
    c = CerebroVocero(Asis(), Almacen(), llave="k", url="http://vocero:3000", sesion=s)
    assert c.atender(turno())["hecho"] == "contestado"
    msgs = [x for x in s.llamadas if x[0].endswith("/api/bot/messages")]
    assert len(msgs) == 1 and msgs[0][1]["conversationId"] == "cv_1" and "Ana" in msgs[0][1]["text"]
    assert msgs[0][2] == {"X-API-Key": "k"} and msgs[0][1]["dispatchId"] == "dsp_1"
    assert c.atender(turno())["hecho"] == "repetido"  # Vocero reintenta: el mismo despacho no se contesta dos veces


def test_si_no_sabe_pasa_a_persona_y_avisa():
    s, avisos = Sesion(), []
    c = CerebroVocero(Asis(escalar=True), Almacen(), llave="k", sesion=s, avisar=avisos.append)
    c.atender(turno())
    assert any(x[0].endswith("/api/bot/handoff") for x in s.llamadas) and avisos and "Ana" in avisos[0]


def test_recibir_rechaza_firma_mala():
    c = CerebroVocero(Asis(), Almacen(), llave="k", sesion=Sesion())
    cuerpo = json.dumps(turno()).encode()
    assert c.recibir(cuerpo, "sha256=mal")[0] == 401
    assert c.recibir(cuerpo, "sha256=" + hmac.new(b"k", cuerpo, hashlib.sha256).hexdigest())[0] == 200


def test_usa_responde_en_su_idioma_y_a_luis_le_llega_en_espanol(monkeypatch, tmp_path):
    import json
    from ventas.asistente import Asistente, Catalogo
    from ventas.vocero import CerebroVocero
    monkeypatch.setenv("MERCADO", "US")
    cat = tmp_path / "c.json"
    cat.write_text(json.dumps({"productos": [{"titulo": "Sink Caddy Organizer", "handle": "sink", "url": "https://hogariva.shop/products/sink",
                                              "precios": {"buy1": 31.99, "buy2": 39.99, "buy3": 67.99},
                                              "beneficios": [{"t": "Fits any sink"}], "entrega": "Ships from a US warehouse"}]}))
    vistos = []
    ia = lambda prompt: vistos.append(prompt) or {"respuesta": "So sorry! A teammate will check it.", "escalar": True,
                                                  "tipo": "pedido", "motivo": "pedido no llega", "traduccion": "¿Dónde está mi pedido?",
                                                  "sugerencia": "Hi! Could you send me your order number?"}
    a = Asistente(Catalogo(cat), llamar_ia=ia, avisar=lambda t: None)
    r = a.responder("where is my order??", [], None, "Kim")
    assert "Emma" in vistos[0] and r["escalar"] and r["traduccion"].startswith("¿Dónde")
    ia2 = lambda prompt: {"respuesta": "Yes! It fits most sinks 😊", "mostrar_producto": True, "escalar": False}
    r2 = Asistente(Catalogo(cat), llamar_ia=ia2).responder("how much is the sink caddy?", [], None)
    assert "Buy 2: $39.99" in r2["respuesta"] and "Order here" in r2["respuesta"]

    class A:
        def primera_vez(self, k): return True
        def mensaje(self, *x): pass
        def historial(self, u): return []
        def ultimo_lead(self, u): return None

    class S:
        def post(self, *a, **k): return None
    avisos = []
    c = CerebroVocero(a, A(), llave="k", url="http://v", sesion=S(), avisar=avisos.append)
    c.atender({"dispatchId": "d1", "conversation": {"id": "c1", "channel": "instagram"}, "contact": {"displayName": "Kim"},
               "messages": [{"type": "text", "text": "where is my order??"}]})
    assert "En español: ¿Dónde está mi pedido?" in avisos[0] and "copiar" in avisos[0]


def test_conversaciones_con_traduccion():
    """21-dic: cada mensaje guarda su traducción al español para el panel."""
    from ventas.nucleo import Almacen
    a = Almacen()
    mid = a.mensaje("vocero:1", "entra", "how much?")
    a.traducir(mid, "¿cuánto?")
    a.mensaje("vocero:1", "sale", "It's $31.99", "Cuesta $31.99")
    c = a.conversaciones()
    assert c[0]["usuario"] == "vocero:1"
    assert [(m["texto"], m["es"]) for m in c[0]["mensajes"]] == [("how much?", "¿cuánto?"), ("It's $31.99", "Cuesta $31.99")]


def test_asistente_prueba_openrouter_gratis_antes_de_claude(monkeypatch):
    from ventas import asistente as A
    orden = []
    monkeypatch.setenv("GROQ_KEY", "g")
    monkeypatch.setenv("GEMINI_KEY", "m")
    monkeypatch.setenv("OPENROUTER_KEY", "o")
    monkeypatch.setenv("ANTHROPIC_KEY", "a")
    monkeypatch.setattr(A, "_groq", lambda mo, p, c: orden.append("groq"))
    monkeypatch.setattr(A, "_gemini", lambda mo, p, c: orden.append("gemini"))
    monkeypatch.setattr(A, "_openrouter", lambda mo, p, c: orden.append("openrouter:" + mo) or '{"respuesta": "Hi!"}')
    monkeypatch.setattr(A, "_claude", lambda mo, p, c: orden.append("claude"))
    assert A.ia("x")["respuesta"] == "Hi!"
    assert "claude" not in orden and all(o.endswith(":free") for o in orden if o.startswith("openrouter"))
