import datetime as dt
import os
import sys
from pathlib import Path

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import semana  # noqa: E402


def test_intencion_cuenta_pedidos_compradores_y_quejas():
    r = semana.intencion(["dónde lo compro?", "precio", "lo quiero ya", "jaja qué bueno", "lo compré y no sirve",
                          "yo lo tengo y me encanta", "", "", "", ""])
    assert r["pide"] == 30 and r["compradores"] == 2 and r["quejas"] == 10


def test_mismo_producto_por_nombre():
    a, b = semana.clave_producto("Desmenuzador de pollo"), semana.clave_producto("Desmenuzador de pollo rápido y fácil")
    assert semana.parecido(a, b)
    assert not semana.parecido(a, semana.clave_producto("Dispensador de aceite 2 en 1"))


def test_pasa_solo_con_los_filtros_de_luis():
    v = lambda vistas, i=10: {"vistas": vistas, "intencion": i}
    bueno = {"videos": [v(2_000_000)] + [v(150_000)] * 5, "intencion": 12, "quejas": 2, "marca": False}
    assert semana.pasa(bueno)[0]
    assert not semana.pasa({**bueno, "videos": [v(900_000)] + [v(150_000)] * 5})[0]   # sin video de 1 M
    assert not semana.pasa({**bueno, "videos": bueno["videos"][:4]})[0]                 # menos de 6 videos
    assert not semana.pasa({**bueno, "intencion": 2})[0]                                # nadie lo pide
    assert not semana.pasa({**bueno, "quejas": 8})[0]                                   # muchas quejas


def test_franjas_lunes_a_sabado_y_domingo_no(monkeypatch):
    monkeypatch.setattr(semana, "ahora_co", lambda: dt.datetime(2026, 12, 15, 11, 30))  # martes
    assert semana.franja() == 0
    monkeypatch.setattr(semana, "ahora_co", lambda: dt.datetime(2026, 12, 15, 17, 30))
    assert semana.franja() == 1
    monkeypatch.setattr(semana, "ahora_co", lambda: dt.datetime(2026, 12, 15, 21, 0))
    assert semana.franja() is None
    monkeypatch.setattr(semana, "ahora_co", lambda: dt.datetime(2026, 12, 20, 11, 30))  # domingo
    assert semana.franja() is None
    assert "domingo" in semana.publicar()["nota"]


def test_el_domingo_se_prepara_la_semana_que_viene():
    assert semana.semana_objetivo(dt.datetime(2026, 12, 20, 14, 0)) == semana.semana_de(dt.datetime(2026, 12, 21, 6, 0))
    assert semana.semana_objetivo(dt.datetime(2026, 12, 15, 14, 0)) == semana.semana_de(dt.datetime(2026, 12, 15, 6, 0))


def test_mensaje_de_la_propuesta():
    c = {"producto": "Desmenuzador de pollo", "puntaje": 78, "pasa": True, "motivos": [], "intencion": 12, "quejas": 2,
         "problema": 7, "novedad": 6, "valor": 7, "icp": 9, "facil": 9,
         "videos": [{"vistas": 5_500_000, "url": "https://www.tiktok.com/@a/video/1"}]}
    m = semana.mensaje_propuesta([c], 20)
    assert "1. ✅ Desmenuzador de pollo" in m and "5.5 M" in m and "elegir 1 y 3" in m
    assert "1) 5.5 M: https://www.tiktok.com/@a/video/1" in m  # todos los videos con su link


def test_puntaje_premia_intencion_y_videos():
    base = {"problema": 7, "novedad": 6, "valor": 7, "icp": 9, "facil": 9, "videos": [{}] * 6, "intencion": 15}
    assert semana.puntaje(base) > semana.puntaje({**base, "intencion": 2}) > semana.puntaje({**base, "intencion": 2, "videos": [{}]})


class _DB:
    def __init__(self): self.sql = []
    def execute(self, q, p=()):
        self.sql.append((q, p))
        class R:
            def fetchall(_): return []
            def fetchone(_): return None
        return R()


def test_proponer_completo_con_datos_falsos(monkeypatch):
    import ia
    from trabajador import video_del_producto as vdp
    db = _DB()
    enviados = []
    monkeypatch.setattr(semana, "conectar", lambda: db)
    monkeypatch.setattr(semana, "ya_usados", lambda db: set())
    monkeypatch.setattr(semana, "avisar", lambda m: enviados.append(m))
    monkeypatch.setattr(semana.time, "sleep", lambda s: None)
    monkeypatch.setattr(semana, "FUENTE", "videos")
    t = 1_790_000_000
    def video(i, vistas, titulo="mira esto para la cocina, no sabía que lo necesitaba"):
        return {"video_id": str(i), "id": str(i), "title": titulo, "play_count": vistas, "create_time": t,
                "cover": f"c{i}", "region": "MX", "author": {"unique_id": f"u{i}"}}
    def buscar(q, orden="most-liked", fecha="last-6-months"):
        if q == "desmenuzador de pollo":
            return [video(i, 200_000 + i) for i in range(10, 27)]
        return [video(1, 5_000_000)]
    monkeypatch.setattr(semana, "buscar", buscar)
    monkeypatch.setattr(semana, "identificar", lambda v: {"producto": "Desmenuzador de pollo", "busqueda": "desmenuzador de pollo",
                                                          "es_producto": True, "hogar": True, "marca": False, "problema": 7,
                                                          "novedad": 6, "valor": 7, "icp": 9, "facil": 9})
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"x")
    monkeypatch.setattr(semana, "confirmar_videos", lambda p, ref, vids: vids)
    monkeypatch.setattr(semana, "comentarios", lambda v: ["dónde lo compro"] * 3 + ["jaja"] * 17)
    monkeypatch.setattr(semana, "proveedor", lambda c, img, fx: {"encontrado": True, "link": "https://es.aliexpress.com/item/1.html",
                                                                  "img": "https://ae/1.jpg", "costo": 6.5, "envio": 3.2,
                                                                  "dias": "10-15", "venta": 69900, "gana": 52000,
                                                                  "venta2": 119900, "gana2": 90000, "pedidos": 2300})
    fichas = []
    from trabajador import avisar as av
    monkeypatch.setattr(av, "enviar", lambda m: enviados.append(m))
    monkeypatch.setattr(av, "enviar_ficha", lambda f, t, b: fichas.append((f, t, b)))
    monkeypatch.setattr(semana, "en_instagram", lambda url, t="", p="": "libre")
    r = semana.proponer(forzar=True)
    c = r["candidatos"][0]
    assert c["pasa"] and len(c["videos"]) >= 6 and c["intencion"] == 15 and c["libres"] == 6
    assert any("INSERT INTO bm.semana_candidatos" in q for q, _ in db.sql)
    foto, txt, botones = fichas[0]
    assert foto == "https://ae/1.jpg" and "DESMENUZADOR DE POLLO" in txt and "▰" in txt and "$69.900" in txt
    assert "NO están en Instagram" in txt
    assert len(txt) <= 1024 and sum(len(f) for f in botones) == 7  # 6 videos + proveedor
    assert len(enviados) == 2  # encabezado y cómo elegir


def test_solo_salen_los_reels_de_la_semana(tmp_path, monkeypatch):
    import json, subprocess
    salida = tmp_path / "resultado.json"
    env = {**os.environ, "TAREA_DATOS": json.dumps({"carpeta": "viejo"}), "MEDIOS_DIR": str(tmp_path)}
    subprocess.run([sys.executable, str(RAIZ / "contenido" / "cadena_publicar.py")], cwd=tmp_path, env=env, check=True)
    assert "sistema de la semana" in json.loads(salida.read_text())["nota"]


def test_sin_tiempo_no_sigue_revisando_instagram(monkeypatch):
    from trabajador import semana
    revisados = []
    monkeypatch.setattr(semana, "en_instagram", lambda url, t="", p="": revisados.append(url) or "libre")
    monkeypatch.setattr(semana, "_INICIO", semana.time.time() - 100_000)
    c = {"videos": [{"video_id": str(i), "url": f"u{i}", "vistas": 1} for i in range(8)]}
    semana.verificar_instagram(c, None)
    assert revisados == [] and c["libres"] == 0


def test_caro_para_lo_que_es_no_pasa():
    from trabajador import semana
    c = {"videos": [{"vistas": 2_000_000}] * 6, "intencion": 10, "quejas": 1,
         "proveedor": {"encontrado": True, "venta": 160000, "valor_precio": 4}}
    ok, motivos = semana.pasa(c)
    assert not ok and motivos == ["caro para lo que es (4/10)"]


def test_candidato_de_tiktok_shop_usa_sus_videos_de_afiliadas(monkeypatch):
    from trabajador import semana, video_del_producto as vdp
    import ia
    import ojos
    import tiktok
    vids = [{"video_id": str(i), "url": f"https://www.tiktok.com/@a{i}/video/{i}", "play_count": 300_000 + i * 300_000, "title": "lo amo",
             "author": {"unique_id": f"a{i}"}} for i in range(16)]
    monkeypatch.setattr(vdp, "shop_videos", lambda url, region: vids)
    monkeypatch.setattr(semana, "es_valido", lambda v, m: True)
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"img")
    monkeypatch.setattr(ojos, "ver", lambda *a, **k: {"producto": "Rallador de verduras", "hogar": True, "problema": 8,
                                                      "novedad": 7, "valor": 7, "icp": 8, "facil": 9})
    monkeypatch.setattr(semana, "comentarios", lambda v: ["dónde lo compro"] * 3 + ["jaja"] * 17)
    monkeypatch.setattr(tiktok, "bajar_mp4", lambda u: b"mp4")
    monkeypatch.setattr(ojos, "encontrar", lambda mp4, t, fx, foto_extra=None: {
        "encontrado": True, "link": "https://es.aliexpress.com/item/9.html", "img": "i", "venta": 99900, "gana": 52000,
        "costo": 9, "envio": 2, "dias": "11-16", "venta2": 179900, "gana2": 90000, "recorte": b"r"})
    monkeypatch.setattr(semana, "valor_precio", lambda c: None)
    (c, ref), motivo = semana.candidato_shop({"url": "u", "img": "i", "titulo": "rallador", "vendidos": 5000}, set(), {})
    assert motivo is None and ref == b"r" and len(c["videos"]) == 16 and c["intencion"] == 15 and c["ganadores"] == 16
    assert c["proveedor"]["encontrado"] and c["shop"]["vendidos"] == 5000 and c["pasa"]


def test_shop_con_pocos_videos_no_sigue(monkeypatch):
    from trabajador import semana, video_del_producto as vdp
    monkeypatch.setattr(vdp, "shop_videos", lambda url, region: [{"video_id": "1", "play_count": 5}])
    monkeypatch.setattr(semana, "es_valido", lambda v, m: False)
    res, motivo = semana.candidato_shop({"url": "u", "img": "i", "titulo": "x", "vendidos": 1}, set(), {})
    assert res is None and "solo 0 videos" in motivo


def test_los_validados_sin_revisar_quedan_para_la_proxima_busqueda():
    from trabajador import semana

    class DB:
        def __init__(self): self.sql = []
        def execute(self, q, p=()):
            self.sql.append((q, p))
            class R:
                def fetchall(_): return [({"id": "7", "titulo": "rallador", "url": "u", "img": "i", "vendidos": 900},)]
            return R()

    db = DB()
    assert semana.pendientes(db)[0]["id"] == "7"
    semana.guardar_pendientes(db, [{"id": "9", "titulo": "x", "url": "u", "img": "i", "vendidos": 1, "_vids": [1]}])
    q, p = db.sql[-1]
    assert "INSERT INTO bm.semana_pendientes" in q and p[0] == "9" and "_vids" not in p[1]


def test_certificado_solo_es_libre_con_pruebas_de_revision():
    from trabajador import semana
    bueno = {"dentro_ig": "34 reels revisados dentro de Instagram", "ok": 3, "cuadros": 30, "revisados": ["a", "b"],
             "perfil_existe": False}
    assert semana.certificar([], bueno)[0] == "libre"
    # 16-dic: sin búsqueda de reels, vale si el creador NO tiene Instagram (visto adentro) + 2 métodos + cuadros
    assert semana.certificar([], {**bueno, "dentro_ig": "0 reels revisados dentro de Instagram"})[0] == "libre"
    assert semana.certificar([], {**bueno, "dentro_ig": "0 reels", "perfil_existe": None})[0] == "sin_certificar"
    assert semana.certificar([], {**bueno, "dentro_ig": "0 reels", "cuadros": 0})[0] == "sin_certificar"
    assert semana.certificar([], {**bueno, "ok": 1})[0] == "sin_certificar"
    assert semana.certificar([], {**bueno, "dudosos": ["x"]})[0] == "dudoso"
    assert semana.certificar(["https://instagram.com/reel/1"], bueno)[0] == "en_instagram"
    est, cert = semana.certificar([], bueno)
    txt = semana.certificado_producto(1, {"producto": "moledor", "videos": [{"url": "u", "cert": {"estado": est, **cert}}]})
    assert "LIBRE" in txt and "34 reels" in txt


def test_busqueda_vacia_no_borra_la_lista_de_la_semana():
    from trabajador import semana

    class DB:
        def __init__(self): self.sql = []
        def execute(self, q, p=()):
            self.sql.append(q)
            class R:
                def fetchone(_): return (1,)
            return R()

    db = DB()
    r = semana.terminar_lista(db, "2026-W51", [], {}, 0, fuente="TikTok Shop")
    assert r["candidatos"] == [] and not any("DELETE" in q for q in db.sql)
    r = semana.terminar_lista(db, "2026-W51", [{"producto": "x", "pasa": False, "puntaje": 10, "proveedor": {}}], {}, 5)
    assert not any("DELETE" in q for q in db.sql)  # ninguno nuevo pasa y la anterior sí: se conserva
    assert "NADA" in semana.mensaje_propuesta([], 0)


def test_tandas_ordenan_despues_de_las_semanas_y_por_fecha():
    a = semana.nuevo_lote(dt.datetime(2026, 12, 16, 15, 40))
    b = semana.nuevo_lote(dt.datetime(2026, 12, 23, 9, 5))
    assert "2026-W51" < a < b and a == "L202612161540"
    assert semana.ordenar_cola([(b, 1, "x"), ("2026-W51", 1, "y"), (a, 2, "z")])[0][1:] == (1, "y")


def test_la_busqueda_ya_no_tiene_dia_fijo():
    from trabajador import cola
    assert not any(t in ("semana_proponer", "semana_chequeo") for t, *_ in cola.PROGRAMADAS)
    assert not any(t == "semana_vigilar" for t, _ in cola.PERIODICAS)  # 18-dic: el español quedó en pausa


def test_vigilar_pausada_no_busca(monkeypatch):
    class DB:
        def __init__(self): self.sql = []
        def execute(self, q, p=()):
            self.sql.append(q)
            class R:
                def fetchall(s): return []
                def fetchone(s): return (1,) if "pausa_busqueda" in q else None
            return R()
    db = DB()
    monkeypatch.setattr(semana, "conectar", lambda: db)
    monkeypatch.setattr(semana, "ahora_co", lambda: dt.datetime(2026, 12, 16, 10, 0))
    monkeypatch.setattr(semana, "avisar", lambda m: None)
    r = semana.vigilar()
    assert "pausada" in r["nota"] and not any("tareas" in q for q in db.sql)


def test_si_scrapecreators_cae_la_busqueda_sigue_por_apify(monkeypatch):
    from trabajador import video_del_producto as vdp
    import apify_tiktok
    llamadas = []
    monkeypatch.setenv("SCRAPECREATORS_KEY", "k")
    monkeypatch.setattr(vdp.time, "sleep", lambda s: None)

    class R:
        status_code = 500
        def json(self): return {}
    monkeypatch.setattr(vdp.requests, "get", lambda *a, **k: llamadas.append(1) or R())
    monkeypatch.setattr(apify_tiktok, "buscar", lambda q: [{"video_id": "1", "fuente": "apify"}])
    monkeypatch.setattr(apify_tiktok, "comentarios", lambda url: ["lo quiero"])
    semana.REPUESTO.update(usado=0, motivo="")
    assert semana.buscar("organizador") == [{"video_id": "1", "fuente": "apify"}]
    assert len(llamadas) == 3  # 3 intentos antes del repuesto
    assert semana.comentarios({"url": "https://www.tiktok.com/@a/video/1"}) == ["lo quiero"]
    assert semana.REPUESTO["usado"] == 2 and "500" in semana.REPUESTO["motivo"]


def test_sin_creditos_va_directo_al_repuesto(monkeypatch):
    from trabajador import video_del_producto as vdp
    import apify_tiktok
    llamadas = []
    monkeypatch.setenv("SCRAPECREATORS_KEY", "k")

    class R:
        status_code = 402
        def json(self): return {"message": "no credits"}
    monkeypatch.setattr(vdp.requests, "get", lambda *a, **k: llamadas.append(1) or R())
    monkeypatch.setattr(apify_tiktok, "buscar", lambda q: [])
    semana.REPUESTO.update(usado=0, motivo="")
    semana.buscar("x")
    assert len(llamadas) == 1 and "402" in semana.REPUESTO["motivo"]


def test_shop_no_vuelve_a_contar_los_mismos(monkeypatch):
    contados = []
    guardados = []

    class DB:
        def execute(self, q, p=()):
            class R:
                def fetchall(s):
                    return [("ya1",), ("ya2",)] if "FROM bm.semana_contados" in q else []
                def fetchone(s): return None
            if q.startswith("INSERT INTO bm.semana_contados"):
                guardados.append(p[0])
            return R()
    prods = [{"id": i, "titulo": i, "url": i, "img": "", "vendidos": 1} for i in ("ya1", "ya2", "n1", "n2")]
    monkeypatch.setattr(semana, "productos_shop", lambda: prods)
    monkeypatch.setattr(semana, "pendientes", lambda db: [])
    monkeypatch.setattr(semana, "guardar_pendientes", lambda db, xs: None)
    monkeypatch.setattr(semana, "videos_ganadores_shop", lambda x: contados.append(x["id"]) or [])
    monkeypatch.setattr(semana, "terminar_lista", lambda db, sem, c, r, n, fuente="": {"candidatos": [], "anclas": n})
    monkeypatch.setattr(semana, "avisar", lambda m: None)
    import sys, types
    monkeypatch.setitem(sys.modules, "radar", types.SimpleNamespace(tasas=lambda: {}))
    semana.RESUMEN.clear()
    semana.preparar_lista_shop(DB(), "L1")
    assert contados == ["n1", "n2"] and guardados == ["n1", "n2"]
    assert "me salté 2" in semana.RESUMEN[0]


def test_ganadores_busca_mas_y_para_al_llegar(monkeypatch):
    llamadas = []
    n = iter(range(10_000))

    def falso(q, orden="most-liked", fecha="last-6-months"):
        llamadas.append((q, orden))
        return [{"video_id": str(next(n)), "play_count": 200_000, "title": "#organizacion"} for _ in range(6)]
    monkeypatch.setattr(semana, "buscar", falso)
    from trabajador import producto_primero as pp
    monkeypatch.setattr(pp, "es_negocio", lambda v: False)
    total, _ = semana.ganadores({"producto": "organizador giratorio", "busqueda": "organizador de especias"})
    assert total >= semana.MIN_GANADORES and len(llamadas) == -(-semana.MIN_GANADORES // 6)  # para apenas llega


def test_solo_hashtags_cuenta_como_espanol():
    from trabajador import descubrir
    assert descubrir.en_espanol({"title": "#organizacion #orden ✨", "region": ""})
    assert not descubrir.en_espanol({"title": "Kitchen gadget you must have", "region": ""})
