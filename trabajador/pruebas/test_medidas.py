"""22-dic: las medidas comprobadas sobreviven al supervisor y se van con el proveedor viejo."""
from trabajador import coherencia as c, reemplazo as rz, supervisor_catalogo as sc

M = "About 43 in wide, 15 in deep and 15 in tall"
HTML = f"<p>x</p><ul>\n<li>{M}</li>\n<li>Padded seat</li>\n<li>Kids&#39; toys</li>\n</ul><p>🚚 Ships</p>"


def test_la_ia_no_borra_la_medida(monkeypatch):
    visto = []
    monkeypatch.setattr(c, "sin_repetidas", lambda u: u)
    monkeypatch.setattr(c, "revisar_fotos", lambda *a, **k: ([], []))
    monkeypatch.setattr(c, "revisar_producto", lambda *a, **k: {"coherente": True, "motivo": ""})
    monkeypatch.setattr(c, "revisar_titulo", lambda *a, **k: {"ok": True, "titulo": "", "motivo": ""})
    monkeypatch.setattr(c, "_imagen", lambda u: b"x")
    monkeypatch.setattr(c, "promesas", lambda *a, **k: [])

    def falsa(t, bs, prov, fotos):
        visto.append(prov)
        return {"ok": False, "bullets": ["Padded seat", "About 40 in wide"], "motivo": "medida sin respaldo"}
    monkeypatch.setattr(c, "revisar_bullets", falsa)
    p = {"titulo": "Bench", "html": HTML, "fotos": ["a", "b"], "variantes": [], "mf": {"medidas": M, "incluye": "1"}}
    sc.revisar(p, c)
    assert p["_bullets"] == [M, "Padded seat"] and M in visto[0]
    p = {"titulo": "Bench", "html": HTML, "fotos": ["a", "b"], "variantes": [], "mf": {"incluye": "1"}}
    sc.revisar(p, c)
    assert p["_bullets"] == ["Padded seat", "About 40 in wide"] and "VERIFIED" not in visto[1]


def test_proveedor_nuevo_quita_la_medida_vieja():
    n = c.sin_medida(HTML, M)
    assert M not in n and "Padded seat" in n and "&amp;" not in n and "🚚 Ships" in n
    assert c.sin_medida(HTML, "") == HTML and c.sin_medida(HTML, "otra") == HTML
    pedidos = []

    def gql(tok, q, v):
        pedidos.append((q, v))
        return {"data": {"productUpdate": {"userErrors": []}, "metafieldsSet": {"userErrors": []}}}
    assert rz.aplicar(gql, "t", "P", {"fuente": "CJ", "pid": "9", "origen": "US", "vid": "1", "variante": "a"}, n, viejas=("medidas",)) == ""
    assert [x["key"] for x in pedidos[-1][1]["m"]] == ["medidas"]
