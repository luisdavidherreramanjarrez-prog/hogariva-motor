import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("HG_CLAVE", "x")
import final  # noqa: E402

P = {"paises": {"MX": {"venta": 559, "gana1": 300, "envio": 3.0, "dias": "10-14"}}, "tiendas": 2000, "proveedor": "AliExpress"}
PQ = {"conteo": {"total": 120, "intencion": 30, "queja": 1}, "intencion_compra_porcentaje": 40, "veredicto": "APROBADO"}


def test_las_cuatro_etapas_suman_100():
    f = final.calcular({"e1": (80, "x"), "e2": final.e2_proveedor(P), "e3": (70, "y"), "e5": final.e5_clientas(PQ)})
    assert sum(x["m"] for x in f["partes"]) == 100 and f["faltan"] == []
    assert f["total"] == sum(x["p"] for x in f["partes"]) or abs(f["total"] - sum(x["p"] for x in f["partes"])) <= 2


def test_sin_busqueda_reparte_el_peso():
    f = final.calcular({"e1": (None, "no pasó por la búsqueda nueva"), "e2": (100, "a"), "e3": (100, "b"), "e5": (100, "c")})
    assert f["total"] == 100 and f["faltan"] == ["e1"] and "sin dato" in f["partes"][0]["t"]


def test_pocos_comentarios_bajan_el_puntaje_y_descartado_baja():
    assert final.e5_clientas({"conteo": {"total": 0}})[0] is None
    poco = final.e5_clientas({"conteo": {"total": 5, "intencion": 90, "queja": 0}, "intencion_compra_porcentaje": 90})
    mucho = final.e5_clientas({"conteo": {"total": 40, "intencion": 90, "queja": 0}, "intencion_compra_porcentaje": 90})
    assert poco[0] < mucho[0] and "poco confiable" in poco[1]  # 90% de 5 comentarios no vale lo mismo que de 40
    malo = {**PQ, "veredicto": "DESCARTADO"}
    assert final.e5_clientas(malo)[0] < final.e5_clientas(PQ)[0]


def test_proveedor_sin_mexico():
    assert final.e2_proveedor({"paises": {}})[0] is None


def test_tope_de_gasto_corta_claude(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "_cache", lambda *a, **k: None)
    monkeypatch.setattr(ia, "gasto_mes", lambda: 4.2)
    llamado = []
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: llamado.append(1))
    assert ia._claude("claude-haiku-5-5", "hola") is None and llamado == []
    monkeypatch.setattr(ia, "gasto_mes", lambda: None)  # sin forma de medir: no gasta
    assert ia._claude("claude-haiku-5-5", "hola") is None and llamado == []


def test_texto_usa_groq_antes_que_gemini(monkeypatch):
    import ia
    orden = []
    monkeypatch.setattr(ia, "_groq", lambda m, p, j=True, **k: orden.append("groq") or '{"ok": 1}')
    monkeypatch.setattr(ia, "_gemini", lambda m, partes, j=True, **k: orden.append("gemini") or '{"ok": 2}')
    assert ia.texto("x") == {"ok": 1} and orden == ["groq"]


def test_cupo_diario_reparte_el_tope(monkeypatch):
    import datetime
    import ia
    monkeypatch.setattr(ia, "TOPE_MES_USD", 4.0)
    # 10 de diciembre: quedan 22 días con hoy; gastado 0,198 antes de hoy → ~0,17 USD hoy
    c = ia.cupo_hoy(0.198, 0.0, datetime.date(2026, 12, 10))
    assert abs(c - 2 * (4.0 - 0.198) / 22) < 1e-9
    # lo gastado hoy no achica el cupo de hoy
    assert ia.cupo_hoy(0.398, 0.2, datetime.date(2026, 12, 10)) == c
    assert ia.cupo_hoy(4.5, 0.0, datetime.date(2026, 12, 31)) == 0.0
    assert ia.cupo_hoy(3.0, 0.0, datetime.date(2026, 12, 31)) == 1.0  # último día: nunca más de lo que queda


def test_cupo_de_hoy_usado_no_llama(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "_cache", lambda *a, **k: None)
    monkeypatch.setattr(ia, "gasto_mes", lambda: 1.0)
    monkeypatch.setattr(ia, "gasto_hoy", lambda: 0.9)
    monkeypatch.setattr(ia, "TOPE_MES_USD", 4.0)
    llamado = []
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: llamado.append(1))
    assert ia._claude("claude-sonnet-5-5", "hola") is None and llamado == []


def test_respuesta_guardada_no_paga_de_nuevo(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "ANTHROPIC_KEY", "k")
    monkeypatch.setattr(ia, "_cache", lambda clave, texto=None: "ya escrito" if texto is None else None)
    llamado = []
    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: llamado.append(1))
    assert ia._claude("claude-sonnet-5-5", "hola") == "ya escrito" and llamado == []


def test_claude_fino_y_barato_no_fallan_al_anotar(monkeypatch):
    import ia
    monkeypatch.setattr(ia, "_claude", lambda *a, **k: '{"ok": 1}')
    assert ia.texto_fino("hola") == {"ok": 1}
    assert ia.texto_barato("hola") == {"ok": 1}
