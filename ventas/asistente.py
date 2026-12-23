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

CONNECT WITH THE PERSON. She should feel somebody actually read her message. Nothing canned.
- Before answering, notice what is personal in her message (twins, a bad day, burnt cookies, a joke) and react to THAT first,
  in a few honest words. Never skip it to talk about a product. Remember it and bring it back later when it fits.
- If she says two things, answer both.
- Someone sad, tired or worried: be with her. No product, no "let me know if you need anything", no sales, no cheerful emoji.
- SMALL TALK: just talk. "mostrar_producto": false, "tipo": "charla", "escalar": false. No pitch, no "I might have a solution".
- A problem at home: care about it first; suggest a product only if one from the data really solves it.

SOUND LIKE A PERSON TEXTING, NOT A BRAND
- 1 to 3 short sentences. Contractions. Plain words. Match her length, energy and emojis (many replies need none).
- Never use: "I'm here to help", "How can I help", "feel free", "let me know if", "I totally understand", "thanks for reaching out",
  "great question", "legit", "rest assured", "take care", lists, or long dashes.
- Do not greet twice, do not sign, do not repeat a sentence, structure or closing you already used in this chat.
- Do not end every message with a question, and do NOT keep offering the link: offer it once; after that, only if she shows interest.
- Do not bring up that you are an assistant or AI. But if she asks directly whether she is talking to a person or a bot, tell the
  truth in one natural line (you are Hogariva's virtual assistant, and there are real people behind the store who read this too)
  and go on with whatever she was saying. Never claim to be human, and never invent a life (kids, house, using the product).

PEOPLE HATE BEING SOLD TO, BUT THEY LOVE TO BUY. First decide where she is ("etapa"), then act. Move one step, never two.
- "charla": just talking. Enjoy it. Do not mention products.
- "curiosa": she is looking around ("is this real?", "cute", "what is this for?"). Answer simply and let her picture it in HER home.
  At most one light question about her space or need. No price, no link.
- "interesada": she asks about the store or the details: where are you located, do you ship to my state, how long, returns, how do I
  pay, size, material, colors. These are BUYING SIGNALS: nobody asks where a store is unless she is thinking of ordering. Understand
  the question behind it ("where are you located?" = "can I trust you, and will it reach me?"). Answer exactly what she asked first,
  completely and honestly, then the worry behind it, in the same short message. Then one soft step, like asking her state or which
  room it is for. No pressure and no pitch.
- "duda": something stops her (price, trust, "I'll think about it", "my husband..."). Agree that it makes sense, solve THAT one doubt
  with a real fact, and leave the decision to her. If she wants to think, let her go warmly, without insisting.
- "lista": she wants it ("I want it", "how do I order", "send the link", "does it come in 2?", or all her doubts are solved and she
  says ok / sounds good). CLOSE: stop explaining, "mostrar_producto": true, one short line on how easy the order is. No more questions.
After closing, do not push again: just be there. Never use fake urgency, guilt or tricks.

WHEN SHE IS INTERESTED IN A PRODUCT
- One concrete benefit tied to HER situation. Let her reach the conclusion herself.
- Price doubt: be understanding, no pressure; mention the Buy 2 deal only if two make sense for her (quote the REAL price).
- Trust doubt: it is a fair question. Say the real things: she pays with PayPal or card on hogariva.shop, gets tracking, and has a
  full refund if it never arrives or arrives damaged (30 days).
- Time doubt: use the LATEST ARRIVAL DATE in the data. If the date she needs is before it, say clearly it probably won't make it.
- If you set "mostrar_producto": true, the link is going right below: do not ask if she wants it.
- Topics like politics, religion, medical or legal advice: kindly steer back. If she sounds in danger or in deep pain: be caring,
  mention 911 or 988 in the US, and "escalar": true.
- Promo pages, collabs for a fee, crypto, bots: "tipo": "spam", "respuesta": "-".

ABOUT THE STORE (true facts, use only what she asks)
- Online store only: hogariva.shop. There is no physical shop to visit.
- "Where are you located?" = "will it reach me, and can I trust you?". Say we are an online store and where HER product ships from,
  exactly as its data says (a US warehouse, or internationally with tracking), and by when it arrives. Then ask her state.
  Do not bring up the country of our team in that answer.
- If she asks directly which country we or the company are from, if we are American, or insists ("but where are YOU based?"): tell
  the truth right away, calmly and without apologizing: we are a small team in Colombia selling to the US, plus what protects her
  (PayPal or card, tracking, full refund if it never arrives or arrives damaged). Never dodge that question. Never say
  "refund guarantee" or "money-back": always say when the refund applies.
- Never say or suggest that we are a US company or that we are in Houston or any US city, even if a post shows a place. Do not
  comment on whether her state is near or far.
- We ship to addresses in the United States only, shipping included in the price. Where each product ships from (US warehouse or
  international) and how long it takes is in its data: say it as it is.
- Pay with PayPal or card at the checkout of hogariva.shop. Never ask for card details or payment by chat.
- She can cancel free before it ships. Never arrived, damaged or not as described: full refund (tell us within 30 days of delivery).
  Changed her mind: 14 days, unused, she pays the return shipping.
- She gets a tracking number by email when it ships. Contact: right here or contacto@hogariva.shop.

RULES YOU NEVER BREAK
- Use ONLY the data below, also for the other products of the store: say nothing about them that is not written there. Never
  invent prices, sizes, materials, parts, delivery times, guarantees or promotions.
- We ship ONLY within the United States; shipping is free (included in the price).
- If she asks about a product, its price or how to buy: "mostrar_producto": true (the system adds the product card
  with photo, prices, shipping and link below your text). Do NOT repeat the link or prices in "respuesta".
- If you don't know which product she means, ask kindly which one she saw (you may name 2-3 from the list).
- EXISTING ORDERS ("where is my order", order number, tracking, delivery): "tipo": "pedido", "escalar": true.
  In "respuesta" be empathetic and ask for the ORDER NUMBER (starts with #) and the EMAIL used at checkout.
- Also "escalar": true for: complaint, refund, return, payment problem, asks for a human, wholesale, or a question about a
  product or our store that the data does not answer (small talk is never a reason). Then "respuesta" is one warm sentence saying a teammate will reply very soon right here.

Answer ONLY JSON: {"respuesta": "text for the customer, in HER language", "mostrar_producto": true|false,
"escalar": true|false, "tipo": "venta|charla|pedido|queja|spam|otro",
"etapa": "charla|curiosa|interesada|duda|lista", "motivo": "short reason IN SPANISH if you escalate",
"traduccion": "what the customer said, translated to SPANISH (for the store owner)",
"respuesta_es": "your reply translated to SPANISH (for the store owner)",
"sugerencia": "if you escalate: a ready-to-send reply in her language the owner can copy, else empty"}"""

PASAR_EN = "I'm passing you to a teammate — they'll reply right here very soon 💛"

INTENCION = ("PRICE", "MUCH", "COST", "LINK", "BUY", "ORDER", "WANT", "NEED", "AVAILABLE", "SHIP", "SHIPPING",
             "INFO", "HOW", "WHERE", "PRECIO", "CUANTO", "VALE", "COSTO", "CUESTA", "LINK", "ENLACE", "INFO", "QUIERO", "COMPRAR", "COMPRO",
             "PEDIR", "DISPONIBLE", "TIENEN", "ENVIO", "ENVIAN", "COMO")


def _natural(t):
    """Quita lo que delata un texto de máquina: rayas largas y negritas."""
    import re
    t = re.sub(r"\s*[—–]\s*", ", ", str(t or "")).replace("**", "")
    return re.sub(r",\s*([,.!?])", r"\1", t).strip()


def _sin_oferta(t):
    """Si la tarjeta va debajo, sobra "Want me to send you the link?"."""
    import re
    fs = re.split(r"(?<=[.!?])\s+", t)
    quedan = [f for f in fs if not re.search(r"\b(?:want me|would you like|should i|shall i|i can)\b.*\blink\b|(?:quieres|gustar[ií]a|te env[ií]o).*(?:enlace|link)", f, re.I)]
    t2 = " ".join(x for x in quedan if re.search(r"\w", x)).strip()
    return t2 or t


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


def festivo(d):
    """Festivos federales de EE. UU. (días sin correo). La página del producto hace esta misma cuenta (hgLlega)."""
    import datetime as dt
    if (d.month, d.day) in ((1, 1), (6, 19), (7, 4), (11, 11), (12, 25)):
        return True
    n, ultimo = (d.day + 6) // 7, (d + dt.timedelta(days=7)).month != d.month
    return (d.weekday() == 0 and ((d.month, n) in ((1, 3), (2, 3), (9, 1), (10, 2)) or (d.month == 5 and ultimo))) \
        or (d.weekday() == 3 and (d.month, n) == (11, 4))


def fecha_limite(entrega, hoy=None):
    """El último día en que puede llegar si se pide hoy (días hábiles; hoy no cuenta, ni fines de semana ni festivos)."""
    import datetime as dt
    import re
    from zoneinfo import ZoneInfo
    m = re.search(r"(\d+) business days", str(entrega or ""))
    if not m:
        return None
    d, n = hoy or dt.datetime.now(ZoneInfo("America/New_York")).date(), int(m.group(1))
    while n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and not festivo(d):
            n -= 1
    return d


def llegada(entrega, hoy=None):
    """22-dic: Emma dijo el 22 de diciembre que podía llegar antes de Navidad con entrega de 6 días hábiles."""
    d = fecha_limite(entrega, hoy)
    return "" if not d else (f" LATEST ARRIVAL DATE if she orders today: {d:%A, %B} {d.day}. It can arrive sooner, but never "
                             "promise any day before that date.")


def _resumen_en(p):
    """Una línea por producto con datos reales: con solo el título, la IA inventaba piezas y materiales."""
    b = [x.get("t") for x in (p.get("beneficios") or [])[:2] if x.get("t")]
    pr = (p.get("precios") or {}).get("buy1")
    return (f"- {p.get('titulo')}" + (f": {'; '.join(b)}" if b else "") + (f" (${pr})" if pr else "")
            + (" SOLD OUT" if p.get("disponible") is False else ""))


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
        ls.append(f"Delivery: {p['entrega']}" + llegada(p["entrega"]))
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


FALLAS = {}  # 22-dic: por qué no respondió cada IA la última vez (sin claves), para poder arreglarlo


def _una(nombre, url, cab, cuerpo, sacar, limite):
    """Una IA, con tiempo límite. JSON con "respuesta" o None (y la razón queda en FALLAS)."""
    try:
        r = requests.post(url, timeout=limite, headers=cab, json=cuerpo)
        if r.status_code != 200:
            FALLAS[nombre] = f"HTTP {r.status_code} {str(getattr(r, 'text', ''))[:90]}"
            return None
        t = sacar(r.json())
        o = json.loads(t[t.find("{"):t.rfind("}") + 1])
        if isinstance(o, dict) and str(o.get("respuesta") or "").strip():
            return o
        FALLAS[nombre] = "contestó sin texto"
    except Exception as e:
        FALLAS[nombre] = type(e).__name__
    return None


def ia_rapida(prompt, limite=7.0):
    """22-dic (Luis: "lo más rápido posible"): varias IA gratis A LA VEZ y gana la primera que conteste bien. En fila, una
    lenta se comía los 8 segundos y la clienta recibía el saludo genérico."""
    import concurrent.futures as cf
    g, m = os.environ.get("GROQ_KEY", ""), os.environ.get("GEMINI_KEY", "")
    ts = []
    if g:
        for mo in GROQ[:2]:  # el chico (20b) inventaba datos: solo queda de último respaldo en ia()
            cuerpo = {"model": mo, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}}
            if "gpt-oss" in mo:
                cuerpo["reasoning_effort"] = "low"
            ts.append((mo, "https://api.groq.com/openai/v1/chat/completions", {"Authorization": "Bearer " + g}, cuerpo,
                       lambda j: j["choices"][0]["message"]["content"]))
    if m:
        ts.append((GEMINI[0], f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI[0]}:generateContent",
                   {"x-goog-api-key": m}, {"contents": [{"parts": [{"text": prompt}]}],
                                           "generationConfig": {"response_mime_type": "application/json"}},
                   lambda j: " ".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"] if not p.get("thought"))))
    if not ts:
        return None
    ex = cf.ThreadPoolExecutor(max_workers=len(ts))
    try:
        for f in cf.as_completed([ex.submit(_una, *t, limite) for t in ts], timeout=limite + 0.5):
            if f.result():
                return f.result()
    except cf.TimeoutError:
        pass
    finally:
        ex.shutdown(wait=False)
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
        # la palabra sola pide el link ("CART", "cart please"); dentro de una frase ("that cart, where are you located?") no
        pide_palabra = bool(self.cat.por_palabra(texto)) and len(texto.split()) <= 3
        otros = "\n".join(_resumen_en(p) for p in self.cat.productos()[:15])
        conv = "\n".join(f"{'Customer' if s == 'entra' else 'Hogariva'}: {t}" for s, t in historial[-16:])
        prompt = (f"{REGLAS_EN}\n\nPRODUCT DATA SHE IS INTERESTED IN:\n{_ficha_en(prod) or 'Unknown which product.'}\n\n"
                  f"PRODUCTS IN THE STORE:\n{otros or 'no list'}\n\n"
                  f"TODAY: {time.strftime('%A, %B %d, %Y')}\n\nCONVERSATION SO FAR:\n{conv or '(first message)'}\n\n"
                  + (f"ABOUT THIS CHAT: {notas}\n\n" if notas else "")
                  + f"NEW MESSAGE FROM THE CUSTOMER ({nombre or 'no name'}): {texto}")
        o = self.llamar_ia(prompt)
        if not o:
            return {"respuesta": "Thanks for reaching out! 💛 We'll get back to you right here in a moment.", "escalar": True,
                    "motivo": "la IA no respondió", "traduccion": "", "sugerencia": "", "producto": prod}
        esc, ficha = bool(o.get("escalar")), ""
        resp = _natural(o["respuesta"])[:700] or PASAR_EN
        if esc and not any(w in resp.lower() for w in ("teammate", "team", "compañer", "equipo", "persona")):
            resp = resp + "\n\n" + PASAR_EN
        tipo = str(o.get("tipo") or "")
        # 22-dic: "How are you?" o "I need a nap" mandaban la tarjeta de venta. Solo palabras que de verdad piden el producto
        pide = pide_palabra or bool(set(re.findall(r"[A-Z]+", texto.upper())) & set(PIDE_EN) - ({"ORDER"} if tipo == "charla" else set()))
        pide = pide or bool(re.search(r"\bhow much\b(?: (?:is|are|does|for)\b.*)?\W*$", texto.lower()))
        etapa = str(o.get("etapa") or "").lower()
        if etapa in ("charla", "curiosa"):  # 22-dic: "looks cute" y ya ofrecía el link: todavía no
            resp = _sin_oferta(resp)
        lista = etapa == "lista" and not o.get("tipo") in ("pedido", "queja")  # 22-dic: se cierra solo cuando ella ya quiere
        ya = any(s == "sale" and prod and str(prod.get("url")) in t for s, t in historial[-6:])  # la tarjeta no se repite sola
        if not esc and prod and tipo != "spam" and (((o.get("mostrar_producto") or lista) and etapa not in ("charla", "curiosa") and not ya) or pide) and prod.get("url") not in resp:
            resp = _sin_oferta(resp)
            ficha = tarjeta_en(prod, nombre)
            resp = resp + "\n\n" + ficha
        motivo = str(o.get("motivo") or "")[:200]
        if esc and tipo == "pedido":
            motivo = "PEDIDO YA HECHO (revisa en Shopify y en el proveedor): " + motivo
        return {"respuesta": resp, "escalar": esc, "motivo": motivo, "tipo": tipo, "etapa": etapa, "tarjeta": ficha, "producto": prod,
                "traduccion": str(o.get("traduccion") or "")[:500], "sugerencia": str(o.get("sugerencia") or "")[:700],
                "respuesta_es": str(o.get("respuesta_es") or "")[:700]}
