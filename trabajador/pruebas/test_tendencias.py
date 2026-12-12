import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trabajador import tendencias as t  # noqa: E402

AHORA = 1_800_000_000
DIA = 86400


def video(vid, autor, dias, vistas, comp=0.0, guard=0.0, coment=0.0):
    return {"video_id": vid, "author": {"unique_id": autor}, "create_time": AHORA - int(dias * DIA),
            "play_count": vistas, "share_count": int(vistas * comp), "collect_count": int(vistas * guard),
            "comment_count": int(vistas * coment), "digg_count": vistas // 20}


def test_prediccion_premia_velocidad_y_compartidos():
    lento = video("a", "x", 10, 50_000)
    rapido = video("b", "y", 1, 50_000, comp=0.01, guard=0.01, coment=0.005)
    assert t.prediccion(rapido, AHORA) > t.prediccion(lento, AHORA)
    assert 0 <= t.prediccion(rapido, AHORA) <= 100


def test_e3_acepta_reciente_y_viejo_sin_distribucion():
    assert t.es_candidato_e3(video("a", "x", 5, 100_000, coment=0.001), AHORA)
    assert t.es_candidato_e3(video("b", "x", 50, 900_000, coment=0.001), AHORA)       # testeo: hasta 90 días (Luis, 12-dic)
    assert not t.es_candidato_e3(video("b2", "x", 95, 900_000, coment=0.001), AHORA)  # más de 90 días y muy visto: no
    assert t.es_candidato_e3(video("c", "x", 120, 8_000, coment=0.002), AHORA)  # viejo casi sin distribución: sí


def test_e3_pide_comentarios_en_proporcion_a_las_vistas():
    assert not t.es_candidato_e3(video("a", "x", 5, 400_000, coment=0.0001), AHORA)  # 40 comentarios en 400 mil: entretiene
    assert t.es_candidato_e3(video("b", "x", 5, 40_000, coment=0.001), AHORA)         # 40 en 40 mil: conversación


def test_e3_no_acepta_video_sin_conversacion():
    assert not t.es_candidato_e3(video("a", "x", 5, 579_000, coment=0.000005), AHORA)  # 2 comentarios
    assert not t.es_candidato_e3(video("c", "x", 90, 8_000), AHORA)


def test_e1_sin_ventana_en_testeo_y_con_ventana_al_escalar():
    vs = [video(str(i), f"c{i}", 40 + i, 200_000) for i in range(5)]
    assert t.calificar_e1(vs, AHORA)[0] is not None  # testeo: los videos viejos también cuentan
    t.usar_fase("escalamiento")
    try:
        s, motivo, _ = t.calificar_e1(vs, AHORA)
        assert s is None and "últimos 14 días" in motivo
    finally:
        t.usar_fase("testeo")


def test_e1_un_creador_basta_en_testeo_no_en_escalamiento():
    vs = [video(str(i), "mismo", 2, 2_000) for i in range(5)]  # 1 creador, 1.000 vistas/día
    s, motivo, _ = t.calificar_e1(vs, AHORA)
    assert s is not None  # Luis (12-dic): en testeo 1 creador basta
    t.usar_fase("escalamiento")
    try:
        assert t.calificar_e1(vs, AHORA)[0] is None
    finally:
        t.usar_fase("testeo")


def test_e1_descarta_saturado():
    vs = [video(str(i), f"c{i}", 3, 3_000_000) for i in range(5)]
    s, motivo, _ = t.calificar_e1(vs, AHORA)
    assert s is None and "saturado" in motivo


def test_elegir_toma_producto_en_tendencia_y_salta_vistos():
    vs = [video(f"v{i}", f"c{i}", 1 + i, 120_000, comp=0.004, coment=0.001) for i in range(4)]
    vs += [video("z1", "solo", 2, 300_000)]
    nombres = {f"v{i}": "organizador de cocina" for i in range(4)}
    nombres["z1"] = "lámpara"
    elegidos, descartes = t.elegir(vs, nombres, vistos={"v0"}, ahora=AHORA)
    assert [x["producto"] for x in elegidos] == ["organizador de cocina"]
    assert elegidos[0]["video"]["video_id"] != "v0"
    assert any(d["producto"] == "lámpara" for d in descartes)


def test_senal_aliexpress_y_bono():
    buscar = lambda q, pais, n: ([{"orders": "350"}, {"lastest_volume": "2,400+"}, {"title": "x"}], {})
    s = t.senal_aliexpress("organizador", buscar)
    assert s == {"resultados": 3, "pedidos": 2400} and t.bono_aliexpress(s) == 15
    assert t.senal_aliexpress("x", lambda *a: ([{"title": "sin dato"}], {}))["pedidos"] is None
    assert t.bono_aliexpress({"pedidos": None}) == 0 and t.senal_aliexpress("x", lambda *a: 1 / 0) is None


def test_aliexpress_reordena():
    els = [{"producto": "a", "e1": 50, "e3": 50}, {"producto": "b", "e1": 49, "e3": 49}]
    t.con_aliexpress(els, lambda q, p, n: ([{"orders": 1000}] if q == "b" else [], {}))
    assert [x["producto"] for x in els] == ["b", "a"]


def test_memoria_de_decisiones():
    filas = [{"producto": "Sandalias de tiburón para ducha", "estado": "RECHAZADO", "motivo_rechazo": "fuera del nicho"},
             {"producto": "Organizador giratorio de especias", "estado": "PUBLICADO"},
             {"producto": "", "estado": "RECHAZADO"}]
    mem = t.memoria(filas, {"PUBLICADO"}, {"RECHAZADO"})
    assert len(mem["rechazados"]) == 1 and mem["aprobados"] == ["Organizador giratorio de especias"]
    els = [{"producto": "sandalia tiburón ducha", "e1": 90, "e3": 90},
           {"producto": "organizador de especias giratorio", "e1": 40, "e3": 40},
           {"producto": "lámpara recargable", "e1": 45, "e3": 40}]
    quedan, fuera = t.aplicar_memoria(els, mem)
    assert [x["producto"] for x in quedan] == ["organizador de especias giratorio", "lámpara recargable"]
    assert "fuera del nicho" in fuera[0]["motivo"]


def test_memoria_visual_descarta_y_premia():
    els = [{"producto": "sandalia", "e1": 90, "e3": 90, "video": {"cover": "c1"}},
           {"producto": "organizador", "e1": 40, "e3": 40, "video": {"cover": "c2"}},
           {"producto": "lámpara", "e1": 45, "e3": 40, "video": {"cover": "c3"}},
           {"producto": "sin foto", "e1": 10, "e3": 10, "video": {}}]
    tabla = {"c1": [{"tipo": "rechazado", "producto": "Sandalias tiburón", "motivo": "fuera del nicho", "parecido": 0.91}],
             "c2": [{"tipo": "aprobado", "producto": "Organizador especias", "parecido": 0.86},
                    {"tipo": "rechazado", "producto": "x", "parecido": 0.6}],
             "c3": [{"tipo": "rechazado", "producto": "algo", "parecido": 0.7}]}
    quedan, fuera = t.memoria_visual(els, lambda u: tabla[u])
    assert [x["producto"] for x in quedan] == ["lámpara", "organizador", "sin foto"] or \
           [x["producto"] for x in quedan][:2] == ["organizador", "lámpara"]
    assert "91%" in fuera[0]["motivo"] and "fuera del nicho" in fuera[0]["motivo"]
    assert next(x for x in quedan if x["producto"] == "organizador")["bono_memoria"] == 10


def test_memoria_visual_si_el_servicio_falla_no_rompe():
    els = [{"producto": "a", "e1": 1, "e3": 1, "video": {"cover": "c"}}]
    quedan, fuera = t.memoria_visual(els, lambda u: 1 / 0)
    assert len(quedan) == 1 and fuera == []


def test_testeo_flexible_escalamiento_exigente():
    v = video("a", "x", 10, 60_000, coment=0.0005)  # 30 comentarios
    try:
        t.usar_fase("testeo")
        assert t.es_candidato_e3(v, AHORA)
        t.usar_fase("escalamiento")
        assert not t.es_candidato_e3(v, AHORA)
        vs = [video(str(i), f"c{i}", 2, 30_000) for i in range(3)]  # 3 creadores, ~15.000 vistas/día
        assert t.calificar_e1(vs, AHORA)[0] is None  # escalamiento pide 5 creadores
        t.usar_fase("testeo")
        assert t.calificar_e1(vs, AHORA)[0] is not None
    finally:
        t.usar_fase("testeo")


def test_unificar_nombres_junta_el_mismo_producto():
    n = t.unificar_nombres({"a": "cepillo eléctrico de limpieza", "b": "cepillo de limpieza eléctrico",
                            "c": "cepillo electrico limpieza", "d": "lámpara de mesa", "e": ""})
    assert n["a"] == n["b"] == n["c"] and n["d"] == "lámpara de mesa" and n["e"] == ""


def test_relleno_completa_el_dia_en_testeo():
    vs = [video(f"v{i}", f"c{i}", 1 + i, 120_000, comp=0.004, coment=0.001) for i in range(4)]
    vs += [video("z1", "solo", 20, 5_000, coment=0.004)]  # crece lento (250 vistas/día): queda cerca
    nombres = {f"v{i}": "organizador de cocina" for i in range(4)}
    nombres["z1"] = "lámpara"
    elegidos, descartes = t.elegir(vs, nombres, vistos=set(), cuantos=6, ahora=AHORA)
    assert [x["producto"] for x in elegidos] == ["organizador de cocina", "lámpara"]
    assert elegidos[1]["relleno"] and not elegidos[0].get("relleno")
    assert all(d["producto"] != "lámpara" for d in descartes)
    t.usar_fase("escalamiento")
    try:
        assert [x["producto"] for x in t.elegir(vs, nombres, vistos=set(), cuantos=6, ahora=AHORA)[0]] == []
    finally:
        t.usar_fase("testeo")


def test_no_cuenta_ingredientes_de_supermercado():
    assert not t.se_puede_vender("vinagre blanco")
    assert not t.se_puede_vender("bicarbonato de sodio")
    assert t.se_puede_vender("escurridor de platos")
    assert t.se_puede_vender("salero de cerámica")
    assert not t.se_puede_vender("")


def test_fuera_tiendas_fisicas_y_hecho_en_casa():
    assert t.es_tienda_o_marca({"author": {"nickname": "MÖBLIS | Muebles & Decoración", "unique_id": "moblis.ec"}})
    assert t.es_tienda_o_marca({"author": {"nickname": "AVILA SHOPT 1", "unique_id": "avila.shopt.1"}})
    assert t.es_tienda_o_marca({"author": {"unique_id": "x"}, "is_ad": True})
    assert t.es_tienda_o_marca({"author": {"unique_id": "wandasolerr"}, "_tipo": "hecho_en_casa"})
    assert not t.es_tienda_o_marca({"author": {"nickname": "Caro en casa", "unique_id": "carohogar"}, "_tipo": "online"})


def test_nombrar_lee_producto_y_quien_publica():
    vs = [{"video_id": "1", "title": "secadora", "author": {"unique_id": "a"}},
          {"video_id": "2", "title": "almohadones", "author": {"unique_id": "b"}}]

    class IA:
        def texto(self, prompt):
            return {"1": {"p": "Secadora portátil", "t": "tienda_fisica"}, "2": "almohadones"}
    n = t.nombrar_productos(vs, IA())
    assert n == {"1": "secadora portátil", "2": "almohadones"} and vs[0]["_tipo"] == "tienda_fisica"


def test_filtro_clientas_deja_solo_con_ganas_de_comprar():
    import sys as _s
    from pathlib import Path as _P
    _s.path.insert(0, str(_P(__file__).resolve().parents[2] / "motor"))
    import escucha
    bromas = ["sabana de lesbianas", "cobijas jaja", "Por qué anuncian una cosa y es otra jajaja", "qué lindo"] * 5
    compran = ["precio?", "dónde lo compro", "lo quiero 😍", "envían a Colombia?", "info porfa", "qué bonito", "wow",
               "me interesa", "cuánto cuesta", "link"] * 2  # 20 comentarios (mínimo de testeo)
    els = [{"producto": "sábanas", "e1": 50, "e3": 60, "url_video": "u1"},
           {"producto": "escurridor", "e1": 45, "e3": 60, "url_video": "u2"},
           {"producto": "tapas", "e1": 40, "e3": 50, "url_video": "u3"}]
    cms = {"u1": bromas, "u2": compran, "u3": ["aún así se pierden", "tupper"]}
    q, f = t.filtro_clientas(els, cms.get, escucha.contar, objetivo=6, log=lambda *_: None)
    assert [x["producto"] for x in q] == ["escurridor"]
    assert {d["producto"] for d in f} == {"sábanas", "tapas"}
    assert q[0]["e3_algoritmo"] == 60 and q[0]["e3"] == 80.0  # 80% de intención → mitad algoritmo + mitad clientas


def test_modo_fresco_cuando_la_mayoria_ya_esta_en_instagram():
    ig = {"motivo": "Ya está (o muy probablemente está) en Instagram: x"}
    ok = {"motivo": "AliExpress · 60/100"}
    tasa, total = t.tasa_instagram([{"gestor": [ig, ig, ig, ig, ok, ok]}, {"gestor": [{"reintentar": True}]}, None])
    assert round(tasa, 2) == 0.67 and total == 6
    try:
        assert not t.modo_fresco(0.4, 10) and t.P["e3_max_dias"] == 90
        assert t.modo_fresco(tasa, total) and t.P["e3_max_dias"] == 7
        assert not t.es_candidato_e3(video("c", "x", 120, 8_000, coment=0.002), AHORA)  # viejos fuera
    finally:
        t.usar_fase("testeo")


def test_licencias_y_tiendas_fisicas_fuera():
    from trabajador import tendencias as t
    assert t.tiene_licencia("Cama para niños diseño Paw Patrol")
    assert t.tiene_licencia("", "Cama Kids Modelo PAW PATROL 🐾")
    assert t.tiene_licencia("termo Stanley")
    assert not t.tiene_licencia("Termo portátil de acero para comida", "cars y motos")
    assert t.es_tienda_o_marca({"author": {"nickname": "Colchones Giormely"}})


def test_con_proveedor_ordena_lo_que_se_consigue_primero():
    from trabajador import tendencias as t
    xs = [{"producto": "a", "e1": 50, "e3": 50, "video": {"cover": "u1"}},
          {"producto": "b", "e1": 40, "e3": 40, "video": {"cover": "u2"}}]
    buscar = lambda q, pais, n: ([{"img": q}], None)
    comparar = lambda fotos, imgs: [0.2] if imgs == ["a"] else [0.95]
    t.con_proveedor(xs, buscar, comparar, lambda y: y, lambda u: b"x")
    assert [x["producto"] for x in xs] == ["b", "a"] and xs[0]["parecido_proveedor"] == 0.95


def test_meta_del_dia_cuenta_solo_la_busqueda(monkeypatch):
    import json, types, sys
    from trabajador import descubrir
    filas = [{"estado": "PENDIENTE", "detalle": json.dumps({"origen": "automatico"})},
             {"estado": "PENDIENTE", "detalle": json.dumps({"origen": "manual"})},
             {"estado": "PENDIENTE", "detalle": "{}"},
             {"estado": "NO PASÓ", "detalle": json.dumps({"origen": "automatico"})}]

    class C:
        def __enter__(s): return s
        def __exit__(s, *a): return False
    fake = types.SimpleNamespace(conectar=lambda: C(), filas=lambda db, t, w, p, limite=100: filas)
    monkeypatch.setitem(sys.modules, "trabajador.n8n_tablas", fake)
    import trabajador
    monkeypatch.setattr(trabajador, "n8n_tablas", fake, raising=False)
    assert descubrir.validados_hoy() == 1


def test_carril_estricto_y_flexible():
    el = [{"producto": "a", "e1": 10, "e3": 10, "url_video": "u1"}, {"producto": "b", "e1": 50, "e3": 50, "url_video": "u2"},
          {"producto": "c", "e1": 10, "e3": 10, "url_video": "u3"}]
    datos = {"u1": {"total": 40, "intencion": 25, "queja": 2},   # cumple todo: estricto
             "u2": {"total": 14, "intencion": 15, "queja": 5},   # no llega al estricto, sí al flexible
             "u3": {"total": 6, "intencion": 50, "queja": 0}}    # ni al flexible
    q, fuera = t.filtro_clientas(el, lambda u: u, lambda u: datos[u], objetivo=5, log=lambda *a: None)
    assert [(x["producto"], x["carril"]) for x in q] == [("a", "estricto"), ("b", "flexible")]  # el estricto va primero
    assert [f["producto"] for f in fuera] == ["c"]
