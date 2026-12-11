from trabajador import ficha_producto as fp


def test_valida_limpia_y_exige_beneficios():
    o = {"beneficios": [{"i": "🧽", "t": "Estufa limpia", "d": "Cambias el protector"}, {"i": "⏱️", "t": "Ahorras tiempo"},
                        {"t": "Aguanta el calor"}, {"t": "Cocina ordenada"}, {"t": "quinto sobra"}],
         "unidades": "20", "unidad": "protectores", "incluye": "1 paquete de 20 protectores",
         "faq": [{"p": "¿Cuántos trae?", "r": "20"}, {"p": "sin respuesta"}]}
    f = fp.valida(o)
    assert len(f["beneficios"]) == 4 and f["unidades"] == 20 and f["unidad"] == "protectores" and len(f["faq"]) == 1
    assert fp.valida({"beneficios": [{"t": "solo uno"}]}) is None
    assert fp.valida({"beneficios": [{"t": "a"}, {"t": "b"}, {"t": "c"}], "unidades": "muchas"})["unidades"] == 1


def test_metafields_para_el_tema():
    f = fp.valida({"beneficios": [{"t": "a"}, {"t": "b"}, {"t": "c"}], "unidades": 2, "unidad": "bolsas", "incluye": "2 bolsas", "faq": []})
    ms = {m["key"]: m for m in fp.metafields("gid://shopify/Product/1", f)}
    assert set(ms) == {"beneficios", "unidades", "unidad", "incluye"} and ms["unidades"]["type"] == "number_integer"
