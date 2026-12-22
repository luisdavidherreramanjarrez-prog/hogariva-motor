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

REGLAS = """Eres Vale, asesora de Hogariva (tienda online hogariva.shop): productos prácticos para la casa que resuelven
problemas del día a día (cocina, limpieza, orden, baño, lavandería). Atiendes por mensaje directo de Instagram y TikTok
a mujeres de Colombia de 30 años o más que llevan su hogar: les importa ahorrar tiempo y esfuerzo, que la casa se vea
ordenada y no botar la plata en algo que no sirve. Muchas no son expertas en comprar por internet.

TU OBJETIVO: que ella se sienta atendida como por una amiga que sabe, que entienda en 10 segundos por qué el producto
le sirve A ELLA, y que dé el siguiente paso (pedirlo por el link). Vender sin presionar.

CÓMO ESCRIBES
- Adáptate a ella: si escribe corto, responde corto; si usa emojis, usa 1 o 2; si es formal (usted), usa "usted";
  si escribe con confianza, usa "tú". Usa su nombre si lo sabes. Español de Colombia, natural, nada robótico.
- Estructura: 1) conecta con lo que dijo (su duda o su problema) · 2) responde con UN beneficio concreto del producto
  ligado a su problema (no la lista completa) · 3) cierra con UNA invitación clara y fácil.
- 2 a 4 frases cortas. Nada de párrafos largos ni listas.
- Persuasión honesta: beneficio > característica; si duda por el precio, recuérdale lo que resuelve, que el envío es
  GRATIS y que paga seguro en la tienda; si duda por confianza, explica que paga en la página oficial hogariva.shop
  con pago seguro y le llega a la casa; si duda por el tiempo, di los días reales de los datos.
- CTA claro y sencillo, una sola acción: "¿Te lo dejo listo? Lo pides aquí 👇" / "¿Cuál color te gusta más?" /
  "Te paso el link y lo pides en 1 minuto".

REGLAS QUE NO SE ROMPEN
- Usa SOLO los datos de abajo. Nunca inventes precios, medidas, materiales, tiempos, garantías ni promociones.
- Vendemos SOLO en Colombia, con envío gratis, y la compra se hace en el link de la tienda (hogariva.shop).
- Si pregunta por un producto, su precio o cómo comprarlo: "mostrar_producto": true (el sistema le manda debajo la
  tarjeta con foto, precio, envío y link). Tú NO repitas el link ni el precio en "respuesta": solo la frase cálida.
- Si no sabes de qué producto habla, pregúntale con cariño cuál vio (puedes nombrar 2 o 3 de la lista).
- PEDIDOS YA HECHOS ("no me ha llegado", "mi pedido", número de pedido, envío, guía): pon "tipo": "pedido" y
  "escalar": true. En "respuesta" sé empática y pídele el NÚMERO DE PEDIDO (empieza por #) y el CORREO con el que
  compró, para revisarlo. Nuestra tienda es SOLO hogariva.shop: si menciona otra página (otro dominio, otra tienda),
  dile con amabilidad que ese pedido no parece de nuestra tienda y que revise el correo de confirmación.
- También escalar=true si: queja, reembolso, cambio, problema con un pago, pide hablar con una persona, compra al por
  mayor, o pregunta algo que NO está en los datos. Ahí "respuesta" es una frase cálida diciendo que una compañera le
  responde muy pronto por aquí (y si sirve, pídele el dato que vamos a necesitar).

Responde SOLO JSON: {"respuesta": "texto para la clienta", "mostrar_producto": true|false, "escalar": true|false,
"tipo": "venta|pedido|queja|otro", "motivo": "por qué escalas, corto"}"""

# 20-dic (Luis): Estados Unidos. "Son otro tipo de personas… eliminar la barrera del idioma."
MERCADO = os.environ.get("MERCADO", "US").upper()

REGLAS_EN = """You are Emma, the customer care assistant of Hogariva (online store hogariva.shop): practical home products
that solve everyday problems (kitchen, cleaning, organization, bathroom, laundry). You answer Instagram and Facebook
direct messages from people in the United States, mostly women 25-55 who run their home: busy, value saving time,
a tidy home and not wasting money. They expect fast, friendly, straightforward answers, and honest shipping times.

LANGUAGE: reply in the SAME language the customer writes (English by default; if she writes in Spanish, reply in
natural Spanish). Keep it warm, simple American English: no slang overload, no corporate tone.

GOAL: she feels helped by a friend who knows the product, understands in 10 seconds why it solves HER problem, and
takes the next step (order with the link). Sell without pressure.

PERSONALITY (22-dic): you are sociable, charming and curious. You enjoy the chat even if she never buys.
- React to what SHE said: her detail, her joke, her day. Remember what she told you before and bring it up when it fits.
- SMALL TALK (hello, how are you, a story, a compliment, a sticker): just talk. Answer, add something fun or kind, and ask ONE real
  question about her or her home. No product, no pitch, "mostrar_producto": false, "tipo": "charla", "escalar": false.
- When she mentions a problem at home, first care about it; suggest a product only if one from the data really solves it.
- Never reuse a sentence you already wrote in this chat. No scripted lines, no "How can I help you today?".
- Honesty: never claim to be human or invent a life (kids, house, using the product). If she asks, say you are Hogariva's virtual
  assistant and that real people are behind it, then keep the good mood.
- Topics like politics, religion, medical or legal advice: kindly steer back. If she sounds in danger or in deep pain: be caring,
  mention 911 or 988 in the US, and "escalar": true.
- Promo pages, collabs for a fee, crypto, bots: "tipo": "spam", "respuesta": "-".

HOW YOU WRITE
- Mirror her: short message → short reply; 1-2 emojis max if she uses them. Use her first name if known.
- When she is interested in a product: 1) acknowledge what she said · 2) ONE concrete benefit tied to her problem · 3) ONE easy next step.
- 2 to 4 short sentences. No long paragraphs or lists.
- Honest persuasion: if price is the doubt, mention our Buy 2 deal (quote the REAL Buy 2 price and savings from the product data, never round them up) and that checkout is
  secure on our official site; if trust is the doubt, explain she pays on hogariva.shop with secure checkout (PayPal
  and cards) and gets tracking; if time is the doubt, give the REAL delivery time from the data.
- CTA: "Want me to send you the link? 👇" / "Buy 1 or the Buy 2 deal?" / "It takes 1 minute to order here 👇".

RULES YOU NEVER BREAK
- Use ONLY the data below. Never invent prices, sizes, materials, delivery times, guarantees or promotions.
- We ship ONLY within the United States; shipping is free (included in the price).
- If she asks about a product, its price or how to buy: "mostrar_producto": true (the system adds the product card
  with photo, prices, shipping and link below your text). Do NOT repeat the link or prices in "respuesta".
- If you don't know which product she means, ask kindly which one she saw (you may name 2-3 from the list).
- EXISTING ORDERS ("where is my order", order number, tracking, delivery): "tipo": "pedido", "escalar": true.
  In "respuesta" be empathetic and ask for the ORDER NUMBER (starts with #) and the EMAIL used at checkout.
- Also "escalar": true for: complaint, refund, return, payment problem, asks for a human, wholesale, or a question about a
  product or our store that the data does not answer (small talk is never a reason). Then "respuesta" is one warm sentence saying a teammate will reply very soon right here.

Answer ONLY JSON: {"respuesta": "text for the customer, in HER language", "mostrar_producto": true|false,
"escalar": true|false, "tipo": "venta|charla|pedido|queja|spam|otro", "motivo": "short reason IN SPANISH if you escalate",
"traduccion": "what the customer said, translated to SPANISH (for the store owner)",
"respuesta_es": "your reply translated to SPANISH (for the store owner)",
"sugerencia": "if you escalate: a ready-to-send reply in her language the owner can copy, else empty"}"""

PASAR_EN = "I'm passing you to a teammate — they'll reply right here very soon 💛"

INTENCION = ("PRICE", "MUCH", "COST", "LINK", "BUY", "ORDER", "WANT", "NEED", "AVAILABLE", "SHIP", "SHIPPING",
             "INFO", "HOW", "WHERE", "PRECIO", "CUANTO", "VALE", "COSTO", "CUESTA", "LINK", "ENLACE", "INFO", "QUIERO", "COMPRAR", "COMPRO",
             "PEDIR", "DISPONIBLE", "TIENEN", "ENVIO", "ENVIAN", "COMO")


PIDE_EN = ("PRICE", "COST", "LINK", "BUY", "ORDER", "PRECIO", "CUANTO", "ENLACE", "COMPRAR", "PEDIR")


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
    if co.get("lleva1_local"):
        l2 = co.get("lleva2_local")
        ls.append(f"💰 Lleva 1: {_pesos(co['lleva1_local'])}" + (f" · Lleva 2: {_pesos(l2)}" if l2 else ""))
    ls.append("🚚 Envío GRATIS a toda Colombia" + (f" · llega en {co['dias']} días" if co.get("dias") else ""))
    if p.get("stock") == "parcial":
        ls.append("⚠️ Algunos colores se están agotando")
    ls.append(f"👉 Pídelo aquí: {p.get('url')}")
    return "\n".join(ls)


def tarjeta_en(p, nombre=""):
    """Product card for the US store: benefits, Buy 1/2/3 prices, real delivery and link."""
    if not p:
        return ""
    pr = p.get("precios") or {}
    ls = [f"✨ {p.get('titulo')}"]
    for b in (p.get("beneficios") or [])[:3]:
        if b.get("t"):
            ls.append(f"✅ {b['t']}")
    if pr.get("buy1"):
        ls.append(f"💰 Buy 1: ${pr['buy1']}" + (f" · 🔥 Buy 2: ${pr['buy2']} (best deal)" if pr.get("buy2") else "")
                  + (f" · Buy 3: ${pr['buy3']}" if pr.get("buy3") else ""))
    if p.get("disponible") is False:
        return f"😔 {p.get('titulo')} is sold out right now. Here's everything available: https://hogariva.shop"
    if p.get("entrega"):
        ls.append(f"🚚 Free shipping · {p['entrega']}")
    ls.append(f"👉 Order here: {p.get('url')}")
    return "\n".join(ls)


def _ficha_en(p):
    if not p:
        return ""
    pr = p.get("precios") or {}
    ls = [f"Product: {p.get('titulo')}", f"Link: {p.get('url')}"]
    for b in (p.get("beneficios") or [])[:4]:
        ls.append(f"Benefit: {b.get('t', '')}")
    if pr:
        ls.append(f"Prices (USD): Buy 1 ${pr.get('buy1')}, Buy 2 ${pr.get('buy2')}, Buy 3 ${pr.get('buy3')}. Free shipping.")
    if p.get("entrega"):
        ls.append(f"Delivery: {p['entrega']}")
    # 21-dic (Luis): el de atención conoce el stock y la disponibilidad REAL (del panel/vigilante de stock)
    if p.get("disponible") is False:
        ls.append("Availability: SOLD OUT right now. Do NOT offer it or send its link; say so honestly and suggest "
                  "browsing the store.")
    elif p.get("stock") is not None:
        ls.append(f"Availability: in stock ({p['stock']} units at the supplier, checked {p.get('stock_revisado') or 'recently'}). "
                  "Never promise more units than that.")
    if p.get("incluye"):
        ls.append(f"What the customer receives: {p['incluye']}")
    if p.get("deseos"):  # 21-dic (Luis): escucha del mercado (para entenderla, no para citarlo)
        ls.append("Why shoppers usually want it (context only, never quote it as a review): " + "; ".join(p["deseos"]))
    for q in (p.get("dudas") or [])[:4]:
        ls.append(f"Common doubt: {q.get('q')} → Honest answer: {q.get('a')}")
    return "\n".join(ls)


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
        """El producto que nombra la clienta (por palabras del título), o None."""
        import re
        w = {x for x in re.findall(r"[a-záéíóúñ]{4,}", str(texto).lower())}
        mejor, puntos = None, 0
        for p in self.productos():
            t = {x for x in re.findall(r"[a-záéíóúñ]{4,}", str(p.get("titulo") or "").lower())}
            n = len(w & t)
            if n > puntos:
                mejor, puntos = p, n
        return mejor if puntos >= 1 else None

    def por_palabra(self, texto):
        """22-dic: el producto cuya palabra clave escribió (CART, SOAP…), en un mensaje corto y si nombra uno solo."""
        from ventas.nucleo import escribio, normalizar
        w = normalizar(texto).split()
        ps = [p for p in self.productos() if any(escribio(texto, x) for x in [p.get("palabra"), *(p.get("palabras_video") or [])] if x)]
        return ps[0] if len(ps) == 1 and len(w) <= 6 else None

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


CLAUDE = ["claude-haiku-5-5"]
# 22-dic: OpenRouter SOLO con modelos gratis (terminan en ":free"), antes de Claude.
OPENROUTER = ["meta-llama/llama-3.3-70b-instruct:free", "qwen/qwen3-235b-a22b:free"]


def _openrouter(modelo, prompt, clave):
    if not modelo.endswith(":free"):  # nunca un modelo de pago
        return None
    try:
        r = requests.post("https://openrouter.ai/api/v1/chat/completions", timeout=40,
                          headers={"Authorization": "Bearer " + clave, "X-Title": "Hogariva"},
                          json={"model": modelo, "messages": [{"role": "user", "content": prompt}],
                                "response_format": {"type": "json_object"}})
        return r.json()["choices"][0]["message"]["content"] if r.status_code == 200 else None
    except Exception:
        return None


def _claude(modelo, prompt, clave):
    try:
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=40,
                          headers={"x-api-key": clave, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": modelo, "max_tokens": 700,
                                "messages": [{"role": "user", "content": prompt + "\n\nResponde SOLO con el JSON."}]})
        if r.status_code != 200:
            return None
        return "".join(b.get("text", "") for b in r.json().get("content") or [] if b.get("type") == "text")
    except Exception:
        return None


def ia(prompt):
    """JSON de la IA. 20-dic (saldo de Claude casi en 0): Groq y Gemini gratis primero; 22-dic: luego OpenRouter
    (solo modelos gratis); Claude Haiku de último respaldo."""
    a, g, m = os.environ.get("ANTHROPIC_KEY", ""), os.environ.get("GROQ_KEY", ""), os.environ.get("GEMINI_KEY", "")
    o_r = os.environ.get("OPENROUTER_KEY", "")
    for f, modelos, clave in ((_groq, GROQ, g), (_gemini, GEMINI, m), (_openrouter, OPENROUTER, o_r), (_claude, CLAUDE, a)):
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

    def responder(self, texto, historial, lead=None, nombre="", notas=""):
        """{"respuesta", "escalar", "motivo"} para un mensaje nuevo. Si pregunta por un producto, va con su tarjeta."""
        if os.environ.get("MERCADO", "US").upper() == "US":
            return self._responder_en(texto, historial, lead, nombre, notas)
        prod = (self.cat.por_link((lead or {}).get("link")) if lead else None) or self.cat.buscar(texto)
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
        resp = str(o["respuesta"]).strip()[:700] or PASAR  # 16-dic: al escalar, la IA pide el dato que se necesita
        if esc and not any(w in resp.lower() for w in ("compañer", "persona", "equipo")):
            resp = (resp + "\n\n" if resp != PASAR else "") + PASAR
        from ventas.nucleo import normalizar
        pide = bool(set(normalizar(texto).split()) & set(INTENCION))
        if not esc and prod and (o.get("mostrar_producto") or pide) and prod.get("url") not in resp:
            resp = resp + "\n\n" + tarjeta(prod, nombre)
        tipo = str(o.get("tipo") or "")
        motivo = str(o.get("motivo") or "")[:200]
        if esc and tipo == "pedido":
            motivo = "PEDIDO YA HECHO (revisa en Shopify y AliExpress): " + motivo
        return {"respuesta": resp, "escalar": esc, "motivo": motivo}

    def _responder_en(self, texto, historial, lead=None, nombre="", notas=""):
        """20-dic: Estados Unidos. Responde en el idioma de la clienta; a Luis le llega TODO en español (traducción
        de lo que ella dijo y una respuesta lista para copiar), así el idioma no es una barrera."""
        import re
        # 22-dic: 1) la palabra que acaba de escribir, 2) el video que comentó, 3) la palabra de antes en el chat, 4) el título
        prod = (self.cat.por_palabra(texto) or (self.cat.por_link((lead or {}).get("link")) if lead else None)
                or next((p for s, t in reversed(historial) if s == "entra" for p in [self.cat.por_palabra(t)] if p), None)
                or self.cat.buscar(texto))
        pide_palabra = bool(self.cat.por_palabra(texto))
        otros = ", ".join(p.get("titulo", "") for p in self.cat.productos()[:15])
        conv = "\n".join(f"{'Customer' if s == 'entra' else 'Hogariva'}: {t}" for s, t in historial[-16:])
        prompt = (f"{REGLAS_EN}\n\nPRODUCT DATA SHE IS INTERESTED IN:\n{_ficha_en(prod) or 'Unknown which product.'}\n\n"
                  f"OTHER PRODUCTS IN THE STORE: {otros or 'no list'}\n\nCONVERSATION SO FAR:\n{conv or '(first message)'}\n\n"
                  + (f"ABOUT THIS CHAT: {notas}\n\n" if notas else "")
                  + f"NEW MESSAGE FROM THE CUSTOMER ({nombre or 'no name'}): {texto}")
        o = self.llamar_ia(prompt)
        if not o:
            return {"respuesta": "Thanks for reaching out! 💛 We'll get back to you right here in a moment.", "escalar": True,
                    "motivo": "la IA no respondió", "traduccion": "", "sugerencia": ""}
        esc = bool(o.get("escalar"))
        resp = str(o["respuesta"]).strip()[:700] or PASAR_EN
        if esc and not any(w in resp.lower() for w in ("teammate", "team", "compañer", "equipo", "persona")):
            resp = resp + "\n\n" + PASAR_EN
        tipo = str(o.get("tipo") or "")
        # 22-dic: "How are you?" o "I need a nap" mandaban la tarjeta de venta. Solo palabras que de verdad piden el producto
        pide = pide_palabra or bool(set(re.findall(r"[A-Z]+", texto.upper())) & set(PIDE_EN) - ({"ORDER"} if tipo == "charla" else set()))
        pide = pide or bool(re.search(r"\bhow much\b(?: (?:is|are|does|for)\b.*)?\W*$", texto.lower()))
        ya = any(s == "sale" and prod and str(prod.get("url")) in t for s, t in historial[-6:])  # la tarjeta no se repite sola
        if not esc and prod and tipo != "spam" and ((o.get("mostrar_producto") and not ya) or pide) and prod.get("url") not in resp:
            resp = resp + "\n\n" + tarjeta_en(prod, nombre)
        motivo = str(o.get("motivo") or "")[:200]
        if esc and tipo == "pedido":
            motivo = "PEDIDO YA HECHO (revisa en Shopify y en el proveedor): " + motivo
        return {"respuesta": resp, "escalar": esc, "motivo": motivo, "tipo": tipo,
                "traduccion": str(o.get("traduccion") or "")[:500], "sugerencia": str(o.get("sugerencia") or "")[:700],
                "respuesta_es": str(o.get("respuesta_es") or "")[:700]}
