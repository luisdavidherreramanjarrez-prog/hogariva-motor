import re, requests
u = "https://www.tiktok.com/@jicc7eroj1/video/7712400690777165062"
h = requests.get(u, timeout=30, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36", "Accept-Language": "es-CO,es;q=0.9"}).text
print("len", len(h), "itemStruct" in h)
for m in re.finditer(r'(?i)(aigc|ai_?generated|aiGenerated|generado por ia|AI-generated|creator_ai|isAI)', h):
    print(repr(h[max(0, m.start()-80):m.end()+80]))
