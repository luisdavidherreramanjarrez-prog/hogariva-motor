"""22-dic: Gemini ve y oye un video nuestro completo y dice qué se nota falso. Uso: python motor/revisor_video.py a.mp4 b.mp4"""
import json
import sys
from ia import _gemini, _video_parte, limpiar_json

MODELOS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]
PREGUNTA = """You are a harsh short-form video director. Watch the whole video WITH sound, at normal speed. It will be posted on Instagram to US women.
Judge only what you really see and hear. Do not be polite. If it is stylised on purpose (a talking object) do not punish that, punish bad execution.
Look for: motion that breaks physics, objects morphing or changing shape between frames, foam or water appearing from nowhere, sudden changes of colour or dirt,
sliding without contact, sound that does not match the action or sounds synthetic, repetitive shots, no story, weak first 2 seconds.
Answer ONLY JSON, texts in Spanish: {"que_es":"1 frase","oyes":"describe el sonido real que oyes","movimiento":0-10,"sonido":0-10,"interes":0-10,"se_ve_falso":0-10,
"fallas":[{"segundo":n,"que":"..."}],"publicar":true|false,"por_que":"1 frase"}"""


def revisar(mp4):
    partes = [_video_parte(mp4), {"text": PREGUNTA}]
    for m in MODELOS:
        o = limpiar_json(_gemini(m, partes, timeout=180))
        if isinstance(o, dict) and "publicar" in o:
            return {"modelo": m, **o}
    return None


if __name__ == "__main__":
    for f in sys.argv[1:]:
        for n in range(2):
            print("REVISION", f, n + 1, json.dumps(revisar(open(f, "rb").read()), ensure_ascii=False), flush=True)
