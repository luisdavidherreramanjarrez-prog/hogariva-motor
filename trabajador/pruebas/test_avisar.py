import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import avisar  # noqa: E402


def test_descubrir_lista_productos():
    t = avisar.texto("descubrir", True, {"elegidos": [{"producto": "organizador", "e1": 70, "e3": 55, "url": "u1"}]})
    assert "organizador" in t and "u1" in t and "no se publica nada solo" in t


def test_validacion_cuenta_y_omite_reintentos():
    r = {"gestor": [{"estado": "validado", "motivo": "CJ · 80/100"}, {"estado": "rechazado", "motivo": "ya está en Instagram"},
                    {"estado": "error", "reintentar": True}]}
    t = avisar.texto("validar_links", True, r)
    assert "1 de 2" in t and "Revisar" in t


def test_sin_aviso_para_tareas_de_rutina_y_sin_token(monkeypatch):
    assert avisar.texto("vigilar_cadena", True, {}) is None
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert avisar.tarea("descubrir", True, {"elegidos": []}) is False


def test_validacion_manda_tarjeta_como_el_panel(monkeypatch):
    import json
    f = {"id": "95", "producto": "organizador", "puntaje": "78", "precio_cop": "89900", "video": "https://www.tiktok.com/@a/video/1",
         "imagen": "https://img/portada.jpg", "foto_producto": "https://ae/foto.jpg", "proveedor_link": "https://es.aliexpress.com/item/9.html",
         "costo_usd": "6.5", "envio_usd": "3.1", "intencion": "35",
         "detalle": json.dumps({"precio_todos_cop": 92900, "colombia": {"precio_cop": 79900, "dias": "8-12"},
                                "envios": "México: 559 MXN (10-14 días)"})}
    t = avisar.texto("validar_links", True, {"gestor": [{"estado": "validado", "motivo": "ok", "link": f["video"]}]})
    assert "1 de 1 pasaron" in t and "botones" in t
    monkeypatch.setenv("REVISAR_CLAVE", "R" * 48)
    foto, txt, bot = avisar.ficha(f, "https://panel.hogariva.shop", "CLAVE")
    assert foto == "https://ae/foto.jpg"
    assert "Nº 95" in txt and "$92.900 COP" in txt and "35% quieren comprar" in txt and "ganancia $50.000" in txt and "Colombia" in txt
    urls = [b["url"] for fila in bot for b in fila]
    assert "https://es.aliexpress.com/item/9.html" in urls
    assert f"https://panel.hogariva.shop/revisar/{'R' * 48}/decidir?id=95&a=aprobar&v=0" in urls
    assert any("a=rechazar&m=precio+alto" in u for u in urls)
    monkeypatch.delenv("REVISAR_CLAVE")
    _, _, sin_clave = avisar.ficha(f, "https://panel.hogariva.shop", "CLAVE")  # sin clave: solo video y proveedor, nunca botones rotos
    assert all("decidir" not in b["url"] for fila in sin_clave for b in fila)


def test_ofertas_por_pais_y_segundo_mensaje():
    import json, sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "motor"))
    import radar
    p = {"paises": {"CO": {"nom": "Colombia", "cur": "COP", "envio": 2.0, "dias": "14-19", "venta": 101900, "venta2": 169900,
                           "gana1": 60000, "gana2": 86000}}}
    o = radar.ofertas(p)[0]
    assert o["lleva1"] == {"precio": 101900, "costo": 41900, "ganas": round(101900 * 0.96 - 41900)}
    assert o["bienvenida"]["precio"] == round(169900 * 0.92) and o["lleva3"]["precio"] == 3 * 101900
    t = radar.ofertas_texto(o)
    assert "🇨🇴 Colombia" in t and "Lleva 2: $169.900" in t and "Bienvenida −8%" in t and "Lleva 3: $305.700" in t
    assert "Presupuesto en 1 países" in radar.ofertas_resumen([o]) and "Revisar" in radar.ofertas_resumen([o])
    f = {"id": "108", "producto": "bolsas", "detalle": json.dumps({"ofertas": [o], "origen": "manual"}), "video": "", "proveedor_link": ""}
    assert "Nº 108" in avisar.ofertas_mensaje(f) and "Colombia" in avisar.ofertas_mensaje(f)
    _, txt, _ = avisar.ficha(f)
    assert "Manual" in txt and "1 países" in txt


def test_tarjeta_no_se_repite_si_telegram_tarda(monkeypatch):
    import requests
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_HOME_CHANNEL", "c")

    def lenta(*a, **k):
        raise requests.exceptions.Timeout()
    monkeypatch.setattr(avisar.requests, "post", lenta)
    assert avisar.enviar_ficha("https://ae/foto.jpg", "txt", []) is True  # se cortó esperando: puede que sí llegó, no se reenvía

    class No:
        ok = False
    monkeypatch.setattr(avisar.requests, "post", lambda *a, **k: No())
    assert avisar.enviar_ficha("https://ae/foto.jpg", "txt", []) is False  # Telegram dijo que no: se reintenta (máx 3)


def test_existe_enviar_que_usan_vigilancia_pedidos_y_videos():
    # se borró por accidente y la vigilancia, los avisos de pedidos y los videos fallaban callados
    from trabajador import avisar
    assert callable(getattr(avisar, "enviar", None))
    import re
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[2]
    for f in list(raiz.glob("trabajador/*.py")) + list(raiz.glob("contenido/*.py")):
        for nombre in set(re.findall(r"\bavisar\.(\w+)\(", f.read_text(encoding="utf-8"))):
            assert hasattr(avisar, nombre), f"{f.name} llama avisar.{nombre} y no existe"


def test_enviar_sin_token_no_falla(monkeypatch):
    from trabajador import avisar
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert avisar.enviar("hola") is False


def test_tarjeta_avisa_proveedor_por_confirmar():
    import json
    from trabajador import avisar
    f = {"id": "200", "producto": "Bolsas", "puntaje": "60", "detalle": json.dumps({"proveedor_por_confirmar": True, "origen": "automatico"})}
    foto, txt, _ = avisar.ficha(f)
    assert "POR CONFIRMAR" in txt
    f["detalle"] = json.dumps({"origen": "automatico"})
    assert "POR CONFIRMAR" not in avisar.ficha(f)[1]


def test_tarjeta_avisa_instagram_sin_verificar():
    import json
    from trabajador import avisar
    f = {"id": "201", "producto": "Luz bici", "puntaje": "60", "detalle": json.dumps({"instagram_sin_verificar": True})}
    assert "INSTAGRAM SIN VERIFICAR" in avisar.ficha(f)[1]
