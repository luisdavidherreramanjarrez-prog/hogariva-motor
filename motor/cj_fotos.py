import sys, base64, requests, io, re, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R), str(R / "motor")]
import ia
from PIL import Image
def ex(*a): print("EX", *a, flush=True)
A = "https://generativelanguage.googleapis.com/v1beta/models"; H = {"x-goog-api-key": ia.GEMINI_KEY}
ms = [m["name"].split("/")[1] for m in requests.get(A + "?pageSize=200", headers=H, timeout=60).json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
ms = [m for m in ms if re.match(r"gem(ini|ma)", m) and not re.search(r"tts|image|live|audio|pro|robot|computer|embed|2\.0|2\.5", m)]
ex(ms)
def foto(c):
    o = io.BytesIO(); Image.new("RGB", (512, 512), c).save(o, "JPEG"); return base64.b64encode(o.getvalue()).decode()
P = [{"text": 'Image 1 is a color. Which of the others are the same color? Reply ONLY JSON {"iguales":[numbers]}'}] + [{"inline_data": {"mime_type": "image/jpeg", "data": foto(c)}} for c in ((200,30,30),(20,30,200),(200,30,30),(0,200,0),(9,9,9),(250,250,0),(80,0,80),(0,99,99))]
def una(m):
    t = time.time()
    try:
        r = requests.post(f"{A}/{m}:generateContent", headers=H, timeout=40, json={"contents": [{"parts": P}]})
        q = re.findall(r'"quotaId": "([^"]+)"', r.text) + re.findall(r'"quotaValue": "([^"]+)"', r.text)
        return r.status_code, round(time.time() - t, 1), q, (r.json().get("error", {}).get("message", "")[:70] if r.status_code != 200 else re.findall(r'iguales[^\]]*\]', r.text)[:1])
    except Exception as e: return type(e).__name__, 40, [], ""
vivos = []
for m in ms:
    x = una(m); ex(m, *x)
    if x[0] == 200: vivos.append(m)
for m in vivos[:6]:
    t = time.time(); c = [una(m) for _ in range(18)]
    ex("RAFAGA", m, "bien", sum(1 for x in c if x[0] == 200), "de 18 en", round(time.time() - t), "seg;", next((x for x in c if x[0] != 200), ""))
