"""22-dic: botones de dudas de la página del producto."""
import datetime as dt
import json
import types

from ventas import toques
from ventas.asistente import fecha_limite, festivo
from ventas.nucleo import Almacen

T = 1_800_000_000.0


def _t(s="visita0001", h="duda", d="size", p="cart", v="instagram", o=""):
    return json.dumps({"s": s, "h": h, "d": d, "p": p, "v": v, "o": o})


def test_guarda_solo_lo_valido():
    db = Almacen().db
    assert toques.guardar(db, _t(), T) and not toques.guardar(db, _t(), T)  # el mismo toque no se cuenta dos veces
    malos = ["", "no es json", "[]", "7", "null", _t(s="corta"), _t(h="borrar"), _t(d="x"), _t(p="<script>"), _t(p="../x"), _t(v="otra-cosa"), _t(s="a" * 700),
             json.dumps({"s": 5, "h": "duda", "d": "size", "p": "cart", "v": "instagram"}), json.dumps({"s": "visita0001"}), _t(s="visita0001'; DROP")]
    assert not any(toques.guardar(db, m, T) for m in malos)
    assert db.execute("SELECT count(*) FROM toques").fetchone()[0] == 1


def test_topes_y_limpieza(monkeypatch):
    db = Almacen().db
    monkeypatch.setattr(toques, "MAX_VISITA", 3)
    monkeypatch.setattr(toques, "MAX_DIA", 5)
    assert [toques.guardar(db, _t(p=f"p{i}x"), T) for i in range(4)] == [True, True, True, False]
    assert [toques.guardar(db, _t(s=f"visita100{i}"), T) for i in range(3)] == [True, True, False]
    assert toques.guardar(db, _t(s="visita2000"), T + 91 * 86400) and db.execute("SELECT count(*) FROM toques").fetchone()[0] == 1


def test_resumen_cuenta_personas_una_vez():
    db = Almacen().db
    g = lambda dt_, **k: toques.guardar(db, _t(**k), T + dt_)
    g(0, h="vio", d="ship", o="videos"); g(1, d="size"); g(2, d="box"); g(3, h="midio"); g(3, h="3d"); g(4, h="carrito", d="box")
    g(5, s="visita0002", h="vio", d="size", v="pinterest"); g(6, s="visita0002", h="carrito", d="", v="pinterest"); g(7, s="visita0002", d="size", v="pinterest")
    g(8, s="visita0002", d="size", p="shelf", v="pinterest")
    x = toques.resumen(db, 30, T + 10)
    assert (x["visitas"], x["carritos"], x["midieron"], x["giraron"], x["videos"]) == (2, 2, 1, 1, {"cart": 1})
    # la 2 agregó ANTES de mirar la medida: no se le acredita a la duda
    assert x["dudas"]["size"] == {"personas": 2, "carrito": 1, "productos": {"cart": 2, "shelf": 1}, "vias": {"instagram": 1, "pinterest": 1}}
    assert x["dudas"]["box"]["carrito"] == 1 and toques.resumen(db, 30, T + 40 * 86400)["visitas"] == 0


def test_rutas(monkeypatch):
    from fastapi.testclient import TestClient
    import ventas.app as va
    a = Almacen()
    monkeypatch.setenv("REVISAR_CLAVE", "k" * 40)
    c = TestClient(va.crear_app(types.SimpleNamespace(a=a)))
    for cuerpo in (_t(h="vio"), "basura", "x" * 5000, ""):  # nunca dice si guardó o no
        r = c.post("/meta/toque", content=cuerpo, headers={"content-type": "text/plain;charset=UTF-8"})
        assert r.status_code == 204 and not r.content
    assert c.get("/panel/toques").status_code == 404
    assert c.get("/panel/toques", headers={"x-clave": "k" * 40}).json()["visitas"] == 1


def test_festivos_y_fecha():
    f = lambda y: sorted(d.strftime("%m-%d") for d in (dt.date(y, 1, 1) + dt.timedelta(days=i) for i in range(365)) if festivo(d))
    assert f(2027) == ["01-01", "01-18", "02-15", "05-31", "06-19", "07-04", "09-06", "10-11", "11-11", "11-25", "12-25"]
    assert fecha_limite("7 business days or less", dt.date(2026, 12, 22)) == dt.date(2027, 1, 4)
    assert fecha_limite("up to 6 business days", dt.date(2026, 12, 22)) == dt.date(2026, 12, 31)
