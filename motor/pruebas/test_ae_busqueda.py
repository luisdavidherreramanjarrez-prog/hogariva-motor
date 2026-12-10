import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("HG_CLAVE", "x")
import ae_principal  # noqa: E402


def _p(pid, nombre="x"):
    return {"itemId": pid, "itemMainPic": f"//img/{pid}.jpg", "title": nombre, "targetSalePrice": "5"}


def test_consultas_texto_varias_formas_sin_repetir():
    qs = ae_principal.consultas_texto({"en": ["portable gas stove grill lid", "camping stove"], "es": "Estufa de gas"})
    assert qs == ["portable gas stove grill lid", "camping stove", "Estufa de gas", "portable gas stove"]
    assert ae_principal.consultas_texto({"en": [], "es": ""}) == []


def test_candidatos_usa_fotogramas_no_portada(monkeypatch):
    usados = []

    def img(url, pais, n, imagen_bytes=None):
        usados.append(("img", url, imagen_bytes))
        return [_p("1"), _p("2")], {}

    monkeypatch.setattr(ae_principal.aliexpress, "buscar_imagen", img)
    monkeypatch.setattr(ae_principal.aliexpress, "buscar_texto", lambda q, p, n: ([_p("2"), _p("3")], {}))
    cs = ae_principal.candidatos([b"a", b"b", b"c", b"d"], "http://portada", {"en": ["stove"], "es": "estufa"})
    assert [u for u in usados if u[1]] == []  # nunca la portada si hay fotogramas
    assert [u[2] for u in usados] == [b"b", b"c"]
    assert [c["pid"] for c in cs] == ["1", "2", "3"]  # sin repetidos
    assert cs[0]["origen"] == "fotograma 1"


def test_ordenar_por_parecido_y_respaldo(monkeypatch):
    cands = [{"pid": "1", "img": "a", "nombre": "A"}, {"pid": "2", "img": "b", "nombre": "B"}]

    class R:
        status_code = 200

        def json(self):
            return {"parecido": [0.5, 0.9]}

    import requests
    monkeypatch.setattr(requests, "post", lambda *a, **k: R())
    out = ae_principal.ordenar_por_parecido([b"x"], [dict(c) for c in cands])
    assert [c["pid"] for c in out] == ["2", "1"]
    assert "B (90%)" in ae_principal.resumen(out)

    def falla(*a, **k):
        raise RuntimeError("memoria caída")
    monkeypatch.setattr(requests, "post", falla)
    assert [c["pid"] for c in ae_principal.ordenar_por_parecido([b"x"], [dict(c) for c in cands])] == ["1", "2"]
