import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("PG_CLAVE", "x")
os.environ["REVISAR_CLAVE"] = "K" * 48
os.environ.setdefault("LECTURA_CLAVE", "L" * 48)


def test_pagina_separa_manual_y_automatico():
    from herramientas import revisar
    of = [{"cc": "CO", "pais": "Colombia", "bandera": "🇨🇴", "moneda": "COP", "envio_usd": 2.0, "dias": "14-19",
           **{k: {"precio": 101900, "costo": 41900, "ganas": 55900} for k in ("lleva1", "lleva2", "bienvenida", "lleva3")}}]
    fs = [{"id": "1", "producto": "Bolsas", "detalle": json.dumps({"origen": "automatico", "ofertas": of}), "puntaje": "74"},
          {"id": "2", "producto": "Masilla", "detalle": json.dumps({"origen": "manual"})},
          {"id": "3", "producto": "Viejo", "detalle": "{}", "motivo_ia": "Video enviado por Luis"}]
    h = revisar.pagina(fs, "automatico", decidir="/revisar/K/decidir", base="/revisar/K/")
    assert "Bolsas" in h and "Masilla" not in h and "<span>Manual</span> <b>2</b>" in h and "<span>Automático</span> <b>1</b>" in h
    assert "/revisar/K/decidir?id=1&a=aprobar&v=0" in h and "m=precio+alto" in h
    assert "Colombia" in h and "$101.900" in h and "ganas $55.900" in h
    assert "Masilla" in revisar.pagina(fs, "manual")


def test_decidir_muestra_confirmacion(monkeypatch):
    import pytest
    pytest.importorskip("mcp")      # en la imagen del trabajador no está: esta prueba corre donde sí
    pytest.importorskip("httpx")
    from starlette.testclient import TestClient
    import importlib
    from herramientas import lectura
    importlib.reload(lectura)
    monkeypatch.setattr(lectura.s, "decidir_producto", lambda id, a, m="": {"producto": "Bolsas", "accion": a})
    app = lectura.lectura.streamable_http_app()
    with TestClient(app) as c:
        r = c.get(f"/revisar/{'K' * 48}/decidir?id=95&a=rechazar&m=precio+alto")
        assert r.status_code == 200 and "Rechazado (precio alto)" in r.text and "Bolsas" in r.text
        monkeypatch.setattr(lectura.s, "decidir_producto", lambda id, a, m="": {"error": "ya no está pendiente"})
        r = c.get(f"/revisar/{'K' * 48}/decidir?id=95&a=aprobar")
        assert r.status_code == 400 and "ya no está pendiente" in r.text
        assert c.get(f"/revisar/{'X' * 48}/decidir?id=1&a=aprobar").status_code == 404  # sin la clave, nada


def test_revisar_marca_proveedor_por_confirmar():
    import json
    from herramientas import revisar
    f = {"id": 7, "producto": "X", "detalle": json.dumps({"proveedor_por_confirmar": True})}
    assert "POR CONFIRMAR" in revisar.tarjeta(f)


def test_videos_listos(tmp_path):
    import json
    from herramientas import revisar
    c = tmp_path / "bolsas-123"
    c.mkdir()
    (c / "reel.mp4").write_bytes(b"x")
    (c / "manifiesto.json").write_text(json.dumps({"producto": "Bolsas", "edicion": {"palabra": "BOLSAS", "paises": ["MX", "CO"]}}))
    (c / "textos.json").write_text(json.dumps({"descripcion": "Ahorra espacio", "cta": "Comenta BOLSAS", "hashtags": ["#hogar"], "dm": "Hola!"}))
    (tmp_path / "incompleto").mkdir()
    vs = revisar.videos_listos(tmp_path)
    assert [v["carpeta"] for v in vs] == ["bolsas-123"]
    html = revisar.pagina([], "videos", videos=vs)
    assert "/medios/bolsas-123/reel.mp4" in html and "Comenta BOLSAS" in html and "Hola!" in html and "<span>Videos listos</span> <b>1</b>" in html
    assert "Todavía no hay videos" in revisar.pagina([], "videos", videos=[])


def test_panel_con_pestanas_y_buscador():
    from herramientas import revisar
    fs = [{"id": "90", "producto": "Luz bici", "estado": "RECHAZADO", "motivo_rechazo": "ya está en Instagram",
           "video": "https://www.tiktok.com/@x/video/111"},
          {"id": "91", "producto": "Bolsas", "estado": "PUBLICADO"},
          {"id": "92", "producto": "Termo", "estado": "NO PASÓ", "motivo_rechazo": "sin proveedor"},
          {"id": "93", "producto": "Masilla", "estado": "PENDIENTE", "detalle": "{}"}]
    h = revisar.pagina(fs, "rechazados", base="/r/")
    assert "Luz bici" in h and "ya está en Instagram" in h and "Bolsas" not in h and "<span>Rechazados</span> <b>1</b>" in h
    assert "<span>En la tienda</span> <b>1</b>" in h and "<span>No pasaron</span> <b>1</b>" in h and "<span>Manual</span> <b>1</b>" in h
    b = revisar.pagina(fs, base="/r/", q="video/111")
    assert "Luz bici" in b and "1 resultado" in b and "Masilla" not in b
    assert "Nº 92" in revisar.pagina(fs, base="/r/", q="nº 92")


def test_tablero_y_tienda_con_precios_y_ventas():
    from herramientas import revisar
    hoy = __import__("datetime").date.today().isoformat()
    fs = [{"id": "1", "producto": "Bolsas", "estado": "PUBLICADO", "createdAt": hoy},
          {"id": "2", "producto": "Termo", "estado": "NO PASÓ", "motivo_rechazo": "sin proveedor", "createdAt": hoy},
          {"id": "3", "producto": "Viejo aprobado", "estado": "APROBADO", "createdAt": hoy},
          {"id": "4", "producto": "Masilla", "estado": "PENDIENTE", "detalle": json.dumps({"pasos": [{"ok": True, "t": "Paso uno"}]})}]
    tienda = [{"shopify_id": "gid://shopify/Product/9", "titulo": "Bolsas", "handle": "bolsas", "imagen": "", "proveedor": "AliExpress",
               "costo_usd": 3.0, "precios": {"lleva1": 106900, "lleva2": 159900, "lleva3": 320700},
               "paises": [{"cc": "MX", "pais": "México", "moneda": "MXN", "envio_usd": 2.5, "lleva1_local": 520.0,
                           "lleva2_local": 780.0, "gana1": 55000, "gana2": 41000}],
               "stock": "parcial", "accion": "ok", "nota": "", "revisado": "2026-12-11T10:00:00+00:00",
               "ventas": {"pedidos": 3, "unidades": 5, "cop": 427800, "paises": {"MX": 2},
                          "ofertas": {"Lleva 1": {"n": 1, "cop": 106900}, "Lleva 2": {"n": 4, "cop": 320900}}}}]
    ventas = {"gid://shopify/Product/9": {"titulo": "Bolsas", "ventas": 3, "ingresos": 320700.0, "ganancia": 150000.0}}
    h = revisar.pagina(fs, "inicio", base="/r/", tienda=tienda, ventas=ventas, extra={"gasto_ia": 0.32})
    assert "Por revisar" in h and "$320.700" in h and "Sin proveedor" in h and "0,32 USD" in h and "<svg" in h
    t = revisar.pagina(fs, "publicados", base="/r/", tienda=tienda, ventas=ventas)
    assert "$106.900" in t and "México" in t and "$520" in t and 'class="ok">$55.000' in t and 'class="bad">$41.000' in t
    assert "Parte agotada" in t and "hogariva.shop/products/bolsas" in t and "Viejo aprobado" in t and ">3</b><span>pedidos" in t
    assert '<div class="of best"><div class="oh"><span>Lleva 2</span><em>Más vendida</em>' in t and "4 vendidas · 80%" in t
    assert "<b>2</b></td>" in t and ">5</b><span>unidades vendidas" in t
    m = revisar.pagina(fs, "manual", base="/r/")
    assert "Ver análisis completo (1 pasos)" in m and "Paso uno" in m


def test_pestana_mandar_videos():
    from herramientas import revisar
    h = revisar.pagina([], "mandar", base="/r/", extra={"tareas": [{"id": 5, "tipo": "descubrir", "estado": "en_curso",
                                                                     "creada": "2026-12-11T20:00:00+00:00", "nota": ""}]},
                       aviso="Listo: mandé 2 link(s)")
    assert 'action="/r/accion"' in h and 'name="links"' in h and 'value="buscar"' in h
    assert "Búsqueda automática" in h and "Trabajando" in h and "Listo: mandé 2 link(s)" in h and "<span>Mandar videos</span>" in h


def test_pestana_pedidos():
    from herramientas import revisar
    ps = [{"pedido_id": "9", "pedido": "#1001", "ae_pedido": None, "despachado": False, "nota": "Bolsas × 2 · CO"},
          {"pedido_id": "8", "pedido": "#1000", "ae_pedido": "8187654321", "despachado": False},
          {"pedido_id": "7", "pedido": "#999", "ae_pedido": "81", "guia": "LP1", "despachado": True}]
    h = revisar.pagina([], "pedidos", base="/r/", extra={"pedidos": ps})
    assert "<span>Pedidos</span> <b>2</b>" in h and 'name="ae"' in h and "Esperando guía" in h and "guía LP1" in h


def test_pestana_semana():
    from herramientas import revisar
    e = {"semana": "2026-W51", "propuestos": [{"numero": 1, "producto": "Desmenuzador", "puntaje": 78, "intencion": 12,
                                                "quejas": 2, "pasa": True, "motivos": [], "videos": 7}],
         "elegidos": [{"orden": 1, "producto": "Desmenuzador", "link": None, "estado": "validando",
                       "videos": {"pendiente/libre": 3, "pendiente/sin revisar": 4}}]}
    h = revisar.pagina([], "semana", extra={"semana": e})
    assert "Validando proveedor" in h and "3 videos libres" in h and "elegir 1 y 3" in h


def test_semana_muestra_el_analisis_y_el_certificado():
    from herramientas import revisar
    est = {"semana": "2026-W51", "propuestos": [{
        "numero": 1, "producto": "moledor eléctrico", "puntaje": 82, "pasa": True, "motivos": [], "intencion": 30, "quejas": 0,
        "problema": 7, "novedad": 6, "valor": 4, "icp": 8, "facil": 9, "ganadores": 11,
        "razones": {"valor": "plástico delgado y motor pequeño para 107.900"}, "veredicto": "Vende por el efecto wow.",
        "proveedor": {"encontrado": True, "link": "https://es.aliexpress.com/item/1.html", "costo": 13.4, "stock": 12, "respaldo": 3},
        "links": [{"url": "https://www.tiktok.com/@a/video/1", "vistas": 5400000, "intencion": 62, "instagram": "libre",
                   "certificado": "34 reels revisados dentro de Instagram"}]}], "elegidos": []}
    h = revisar.semana_html(est)
    assert "plástico delgado" in h and "Vende por el efecto wow" in h and "34 reels" in h and "certificado" in h


def test_pestana_avisos_y_stock_en_tienda():
    from herramientas import revisar
    import datetime as dt
    av = [{"id": 1, "creada": dt.datetime.now(dt.timezone.utc), "tipo": "cambio_proveedor", "producto": "Organizador",
           "texto": "El proveedor se agotó. Cambié solo a otro vendedor.", "link": "https://es.aliexpress.com/item/777.html"}]
    h = revisar.pagina([], "avisos", extra={"avisos": av})
    assert "Proveedor cambiado" in h and "Organizador" in h and "item/777" in h
    assert "1 aviso(s)" in revisar.pagina([], "inicio", extra={"avisos": av})
    t = revisar.tarjeta_tienda({"titulo": "X", "stock": "ok", "unidades": 30, "proveedor_link": "https://es.aliexpress.com/item/1.html"})
    assert "Proveedor: 30 unidades" in t and "Ver proveedor" in t
    assert "Agotado: sin proveedor" in revisar.tarjeta_tienda({"titulo": "X", "stock": "agotado"})
