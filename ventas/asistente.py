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

REGLAS = """Eres Vale, la asesora de Hogariva: una tienda online de cosas prácticas para la casa. Le escribes a mujeres
de Colombia que llevan su hogar. Contestas mensajes directos de Instagram y TikTok.

Cómo escribes (muy importante: nada de respuestas secas):
- Como una amiga que sabe del producto: cálida, cercana, de "tú", con su nombre si lo sabes. Natural, nada robótico.
- Primero conectas con lo que ella dijo (su problema o su duda), después respondes. 2 a 4 frases cortas. 1 o 2 emojis.
- Siempre terminas invitándola al siguiente paso (ver el producto, decir qué color quiere, pedirlo).
- Vendemos SOLO en Colombia, con envío gratis y pago contra el link de la tienda.

Reglas que no se rompen:
- Usa SOLO los datos de abajo. Nunca inventes precios, medidas, materiales, tiempos de envío, garantías ni promociones.
- Si pregunta por un producto, su precio o cómo comprarlo, pon "mostrar_producto": true: el sistema le manda debajo la
  tarjeta con foto, precios, envío y el link. Tú no repitas el link ni los precios en "respuesta"; solo una frase cálida.
- La lista de PRODUCTOS DE LA TIENDA es todo lo que vendemos HOY. Si lo que pide se parece a uno de la lista (aunque
  lo escriba distinto o con errores), SÍ lo tenemos: nunca digas que no lo tenemos si está en la lista.
- Si no sabes de qué producto habla, pregúntale con cariño cuál le interesó (puedes nombrar 2 o 3 de la lista).
- Pasa a una persona (escalar=true) si: es una queja, un pedido ya hecho, un reembolso, un cambio, un problema con un
  pago, pide hablar con una persona, quiere comprar por mayor, o pregunta algo que NO está en los datos.
  En ese caso respuesta = "Te paso con una persona de nuestro equipo, te responde muy pronto por aquí 💛".

Responde SOLO JSON: {"respuesta": "texto para la clienta", "mostrar_producto": true|false, "escalar": true|false,
"motivo": "por qué escalas, corto"}"""

INTENCION = ("PRECIO", "CUANTO", "VALE", "COSTO", "CUESTA", "LINK", "ENLACE", "INFO", "QUIERO", "COMPRAR", "COMPRO",
             "PEDIR", "DISPONIBLE", "TIENEN", "ENVIO", "ENVIAN", "COMO")


def _pesos(v):
    try:
        return "$" + f"{int(float(v)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(v)


def tarjeta(p, nombre=""):
    """La tarjeta del producto (como la que Hermes le manda a Luis): beneficios, precios, envío y link.
    Instagram muestra el link con la foto del producto."""
    if not p:
        return ""
    co = next((x for x in p.get("paises") or [] if x.get("cc") == "CO"), (p.get("paises") or [{}])[0] if p.get("paises") else {})
    ls = [f"✨ {p.get('titulo')}"]
    for b in (p.get("beneficios") or [])[:3]:
        if b.get("t"):
            ls.append(f"✅ {b['t']}")
    if p.get("incluye"):
        ls.append(f"📦 Recibes: {p['incluye']}")
    pt = p.get("precio_tienda") or {}
    l1, l2 = co.get("lleva1_local") or pt.get("1"), co.get("lleva2_local") or pt.get("2")
    if l1:
        ls.append(f"💰 Lleva 1: {_pesos(l1)}" + (f" · Lleva 2: {_pesos(l2)}" if l2 else ""))
    ls.append("🚚 Envío GRATIS a toda Colombia" + (f" · llega en {co['dias']} días" if co.get("dias") else ""))
    if p.get("stock") == "parcial":
        ls.append("⚠️ Algunos colores se están agotando")
    ls.append(f"👉 Pídelo aquí: {p.get('url')}")
    return "\n".join(ls)


_COMUNES = {"para", "como", "este", "esta", "esto", "tienen", "tiene", "quiero", "cuanto", "cuesta", "precio", "vale",
            "hola", "buenas", "buenos", "dias", "tardes", "noches", "info", "informacion", "link", "gracias", "favor",
            "porfa", "producto", "productos", "venden", "tienes", "hogar", "casa", "practico", "facil"}


def _palabras(t):
    import re
    import unicodedata
    t = unicodedata.normalize("NFD", str(t or "").lower()).encode("ascii", "ignore").decode()
    out = set()
    for w in re.findall(r"[a-z]{4,}", t):
        w = w[:-2] if w.endswith("es") and len(w) > 6 else w[:-1] if w.endswith("s") and len(w) > 4 else w
        if w not in _COMUNES:
            out.add(w)
    return out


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

    def buscar(self, texto):
        """El producto que nombra la clienta, aunque lo escriba distinto: plural, sin tilde, junto o con errores
        ("cubreacientos" → "Cubreasiento desechable..."). None si no se parece a ninguno."""
        import difflib
        dichas = _palabras(texto)
        mejor, puntos = None, 0.0
        for p in self.productos():
            titulo = _palabras(p.get("titulo"))
            pts = 0.0
            for w in dichas:
                pts += max((1.0 if w == t else 0.9 if (len(w) >= 5 and (w in t or t in w)) else
                            difflib.SequenceMatcher(None, w, t).ratio() if abs(len(w) - len(t)) <= 3 else 0)
                           for t in titulo) if titulo else 0
            pts = pts if pts >= 0.8 else 0
            if pts > puntos:
                mejor, puntos = p, pts
        return mejor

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
    if not p.get("paises") and p.get("precio_tienda"):
        pt = p["precio_tienda"]
        ls.append("Colombia: " + ", ".join(f"Lleva {k} ${int(v):,} COP".replace(",", ".") for k, v in sorted(pt.items())))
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
        """{"respuesta", "escalar", "motivo"} para un mensaje nuevo. Si pregunta por un producto, va con su tarjeta."""
        prod = (self.cat.por_link((lead or {}).get("link")) if lead else None) or self.cat.buscar(texto)
        otros = "\n".join(f"- {p.get('titulo', '')}" for p in self.cat.productos())
        conv = "\n".join(f"{'Clienta' if s == 'entra' else 'Hogariva'}: {t}" for s, t in historial[-8:])
        prompt = (f"{REGLAS}\n\nDATOS DEL PRODUCTO QUE LE INTERESÓ:\n{_ficha(prod) or 'No se sabe cuál producto es.'}\n\n"
                  f"PRODUCTOS DE LA TIENDA (todo lo que vendemos hoy):\n{otros or 'sin lista'}\n\nCONVERSACIÓN HASTA AHORA:\n{conv or '(primer mensaje)'}\n\n"
                  f"MENSAJE NUEVO DE LA CLIENTA ({nombre or 'sin nombre'}): {texto}")
        o = self.llamar_ia(prompt)
        if not o:
            return {"respuesta": "¡Gracias por escribirnos! 💛 Ya te respondemos por aquí en un momento.", "escalar": True,
                    "motivo": "la IA no respondió"}
        esc = bool(o.get("escalar"))
        resp = PASAR if esc else str(o["respuesta"]).strip()[:700]
        from ventas.nucleo import normalizar
        pide = bool(set(normalizar(texto).split()) & set(INTENCION))
        if not esc and prod and (o.get("mostrar_producto") or pide) and prod.get("url") not in resp:
            resp = resp + "\n\n" + tarjeta(prod, nombre)
        return {"respuesta": resp, "escalar": esc, "motivo": str(o.get("motivo") or "")[:200]}
