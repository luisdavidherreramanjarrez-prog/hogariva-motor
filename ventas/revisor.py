"""Revisor de Emma (22-dic, Luis: "no quiero errores, o ninguno que no pueda solucionarse en 5 minutos y automático").
Un mensaje enviado no se puede deshacer: por eso se revisa ANTES. Primero reglas fijas (precios, porcentajes, fechas, links,
decir que es humana, pedir datos de pago…) y, si el mensaje afirma algo, una segunda IA gratis lo compara con los datos.
Si algo no cuadra se reescribe una vez; si sigue mal se quitan esas frases; si no queda nada, se dice que se va a confirmar y
se le pasa a Luis."""
import datetime as dt
import re

MESES = ("january february march april may june july august september october november december").split()
SEGURO = "I want to give you the right answer on that, so let me check with the team and I'll tell you right here."
SEGURO_ES = "Quiero darte el dato correcto, así que lo confirmo con el equipo y te cuento por aquí."

REGLAS = [
    (r"\b(?:i'?m|i am|yes,? i'?m)\s+(?:a |an )?(?:real |actual )?(?:human|person)\b|\bnot a (?:bot|robot)\b|\bsoy (?:una )?(?:persona|humana)\b",
     "says she is human"),
    (r"\bmy (?:kids|son|daughter|husband|house|home|kitchen|closet)\b|\bi (?:use|have|own|bought) (?:this|it|one|mine)\b", "invents a personal life"),
    (r"\b(?:card number|cvv|security code|zelle|venmo|cash ?app|wire transfer|bank account)\b", "talks about payment data by chat"),
    (r"\b(?:use|enter|with) (?:the )?(?:code|coupon)\b", "offers a code that does not exist"),
    (r"\blifetime (?:warranty|guarantee)\b|\b\d+[- ]year (?:warranty|guarantee)\b", "offers a warranty we don't give"),
    (r"\b(?:based|located) in (?:the (?:us|u\.s\.|united states|states)|houston|texas|new york|california|florida)\b|\b(?:american|us|u\.s\.)[- ](?:company|based)\b",
     "says we are a US company"),
    (r"\b(?:only|just) \d+ left\b|\b(?:selling out|almost gone|last chance|ends (?:today|tonight|soon))\b", "false urgency"),
]
AFIRMA = re.compile(r"\d|\$|ship|deliver|arriv|refund|return|warrant|steel|wood|metal|plastic|fabric|inch|feet|weigh|hold|fit|includ|"
                    r"comes with|made of|env[ií]|llega|incluye|material|devol", re.I)

PROMPT = """Check a chat reply before it is sent to a customer. FACTS are the only truth.
FACTS:
{hechos}
CUSTOMER SAID: "{ella}"
REPLY: "{resp}"
List ONLY statements in the reply about the product, price, delivery, returns, payment or the store that CONTRADICT the facts or
state as true something the facts do not say. Opinions, empathy, jokes, questions, general home talk, and saying that something
is unknown are fine. A US address being the only place we ship to is a fact.
Answer ONLY JSON: {{"respuesta": "ok", "fallas": ["short reason"]}}"""

ARREGLA = """You are Emma, chatting for Hogariva. Rewrite your reply so it no longer has these problems: {fallas}.
Use only the FACTS. If a fact is missing, say naturally that you are not sure. Keep the same language, warmth and length.
FACTS:
{hechos}
CUSTOMER SAID: "{ella}"
YOUR REPLY: "{resp}"
Answer ONLY JSON: {{"respuesta": "the new reply"}}"""


def _num(t):
    return round(float(t.replace(",", "")), 2)


def _precios(prods):
    out = set()
    for p in prods:
        pr = p.get("precios") or {}
        try:
            b = {k: float(pr[k]) for k in ("buy1", "buy2", "buy3") if pr.get(k)}
        except (TypeError, ValueError):
            continue
        out |= set(b.values())
        for k, n in (("buy2", 2), ("buy3", 3)):
            if b.get("buy1") and b.get(k):
                out |= {n * b["buy1"], n * b["buy1"] - b[k], b[k] / n}
    return {round(x, 2) for x in out}


def _descuentos(prods):
    out = set()
    for p in prods:
        pr = p.get("precios") or {}
        for k, n in (("buy2", 2), ("buy3", 3)):
            try:
                out.add(round(100 * (1 - float(pr[k]) / (n * float(pr["buy1"])))))
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                pass
    return out


def limite(entrega, hoy=None):
    """Último día en que puede llegar, según los días hábiles de la ficha (o None)."""
    from ventas.asistente import fecha_limite
    return fecha_limite(entrega, hoy)


PESO = re.compile(r"\b(?:lbs?|pounds?|kgs?|kilos?|weight|heavy|sturdy enough|strong enough)\b|\d(?:lbs?|kg)\b|how much (?:can|does|will) (?:it|they) (?:hold|support)|"
                  r"\b(?:hold|support)s? (?:a|my|the) (?:\w+ ){0,2}(?:tv|microwave|person|adult)\b", re.I)
NO_SE = re.compile(r"not sure|don'?t (?:have|know|want to guess)|do not have|can'?t (?:say|confirm|promise)|isn'?t listed|not listed|doesn'?t (?:say|list|specify)|"
                   r"(?:let me|i'?ll|we'?ll) (?:check|confirm|ask|find out)|check with|no (?:official |exact )?(?:weight|number|rating)|won'?t guess", re.I)


def _peso_sin_dato(resp, prod, ella):
    """22-dic, prueba en vivo: "does it hold a 40 lb tv?" → se inventó para qué sirve. Un peso mal dicho puede lastimar a alguien."""
    if not prod or not PESO.search(ella or "") or NO_SE.search((resp or "").replace("’", "'")):
        return False
    from ventas.asistente import _ficha_en
    return not re.search(r"\d\s?(?:lbs?|pounds?|kgs?)\b", str(_ficha_en(prod)), re.I)


def fijas(resp, prod, ella="", catalogo=(), hoy=None):
    """[(frase con el problema, razón)] por reglas exactas. Lo que ella misma escribió no es una afirmación nuestra."""
    from zoneinfo import ZoneInfo
    hoy = hoy or dt.datetime.now(ZoneInfo("America/New_York")).date()
    prods = ([prod] if prod else []) + list(catalogo or [])
    reales, dctos, urls = _precios(prods), _descuentos(prods), {str(p.get("url")).split("?")[0] for p in prods if p.get("url")}
    dichos = {_num(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", ella or "")}
    lim = limite((prod or {}).get("entrega"), hoy)
    out = [(f, "she asks about weight and the facts do not give it: say you don't have that number and don't guess")
           for f in re.split(r"(?<=[.!?])\s+|\n+", resp or "")] if _peso_sin_dato(resp, prod, ella) else []
    for frase in re.split(r"(?<=[.!?])\s+|\n+", resp or ""):
        f = frase.lower().replace("’", "'")
        for pat, razon in REGLAS:
            if re.search(pat, f) and not (razon == "says we are a US company" and re.search(r"\b(?:not|n't|isn't|aren't)\b", f)):
                out.append((frase, razon))
        # 22-dic, prueba en vivo: dijo "a full refund guarantee". La devolución completa tiene condiciones y hay que decirlas
        if re.search(r"\bfull(?:y)? refund|\brefund guarantee|\bmoney[- ]back|\bsatisfaction guarantee|\bno questions asked", f) and not re.search(
                r"never (?:arriv|show|reach|get)|does(?:n't| not) (?:arrive|show|reach|get)|damag|broken|defect|not as described|"
                r"before it ships|\b(?:not|no|can't|cannot|don't)\b", f):
            out.append((frase, "a full refund only applies if it never arrives, arrives damaged or is not as described"))
        for x in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)", f):
            v = _num(x)
            if v and v not in dichos and not any(abs(v - r) < 0.02 or (v == int(v) and int(v) in (int(r), round(r))) for r in reales):
                out.append((frase, f"${x} is not a real price"))
        for x in re.findall(r"(\d+)\s?%", f):
            niega_dcto = float(x) in dichos and re.search(r"\b(?:no|not|n't|don't|can't|cannot|wish)\b", f)
            if int(x) not in dctos and x != "100" and not niega_dcto:  # "100%" suelto es una muletilla, no un descuento
                out.append((frase, f"{x}% is not a real saving"))
        for u in re.findall(r"(?:https?://|www\.)\S+", frase):
            u = u.rstrip(".,!?)").split("?")[0]
            if u not in urls and u.rstrip("/") not in ("https://hogariva.shop", "https://www.hogariva.shop"):
                out.append((frase, "wrong link"))
        if lim:
            niega = re.search(r"\b(?:not|won't|can't|cannot|unlikely|probably not|no llega|doesn't|don't|after|latest|may not|might not)\b", f)
            llega = re.search(r"\b(?:arriv|get (?:it|there|to you)|gets? there|reach|deliver|make it|in time|have it|be there|llega)", f)
            tarde = lambda d: hoy <= d < lim
            if llega and not niega:
                for nombre, d in ((r"christmas|xmas|navidad", dt.date(hoy.year, 12, 25)), (r"new year'?s? eve", dt.date(hoy.year, 12, 31)),
                                  (r"tomorrow|mañana", hoy + dt.timedelta(days=1)), (r"today|tonight", hoy)):
                    if re.search(nombre, f) and tarde(d) and not (nombre.startswith("today") and re.search(r"order(?:ed|ing)?\b", f)):
                        out.append((frase, f"it may arrive as late as {lim:%B} {lim.day}: do not promise {nombre.split('|')[0]}"))
                for mes, dia in re.findall(r"\b(" + "|".join(sorted({m for m in MESES} | {m[:3] for m in MESES} | {"sept"}, key=len, reverse=True)) + r")\.? (\d{1,2})\b", f):
                    k = next((i for i, m in enumerate(MESES, 1) if m.startswith(mes[:3])), None)
                    try:
                        d = dt.date(hoy.year + (1 if k < hoy.month - 6 else 0), k, int(dia))
                    except (TypeError, ValueError):
                        continue
                    if hoy < d < lim:
                        out.append((frase, f"it may arrive as late as {lim:%B} {lim.day}"))
    return out


def hechos(prod, catalogo=()):
    from ventas.asistente import REGLAS_EN, _ficha_en, _resumen_en
    i, j = REGLAS_EN.find("ABOUT THE STORE"), REGLAS_EN.find("RULES YOU NEVER BREAK")
    return ((_ficha_en(prod) or "No specific product.") + "\nOTHER PRODUCTS:\n" + "\n".join(_resumen_en(p) for p in list(catalogo)[:15])
            + "\n" + REGLAS_EN[i:j])


def asegurar(resp, prod, ella="", catalogo=(), ia=None, con_ia=True, hoy=None):
    """(texto que se puede enviar, qué se corrigió, hay que pasarlo a Luis)."""
    catalogo = list(catalogo or [])
    malas = fijas(resp, prod, ella, catalogo, hoy)
    razones = [r for _, r in malas]
    h = None
    if ia and con_ia and AFIRMA.search(resp or ""):
        h = hechos(prod, catalogo)
        try:
            o = ia(PROMPT.format(hechos=h, ella=str(ella)[:500], resp=str(resp)[:900]))
        except Exception:
            o = None
        if isinstance(o, dict) and isinstance(o.get("fallas"), list):
            razones += [str(x)[:140] for x in o["fallas"][:4]
                        if str(x).strip() and not re.match(r"(?:none|no |ok\b|n/a)", str(x).strip(), re.I)]
    if not razones:
        return resp, [], False
    if ia:
        from ventas.asistente import _natural
        try:
            o = ia(ARREGLA.format(fallas="; ".join(dict.fromkeys(razones)), hechos=h or hechos(prod, catalogo), ella=str(ella)[:500],
                                  resp=str(resp)[:900]))
        except Exception:
            o = None
        nuevo = _natural((o or {}).get("respuesta"))[:700] if isinstance(o, dict) else ""
        if len(nuevo) > 1 and not fijas(nuevo, prod, ella, catalogo, hoy):
            return nuevo, razones, False
    if malas:  # sin reescritura buena: fuera las frases con el problema
        fuera = {f for f, _ in malas}
        quedan = " ".join(f for f in re.split(r"(?<=[.!?])\s+|\n+", resp) if f not in fuera).strip()
        if len(re.findall(r"\w+", quedan)) >= 4:
            return quedan, razones, False
    es = bool(re.search(r"[¿¡ñáéíóú]|\b(?:hola|gracias|quiero|cu[aá]nto|pedido)\b", ella or "", re.I))
    return (SEGURO_ES if es else SEGURO), razones, True
