import sys, base64, requests, io, re, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import ia
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
o = io.BytesIO(); Image.new("RGB", (300, 300), (200, 30, 30)).save(o, "JPEG"); b = base64.b64encode(o.getvalue()).decode()
ex("openrouter", bool(ia.OPENROUTER_KEY), "anthropic", bool(ia.ANTHROPIC_KEY))
for m in dict.fromkeys(ia.GEMINI_CONFIRMA + ia.GEMINI_VISION):
    t = time.time()
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", headers={"x-goog-api-key": ia.GEMINI_KEY}, timeout=90,
          json={"contents": [{"parts": [{"text": "Color? one word"}, {"inline_data": {"mime_type": "image/jpeg", "data": b}}]}]})
        ex(m, r.status_code, round(time.time() - t, 1), "seg", re.findall(r'"quotaId": "([^"]+)"|"quotaValue": "([^"]+)"', r.text), r.json().get("error", {}).get("message", "")[:160].replace("\n", " "))
    except Exception as e: ex(m, "falla", type(e).__name__)
for m in ia.modelos_gratis(vision=True): ex("or", m)
