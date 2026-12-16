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


def _dm(mid, texto, quien="U1"):
    return {"entry": [{"messaging": [{"sender": {"id": quien}, "message": {"mid": mid, "text": texto}}]}]}


def _catalogo(tmp_path):
    from ventas.asistente import Catalogo
    (tmp_path / "catalogo.json").write_text(json.dumps({"productos": [{
        "titulo": "Torre Slim organizador de baño", "handle": "torre-slim", "url": "https://hogariva.shop/products/torre-slim",
        "beneficios": [{"t": "Ahorra espacio"}], "incluye": "1 torre", "faq": [{"p": "¿Es de metal?", "r": "Sí, acero"}],
        "paises": [{"cc": "CO", "pais": "Colombia", "moneda": "COP", "lleva1_local": 99900, "lleva2_local": 159900, "dias": "13-18"}]}]}))
    return Catalogo(tmp_path / "catalogo.json")


def test_palabra_propia_del_video(tmp_path):
    ig = IGFalso()
    m = _medios(tmp_path)
    man = json.loads((m / "reel-001" / "manifiesto.json").read_text())
    man["edicion"] = {"palabra": "TORRE"}
    (m / "reel-001" / "manifiesto.json").write_text(json.dumps(man))
    v = Ventas(Almacen(), Productos(m), ig)
    assert v.procesar(_comentario("C9", "torre!!"))[0]["accion"] == "respuesta privada"


def test_asistente_responde_con_datos_y_pasa_a_luis(tmp_path):
    from ventas.asistente import Asistente
    vistos, avisos = [], []

    def ia_falsa(prompt):
        vistos.append(prompt)
        if "reembolso" in prompt.split("MENSAJE NUEVO")[1]:
            return {"respuesta": "x", "escalar": True, "motivo": "reembolso"}
        return {"respuesta": "En Colombia el Lleva 1 cuesta 99.900 COP y llega en 13-18 días 😊", "escalar": False}
    ig = IGFalso()
    asis = Asistente(_catalogo(tmp_path), llamar_ia=ia_falsa, avisar=lambda t: avisos.append(t) or True)
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), ig, asistente=asis)
    v.procesar(_comentario("C10", "precio"))
    r = v.procesar(_dm("M10", "cuanto cuesta en colombia?"))
    assert "99.900" in r[0]["texto"] and not r[0]["escalar"]
    assert "Lleva 1 99900 COP" in vistos[0] and "envío en 13-18 días" in vistos[0] and "¿Es de metal?" in vistos[0]
    r = v.procesar(_dm("M11", "quiero un reembolso de mi pedido"))
    assert r[0]["escalar"] and "persona" in r[0]["texto"] and "reembolso" in avisos[0]
    assert v.procesar(_dm("M12", "hola?"))[0]["accion"] == "lo atiende Luis"  # Luis la atiende: el bot calla


def test_sin_ia_no_improvisa(tmp_path):
    from ventas.asistente import Asistente
    avisos = []
    asis = Asistente(_catalogo(tmp_path), llamar_ia=lambda p: None, avisar=lambda t: avisos.append(t) or True)
    v = Ventas(Almacen(), Productos(_medios(tmp_path)), IGFalso(), asistente=asis)
    r = v.procesar(_dm("M20", "tienen en azul?", quien="U9"))
    assert r[0]["escalar"] and avisos and "http" not in r[0]["texto"]


def test_pedido_ya_hecho_pide_numero_y_avisa_a_luis_como_pedido():
    from ventas.asistente import Asistente, Catalogo
    a = Asistente(Catalogo(None), llamar_ia=lambda p: {
        "respuesta": "¡Qué pena la espera! 💛 ¿Me compartes el número de pedido (empieza por #) y tu correo? Una compañera lo revisa ya.",
        "escalar": True, "tipo": "pedido", "motivo": "no le ha llegado"}, avisar=lambda t: True)
    r = a.responder("hace dos semanas pedí y no me ha llegado", [])
    assert r["escalar"] and "número de pedido" in r["respuesta"] and r["motivo"].startswith("PEDIDO YA HECHO")
    assert "REGLAS" not in r["respuesta"]


def test_no_se_responde_a_la_cuenta_propia(monkeypatch):
    from ventas.nucleo import Ventas
    monkeypatch.setenv("MARCA_USUARIOS", "hogariva.shop")

    class Alm:
        def primera_vez(self, k): return True

    v = Ventas(Alm(), None, type("IG", (), {"ig_id": None})())
    assert v._comentario({"id": "c1", "text": "PRECIO", "from": {"id": "9", "username": "hogariva.shop"}}) == {"accion": "es de la marca"}
