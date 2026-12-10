import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import escucha  # noqa: E402

CS = ["precio?", "Cuánto cuesta??", "lo quiero 😍", "envían a México?", "eso se rompe rápido", "jajaja",
      "donde lo compro", "me interesa", "qué lindo", "es real o fake?", "info porfa", "no sirve, me llegó roto"]


class IA:
    def __init__(self, r): self.r, self.prompts = r, []
    def texto(self, prompt, json_mode=True): self.prompts.append(prompt); return self.r


def test_conteo_sin_ia():
    c = escucha.contar(CS)
    assert c["total"] == 12 and c["intencion"] >= 50 and c["queja"] > 0 and c["envio"] > 0


def test_pocos_comentarios_no_inventa():
    p = escucha.paquete(CS[:5], ia=IA({"angulo": "x"}))  # 5 comentarios: muy pocos
    assert "angulo" not in p and "pocos" in p["nota"]


def test_paquete_con_ia_y_compatibilidad_radar():
    ia = IA({"intencion_compra_porcentaje": 60, "veredicto": "APROBADO", "angulo": "cocinar sin ensuciar",
             "objeciones": [{"objecion": "se rompe", "respuesta": "averiguar material"}], "alerta": ""})
    p = escucha.paquete(CS * 3, producto="organizador", ficha="plástico ABS", ia=ia)
    assert p["angulo"] == "cocinar sin ensuciar" and "alerta" not in p and p["conteo"]["total"] == 36
    assert "plástico ABS" in ia.prompts[0] and "30+" in ia.prompts[0]
    assert escucha.para_radar(p) == {"intencion_compra_porcentaje": 60, "veredicto": "APROBADO"}


def test_ia_caida_deja_conteo_para_radar():
    p = escucha.paquete(CS * 3, ia=IA(None))
    assert "IA no respondió" in p["nota"]
    assert escucha.para_radar(p)["intencion_compra_porcentaje"] == p["conteo"]["intencion"]


def test_usa_claude_si_existe():
    class IAFina(IA):
        def texto_barato(self, prompt, json_mode=True): self.prompts.append("barato"); return {"angulo": "fino"}
    ia = IAFina({"angulo": "gratis"})
    assert escucha.paquete(CS * 3, ia=ia)["angulo"] == "fino"
