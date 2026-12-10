import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import copy_tienda  # noqa: E402

PQ = {"texto_pagina": {"titular": "Tu clóset en orden", "subtitulo": "Guarda cobijas sin ocupar espacio",
                       "beneficios": ["Reduce el volumen", "Bomba manual incluida", "Reutilizable"]},
      "preguntas_frecuentes": [{"pregunta": "¿Necesita aspiradora?", "respuesta": "No, trae bomba manual."}],
      "objeciones": [{"objecion": "¿Se rompe?", "respuesta": "averiguar el material"}]}


def test_arma_copy_con_lo_que_dicen_las_clientas():
    h = copy_tienda.armar(PQ, "<p>Ficha original</p>")
    assert "Tu clóset en orden" in h and h.count("<li>") == 3 and "¿Necesita aspiradora?" in h
    assert "¿Se rompe?" not in h  # sin respuesta real no se publica
    assert h.endswith("<h3>Detalles del producto</h3><p>Ficha original</p>")
    assert copy_tienda.armar({"texto_pagina": {"titular": "x"}}) is None


def test_aplica_una_sola_vez():
    llamadas = []

    def gql(tok, q, v):
        llamadas.append(q)
        if "productUpdate" in q:
            assert "copy-clientas" in v["p"]["tags"]
            return {"productUpdate": {"userErrors": []}}
        return {"productByIdentifier": {"id": "gid://shopify/Product/1", "descriptionHtml": "<p>a</p>", "tags": []}}
    assert "puesto" in copy_tienda.aplicar("bolsas", PQ, gql, "t")

    def gql2(tok, q, v):
        return {"productByIdentifier": {"id": "1", "descriptionHtml": "", "tags": ["copy-clientas"]}}
    assert "ya estaba" in copy_tienda.aplicar("bolsas", PQ, gql2, "t")
