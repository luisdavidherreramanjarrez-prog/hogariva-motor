"""Pruebas del módulo de Ventas con Instagram simulado (no llama a internet)."""
import hashlib
import hmac
import json
import os

os.environ["VENTAS_ARRANCAR"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from ventas.app import crear_app  # noqa: E402
from ventas.nucleo import Almacen, Productos, Ventas, tiene_palabra  # noqa: E402


class IGFalso:
    ig_id = "MARCA"

    def __init__(self, fallar=False):
        self.enviados, self.fallar = [], fallar

    def respuesta_privada(self, cid, texto):
        if self.fallar:
            raise RuntimeError("(#10) fuera de la ventana de 7 días")
        self.enviados.append(("privada", cid, texto))

    def responder_comentario(self, cid, texto):
        self.enviados.append(("publica", cid, texto))

    def mensaje(self, uid, texto):
        self.enviados.append(("mensaje", uid, texto))


def _medios(tmp_path):
    c = tmp_path / "reel-001"
    c.mkdir()
    (c / "manifiesto.json").write_text(json.dumps({"producto": "Torre Slim organizador de baño",
                                                   "publicaciones": {"instagram": {"estado": "publicado", "id": "MEDIA9"}}}))
    (c / "textos.json").write_text(json.dumps({"link": "https://hogariva.shop/products/torre-slim"}))
    return tmp_path


def _comentario(cid, texto, media="MEDIA9", quien="U1"):
    return {"object": "instagram", "entry": [{"changes": [{"field": "comments", "value": {
        "id": cid, "text": texto, "from": {"id": quien, "username": "maria"}, "media": {"id": media}}}]}]}


def test_palabras_clave_sin_tildes_ni_mayusculas():
    assert tiene_palabra("precio") and tiene_palabra("¿Cuánto?") and tiene_palabra("PRECIO por favor 🙏")
    assert not tiene_palabra("qué lindo") and not tiene_palabra("preciosa")


def test_comenta_precio_manda_link_una_sola_vez(tmp_path):
    ig = IGFalso()
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig)
    r = v.procesar(_comentario("C1", "PRECIO"))
    assert r[0]["accion"] == "respuesta privada" and r[0]["producto"].startswith("Torre Slim")
    privada = [e for e in ig.enviados if e[0] == "privada"][0]
    assert "https://hogariva.shop/products/torre-slim" in privada[2] and "maria" in privada[2]
    assert any(e[0] == "publica" for e in ig.enviados)
    assert v.procesar(_comentario("C1", "PRECIO"))[0]["accion"] == "repetido"  # Meta reenvía: no se duplica
    assert v.a.contar("leads") == 1


def test_ignora_sin_palabra_y_comentarios_de_la_marca(tmp_path):
    ig = IGFalso()
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig)
    assert v.procesar(_comentario("C2", "me encanta"))[0]["accion"] == "sin palabra clave"
    assert v.procesar(_comentario("C3", "precio", quien="MARCA"))[0]["accion"] == "es de la marca"
    assert ig.enviados == []


def test_video_sin_producto_no_inventa_link(tmp_path):
    ig = IGFalso()
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig)
    v.procesar(_comentario("C4", "info", media="OTRO"))
    assert "http" not in ig.enviados[0][2]


def test_error_de_meta_queda_registrado(tmp_path):
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), IGFalso(fallar=True))
    r = v.procesar(_comentario("C5", "precio"))
    assert r[0]["estado"].startswith("error") and v.a.contar("leads") == 1


def test_si_responde_por_mensaje_le_reenvia_el_link(tmp_path):
    ig = IGFalso()
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig)
    v.procesar(_comentario("C6", "precio"))
    r = v.procesar({"entry": [{"messaging": [{"sender": {"id": "U1"}, "message": {"mid": "M1", "text": "me pasas el link?"}}]}]})
    assert "torre-slim" in r[0]["texto"]


def test_webhook_verifica_y_exige_firma(tmp_path):
    ig = IGFalso()
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig)
    cli = TestClient(crear_app(v, verify_token="tok", app_secret="secreto"))
    assert cli.get("/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "tok", "hub.challenge": "123"}).text == "123"
    assert cli.get("/meta/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "malo", "hub.challenge": "1"}).status_code == 403
    cuerpo = json.dumps(_comentario("C7", "PRECIO")).encode()
    assert cli.post("/meta/webhook", content=cuerpo, headers={"X-Hub-Signature-256": "sha256=falsa"}).status_code == 403
    firma = "sha256=" + hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()
    r = cli.post("/meta/webhook", content=cuerpo, headers={"X-Hub-Signature-256": firma})
    assert r.status_code == 200 and r.json()["hechos"][0]["accion"] == "respuesta privada"
    assert cli.get("/salud").json()["leads"] == 1
