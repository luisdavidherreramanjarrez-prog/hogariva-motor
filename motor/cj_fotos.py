"""Lista TODAS las fotos que CJ tiene de un producto (galería + variantes + descripción).
Entrada: PIDS = "pid1,pid2". Salida: imprime y sube al servidor (id cj_fotos_out)."""
import base64, json, os, re, time
import requests

CJ = "https://developers.cjdropshipping.com/api2.0/v1"


def fotos_cj(tok, pid):
    d = {}
    for _ in range(3):
        try:
            d = requests.get(CJ + "/product/query", params={"pid": pid}, headers={"CJ-Access-Token": tok}, timeout=30).json().get("data") or {}
            break
        except Exception:
            time.sleep(2)
    time.sleep(1.1)
    out = []
    def add(u):
        u = str(u or "").strip()
        if u.startswith("http") and u not in out:
            out.append(u)
    s = d.get("productImageSet") or d.get("productImage") or []
    if isinstance(s, str):
        s = re.findall(r"https?://[^\s\",\]]+", s)
    for u in s:
        add(u)
    for v in d.get("variants") or []:
        add(v.get("variantImage"))
    desc = [u for u in re.findall(r'src=["\'](https?://[^"\']+)', str(d.get("description") or ""))]
    variantes = [{"nombre": v.get("variantNameEn"), "opcion": v.get("variantKey"), "medida": v.get("variantStandard"), "peso": v.get("variantWeight"),
                  "foto": v.get("variantImage"), "bodegas": [i.get("countryCode") for i in v.get("inventories") or []]} for v in d.get("variants") or []]
    texto = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(d.get("description") or "")))[:1500]
    return {"pid": pid, "nombre": d.get("productNameEn"), "galeria": out, "descripcion": desc, "variantes": variantes, "texto": texto,
            "videos": {k: v for k, v in d.items() if "ideo" in k and v}}


if __name__ == "__main__":
    r = requests.post(CJ + "/authentication/getAccessToken", json={"apiKey": os.environ["CJ_API_KEY"]}, timeout=30).json()
    tok = (r.get("data") or {}).get("accessToken")
    res = [fotos_cj(tok, p.strip()) for p in os.environ.get("PIDS", "").split(",") if p.strip()]
    for x in res:
        print(x["pid"], x["nombre"], "galería:", len(x["galeria"]), "descripción:", len(x["descripcion"]))
    t = json.dumps(res)
    print(t)
    import rutas
    requests.post(rutas.frame_subir(), json={"id": "cj_fotos_out", "b64": base64.b64encode(t.encode()).decode()}, timeout=30)
