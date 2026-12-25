import datetime as dt, json, sys
from pathlib import Path
from trabajador import cola


class DB:
    def __init__(self): self.sql = []
    def execute(self, q, p=()):
        self.sql.append((q, p)); return self
    def fetchone(self): return (7,)


def test_variables_pasa_solo_campos_conocidos():
    env = cola.variables("validar_links", {"links": ["a", "b"], "publicar": "si", "raro": "x"})
    assert env["LINKS"] == "a b" and env["PUBLICAR"] == "si" and "RARO" not in env


def test_reintento_google_solo_links_marcados():
    r = {"gestor": [{"link": "l1", "reintentar": True}, {"link": "l2"}]}
    n = cola.reintentos_google("validar_links", {"links": "l1 l2", "intento": "0"}, r)
    assert n["links"] == "l1" and n["intento"] == "1" and n["reanalizar"] == "si"
    assert cola.reintentos_google("validar_links", {"intento": "3"}, r) is None
    assert cola.reintentos_google("radar", {}, r) is None


def test_programar_vigilante_una_vez_al_dia():
    db = DB()
    cola.programar(db, dt.datetime(2026, 12, 9, 9, 50))
    assert [q[1][1].split(":")[0] for q in db.sql] == ["finanzas", "pedidos_ae", "vigilancia", "busqueda_exacta", "cruces", "diagnostico", "usa_subir", "usa_publicar", "renovar_token_ig", "subnichos", "seguimiento", "especialistas", "supervisor_catalogo", "stock_usa", "rescate", "rendimiento_usa", "historias_usa", "escucha_usa", "pinterest", "respaldos", "vias", "medidas", "tres_d", "costos_usa", "video_igual"]  # antes de las 10:00 solo lo periódico
    db.sql.clear()
    cola.programar(db, dt.datetime(2026, 12, 9, 11, 7))
    claves = [q[1][1] for q in db.sql]
    assert {"vigilante:diario:2026-12-09", "aprender:diario:2026-12-09"} <= set(claves)
    assert not any(c.startswith("semana_proponer:") for c in claves)  # 16-dic: sin día fijo (semana_vigilar)
    assert not any(c.startswith("descubrir:") for c in claves)  # 15-dic: la búsqueda diaria vieja quedó apagada


def test_sistema_en_espanol_en_pausa_y_usa_activo():
    db = DB()
    cola.programar(db, dt.datetime(2026, 12, 9, 22, 35))
    claves = {q[1][1] for q in db.sql}
    assert not any(c.startswith("semana_publicar") for c in claves)  # 18-dic: el español queda en pausa
    assert any(c.startswith("usa_publicar:") for c in claves)
    assert not any(c.startswith("vigilar_cadena") for c in claves)


def test_encolar_rechaza_tipo_desconocido():
    try:
        cola.encolar(DB(), "borrar_todo"); assert False
    except ValueError:
        pass


def test_ejecutar_lee_resultado(tmp_path, monkeypatch):
    (tmp_path / "motor").mkdir()
    (tmp_path / "motor" / "vigilante.py").write_text(
        "import json;json.dump({'ok':1},open('resultado.json','w'))")
    monkeypatch.setattr(cola, "RAIZ", tmp_path)
    ok, res, _ = cola.ejecutar("vigilante", {})
    assert ok and res["ok"] == 1


def test_recupera_tareas_huerfanas_al_arrancar():
    from trabajador import cola as c

    class DB:
        def __init__(self): self.sql = []
        def execute(self, q, p=()):
            self.sql.append((q, p))
            class R:
                def fetchall(_): return [(15584, "validar_links")]
            return R()
    db = DB()
    assert c.recuperar_huerfanas(db) == 1
    assert "en_curso" in db.sql[0][0] and "tomada_por, '') <>" not in db.sql[0][0]


def test_panel_tienda_se_refresca_solo():
    from trabajador import cola
    # 23-dic: la tienda en español está en pausa: sus trabajos no se programan, pero siguen existiendo
    fijas = {t for t, _ in cola.PERIODICAS}
    assert not fijas & set(cola.EN_PAUSA) and set(cola.EN_PAUSA) <= set(cola.TIPOS)
    assert cola.TIPOS["panel_tienda"][0] == cola.TIPOS["verificar_precios"][0]
    assert cola.variables("panel_tienda", {})["TIPO_TAREA"] == "panel_tienda"
    assert cola.variables("verificar_precios", {"silencioso": "si"})["SILENCIOSO"] == "si"


def test_mas_vueltas_de_busqueda_y_estanque_que_rota(monkeypatch):
    from trabajador import cola, descubrir
    assert sum(1 for t, *_ in cola.PROGRAMADAS if t == "descubrir") == 0  # 15-dic: eliminada (sistema de la semana)
    assert not {"descubrir", "descubrir_videos", "radar", "vigilar_cadena"} & set(cola.TIPOS)
    monkeypatch.setattr(descubrir.time, "time", lambda: 1797000000.0)
    a = descubrir.consultas_del_dia(hoy=100)
    b = descubrir.consultas_del_dia(hoy=101)
    assert set(descubrir.CONSULTAS) <= set(a) and len(a) >= len(descubrir.CONSULTAS) + 8
    assert set(a) != set(b)  # cada día busca tipos de producto distintos


def test_cierra_tareas_del_sistema_viejo_al_arrancar():
    class DB:
        def __init__(self): self.sql = []
        def execute(self, q, p=()):
            self.sql.append((q, p))
            class R:
                def fetchall(_): return [(1,), (2,)]
            return R()
    db = DB()
    assert cola.limpiar_tipos_viejos(db) == 4
    assert "NOT (tipo = ANY" in db.sql[0][0] and "descubrir" not in db.sql[0][1][0]


def test_ejecutar_muestra_el_avance_en_vivo_y_guarda_lo_escrito_si_se_pasa_del_tiempo(tmp_path, monkeypatch, capsys):
    (tmp_path / "motor").mkdir()
    (tmp_path / "motor" / "vigilante.py").write_text("import time\nprint('paso 1', flush=True)\ntime.sleep(30)")
    monkeypatch.setattr(cola, "RAIZ", tmp_path)
    monkeypatch.setitem(cola.TIPOS, "vigilante", ("motor/vigilante.py", 0.03, {}))
    ok, res, msg = cola.ejecutar("vigilante", {})
    assert not ok and "tardó" in msg and "paso 1" in res["registro"]
    assert "[vigilante] paso 1" in capsys.readouterr().out


def test_lo_urgente_va_primero(monkeypatch):
    """Un reel con hora no espera detrás de trabajos largos que llegaron antes."""
    assert set(cola.URGENTES) <= set(cola.TIPOS) and "usa_publicar" in cola.URGENTES
    pedidos = []

    class Base:
        def execute(self, sql, params=()):
            if "tomar_tarea" in sql:
                pedidos.append(params[1])

            class R:
                def fetchone(self):
                    return None
            return R()
    assert cola.una_vuelta(Base()) is False
    assert pedidos == [cola.URGENTES, list(cola.TIPOS)]


def test_parada_no_busca_ni_publica(monkeypatch):
    """25-dic: Luis paró Hogariva. Solo sigue lo que cuida a una clienta que compre."""
    puestas = []
    monkeypatch.setattr(cola, "encolar", lambda db, tipo, **k: puestas.append(tipo))
    monkeypatch.setenv("HOGARIVA_ACTIVA", "0")
    cola.programar(None, dt.datetime(2026, 12, 25, 23, 59))
    assert set(puestas) == set(cola.SIGUEN)
    assert not {"usa_publicar", "publicar_video", "preparar_video", "cruces", "busqueda_exacta", "pinterest"} & set(cola.permitidos(list(cola.TIPOS)))
    monkeypatch.setenv("HOGARIVA_ACTIVA", "1")
    assert cola.permitidos(list(cola.TIPOS)) == list(cola.TIPOS)
