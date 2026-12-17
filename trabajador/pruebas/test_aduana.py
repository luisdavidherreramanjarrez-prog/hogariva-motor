"""17-dic: la aduana con PostgreSQL de verdad (PRUEBA_PG=1). Lo único simulado es lo que responde la IA al mirar."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import aduana, semana  # noqa: E402


def test_veredictos():
    assert aduana.veredicto({"mismo_modelo": "si"})["pasa"]
    assert not aduana.veredicto({"mismo_modelo": "no"})["pasa"]                           # organizador de otro modelo
    assert not aduana.veredicto({"mismo_modelo": "si", "otros_productos": True})["pasa"]  # combo molino + saleros
    assert not aduana.veredicto({"mismo_modelo": "si", "negocio": True})["pasa"]          # bodega de merkalux
    assert not aduana.veredicto({"mismo_modelo": "no_se_ve"})["pasa"]
    assert aduana.veredicto({"mismo_modelo": "si", "ia": True})["pasa"]                   # IA sí, si es el mismo modelo


def test_sin_foto_o_sin_video_no_pasa(monkeypatch):
    assert aduana.revisar("u", None, "x")["pasa"] is None
    monkeypatch.setattr(aduana, "_cuadros", lambda url: None)
    assert aduana.revisar("u", b"img", "x")["pasa"] is None


pg = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita PostgreSQL local (PRUEBA_PG=1)")


@pytest.fixture
def db(monkeypatch):
    import psycopg
    c = psycopg.connect(host="/tmp/pgt", port=55432, dbname="hogariva", user="hogariva", autocommit=True,
                        options="-c search_path=bm,public")
    c.execute("DROP TABLE IF EXISTS bm.semana_videos, bm.semana_productos CASCADE")
    monkeypatch.setattr(semana, "conectar", lambda: (c.execute(semana.SQL), c)[1])
    semana.conectar()
    c.execute("INSERT INTO bm.semana_productos (semana, orden, producto, datos, link, estado) VALUES "
              "('2026-W51', 1, 'Mini procesador', %s, 'https://hogariva.shop/products/mini', 'listo')",
              (json.dumps({"proveedor": {"img": "http://foto"}}),))
    for i, (vid, url) in enumerate([("1", "https://t/combo"), ("2", "https://t/bodega"), ("3", "https://t/bueno")]):
        c.execute("INSERT INTO bm.semana_videos (semana, orden, video_id, url, vistas, intencion, instagram, estado) "
                  "VALUES ('2026-W51', 1, %s, %s, %s, 5, 'libre', 'pendiente')", (vid, url, 1000 - i))
    yield c
    c.close()


def _ia(monkeypatch, respuestas):
    import ia
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"foto")
    monkeypatch.setattr(aduana, "_cuadros", lambda url: b"hoja:" + url.encode())
    vistos = []

    def ver(prompt, bloques, **k):
        url = bloques[3].decode().split(":", 1)[1]
        vistos.append(url)
        return respuestas[url]
    import ojos
    monkeypatch.setattr(ojos, "ver", ver)
    return vistos


@pg
def test_publicar_salta_los_malos_y_los_descarta(db, monkeypatch):
    enviados, encolados = [], []
    monkeypatch.setattr(semana, "avisar", enviados.append)
    from trabajador import cola
    monkeypatch.setattr(cola, "encolar", lambda d, t, datos, clave=None: encolados.append(datos["video"]))
    vistos = _ia(monkeypatch, {
        "https://t/combo": {"mismo_modelo": "no", "otros_productos": True, "motivo": "set molino y saleros"},
        "https://t/bodega": {"mismo_modelo": "si", "negocio": True, "motivo": "bodega con cajas"},
        "https://t/bueno": {"mismo_modelo": "si", "motivo": "mismo procesador en una cocina"}})
    r = semana.publicar(forzar_franja=0)
    assert encolados == ["https://t/bueno"], r
    est = dict(db.execute("SELECT video_id, estado || '/' || instagram FROM bm.semana_videos").fetchall())
    assert est == {"1": "descartado/aduana", "2": "descartado/aduana", "3": "en_cola/libre"}
    assert "combo" in enviados[0] and "negocio" in enviados[0]
    # el veredicto queda guardado: no se vuelve a gastar IA en el mismo video
    db.execute("UPDATE bm.semana_videos SET estado='pendiente', franja=NULL WHERE video_id='3'")
    assert semana.pasa_aduana(db, "2026-W51", 1, "3", "https://t/bueno") is True
    assert vistos.count("https://t/bueno") == 1


@pg
def test_si_no_puede_mirar_no_publica(db, monkeypatch):
    enviados, encolados = [], []
    monkeypatch.setattr(semana, "avisar", enviados.append)
    from trabajador import cola
    monkeypatch.setattr(cola, "encolar", lambda d, t, datos, clave=None: encolados.append(datos["video"]))
    import ia
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: b"foto")
    monkeypatch.setattr(aduana, "_cuadros", lambda url: None)  # tikwm caído
    r = semana.publicar(forzar_franja=0)
    assert encolados == [] and "aduana" in r["nota"]
    assert db.execute("SELECT count(*) FROM bm.semana_videos WHERE estado='pendiente'").fetchone()[0] == 3  # no se pierden


@pg
def test_barrido_de_la_cola(db, monkeypatch):
    enviados = []
    monkeypatch.setattr(semana, "avisar", enviados.append)
    _ia(monkeypatch, {"https://t/combo": {"mismo_modelo": "no"}, "https://t/bodega": {"mismo_modelo": "si", "negocio": True},
                      "https://t/bueno": {"mismo_modelo": "si"}})
    r = semana.aduana_cola()
    assert "1 pasan" in r["nota"] and "2 descartados" in r["nota"]
    assert len(enviados) == 1 and "descarté 2" in enviados[0]
    assert semana.aduana_cola()["nota"].startswith("aduana: 1 por revisar")  # el bueno ya tiene veredicto: no gasta
