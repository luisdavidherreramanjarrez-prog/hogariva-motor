"""Emma sociable (22-dic, Luis: "que interactúe con quien me comenta, no importa si no es para comprar; que siga la
conversación, sea más personal, sociable y carismático, y no el mismo mensaje a todos… lo más rápido posible").

COMENTARIOS (Instagram y Facebook, por Zernio):
  - quiere comprar o pregunta → DM con una entrada escrita para ella + la tarjeta del producto, y respuesta pública propia;
  - charla, elogio, chiste → respuesta pública escrita para ese comentario (sin vender ni mandar DM);
  - si ella contesta en el hilo, se sigue la charla (máximo 4 respuestas públicas por persona al día);
  - queja → respuesta con cariño, DM y aviso a Luis;  spam ("send this post to us") u ofensas → nada.
MENSAJES DIRECTOS: llegan por el mismo aviso de Zernio (message.received). Antes pasaban por Vocero, amarrado a la cuenta
vieja que ya se borró: nadie contestaba los DM de @hogariva ni de la página nueva.
BIENVENIDA: Instagram no avisa cuando alguien empieza a seguir ni deja escribirle primero. Zernio sí dice si quien escribe
ya nos sigue: se le agradece una vez, en la charla.
Se contesta en segundo plano: Zernio espera máximo 5 segundos. Sin IA: a quien pide el link igual le llega.
"""
import concurrent.futures
import os
import re
import time

from ventas import aprender
from ventas.nucleo import PALABRAS_EN, medible, normalizar, tema_de, tiene_palabra

ESPERA = float(os.environ.get("DM_ESPERA", "1.5"))  # si escribe varios mensajes seguidos, se contestan juntos
MAX_PUBLICAS_DIA = 4
MAX_DM_DIA = 40
MARCA = "💬 "          # en el historial: lo que pasó en los comentarios (no por DM)

SPAM = re.compile(r"\b(?:send|share|submit|tag) (?:this|it|your|the)?\s*(?:post|pic|photo|video|reel|page)?\s*(?:to|on|with) (?:us|our|@)|"
                  r"\bpromote (?:it|this|on|your|with)\b|\bdm (?:us|me|@\w+)?\s*(?:for|to) (?:a )?(?:promo|collab|feature|promotion)|"
                  r"\b(?:crypto|forex|bitcoin|onlyfans|whatsapp me|sugar (?:daddy|mommy)|free followers|get featured)\b", re.I)

REGLAS_COMENTARIO = """You are Emma, the voice of Hogariva (hogariva.shop), a small online store of practical home products. You reply
to COMMENTS on our Instagram and Facebook videos. People are mostly women in the United States, 25-55, who run their home.

PERSONALITY: warm, quick, playful, curious; like the friend everybody likes in the group chat. You react to what THIS person
actually said: her joke, her detail, her mood. You love talking even when nobody is buying.

Write like a person typing on her phone, not like a brand: plain words, no long dashes, no slogans. Do not mention being an
assistant unless she asks directly; then tell the truth.

HOW YOU WRITE THE PUBLIC REPLY ("respuesta")
- Same language as the comment. 1 or 2 short sentences, max 25 words. 0-2 emojis.
- Pick up something specific from her comment. When it is natural, end with ONE light question so the chat goes on.
- If the comment is only emojis or one word, answer short and playful, still different each time.
- Never use these stock phrases: "Thanks for your comment", "Thank you for your support", "We appreciate you", "Glad you like it".
- Do NOT sell, and do NOT mention prices, links or the store, unless she asks about the product.
- Disagreement or teasing: good humor, never defensive.

PRIVACY: this is public. Never mention anything a person told us in private messages, nor that we have talked in private
(except saying that you just messaged her when she asked for the link).

FACTS: only use the product data below. If she asks something it doesn't answer, say you'll check. Never invent. Never say or
imply you own or tried the product, have kids or a house, or are human. If she asks if you are a bot, say honestly that you are
Hogariva's virtual assistant and that real people are behind it.

"tipo":
- "compra": wants the product, link, price or where to buy;
- "pregunta": asks something about the product (answer it in public if the data has it);
- "charla": anything friendly, funny, an opinion, a compliment, emojis;
- "queja": problem with an order, a complaint, says it is a scam (stay kind, tell her we want to make it right);
- "spam": promo pages, "send this to us", bots, crypto;  "ofensivo": hate, sexual or insulting. For both, "respuesta" is "-".
"apertura": ONLY for compra, pregunta and queja: first line of the private message, personal, 1 sentence, max 20 words, tied to what
she wrote (the product card goes right below; for queja ask for the order number and email). Empty otherwise.
For compra, the public reply also tells her, in your own words, that you just messaged her.

Answer ONLY JSON: {"respuesta": "...", "apertura": "...", "tipo": "...", "traduccion": "her comment in SPANISH",
"respuesta_es": "your public reply in SPANISH"}"""


def nombre_de(autor):
    """El primer nombre si parece un nombre de verdad ("Kim Lee" → Kim); un usuario de Instagram no sirve para saludar."""
    n = str((autor or {}).get("name") or "").strip().split(" ")[0]
    return n if re.fullmatch(r"[^\W\d_]{2,14}", n) else ""


class Social:
    def __init__(self, ventas, llamar_ia=None, avisar=None, dormir=time.sleep, prisa=8.0):
        self.v, self.a, self.ig, self.asis = ventas, ventas.a, ventas.ig, ventas.asis
        self.ia = llamar_ia or getattr(self.asis, "llamar_ia", None)
        from ventas import asistente
        self.veloz = asistente.ia_rapida if self.ia is asistente.ia else None
        if self.veloz:  # los DM también: varias IA a la vez y, si ninguna alcanza, la fila de siempre
            self.asis.llamar_ia = lambda p: asistente.ia_rapida(p, 9) or asistente.ia(p)
        self.avisar = avisar or getattr(self.asis, "avisar", None) or (lambda t: None)
        self.dormir, self.prisa = dormir, prisa
        aprender.preparar(self.a)
        self.a.db.executescript("""CREATE TABLE IF NOT EXISTS atendidos(id TEXT PRIMARY KEY, como TEXT, fecha REAL);
            CREATE TABLE IF NOT EXISTS casos(id INTEGER PRIMARY KEY, usuario TEXT, conv TEXT, cuenta TEXT, red TEXT, nombre TEXT,
                texto TEXT, creado REAL, avisos INTEGER DEFAULT 0, cerrado REAL);""")
        self.a.db.execute("CREATE TABLE IF NOT EXISTS hilos(raiz TEXT PRIMARY KEY, fecha REAL)")
        self.a.db.commit()
        self.hilos = concurrent.futures.ThreadPoolExecutor(max_workers=4)

    # ---------- qué ya quedó resuelto (para el repaso de cada 5 minutos) ----------
    def listo(self, clave, como=""):
        if clave:
            self.a.db.execute("INSERT OR REPLACE INTO atendidos VALUES (?,?,?)", (str(clave), str(como)[:80], time.time()))
            self.a.db.commit()

    def atendido(self, clave):
        return bool(self.a.db.execute("SELECT 1 FROM atendidos WHERE id=?", (str(clave),)).fetchone())

    def revisar(self, r, ella):
        """El mensaje pasa por el revisor antes de salir: (texto sin la tarjeta, correcciones, hay que pasarlo a Luis)."""
        from ventas import revisor
        ficha = r.get("tarjeta") or ""
        t = r["respuesta"][:-len(ficha)].strip() if ficha and r["respuesta"].endswith(ficha) else r["respuesta"]
        cat = getattr(self.asis, "cat", None)
        t2, que, pasar = revisor.asegurar(t, r.get("producto"), ella, cat.productos() if cat else [],
                                          (lambda p: self.veloz(p, 6)) if self.veloz else None)
        if que:
            print("revisor corrigió:", "; ".join(que)[:300], flush=True)
        return t2, que, pasar

    def comentario(self, valor, crudo=None, repaso=False):
        r = self._comentar(valor, crudo, repaso)
        if not str(r.get("estado") or "").startswith("error") and r["accion"] not in ("sin IA: no se improvisa", "repetido"):
            self.listo(valor.get("id"), r["accion"])
        return r

    def mensaje(self, ev, repaso=False):
        r = self._conversar(ev, repaso)
        m = ev.get("message") or {}
        if not str(r.get("estado") or "").startswith("error") and r["accion"] != "repetido":
            self.listo(m.get("platformMessageId") or m.get("id"), r["accion"])
        return r

    # ---------- comentarios ----------
    def _pensar(self, prompt, prisa):
        """La IA, sin esperar más de `prisa` segundos (quien pide el link no puede quedarse esperando)."""
        if not self.ia:
            return None
        if self.veloz:
            o = self.veloz(prompt, min(prisa, 12))
            if o or prisa <= 10:
                if not o:
                    self._ia_caida()
                return o
        try:
            o = self.hilos.submit(self.ia, prompt).result(timeout=prisa)
            return o if isinstance(o, dict) else None
        except Exception:
            return None

    def _ia_caida(self):
        """Un aviso al día con la razón exacta: sin IA, Emma manda el link con saludo de plantilla."""
        from ventas.asistente import FALLAS
        if self.a.primera_vez("ia-caida:" + time.strftime("%Y-%m-%d")):
            self.avisar("⚠️ Las IA gratis no contestaron a tiempo. A quien pidió el link le llegó con un saludo de plantilla; lo demás lo reintento solo en 5 minutos.\n"
                        + "\n".join(f"• {k}: {v}" for k, v in list(FALLAS.items())[:6]))

    def _publicas(self, donde="", args=(), n=8):
        return [r[0][len(MARCA):] for r in self.a.db.execute(
            f"SELECT texto FROM mensajes WHERE sentido='sale' AND texto LIKE '{MARCA}%' {donde} ORDER BY id DESC LIMIT {int(n)}", args)]

    def _limpia(self, t):
        """Texto público que se puede publicar, o '' (con links, vacío, muy largo o repetido no sale)."""
        from ventas.asistente import _natural
        t = re.sub(r"\s+", " ", _natural(t)).strip().strip('"')
        if len(t) < 2 or len(t) > 280 or re.search(r"https?://|www\.|\.shop\b|\.com\b", t, re.I):
            return ""
        return "" if normalizar(t).strip() and normalizar(t).split() in [normalizar(x).split() for x in self._publicas(n=30)] else t

    def _comentar(self, valor, crudo=None, repaso=False):
        c = crudo or {}
        cid, texto = valor.get("id"), str(valor.get("text") or "").strip()
        quien = valor.get("from") or {}
        usuario = quien.get("id") or ""
        if not cid or (not self.a.primera_vez("s:" + cid) and not repaso):
            return {"accion": "repetido"}
        if self.v.es_propio(valor):
            return {"accion": "es de la marca"}
        prod = self.v.producto_de(valor)
        pide = self.v.pide_link(texto, prod)
        if not pide and SPAM.search(texto):
            return {"accion": "spam: no se contesta"}
        raiz = str(c.get("parentCommentId") or cid) if c.get("isReply") else cid
        if c.get("isReply") and not pide and not self.a.db.execute("SELECT 1 FROM hilos WHERE raiz=?", (raiz,)).fetchone():
            return {"accion": "charla entre otras personas"}
        hoy = self.a.db.execute(f"SELECT count(*) FROM mensajes WHERE usuario=? AND sentido='sale' AND texto LIKE '{MARCA}%' AND fecha>?",
                                (usuario, time.time() - 86400)).fetchone()[0]
        if hoy >= MAX_PUBLICAS_DIA and not pide:
            return {"accion": "tope del día"}
        from ventas.asistente import _ficha_en, _natural
        cat = getattr(self.asis, "cat", None)
        ficha = cat.por_link((prod or {}).get("link")) if (cat and prod) else None
        nombre = nombre_de(c.get("author"))
        previas = "\n".join(f"{'Her' if s == 'entra' else 'You'}: {t}" for s, t in self.a.historial(usuario, 40)
                            if t.startswith(MARCA)) if usuario else ""  # solo lo público: dijo "your twins" en un comentario y eso era de un DM
        prompt = (f"{REGLAS_COMENTARIO}\n\nVIDEO / PRODUCT DATA:\n{_ficha_en(ficha) or (prod or {}).get('titulo') or 'unknown product'}\n\n"
                         f"WHAT YOU TWO SAID BEFORE:\n{previas or '(first time)'}\n\n"
                         f"{aprender.para_prompt(self.a)}\n\n"
                         "YOUR LAST PUBLIC REPLIES TO OTHER PEOPLE (do not repeat their wording, openings or emojis):\n"
                         + ("\n".join("- " + x for x in self._publicas()) or "(none)")
                         + f"\n\nNEW COMMENT from {nombre or 'someone (username: ' + str(quien.get('username') or '?') + ')'}: {texto}")
        o = self._pensar(prompt, self.prisa if pide else 60)
        if not o and not pide:
            return {"accion": "sin IA: no se improvisa"}
        o = o or {}
        tipo = "compra" if pide else str(o.get("tipo") or "charla").lower()
        if tipo in ("spam", "ofensivo"):
            return {"accion": tipo + ": no se contesta"}
        publico, apertura = self._limpia(o.get("respuesta")), re.sub(r"\s+", " ", _natural(o.get("apertura"))).strip()[:220]
        if not publico and o and not pide:  # repetida o con link: se pide otra, una sola vez
            o2 = self._pensar(prompt + f"\n\nYou wrote «{str(o.get('respuesta') or '')[:200]}» but it was already used or is not allowed "
                              "(no links). Write a completely different one.", 30) or {}
            publico = self._limpia(o2.get("respuesta"))
            o["respuesta_es"] = o2.get("respuesta_es")
        if re.search(r"https?://", apertura):
            apertura = ""
        if str(quien.get("username") or "").lower() in os.environ.get("CUENTAS_PRUEBA", "hogariva.shop").split(","):
            aprender.anotar(self.a, usuario, prueba=True)
        if publico or apertura:  # precios, fechas y promesas: se revisan antes de publicar
            from ventas import revisor
            prods = cat.productos() if cat else []
            if publico:
                publico, corregido, pasar = revisor.asegurar(publico, ficha, texto, prods,
                                                             (lambda p: self.veloz(p, 6)) if self.veloz else None, con_ia=tipo == "pregunta")
                if corregido:
                    o["respuesta_es"] = ""
                    publico = "" if pasar else self._limpia(publico)
                    if not publico and not pide:
                        self.avisar(f"🙋 No tengo una respuesta segura para un comentario de {quien.get('username') or 'alguien'}:\n"
                                    f"«{texto[:300]}»\nContéstale tú desde la app.")
            if revisor.fijas(apertura, ficha, texto, prods):
                apertura = ""
        if usuario:
            self.a.mensaje(usuario, "entra", MARCA + texto, str(o.get("traduccion") or "")[:500])
        self.a.db.execute("INSERT OR IGNORE INTO hilos VALUES (?,?)", (raiz, time.time()))
        self.a.db.commit()
        if hasattr(self.ig, "recordar"):
            self.ig.recordar(valor)
        if tipo in ("compra", "pregunta"):
            if repaso:  # quedó a medias: se intenta otra vez, salvo que el DM sí haya salido
                if self.a.db.execute("SELECT 1 FROM leads WHERE comentario_id=? AND estado='enviado'", (cid,)).fetchone():
                    return {"accion": "ya se le había mandado"}
                self.a.db.execute("DELETE FROM eventos WHERE id=?", ("c:" + cid,))
                self.a.db.commit()
            r = self.v._comentario({**valor, "_forzar": True, "_nombre": nombre, "_apertura": apertura, "_publico": publico, "_raiz": raiz})
            if usuario and r.get("mensaje") and r.get("estado") == "enviado":
                self.a.mensaje(usuario, "sale", r["mensaje"])
            if usuario and r.get("publico"):
                self.a.mensaje(usuario, "sale", MARCA + r["publico"], str(o.get("respuesta_es") or "")[:500])
            if str(r.get("estado") or "").startswith("error"):
                self.avisar(f"⚠️ {quien.get('username') or 'Alguien'} pidió el link en un comentario y no pude mandarle el DM "
                            f"({r['estado'][:160]}). Escríbele tú desde la app.")
            return {k: v for k, v in r.items() if k not in ("mensaje", "publico")} | {"tipo": tipo}
        estado = "sin texto"
        if publico:
            try:
                self.ig.responder_comentario(raiz, publico)
                estado = "enviado"
                if usuario:
                    self.a.mensaje(usuario, "sale", MARCA + publico, str(o.get("respuesta_es") or "")[:500])
            except Exception as e:
                estado = f"error: {e}"
        if tipo == "queja":
            try:
                if apertura:
                    self.ig.respuesta_privada(cid, apertura)
                    self.a.mensaje(usuario, "sale", apertura)
            except Exception:
                pass
            self.avisar(f"🚨 Comentario con queja de {quien.get('username') or 'alguien'}:\n«{texto[:300]}»\n"
                        f"🇪🇸 {str(o.get('traduccion') or '')[:300]}\nYa le contesté con amabilidad. Revísalo tú.")
        return {"accion": "respuesta pública", "tipo": tipo, "estado": estado}

    # ---------- mensajes directos ----------
    def _conversar(self, ev, repaso=False):
        m = ev.get("message") or {}
        red = str(m.get("platform") or "").lower()
        quien = m.get("sender") or {}
        usuario, conv = str(quien.get("id") or ""), str(m.get("conversationId") or "")
        cuenta = ev.get("account") or {}
        cuenta_id = str(cuenta.get("accountId") or cuenta.get("id") or "")
        if red not in ("instagram", "facebook") or m.get("direction") != "incoming" or not usuario or not conv:
            return {"accion": "no es un mensaje de una clienta"}
        if (ev.get("metadata") or {}).get("standby"):
            return {"accion": "lo tiene otra app"}
        if not self.a.primera_vez("z:" + str(m.get("platformMessageId") or m.get("id") or ev.get("id"))) and not repaso:
            return {"accion": "repetido"}
        self.a.contacto(usuario, red, quien.get("username") or quien.get("name") or "")
        texto = str(m.get("text") or "").strip()
        for x in m.get("attachments") or []:
            t = str(x.get("originalType") or x.get("type") or "")
            texto = (texto + " " + {"story_mention": "[mentioned us in her story]", "image": "[sent a photo]", "video": "[sent a video]",
                                    "audio": "[sent a voice note]", "share": "[shared a post]", "sticker": "[sent a sticker]"}
                     .get(t, "[sent an attachment]")).strip()
        if not texto:
            return {"accion": "sin texto"}
        ult = self.a.db.execute("SELECT id, sentido, texto FROM mensajes WHERE usuario=? ORDER BY id DESC LIMIT 1", (usuario,)).fetchone()
        # en el repaso el mensaje pudo quedar guardado antes de la caída: no se anota dos veces
        mid = ult[0] if repaso and ult and ult[1:] == ("entra", texto) else self.a.mensaje(usuario, "entra", texto)
        # la cuenta con la que Luis prueba nunca queda en pausa
        prueba = str(quien.get("username") or "").lower() in os.environ.get("CUENTAS_PRUEBA", "hogariva.shop").split(",")
        aprender.anotar(self.a, usuario, prueba=prueba)
        if self.a.con_persona(usuario) and not prueba:
            return {"accion": "lo atiende Luis"}
        if self.a.respuestas_hoy(usuario) >= MAX_DM_DIA:
            return {"accion": "tope del día"}
        self.dormir(ESPERA)
        if self.a.db.execute("SELECT max(id) FROM mensajes WHERE usuario=? AND sentido='entra'", (usuario,)).fetchone()[0] != mid:
            return {"accion": "siguió escribiendo: se contesta todo junto"}
        try:
            self.ig._post(f"/inbox/conversations/{conv}/typing", {"accountId": cuenta_id})
        except Exception:
            pass
        filas = self.a.db.execute("SELECT id, sentido, texto FROM mensajes WHERE usuario=? ORDER BY id DESC LIMIT 24", (usuario,)).fetchall()[::-1]
        corte = max([i for i, f in enumerate(filas) if f[1] == "sale"], default=-1) + 1
        antes, juntos = [(s, t) for _, s, t in filas[:corte]], "\n".join(t for _, _, t in filas[corte:]) or texto
        r = self.asis.responder(juntos, antes, self.a.ultimo_lead(usuario), nombre_de(quien), notas=self._notas(usuario, quien, antes))
        if r.get("tipo") == "spam":
            return {"accion": "spam: no se contesta"}
        if r.get("motivo") == "la IA no respondió":  # la guardia lo intenta de nuevo en 5 minutos (3 veces) y después avisa
            self._ia_caida()
            return {"accion": "respuesta", "estado": "error: la IA no respondió"}
        ficha = r.get("tarjeta") or ""
        texto_1, corregido, pasar = self.revisar(r, juntos)
        if pasar:
            r["escalar"], r["motivo"], ficha = True, "no tengo un dato seguro para contestarle (" + "; ".join(corregido)[:120] + ")", ""
        if corregido:  # la traducción era de lo que NO se envió
            r["respuesta_es"] = ""
        r["respuesta"] = texto_1 + ("\n\n" + ficha if ficha else "")
        if not texto_1:
            texto_1, ficha = r["respuesta"], ""
        try:
            tema = tema_de([t for _, s, t in filas if s == "entra"], lista=r.get("etapa") == "lista" or bool(ficha))
            self.ig._post(f"/inbox/conversations/{conv}/messages", {"accountId": cuenta_id, "message": medible(texto_1, red, self.a.marca(usuario), tema)})
            if ficha:  # la tarjeta va aparte, como cuando uno escribe y luego pega el link
                self.ig._post(f"/inbox/conversations/{conv}/messages", {"accountId": cuenta_id, "message": medible(ficha, red, self.a.marca(usuario), tema)})
        except Exception as e:
            self.avisar(f"⚠️ No pude contestarle un DM a {quien.get('username') or quien.get('name') or 'una clienta'} en {red} "
                        f"({str(e)[:160]}).\nElla dijo: {juntos[:300]}\nContéstale tú desde la app.")
            return {"accion": "respuesta", "estado": f"error: {e}"}
        self.a.link_enviado(usuario, r["respuesta"], tema)
        self.a.mensaje(usuario, "sale", r["respuesta"], r.get("respuesta_es") or "")
        self.a.traducir(mid, r.get("traduccion") or "")
        aprender.anotar(self.a, usuario, r.get("etapa") or "")
        if r.get("escalar"):
            self.a.pasar_a_persona(usuario, r.get("motivo") or "", horas=12)
            if not prueba:
                self.a.db.execute("INSERT INTO casos(usuario,conv,cuenta,red,nombre,texto,creado) VALUES (?,?,?,?,?,?,?)",
                                  (usuario, conv, cuenta_id, red, quien.get("username") or quien.get("name") or "", juntos[:500], time.time()))
                self.a.db.commit()
            self.avisar(f"🙋 {quien.get('username') or quien.get('name') or 'Una clienta'} te necesita en {red} — "
                        f"{r.get('motivo') or 'el asistente no supo'}.\nElla dijo: {juntos[:300]}"
                        + (f"\n🇪🇸 {r['traduccion'][:300]}" if r.get("traduccion") else "")
                        + (f"\n\n✍️ Para copiar y pegar:\n{r['sugerencia']}" if r.get("sugerencia") else "")
                        + "\n\nContéstale desde la app. Emma no le escribe mientras tanto.")
        return {"accion": "respuesta", "estado": "ok", "escalar": bool(r.get("escalar"))}

    def _notas(self, usuario, quien, antes):
        ns, p = [], quien.get("instagramProfile") or {}
        dm_antes = [t for s, t in antes if s == "sale" and not t.startswith(MARCA)]
        ns.append("You already know each other: continue the chat, do NOT greet or introduce yourself again."
                  if dm_antes else "First private message with her: a short, natural hello that fits what she wrote.")
        if p.get("isFollower") is True and self.a.primera_vez("bienvenida:" + usuario):
            ns.append("She follows us: welcome her once, in a few warm words of your own, as part of the chat.")
        elif p.get("isFollower") is False and len(dm_antes) >= 2 and self.a.primera_vez("invitar:" + usuario):
            ns.append("She does not follow us yet: only if it fits, invite her once, lightly, to follow us for home ideas.")
        ns.append(f"Lines starting with '{MARCA.strip()}' were public comments on our videos.")
        lecciones = aprender.para_prompt(self.a)
        return " ".join(ns) + ("\n\n" + lecciones if lecciones else "")
