"""Vigilante Hogariva: revisa cada mañana que todo lo que usa el sistema siga vivo.
Deja el informe en el tablero de n8n (tabla 'Corridas del motor') para verlo en el panel."""
import json
import os
import time

import requests

N8N = os.environ.get("N8N_URL", "https://hogariva-n8n.onrender.com").rstrip("/")
PUERTA = os.environ.get("N8N_PUERTA", "motor-hogariva-7q3kx9")
GEMINI_KEY = os.environ.get("GEMINI_KEY", "")
GROQ_KEY = os.environ.get("GROQ_KEY", "")
SERPER_KEY = os.environ.get("SERPER_KEY", "")
CJ_KEY = os.environ.get("CJ_API_KEY", "")
APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
R = []


def chequeo(nombre, fn, importante=True):
    try:
        ok, detalle = fn()
    except Exception as e:
        ok, detalle = False, str(e)[:150]
    R.append({"parte": nombre, "ok": ok, "detalle": detalle, "importante": importante})
    print(("✅" if ok else ("❌" if importante else "⚠️")), nombre, "—", detalle, flush=True)


def servidor():
    r = requests.get(N8N + "/healthz", timeout=90)
    return r.status_code == 200, f"responde {r.status_code}"


def tablero():
    r = requests.get(f"{N8N}/webhook/{PUERTA}", timeout=90).json()
    return "pids" in r, f"{len(r.get('pids', []))} productos ya en el tablero"


def gemini():
    vivos = []
    for m in ["gemini-flash-lite-latest", "gemma-4-26b-a4b-it", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                          headers={"x-goog-api-key": GEMINI_KEY}, json={"contents": [{"parts": [{"text": "di ok"}]}]}, timeout=60)
        if r.status_code == 200:
            vivos.append(m)
        time.sleep(1)
    return len(vivos) > 0, f"{len(vivos)}/4 modelos responden: {', '.join(vivos) or 'ninguno'}"


def groq():
    if not GROQ_KEY:
        return False, "sin clave (plan B de IA apagado)"
    r = requests.get("https://api.groq.com/openai/v1/models", headers={"Authorization": "Bearer " + GROQ_KEY}, timeout=30)
    return r.status_code == 200, f"responde {r.status_code}"


def cj():
    r = requests.post("https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken", json={"apiKey": CJ_KEY}, timeout=30).json()
    return bool((r.get("data") or {}).get("accessToken")), str(r.get("message"))


def serper():
    r = requests.get("https://google.serper.dev/account", headers={"X-API-KEY": SERPER_KEY}, timeout=30)
    if r.status_code != 200:
        return False, f"responde {r.status_code}"
    saldo = r.json().get("balance")
    return (saldo or 0) > 100, f"quedan {saldo} créditos"


def tikwm():
    r = requests.get("https://www.tikwm.com/api/", params={"url": "https://www.tiktok.com/@tiktok/video/7106594312292453675"}, timeout=45)
    return r.status_code == 200 and (r.json() or {}).get("code") == 0, f"responde {r.status_code}"


def apify():
    if not APIFY_TOKEN:
        return False, "sin clave (se activa el 23 de diciembre)"
    r = requests.get("https://api.apify.com/v2/users/me/limits", headers={"Authorization": "Bearer " + APIFY_TOKEN}, timeout=30).json()
    d = r.get("data") or {}
    usado, tope = (d.get("current") or {}).get("monthlyUsageUsd", 0), (d.get("limits") or {}).get("maxMonthlyUsageUsd", 5)
    return usado < tope - 0.2, f"usado {round(usado, 2)} de {tope} USD este mes"


chequeo("Servidor n8n (Render)", servidor)
chequeo("Puerta del tablero", tablero)
chequeo("IA Gemini", gemini)
chequeo("IA Groq (plan B)", groq, importante=False)
chequeo("CJ proveedor", cj)
chequeo("Serper (Google)", serper, importante=False)
chequeo("TikWM (videos y comentarios)", tikwm)
chequeo("Apify (TikTok)", apify, importante=False)

malos = [x for x in R if not x["ok"] and x["importante"]]
nota = "VIGILANTE: " + ("todo bien ✅" if not malos else "FALLA ❌ " + ", ".join(x["parte"] for x in malos))
requests.post(f"{N8N}/webhook/{PUERTA}", json={"filas": [], "nota": nota, "minutos": 0, "motores": {"vigilante": R},
                                               "log": [f"{'OK' if x['ok'] else 'FALLA'} · {x['parte']}: {x['detalle']}" for x in R]}, timeout=120)
print(nota)
