"""18-dic: ensayo Estados Unidos. Simulados: ScrapeCreators, Whisper, la IA y CJ."""
import pytest
import os
import sys
from pathlib import Path

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import ensayo_usa as eu  # noqa: E402

@pytest.fixture(autouse=True)
def _parametros_de_antes(monkeypatch):
    """Estas pruebas cuidan la LÓGICA con los parámetros con que se escribieron; los de hoy se prueban en test_estrategia_cj.py."""
    from trabajador import nota_video as nv, proveedores
    monkeypatch.setattr(nv, "MIN_GANADORES", 3)
    monkeypatch.setattr(nv, "PISO_VISTAS", 100_000)
    monkeypatch.setattr(proveedores, "MAX_DIAS_US", 14)


def test_pide_en_ingles():
    t = ["Where can I get this??", "link please", "need this in my life", "added to cart", "so cute", "lol",
         "how much is it", "What's it called?", "my dog would hate this", "nice"]
    c = eu.intencion(t)
    assert c["leidos"] == 10 and c["pide"] == 60


def test_descripcion_no_inglesa():
    assert eu.descripcion_no_inglesa("Mira este cepillo que me cambió la vida para la casa")
    assert not eu.descripcion_no_inglesa("This saves my back and arms #cleaning")
    assert not eu.descripcion_no_inglesa("#cleaning #homefinds ✨")


def test_shop_videos_pide_los_videos_de_afiliadas(monkeypatch):
    from trabajador import video_del_producto as vdp
    pedidos = []
    monkeypatch.setattr(vdp, "_pedir", lambda ruta, **k: pedidos.append(k) or {"related_videos": [
        {"item_id": "9", "url": "https://www.tiktok.com/@ana/video/9", "play_count": "120000"}]})
    vs = vdp.shop_videos("u", "US")
    assert pedidos[0]["get_related_videos"] == "true" and vs[0]["play_count"] == 120000


def test_precio_de_tiktok_shop():
    from trabajador import video_del_producto as vdp
    assert vdp._precio({"product_price_info": {"sale_price_decimal": "24.99"}}) == 24.99
    assert vdp._precio({"price": "$12"}) == 12.0
    assert vdp._precio({}) == 0.0


def _vid(i, vistas, titulo="this changed my kitchen"):
    return {"video_id": str(i), "url": f"https://t/@a{i}/video/{i}", "play_count": vistas, "create_time": 1_790_000_000,
            "title": titulo, "cover": f"c{i}", "author": {"unique_id": f"a{i}"}}


def _probar_con(monkeypatch, vids, proveedor_ok=True, stock=5000, comentarios=None, numeros=None, seguidores=1000, demo=True,
                coherente=True, promesa=None, respaldos=(), igual=None):
    import ia
    from trabajador import promesa_video as pvid
    import ojos
    from trabajador import nota_video as nv
    from trabajador import semana, simulacro
    from trabajador import video_del_producto as vdp
    llamadas = {"videos": 0}

    def shop(url, region):
        llamadas["videos"] += 1
        return [dict(v) for v in vids]
    monkeypatch.setattr(vdp, "shop_videos", shop)
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: (u or "x").encode())
    monkeypatch.setattr(ojos, "ver", lambda p, b, **k: {"videos": [
        {"n": j, "mismo": True, "texto": "en", "negocio": False} for j in range(1, (len(b) - 2) // 2 + 1)]})
    monkeypatch.setattr(eu, "idioma_audio", lambda v: "otro" if v["video_id"] == "1" else "ingles")
    monkeypatch.setattr(semana, "comentarios", comentarios or (lambda v: ["where can i buy this"] * 5 + ["cute"] * 15))
    monkeypatch.setattr(nv, "numeros", numeros or (lambda url: {"compartidos": 6000, "guardados": 12000, "duracion": 15, "hd": True}))
    monkeypatch.setattr(nv, "seguidores", lambda a: seguidores)
    monkeypatch.setattr(nv, "mirar", lambda mp4, ref, prod: (demo, 9, ""))
    monkeypatch.setattr(simulacro, "_mp4", lambda url: url.encode())
    from trabajador import video_igual
    monkeypatch.setattr(video_igual, "juzgar", lambda mp4, f, t, v="": (igual or (lambda u: ("si", "")))(mp4.decode()))
    uno = [{"pieza": "brush", "es": "cepillo", "cantidad": 1, "principal": True}]
    monkeypatch.setattr(pvid, "promesa", lambda mp4, prod, voz, texto, dur: promesa(texto) if promesa else uno)
    monkeypatch.setattr(pvid, "paquete", lambda pv: pv.get("trae") or "brush")
    monkeypatch.setattr(pvid, "falta", lambda prom, paq, foto=None, ver=None: None if prom is None else [
        x["es"] for x in prom if paq and x["pieza"] not in paq])
    monkeypatch.setattr(eu, "proveedor_cj", lambda p, tok=None: {"ok": True, "respaldos": list(respaldos), "costo": 5, "envio": 4, "venta": 39.99, "ganancia": 27.79}
                        if proveedor_ok else {"ok": False, "motivo": "CJ no tiene el mismo producto"})
    monkeypatch.setattr(eu, "coherencia_proveedor", lambda p, pv: {"coherente": coherente, "motivo": "es un engranaje de repuesto"})
    monkeypatch.setattr(eu, "unidades_proveedor", lambda pv: stock)
    r = eu.probar({"nombre": "Cepillo", "titulo": "Brush", "vendidos": 5000, "url": "u", "img": "ref", "precio": 39.99})
    return r, llamadas


def test_sin_proveedor_no_se_gastan_videos(monkeypatch):
    r, ll = _probar_con(monkeypatch, [_vid(0, 900_000)], proveedor_ok=False)
    assert ll["videos"] == 0 and not r["valido"] and r["sirven"] == 0 and r["motivo"].startswith("sin proveedor")


def test_proveedor_que_manda_otra_cosa_no_gasta_videos(monkeypatch):
    """21-dic: el trapeador tenía de proveedor un engranaje. Se detecta en el paso del proveedor, antes de los videos."""
    r, ll = _probar_con(monkeypatch, [_vid(0, 900_000)], coherente=False)
    assert ll["videos"] == 0 and not r["valido"] and "engranaje" in r["motivo"] and not r["proveedor"]["ok"]
    r, ll = _probar_con(monkeypatch, [_vid(0, 900_000)], coherente=None)  # la IA no respondió: no se da por bueno
    assert ll["videos"] == 0 and not r["valido"]


def test_producto_valido_con_3_ganadores(monkeypatch):
    vids = [_vid(0, 900_000), _vid(1, 600_000), _vid(2, 500_000, "mira que bueno para la casa de mi mamá"),
            _vid(3, 400_000), _vid(4, 10_000), _vid(5, 800_000), _vid(6, 700_000)]
    r, _ = _probar_con(monkeypatch, vids)
    m = {v["url"].rsplit("/", 1)[1]: v for v in r["videos"]}
    assert m["1"]["motivo"] == "habla en otro idioma" and m["2"]["motivo"] == "descripción en otro idioma"
    assert "menos de" in m["4"]["motivo"]
    assert all(m[k]["ganador"] and m[k]["nota"] >= 70 for k in ("0", "3", "5", "6"))
    assert r["valido"] and r["ganadores"] == 4 and r["sirven"] == 4


def test_lo_que_dice_el_video_lo_manda_el_proveedor(monkeypatch):
    """22-dic (Luis): si la del video vende un combo, sale ese video, no el producto; si otro proveedor lo manda, se usa ese."""
    b = {"pieza": "brush", "es": "cepillo", "cantidad": 1, "principal": True}
    d = {"pieza": "plunger", "es": "destapador", "cantidad": 1, "principal": False}
    vids = [_vid(0, 900_000), _vid(3, 400_000), _vid(5, 800_000), _vid(6, 700_000, "my combo deal")]
    prom = lambda t: [b, d] if "combo" in t else [b]
    r, _ = _probar_con(monkeypatch, vids, promesa=prom)
    m = {v["url"].rsplit("/", 1)[1]: v for v in r["videos"]}
    assert r["valido"] and r["sirven"] == 3 and not m["6"]["ganador"] and "destapador" in m["6"]["motivo"]
    assert m["6"]["promete"] == ["1 cepillo", "1 destapador"]
    r, _ = _probar_con(monkeypatch, vids, promesa=prom, respaldos=[{"pid": "B", "trae": "brush plunger"}])
    assert r["sirven"] == 4 and r["proveedor"]["pid"] == "B"
    r, _ = _probar_con(monkeypatch, vids, promesa=lambda t: [b, d])  # todos prometen el kit y nadie lo manda
    assert not r["valido"] and r["sirven"] == 0
    r, _ = _probar_con(monkeypatch, vids, promesa=lambda t: None)  # la IA no respondió: no se da por bueno
    assert not r["valido"]


def test_video_de_otro_modelo_no_valida(monkeypatch):
    """23-dic (Luis: "en automático antes de validar"): el video muestra 5 niveles y el proveedor manda 4."""
    vids = [_vid(0, 900_000), _vid(3, 400_000), _vid(5, 800_000), _vid(6, 700_000)]
    r, _ = _probar_con(monkeypatch, vids, igual=lambda u: ("no", "5 niveles; manda 4") if u.endswith("/6") else ("si", ""))
    assert r["valido"] and r["sirven"] == 3 and any("5 niveles" in (v["motivo"] or "") for v in r["videos"])
    r, _ = _probar_con(monkeypatch, vids, igual=lambda u: ("no", "otro color") if u[-1] in "56" else ("si", ""))
    assert not r["valido"] and r["sirven"] == 0  # solo 2 del producto exacto: no se sube
    r, _ = _probar_con(monkeypatch, vids, igual=lambda u: (None, "sin IA"))
    assert not r["valido"]


def test_con_menos_de_3_ganadores_no_se_valida(monkeypatch):
    r, _ = _probar_con(monkeypatch, [_vid(0, 900_000), _vid(3, 400_000)])
    assert r["ganadores"] == 2 and not r["valido"] and r["sirven"] == 0 and "hacen falta 3" in r["motivo"]


def test_video_flojo_no_es_ganador_y_no_gasta_comentarios(monkeypatch):
    pedidos = []
    r, _ = _probar_con(monkeypatch, [_vid(0, 900_000)], seguidores=5_000_000,
                       numeros=lambda url: {"compartidos": 10, "guardados": 10, "duracion": 120, "hd": False},
                       comentarios=lambda v: pedidos.append(v) or ["lol"])
    assert not r["videos"][0]["ganador"] and "comparte" in r["videos"][0]["motivo"] and pedidos == []


def test_nota_video():
    from trabajador import nota_video as nv
    top = {"vistas": 1_000_000, "seguidores": 50_000, "compartidos": 8000, "guardados": 15000, "pide": 12, "demo": True,
           "duracion": 12, "hd": True, "dias": 20}
    assert nv.nota(top) == 100
    flojo = {**top, "seguidores": 2_000_000, "compartidos": 100, "guardados": 200, "pide": 1, "demo": False, "duracion": 90}
    assert nv.nota(flojo) < 40 and "flojo en" in nv.porque(flojo)
    sin_medir = {"vistas": 1_000_000}
    assert 40 <= nv.nota(sin_medir) <= 60  # lo que no se midió cuenta la mitad
    assert nv.techo({**flojo, "pide": None, "demo": None}) > nv.nota(flojo)


def test_calendario_pone_todos_los_ganadores_sin_repetir_producto_el_mismo_dia():
    rs = []
    for k in range(4):
        rs.append({"producto": f"P{k}", "sirven": 8, "venden": k, "valido": True, "proveedor": {"ok": True},
                   "videos": [{"url": f"https://t/{k}/{i}", "vistas": 1000 * i, "ganador": i < 8, "nota": 70 + i}
                              for i in range(10)]})
    rs.append({"producto": "NoValido", "sirven": 0, "valido": False, "proveedor": {"ok": True},
               "videos": [{"url": "x", "vistas": 1, "ganador": True, "nota": 90}] * 2})
    rs.append({"producto": "SinProveedor", "sirven": 50, "venden": 50, "proveedor": {"ok": False},
               "videos": [{"url": "x", "vistas": 1}] * 50})
    cal = eu.calendario(rs)
    assert len(cal) == 32 and {c["producto"] for c in cal} == {"P0", "P1", "P2", "P3"}  # 8 días de 4
    for d in {c["dia"] for c in cal}:
        ps = [c["producto"] for c in cal if c["dia"] == d]
        assert len(ps) == 4 and len(set(ps)) == 4
    assert cal[0]["nota"] == 77  # la mejor nota de cada producto primero
    assert "Validados" in eu.resumen(rs, cal) and "No validados" in eu.resumen(rs, cal)


def test_calendario_corrida_vieja_sigue_igual():
    rs = [{"producto": "P", "sirven": 3, "venden": 1, "proveedor": {"ok": True},
           "videos": [{"url": f"u{i}", "vistas": 1} for i in range(3)] + [{"url": "m", "vistas": 1, "motivo": "otro"}]}]
    cal = eu.calendario(rs)
    assert [c["url"] for c in cal] == ["u0", "u1", "u2"]


def test_stock_eeuu_lee_el_inventario_por_bodega():
    r = {"data": [{"countryCode": "CN", "totalInventoryNum": 5000}, {"countryCode": "US", "totalInventoryNum": 120},
                  {"areaEn": "US Warehouse", "storageNum": "30"}]}
    assert eu.stock_eeuu(r) == 150
    assert eu.stock_eeuu({"data": {"inventories": [{"countryCode": "CN", "storageNum": 9}]}}) == 0
    assert eu.stock_eeuu({}) == 0


def test_proveedor_sigue_buscando_si_el_primero_no_tiene_bodega(monkeypatch):
    import gestor
    import ia
    import radar
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"x")
    monkeypatch.setattr(ia, "comparar_fotos", lambda a, b: {"mismo": "igual"})
    monkeypatch.setattr(gestor, "cj_por_imagen", lambda tok, u: [{"pid": "A", "img": "a", "precio": 5}, {"pid": "B", "img": "b", "precio": 6}])
    monkeypatch.setattr(gestor, "cj_por_nombre", lambda tok, en: [])
    def get(tok, ruta, **k):
        if ruta == "/product/query":
            return {"data": {"variants": [{"vid": k["pid"] + "1", "variantSellPrice": 6}]}}
        return {"data": [{"countryCode": "US", "storageNum": 50 if k["pid"] == "B" else 0}]}
    monkeypatch.setattr(radar, "cj_get", get)
    monkeypatch.setattr(radar, "cj_post", lambda tok, ruta, body: {"data": [{"logisticPrice": 4, "logisticAging": "2-5"}]})
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: None)
    r = eu.proveedor_cj({"img": "ref", "titulo": "t", "precio": 39.99}, tok="t", unidades=lambda pv: 500,
                        coherente=lambda p, pv: {"coherente": True})
    assert r["ok"] and r["pid"] == "B" and r["ganancia"] == round(39.99 * 0.92 - 6 - 4, 2)


def test_califica_proveedores_y_guarda_respaldos(monkeypatch):
    """21-dic (Luis): todos los proveedores del mismo producto se califican (stock, margen, envío, ventas, reseñas);
    gana el mejor y los demás quedan de respaldo. Sin stock suficiente, lento o sin margen: fuera."""
    todos = [{"fuente": "AliExpress", "pid": "AE1", "origen": "CN", "dias_max": 6, "ganancia": 25, "pedidos": 5000, "resenas": 97},
             {"fuente": "CJ", "pid": "CJ1", "origen": "US", "dias_max": 4, "ganancia": 30, "pedidos": 40},
             {"fuente": "CJ", "pid": "CJ2", "origen": "US", "dias_max": 5, "ganancia": 28},
             {"fuente": "AliExpress", "pid": "LENTO", "origen": "CN", "dias_max": 12, "ganancia": 40},
             {"fuente": "AliExpress", "pid": "POBRE", "origen": "US", "dias_max": 3, "ganancia": 8}]
    monkeypatch.setattr(eu, "_aliexpress", lambda p, cn: cn.extend(dict(x) for x in todos if x["fuente"] == "AliExpress"))
    monkeypatch.setattr(eu, "_cj", lambda p, tok, cn: cn.extend(dict(x) for x in todos if x["fuente"] == "CJ") or {"ok": False})
    stock = {"AE1": 9000, "CJ1": 3000, "CJ2": 20}
    r = eu.proveedor_cj({"img": "x", "titulo": "t"}, unidades=lambda pv: stock.get(pv["pid"]),
                        coherente=lambda p, pv: {"coherente": True})
    assert r["ok"] and r["pid"] in ("CJ1", "AE1") and r["nota"] > 0
    pids = {r["pid"]} | {x["pid"] for x in r["respaldos"]}
    assert pids == {"AE1", "CJ1"}  # CJ2 (20 unidades), LENTO (12 días) y POBRE (8 USD) quedan fuera
    # si la IA dice que no es el mismo producto completo, no entra ni como respaldo
    r = eu.proveedor_cj({"img": "x", "titulo": "t"}, unidades=lambda pv: stock.get(pv["pid"]),
                        coherente=lambda p, pv: {"coherente": pv["pid"] != "CJ1"})
    assert r["pid"] == "AE1" and r["respaldos"] == []


def test_nota_del_proveedor():
    alto = eu.calificar({"stock": 5000, "ganancia": 40, "origen": "US", "dias_max": 4, "pedidos": 1000, "resenas": 100})
    bajo = eu.calificar({"stock": 60, "ganancia": 21, "origen": "CN", "dias_max": 7, "pedidos": 3, "resenas": 91})
    assert alto == 100 and bajo < 60


def test_ganancia_desde_china_suma_arancel():
    r = eu._ganancia({}, 39.99, 5.0, 6.0, True)
    assert r["arancel"] == 4.0 and r["ganancia"] == round(39.99 * 0.92 - 5 - 6 - 4, 2)
    r = eu._ganancia({}, 39.99, 8.0, 5.0, False)
    assert r["arancel"] == 0 and r["ganancia"] == round(39.99 * 0.92 - 13, 2)


def test_calendario_prefiere_bodega_eeuu():
    rs = [{"producto": "China", "sirven": 9, "venden": 9, "proveedor": {"ok": True, "origen": "CN"},
           "videos": [{"url": f"c{i}", "vistas": 1} for i in range(9)]},
          {"producto": "USA", "sirven": 1, "venden": 0, "proveedor": {"ok": True, "origen": "US"},
           "videos": [{"url": "u0", "vistas": 1}]}]
    cal = eu.calendario(rs)
    assert cal[0]["producto"] == "USA"


import datetime as _dt  # noqa: E402

import pytest  # noqa: E402


@pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita Postgres real")
def test_busca_solo_cuando_falta_y_para_al_pasar_una_semana(monkeypatch):
    import psycopg
    from trabajador import cola, semana, usa
    def con():
        db = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                             options="-c search_path=bm,public")
        db.execute(eu.SQL)
        db.execute(semana.SQL)
        return db
    monkeypatch.setattr(cola, "conectar", con)
    db = con()
    db.execute(usa.SQL)
    db.execute("DELETE FROM bm.usa_videos; DELETE FROM bm.ensayo_shop WHERE version LIKE 'u20%'; "
               "DELETE FROM bm.semana_marcas WHERE clave LIKE 'ensayo_usa_u20%' OR clave LIKE 'usa_busqueda_corta:%'")
    avisos = []
    monkeypatch.setattr(semana, "avisar", lambda m: avisos.append(m))
    ps = [{"id": str(i), "nombre": f"P{i}", "titulo": f"T{i}", "vendidos": 100, "url": "u", "img": "i"} for i in range(10)]
    monkeypatch.setattr(eu, "productos", lambda excluir=frozenset(): ps)
    probados = []
    monkeypatch.setattr(eu, "probar", lambda p, tok=None: probados.append(p["nombre"]) or {
        "producto": p["nombre"], "valido": True, "sirven": 10, "venden": 0, "ganadores": 10, "proveedor": {"ok": True},
        "videos": [{"url": f"https://t/{p['nombre']}/{i}", "ganador": True, "nota": 80} for i in range(10)]})
    import radar
    monkeypatch.setattr(radar, "cj_token", lambda: "t")
    # la fila alcanza 10 días: no busca
    for i in range(40):
        db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video) VALUES (%s,'A','X',%s)", (i, f"v{i}"))
    assert "no hace falta" in eu.main()["nota"] and probados == []
    # queda 1 semana o menos (21 videos = 7 días): busca y para al pasar 1 semana (22 videos = 3 productos de 10)
    db.execute("DELETE FROM bm.usa_videos WHERE orden >= 21")
    db.execute("SELECT pg_advisory_unlock_all()")
    r = eu.main(_dt.datetime(2026, 12, 22, 12, tzinfo=_dt.timezone.utc))
    assert probados == ["P0", "P1", "P2"] and r["nuevos"] == 30 and r["meta"] == 22
    assert "Búsqueda Estados Unidos terminada" in avisos[-1]
    cal = eu.leer_todo(db)["__calendarios__"]
    assert len([c for c in cal if c["url"].startswith("https://t/P")]) == 30
    # terminada: no queda abierta; y con la fila llena no vuelve a buscar
    assert eu.corrida_abierta(db) is None
    import ia
    assert "busqueda_solo_gratis" in ia._SIN_SALDO and ia._claude("m", "p") is None  # nunca gasta en Claude
    ia._SIN_SALDO.clear()


def test_poco_stock_no_entra_ni_gasta_en_videos(monkeypatch):
    """21-dic (Luis: "no podemos tener stock tan bajo"): con menos de 50 unidades el producto no entra."""
    r, _ = _probar_con(monkeypatch, [], stock=20)
    assert r["valido"] is False and "20 unidades" in r["motivo"] and r["videos_total"] == 0


def test_si_el_oido_gratis_no_contesta_entra_el_del_servidor(monkeypatch):
    from contenido import preparar
    from trabajador import ensayo_usa as eu, simulacro
    monkeypatch.setattr(simulacro, "_mp4", lambda u: b"v")
    monkeypatch.setattr(preparar, "transcribir_groq", lambda f, detectar=False: None)

    def local(f, detectar=False):
        preparar.IDIOMA.update(ultimo="english", voz=True)
        return [{"t": "hi"}] * 9
    monkeypatch.setattr(preparar, "transcribir", local)
    assert eu.idioma_audio({"url": "u"}) == "ingles"
    monkeypatch.setattr(preparar, "transcribir", lambda *a, **k: 1 / 0)
    assert eu.idioma_audio({"url": "u"}) is None


def test_para_darlo_por_musica_coinciden_los_dos_oidos(monkeypatch):
    from contenido import preparar
    from trabajador import ensayo_usa as eu, simulacro
    monkeypatch.setattr(simulacro, "_mp4", lambda u: b"v")

    def oye(idioma, voz, n=9):
        def f(archivo, detectar=False):
            preparar.IDIOMA.update(ultimo=idioma, voz=voz)
            return [{"t": "x"}] * n
        return f
    monkeypatch.setattr(preparar, "transcribir_groq", oye("hindi", False))
    for local, espera in ((oye("hi", True), "otro"), (oye("jw", False), "sin_voz"), (oye("english", True), "ingles"), (oye("hi", None, 0), "sin_voz"), (lambda *a, **k: 1 / 0, "otro")):
        monkeypatch.setattr(preparar, "transcribir", local)
        assert eu.idioma_audio({"url": "u"}) == espera
