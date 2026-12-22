from trabajador import promesa_video as pv

CEP = {"pieza": "toilet brush", "es": "cepillo", "cantidad": 1, "principal": True}
DES = {"pieza": "plunger", "es": "destapador", "cantidad": 1, "principal": False}


def test_promesa_lee_el_video_y_sin_respuesta_no_se_da_por_buena():
    vistos = []

    def ver(p, b, **k):
        vistos.append(p)
        return {"recibe": [{"pieza": "brush", "es": "cepillo", "cantidad": "1", "principal": True}, {"pieza": ""}, "x",
                           {"pieza": "refill", "es": "repuesto", "cantidad": 40}]}
    r = pv.promesa(None, "Toilet brush", "it comes with 40 refills", "cap", ver=ver, fotos=[b"1"])
    assert [(x["es"], x["cantidad"]) for x in r] == [("cepillo", 1), ("repuesto", 40)] and "40 refills" in vistos[0]
    assert pv.promesa(None, "x", ver=lambda *a, **k: None, fotos=[b"1"]) is None
    assert pv.promesa(None, "x", ver=lambda *a, **k: {"recibe": []}, fotos=[b"1"]) is None
    assert pv.falta(None, "algo") is None


def test_producto_solo_no_gasta_ia():
    assert pv.falta([CEP], "brush", ver=lambda *a, **k: 1 / 0) == []
    assert pv.falta([CEP, DES], "brush", ver=lambda *a, **k: 1 / 0) is None
    assert pv.falta([{**CEP, "cantidad": 3}], "one brush", ver=lambda *a, **k: {"faltan": ["3 cepillos"]}) == ["3 cepillos"]


def _ver(p, b, **k):  # el paquete trae destapador o no
    return {"faltan": [] if "plunger" in p.split("A video promises")[0] else ["destapador"]}


def test_gana_el_proveedor_que_manda_lo_que_dicen_los_videos():
    prov = {"ok": True, "coherente_ok": True, "pid": "A", "nota": 90,
            "respaldos": [{"pid": "B", "nota": 80}, {"pid": "C", "nota": 70}]}
    paq = lambda x: {"A": "brush", "B": "brush + plunger", "C": "brush"}[x["pid"]]
    r, f = pv.escoger(prov, {"u1": [CEP, DES], "u2": [CEP]}, paq, lambda u: None, _ver)
    assert r["pid"] == "B" and r["ok"] and f == {"u1": [], "u2": []}
    assert r["respaldos"] == []  # A y C no cumplen con u1: no pueden quedar de respaldo


def test_combo_de_otra_vendedora_solo_saca_ese_video():
    prov = {"ok": True, "pid": "A", "respaldos": [{"pid": "C"}]}
    r, f = pv.escoger(prov, {"combo": [CEP, DES], "u2": [CEP], "mudo": None}, lambda x: "brush", lambda u: None, _ver)
    assert r["pid"] == "A" and f == {"combo": ["destapador"], "u2": [], "mudo": None}
    assert [x["pid"] for x in r["respaldos"]] == ["C"]  # sigue sirviendo para los videos que quedan


def test_paquete_pone_primero_la_lista_y_aguanta_fallas():
    d = {"data": {"productNameEn": "Brush", "description": "<p>" + "bla " * 300 + "Packing list: Brush x1, Refills x40</p>"}}
    t = pv.paquete({"pid": "1", "nombre_cj": "Brush set", "variante": "White"}, cj=lambda pid: d)
    assert "Refills x40" in t and "model: White" in t and len(t) <= 1500
    assert pv.paquete({"pid": "1", "nombre_cj": "Brush set"}, cj=lambda pid: 1 / 0) == "Brush set"
    a = {"ae_item_base_info_dto": {"subject": "Kit", "detail": "<b>Package includes: plunger</b>"}}
    assert "plunger" in pv.paquete({"fuente": "AliExpress", "pid": "9"}, ae=lambda pid: a)


def test_hechos_de_la_tienda():
    n = {"title": "Shelf", "descriptionHtml": "<li>Holds towels</li><p>🚚 Ships internationally · up to 6 business days.</p>",
         "metafields": {"nodes": [{"key": "origen_envio", "value": "CN"}, {"key": "cj_pid", "value": "1"}, {"key": "variante", "value": "White"}]}}
    t = pv.hechos_de_tienda("h", lambda tok, q, v: {"productByIdentifier": n}, "t", lambda p: "iron 30 cm")
    for x in ("up to 6 business days", "White", "Holds towels", "iron 30 cm", "no chemicals", "14 days"):
        assert x in t
    assert pv.hechos_de_tienda("h", lambda *a: 1 / 0, "t") == ""
