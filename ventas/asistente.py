"""Asistente de mensajes de Hogariva: responde DMs con datos REALES del producto y pasa a Luis lo que no sabe.

- Datos: /medios/catalogo.json (lo escribe la revisión de precios cada 3 horas: beneficios, qué recibe, preguntas,
  precio por país en su moneda, días de envío y stock). Nunca inventa precios, tiempos ni promesas.
- IA gratis (Groq primero, Gemini de respaldo). Sin IA disponible, no improvisa: avisa a Luis.
- Pasa a Luis (Telegram) quejas, pedidos ya hechos, reembolsos, mayoristas y todo lo que no esté en los datos.
  Mientras Luis atiende a esa persona, el asistente no le contesta (12 horas).
"""
import json
import os
import time
from pathlib import Path

import requests

GROQ = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"]
GEMINI = ["gemini-flash-lite-latest", "gemini-2.5-flash-lite"]

REGLAS = """Eres la asesora de ventas de Hogariva, una tienda online de productos prácticos para el hogar para mujeres
hispanohablantes. Respondes mensajes directos de Instagram.

Cómo escribes:
- Español neutro, cálido y respetuoso (de "tú"), como una asesora amable. Corto: 1 a 3 frases. Máximo 1 emoji.
- Respondes exactamente lo que te preguntan. Si quiere comprar, le das el link del producto.
- El envío es gratis. El precio exacto en su moneda y las formas de pago de su país las ve al abrir el link.

Reglas que no se rompen:
- Usa SOLO los datos de abajo. Nunca inventes precios, medidas, materiales, tiempos de envío, garantías ni promociones.
- Si te pregunta el precio y no sabes de qué país es, pregúntale de qué país te escribe. Si lo sabes, dale el precio de
  ese país de los datos ("Lleva 1" y "Lleva 2").
- Si pregunta cuánto tarda, usa los días de envío de su país de los datos. Si no están, dile que en el link ve el tiempo.
- Si no sabes de qué producto habla, pregúntale cuál le interesó (puedes nombrar los de la lista).
- Pasa a una persona (escalar=true) si: es una queja, un pedido ya hecho, un reembolso, un cambio, un problema con un
  pago, pide hablar con una persona, quiere comprar por mayor, o pregunta algo que NO está en los datos.
  En ese caso respuesta = "Te paso con una persona de nuestro equipo, te responde muy pronto por aquí 💛".

Responde SOLO JSON: {"respuesta": "texto para la clienta", "escalar": true|false, "motivo": "por qué escalas, corto"}"""


class Catalogo:
    def __init__(self, ruta):
        self.ruta, self._mtime, self._datos = Path(ruta) if ruta else None, None, []

    def productos(self):
        if not self.ruta or not self.ruta.exists():
            return []
        m = self.ruta.stat().st_mtime
        if m != self._mtime:
            try:
                self._datos = json.loads(self.ruta.read_text(encoding="utf-8")).get("productos") or []
                self._mtime = m
            except (OSError, ValueError):
                pass
        return self._datos

    def por_link(self, link):
        link = str(link or "").split("?")[0].rstrip("/")
        h = link.rsplit("/", 1)[-1] if "/products/" in link else ""
        return next((p for p in self.productos() if p.get("handle") and p.get("handle") == h), None)


def _ficha(p):
    if not p:
        return ""
    ls = [f"Producto: {p.get('titulo')}", f"Link: {p.get('url')}"]
    if p.get("stock") == "parcial":
        ls.append("Ojo: algún color está agotado.")
    for b in (p.get("beneficios") or [])[:4]:
        ls.append(f"Beneficio: {b.get('t', '')}. {b.get('d', '')}".strip())
    if p.get("incluye"):
        ls.append(f"Qué recibe: {p['incluye']}")
    if p.get("unidades") and p.get("unidad"):
        ls.append(f"Lleva 1 = {p['unidades']} {p['unidad']}; Lleva 2 = el doble; Lleva 3 = el triple.")
    for x in p.get("paises") or []:
        ls.append(f"{x.get('pais')}: Lleva 1 {x.get('lleva1_local')} {x.get('moneda')}, Lleva 2 {x.get('lleva2_local')} "
                  f"{x.get('moneda')}" + (f", envío en {x['dias']} días" if x.get("dias") else ""))
    for q in (p.get("faq") or [])[:6]:
        if isinstance(q, dict):
            ls.append(f"Pregunta frecuente: {q.get('p') or q.get('q') or ''} → {q.get('r') or q.get('a') or ''}")
    return "\n".join(ls)


def _groq(modelo, prompt, clave):
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=40,
                          headers={"Authorization": "Bearer " + clave},
                          json={"model": modelo, "messages": [{"role": "user", "content": prompt}],
                                "response_format": {"type": "json_object"}})
        return r.json()["choices"][0]["message"]["content"] if r.status_code == 200 else None
    except Exception:
        return None


def _gemini(modelo, prompt, clave):
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent", timeout=40,
                          headers={"x-goog-api-key": clave},
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"response_mime_type": "application/json"}})
        if r.status_code != 200:
            return None
        return " ".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
    except Exception:
        return None


def ia(prompt):
    """JSON de la IA gratis, o None si ninguna respondió."""
    g, m = os.environ.get("GROQ_KEY", ""), os.environ.get("GEMINI_KEY", "")
    for f, modelos, clave in ((_groq, GROQ, g), (_gemini, GEMINI, m)):
        if not clave:
            continue
        for mo in modelos:
            t = f(mo, prompt, clave)
            if not t:
                continue
            try:
                i, j = t.find("{"), t.rfind("}")
                o = json.loads(t[i:j + 1])
                if isinstance(o, dict) and str(o.get("respuesta") or "").strip():
                    return o
            except ValueError:
                continue
    return None


def avisar_luis(texto):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_HOME_CHANNEL", "")
    if not (tok and chat):
        return False
    try:
        return requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=20,
                             data={"chat_id": chat, "text": texto[:3900]}).status_code == 200
    except Exception:
        return False


PASAR = "Te paso con una persona de nuestro equipo, te responde muy pronto por aquí 💛"


class Asistente:
    def __init__(self, catalogo, llamar_ia=ia, avisar=avisar_luis):
        self.cat, self.llamar_ia, self.avisar = catalogo, llamar_ia, avisar

    def responder(self, texto, historial, lead=None, nombre=""):
        """{"respuesta", "escalar", "motivo"} para un mensaje nuevo."""
        prod = self.cat.por_link((lead or {}).get("link")) if lead else None
        otros = ", ".join(p.get("titulo", "") for p in self.cat.productos()[:15])
        conv = "\n".join(f"{'Clienta' if s == 'entra' else 'Hogariva'}: {t}" for s, t in historial[-8:])
        prompt = (f"{REGLAS}\n\nDATOS DEL PRODUCTO QUE LE INTERESÓ:\n{_ficha(prod) or 'No se sabe cuál producto es.'}\n\n"
                  f"OTROS PRODUCTOS DE LA TIENDA: {otros or 'sin lista'}\n\nCONVERSACIÓN HASTA AHORA:\n{conv or '(primer mensaje)'}\n\n"
                  f"MENSAJE NUEVO DE LA CLIENTA ({nombre or 'sin nombre'}): {texto}")
        o = self.llamar_ia(prompt)
        if not o:
            return {"respuesta": "¡Gracias por escribirnos! 💛 Ya te respondemos por aquí en un momento.", "escalar": True,
                    "motivo": "la IA no respondió"}
        esc = bool(o.get("escalar"))
        resp = PASAR if esc else str(o["respuesta"]).strip()[:900]
        return {"respuesta": resp, "escalar": esc, "motivo": str(o.get("motivo") or "")[:200]}
