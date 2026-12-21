from trabajador import especialistas as es


class DB:
    def __init__(self):
        self.filas = {}

    def execute(self, sql, params=()):
        self.ultimo = (sql, params)
        if sql.startswith("INSERT INTO bm.especialistas"):
            self.filas[params[0]] = (params[1], params[5])
        return self

    def fetchone(self):
        sql, params = self.ultimo
        if "FROM bm.especialistas" in sql:
            return self.filas.get(params[0])
        return None

    def fetchall(self):
        return []


def test_avisa_una_vez_cuando_cae_y_cuando_vuelve():
    estado = {"ok": False}
    eq = [("Publicador", "Zernio", lambda db: (estado["ok"], "falta la llave", ""), [])]
    db, enviados = DB(), []
    es.ronda(db, enviados.append, equipo=eq)
    es.ronda(db, enviados.append, equipo=eq)  # sigue caído: no repite el aviso
    assert len(enviados) == 1 and "🔴 Publicador" in enviados[0]
    estado["ok"] = True
    es.ronda(db, enviados.append, equipo=eq)
    assert len(enviados) == 2 and "volvió" in enviados[1]


def test_los_arreglos_se_cuentan_y_un_especialista_roto_no_tumba_a_los_demas():
    def roto(db):
        raise RuntimeError("se cayó la base")
    eq = [("Editor", "ffmpeg", lambda db: (True, "bien", "reintenté 2 video(s)"), []), ("Roto", "x", roto, [])]
    db, enviados = DB(), []
    estado, _ = es.ronda(db, enviados.append, equipo=eq)
    assert estado["Editor"]["ok"] and not estado["Roto"]["ok"]
    assert "🔧 Editor: reintenté 2" in enviados[0] and "Roto" in enviados[0]


class IA:
    def texto(self, prompt):
        return {"falla": "No publica.", "causa": "La cuenta se desconectó.", "que_hacer": "Reconectar en Zernio.", "necesita_a_luis": True}


def test_diagnostico_con_ia_solo_con_errores_reales():
    assert es.diagnosticar("Publicador", "Zernio", "mal", [], IA()) == ""
    d = es.diagnosticar("Publicador", "Zernio", "mal", ["401 unauthorized"], IA())
    assert "Reconectar" in d and "necesita que lo hagas tú" in d


def test_el_equipo_cubre_todas_las_areas():
    nombres = {e[0] for e in es.EQUIPO}
    assert {"Buscador de productos", "Validador", "Tienda Shopify", "Editor de videos", "Publicador",
            "Atención al cliente", "Pedidos y envíos", "Aprendizaje"} <= nombres


def test_tienda_sin_productos_no_avisa_cada_15_min(monkeypatch):
    from trabajador import especialistas as e
    from trabajador import finanzas
    monkeypatch.setattr(finanzas, "token", lambda: "t")
    monkeypatch.setattr(finanzas, "gql", lambda t, q, v: {"productsCount": {"count": 0}})
    ok, det, arreglo = e.tienda(object())
    assert ok and arreglo == "" and "0 productos" in det


def test_mismo_arreglo_se_avisa_una_vez(monkeypatch):
    from trabajador import especialistas as e

    class R:
        def __init__(self, v): self.v = v
        def fetchone(self): return self.v

    class DB:
        def __init__(self): self.marcas = set()
        def execute(self, sql, p=()):
            if "FROM bm.semana_marcas" in sql:
                return R((1,) if p[0] in self.marcas else None)
            if "INSERT INTO bm.semana_marcas" in sql:
                self.marcas.add(p[0])
                return R(None)
            if "SELECT ok, escalado" in sql:
                return R((True, False))
            return R(None)
    db = DB()
    eq = [("Tienda Shopify", "", lambda db: (True, "x", "puse al día el panel"), [])]
    enviados = []
    e.ronda(db, enviados.append, None, eq)
    e.ronda(db, enviados.append, None, eq)
    assert len(enviados) == 1
