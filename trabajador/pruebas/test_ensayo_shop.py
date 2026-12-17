"""17-dic: ensayo de TikTok Shop. Simulados: ScrapeCreators (productos, videos y comentarios), Whisper y la IA."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("HG_CLAVE", "x")
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ)); sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import ensayo_shop as es  # noqa: E402


def test_descripcion_extranjera():
    assert es.descripcion_extranjera("This saves my back and arms #spinscrubber")
    assert es.descripcion_extranjera("faxina satisfatória com a escova elétrica")
    assert not es.descripcion_extranjera("Mira este cepillo que me cambió la vida para la casa")
    assert not es.descripcion_extranjera("#limpieza #hogar ✨")


def _vid(i, vistas, titulo="mira que bueno para la casa"):
    return {"video_id": str(i), "url": f"https://t/@a{i}/video/{i}", "play_count": vistas, "create_time": 1_790_000_000,
            "title": titulo, "cover": f"c{i}", "author": {"unique_id": f"a{i}"}}


def test_probar_cuenta_solo_lo_que_sirve_y_lo_que_vende(monkeypatch):
    import ia
    import ojos
    from trabajador import semana, simulacro
    from trabajador import video_del_producto as vdp
    vids = [_vid(0, 900_000), _vid(1, 600_000), _vid(2, 500_000, "This is the best thing for your home"),
            _vid(3, 400_000), _vid(4, 300_000), _vid(5, 200_000), _vid(6, 10_000)]
    monkeypatch.setattr(vdp, "shop_videos", lambda url, region: [dict(v) for v in vids])
    monkeypatch.setattr(ia, "bajar_imagen", lambda u: (u or "x").encode())
    # portada 4: otro producto; portada 5: texto en inglés
    monkeypatch.setattr(ojos, "ver", lambda p, b, **k: {"videos": [
        {"n": j, "mismo": not (bloques_cover(b, j) == b"c4"), "texto": "en" if bloques_cover(b, j) == b"c5" else "es",
         "negocio": False} for j in range(1, (len(b) - 2) // 2 + 1)]})
    monkeypatch.setattr(simulacro, "_mp4", lambda url: url.encode())
    monkeypatch.setattr(simulacro, "idioma_de", lambda mp4: "otro" if mp4.endswith(b"/1") else "espanol")
    monkeypatch.setattr(semana, "comentarios", lambda v: (["dónde lo compro"] * 4 + ["qué lindo"] * 16) if v["video_id"] == "0" else ["jaja"] * 20)
    r = es.probar({"nombre": "Cepillo", "titulo": "Cepillo", "region": "MX", "vendidos": 5000, "url": "u", "img": "ref"})
    m = {v["url"].rsplit("/", 1)[1]: v["motivo"] for v in r["videos"]}
    assert m["1"] == "habla en otro idioma" and m["2"] == "descripción en otro idioma"
    assert m["4"] == "otro producto" and m["5"] == "texto en pantalla en en" and "menos de" in m["6"]
    assert r["sirven"] == 2 and r["venden"] == 1        # 0 y 3 sirven; solo 0 vende (20 % piden)
    assert r["con_numeros"] == 6


def bloques_cover(b, j):
    return b[2 + 2 * (j - 1) + 1]


def test_pagina_y_resumen():
    d = {"__productos__": [], "Cepillo": {"producto": "Cepillo", "region": "MX", "vendidos": 5000, "sirven": 5, "venden": 3,
                                          "videos": [{"url": "https://t/1", "vistas": 900000, "vende": True, "pide": 20, "leidos": 20}]}}
    h = es.pagina(d)
    assert "Cepillo" in h and "💰" in h
    s = es.resumen([d["Cepillo"]])
    assert "Con 5+ videos que sirven" in s and "con 3+ que VENDEN: 1" in s
