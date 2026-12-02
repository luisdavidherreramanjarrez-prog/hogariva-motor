import re, json, requests
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36", "Accept-Language": "es-CO,es;q=0.9"}
for u in ["https://www.tiktok.com/@jicc7eroj1/video/7712400690777165062", "https://www.tiktok.com/@yasp1847770/video/7694614874478972190"]:
    h = requests.get(u, timeout=30, headers=H).text
    m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', h, re.S)
    if not m:
        print(u, "sin datos"); continue
    d = json.loads(m.group(1))
    it = (((d.get("__DEFAULT_SCOPE__") or {}).get("webapp.video-detail") or {}).get("itemInfo") or {}).get("itemStruct") or {}
    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items():
                p = path + "." + k
                if re.search(r"(?i)aigc|ai_?gen|synthetic|label|creatorAI|isAI", k):
                    print("  ", p, "=", json.dumps(v)[:150])
                walk(v, p)
        elif isinstance(o, list):
            for i, v in enumerate(o[:5]):
                walk(v, path + f"[{i}]")
    print(u, "keys:", len(it))
    walk(it)
