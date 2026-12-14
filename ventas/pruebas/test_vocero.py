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
