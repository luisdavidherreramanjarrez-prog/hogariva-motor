from trabajador import ficha_producto as fp


def test_valida_limpia_y_exige_beneficios():
    o = {"beneficios": [{"i": "🧽", "t": "Se acabó restregar la estufa", "d": "Cambias el protector"},
                        {"i": "⏱️", "t": "Ahorras tiempo"}, {"t": "Aguanta el calor de la olla"},
                        {"t": "La cocina huele a limpio"}, {"t": "quinto sobra"}],
         "unidades": "20", "unidad": "protectores", "incluye": "1 paquete de 20 protectores",
         "faq": [{"p": "¿Cuántos trae?", "r": "20"}, {"p": "sin respuesta"}]}
    f = fp.valida(o)
    assert len(f["beneficios"]) == 4 and f["unidades"] == 20 and f["unidad"] == "protectores" and len(f["faq"]) == 1
    assert fp.valida({"beneficios": [{"t": "solo uno"}]}) is None
    assert fp.valida({"beneficios": [{"t": "ya no hay grasa"}, {"t": "no más olores"}, {"t": "cero manchas"}],
                      "unidades": "muchas"})["unidades"] == 1


def test_rechaza_beneficios_genericos():
    o = {"beneficios": [{"t": "Práctico y fácil de usar"}, {"t": "Alta calidad garantizada"}, {"t": "Ya no restriegas la estufa"}]}
    assert fp.valida(o) is None
    assert fp.generico({"t": "Diseño moderno"}) and not fp.generico({"t": "Adiós a la grasa pegada"})


def test_metafields_para_el_tema():
    f = fp.valida({"beneficios": [{"t": "ya no hay grasa"}, {"t": "no más olores"}, {"t": "cero manchas"}],
                   "unidades": 2, "unidad": "bolsas", "incluye": "2 bolsas", "faq": []})
    ms = {m["key"]: m for m in fp.metafields("gid://shopify/Product/1", f)}
    assert set(ms) == {"beneficios", "unidades", "unidad", "incluye", "ben_v"} and ms["unidades"]["type"] == "number_integer"
    assert ms["ben_v"]["value"] == fp.VERSION


def test_prompt_lleva_la_voz_de_la_clienta():
    p = fp.PROMPT.format(titulo="Protector", datos="Título: x", voz="\nLO QUE DIJERON: 'mi estufa da asco'\n", lecciones="")
    assert "mi estufa da asco" in p and "DOLOR" in p
