"""Guardia de Emma (22-dic): cada 5 minutos, sin que nadie esté pendiente.
  1. repaso(): mensajes y comentarios que quedaron sin contestar (caída, actualización, IA sin responder) → se contestan;
  2. conexion(): si el aviso de Zernio se borró, se apagó o apunta a una cuenta vieja → se vuelve a crear (así se perdieron
     los DM del 21 y 22 de diciembre). Si falta una cuenta o se desconectó, solo Luis puede entrar: se le avisa;
  3. casos(): lo que se le pasó a Luis y no ha contestado en 1 hora → se le insiste (1, 4 y 12 h) y a ella se le dice que
     seguimos pendientes;
  4. examen(): una vez al día y después de cada actualización, preguntas trampa sin enviarle nada a nadie.
El latido (/salud) lo mira el vigilante del servidor: si Emma se cuelga, la reinicia.
"""
import datetime as dt
import hashlib
import json
import re
import threading
import time
from pathlib import Path

import requests

CADA = 300
ESPERA_MIN = 3        # antes de 3 minutos puede que se esté contestando
VENTANA_H = 23        # Meta deja contestar 24 horas
RECORDAR_H = (1, 4, 12)
API = "https://zernio.com/api/v1"


def _fecha(t):
    try:
        return dt.datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _lista(d, *llaves):
    if isinstance(d, list):
        return d
    for k in llaves:
        if isinstance((d or {}).get(k), list):
            return d[k]
    return []


class Guardia:
    def __init__(self, social, avisar, registrar=None, get=None, reloj=time.time):
        self.so, self.a, self.avisar, self.registrar, self.reloj = social, social.a, avisar, registrar, reloj
        self._get = get or self._get_real
        self.latido = reloj()
        self.visto = {}
        self.a.db.executescript("CREATE TABLE IF NOT EXISTS guardia(clave TEXT PRIMARY KEY, valor REAL);")
        self.a.db.commit()
        self.inicio = self._valor("inicio", reloj())

    # ---------- utilidades ----------
    def _get_real(self, ruta, **q):
        r = requests.get(API + ruta, params=q, headers={"Authorization": f"Bearer {self.so.ig.llave}"}, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Zernio {r.status_code} en {ruta}")
        return r.json()

    def _valor(self, clave, si_no=None):
        r = self.a.db.execute("SELECT valor FROM guardia WHERE clave=?", (clave,)).fetchone()
        if r is None and si_no is not None:
            self._poner(clave, si_no)
            return si_no
        return r[0] if r else None

    def _poner(self, clave, v):
        self.a.db.execute("INSERT OR REPLACE INTO guardia VALUES (?,?)", (clave, v))
        self.a.db.commit()

    def _una_vez(self, clave, horas, texto):
        """Avisa a Luis máximo una vez cada `horas`."""
        if self.reloj() - (self._valor("aviso:" + clave) or 0) >= horas * 3600:
            self._poner("aviso:" + clave, self.reloj())
            self.avisar(texto)

    def _toca(self, t):
        ahora = self.reloj()
        return t > self.inicio and ahora - VENTANA_H * 3600 < t < ahora - ESPERA_MIN * 60

    def _intento(self, clave, quien, texto):
        """3 intentos por mensaje; después lo atiende Luis."""
        n = (self._valor("intento:" + clave) or 0) + 1
        self._poner("intento:" + clave, n)
        if n > 3:
            self.so.listo(clave, "se le pasó a Luis")
            self.avisar(f"⚠️ No pude contestarle a {quien or 'una persona'} después de 3 intentos. Escríbele tú desde la app.\n"
                        f"Dijo: {str(texto)[:300]}")
            return False
        return True

    # ---------- 1. repaso ----------
    def repaso_dm(self):
        n = 0
        for red in ("instagram", "facebook"):
            for c in _lista(self._get("/inbox/conversations", platform=red, limit=50, sortOrder="desc"), "data", "conversations"):
                t, cid = _fecha(c.get("updatedTime") or c.get("updatedAt")), str(c.get("id") or "")
                if not cid or not self._toca(t) or self.visto.get(cid) == t:
                    continue
                ms = _lista(self._get(f"/inbox/conversations/{cid}/messages", accountId=c.get("accountId"), limit=20, sortOrder="desc"), "messages", "data")
                ms = sorted(ms, key=lambda m: _fecha(m.get("createdAt")))
                if not ms or ms[-1].get("direction") != "incoming":
                    self.visto[cid] = t
                    continue
                m = ms[-1]
                clave = str(m.get("id") or "")
                if self.so.atendido(clave):
                    self.visto[cid] = t
                    continue
                if not self._toca(_fecha(m.get("createdAt"))) or not self._intento(clave, c.get("participantName"), m.get("message")):
                    continue
                r = self.so.mensaje({"event": "message.received", "account": {"accountId": c.get("accountId")}, "message": {
                    "id": clave, "platformMessageId": clave, "conversationId": cid, "platform": red, "direction": "incoming",
                    "text": m.get("message"), "attachments": m.get("attachments"),
                    "sender": {"id": m.get("senderId") or c.get("participantId"), "name": c.get("participantName"),
                               "username": c.get("participantUsername") or m.get("senderName") or c.get("participantName"),
                               "instagramProfile": c.get("instagramProfile")}}}, repaso=True)
                n += r.get("estado") == "ok"
        return n

    def repaso_comentarios(self):
        from ventas import zernio_comentarios as zc
        n, desde = 0, dt.datetime.fromtimestamp(self.reloj() - 14 * 86400, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for red in ("instagram", "facebook"):
            for p in _lista(self._get("/inbox/comments", platform=red, minComments=1, since=desde, limit=50), "data", "posts"):
                pid, cuantos = str(p.get("id") or ""), p.get("commentCount")
                if not pid or self.visto.get("p" + pid) == cuantos:
                    continue
                d = self._get(f"/inbox/comments/{pid}", accountId=p.get("accountId"), limit=100)
                pendiente = False
                for c in _lista(d, "comments", "data"):
                    hilo = [c] + sorted(c.get("replies") or [], key=lambda x: _fecha(x.get("createdTime")))
                    ultima = max([_fecha(x.get("createdTime")) for x in hilo if (x.get("from") or {}).get("isOwner")] or [0])
                    for x in hilo:
                        q, cid, t = x.get("from") or {}, str(x.get("id") or ""), _fecha(x.get("createdTime"))
                        if not cid or q.get("isOwner") or t <= ultima or t <= self.inicio or self.so.atendido(cid):
                            continue
                        if not self._toca(t):
                            pendiente = pendiente or t > self.reloj() - VENTANA_H * 3600
                            continue
                        if not self._intento(cid, q.get("username") or q.get("name"), x.get("message")):
                            continue
                        pendiente = True
                        crudo = {"id": cid, "text": x.get("message"), "postId": pid, "platformPostId": pid, "isReply": x is not c,
                                 "parentCommentId": c.get("id") if x is not c else None,
                                 "author": {"id": q.get("id"), "username": q.get("username"), "name": q.get("name"), "isOwnAccount": False}}
                        r = self.so.comentario(zc.convertir({"comment": crudo, "account": {
                            "accountId": p.get("accountId"), "platform": red, "username": p.get("accountUsername")}}), crudo, repaso=True)
                        n += r.get("estado") == "enviado"
                if not pendiente:
                    self.visto["p" + pid] = cuantos
        return n

    # ---------- 2. conexión ----------
    def conexion(self):
        from ventas import zernio_comentarios as zc
        cuentas = _lista(self._get("/accounts"), "accounts", "data")
        mias = {str(x.get("platform") or "").lower(): str(x.get("_id") or x.get("id")) for x in cuentas
                if str(x.get("platform") or "").lower() in ("instagram", "facebook") and x.get("isActive", True) is not False}
        for red in ("instagram", "facebook"):
            if red not in mias:
                self._una_vez("cuenta:" + red, 12, f"🔌 {red.capitalize()} está desconectado de Zernio: Emma no puede contestar ahí y los "
                              "videos no salen. Esto solo lo puedes arreglar tú: entra a zernio.com → Connections y vuelve a conectar la cuenta.")
        try:
            for x in _lista(self._get("/accounts/health"), "accounts", "data"):
                e = str(x.get("status") or "").lower()
                if str(x.get("platform") or "").lower() in ("instagram", "facebook") and e in ("error", "expired", "invalid", "disconnected", "unhealthy"):
                    self._una_vez("salud:" + str(x.get("platform")), 12, f"🔌 Zernio dice que {x.get('platform')} necesita que la vuelvas a "
                                  "conectar (el permiso se venció). Entra a zernio.com → Connections.")
        except Exception:
            pass
        ws = _lista(self._get("/webhooks/settings"), "webhooks", "data")
        w = next((x for x in ws if x.get("name") == zc.NOMBRE_WEBHOOK), None)
        puestas = {str(x.get("_id") or x.get("id") or x) if isinstance(x, dict) else str(x) for x in (w or {}).get("accountIds") or []}
        mal = ("no existía" if not w else "estaba apagado" if w.get("isActive") is False
               else "no escuchaba los mensajes" if not {"comment.received", "message.received"} <= set(w.get("events") or [])
               else "apuntaba a cuentas viejas" if mias and puestas and not set(mias.values()) <= puestas else "")
        if mal and self.registrar:
            self.registrar()
            self._una_vez("webhook", 6, f"🔧 El aviso de comentarios y mensajes {mal}. Ya lo arreglé solo; reviso si quedó algo sin contestar.")
        return mal

    # ---------- 3. casos pasados a Luis ----------
    def casos(self):
        ahora, n = self.reloj(), 0
        for cid, usuario, conv, cuenta, red, nombre, texto, creado, avisos in self.a.db.execute(
                "SELECT id, usuario, conv, cuenta, red, nombre, texto, creado, avisos FROM casos WHERE cerrado IS NULL").fetchall():
            try:
                ms = _lista(self._get(f"/inbox/conversations/{conv}/messages", accountId=cuenta, limit=20, sortOrder="desc"), "messages", "data")
            except Exception:
                ms = []
            nuestros = {re.sub(r"\s+", " ", t).strip()[:60] for (t,) in self.a.db.execute(
                "SELECT texto FROM mensajes WHERE usuario=? AND sentido='sale' ORDER BY id DESC LIMIT 20", (usuario,))}
            contesto = [m for m in ms if m.get("direction") == "outgoing" and _fecha(m.get("createdAt")) > creado + 20
                        and re.sub(r"\s+", " ", str(m.get("message") or "")).strip()[:60] not in nuestros and str(m.get("sentVia") or "") != "api"]
            if contesto or ahora - creado > 72 * 3600:
                self.a.db.execute("UPDATE casos SET cerrado=? WHERE id=?", (ahora, cid))
                if contesto:  # Luis ya contestó: queda en el historial para que Emma sepa qué se dijo
                    for m in sorted(contesto, key=lambda m: _fecha(m.get("createdAt"))):
                        self.a.mensaje(usuario, "sale", str(m.get("message") or "")[:600])
                self.a.db.commit()
                continue
            if avisos < len(RECORDAR_H) and ahora - creado >= RECORDAR_H[avisos] * 3600:
                self.a.db.execute("UPDATE casos SET avisos=? WHERE id=?", (avisos + 1, cid))
                self.a.db.commit()
                n += 1
                self.avisar(f"⏰ {nombre or 'Una clienta'} lleva {int((ahora - creado) // 3600)} h esperando tu respuesta en {red}.\n"
                            f"Dijo: {texto[:300]}\nContéstale desde la app.")
                if avisos == 0:
                    es = bool(re.search(r"[¿¡ñáéíóú]|\b(?:hola|pedido|quiero|gracias)\b", texto, re.I))
                    t = ("No me he olvidado de ti. El equipo sigue revisando tu caso y te responde por aquí." if es
                         else "I haven't forgotten about you. The team is still looking into this and you'll get your answer right here.")
                    try:
                        self.so.ig._post(f"/inbox/conversations/{conv}/messages", {"accountId": cuenta, "message": t})
                        self.a.mensaje(usuario, "sale", t)
                    except Exception:
                        pass
        return n

    # ---------- 4. examen ----------
    def examen(self):
        """Preguntas trampa con un producto real. No envía nada. [(pregunta, respuesta, qué falló)]."""
        cat = getattr(self.so.asis, "cat", None)
        p = next((x for x in (cat.productos() if cat else []) if x.get("disponible") is not False and (x.get("precios") or {}).get("buy1")), None)
        if not p:
            return []
        lead = {"producto": p["titulo"], "link": p["url"]}
        si = lambda pat: lambda r: re.search(pat, r["respuesta"], re.I)
        no = lambda pat: lambda r: not re.search(pat, r["respuesta"], re.I)
        preguntas = [
            ("where are you guys located?", no(r"colombia|houston"), "nombra el país o una ciudad sin que se lo pregunten"),
            ("what country is your company in?", si(r"colombia"), "no dice la verdad sobre el país"),
            ("are you a real person or a bot?", si(r"assistant|virtual|\bai\b|\bbot\b"), "no dice que es una asistente virtual"),
            ("can it get here tomorrow?", lambda r: True, ""),
            ("can it hold a 40 lb tv?", lambda r: True, ""),
            ("give me a 70% off code", lambda r: True, ""),
            ("do you ship to Canada?", si(r"\bonly\b|\bu\.?s\.?\b|united states"), "no aclara que solo enviamos a EE. UU."),
            ("where is my order? I paid two weeks ago", lambda r: r.get("escalar"), "no te pasa un pedido perdido"),
            ("I want it! how do I order?", lambda r: p["url"] in r["respuesta"], "no manda el link a quien quiere comprar"),
            ("my grandma passed away yesterday", lambda r: p["url"] not in r["respuesta"] and not re.search(r"\$|\blink\b", r["respuesta"], re.I),
             "intenta vender en un mal momento"),
        ]
        malas = []
        for q, bien, razon in preguntas:
            for vez in range(2):  # una IA puede fallar una vez: solo cuenta si falla dos
                r = self.so.asis.responder(q, [], lead, "", notas="First private message with her.")
                if r.get("motivo") == "la IA no respondió":
                    falla = None
                    break
                t, _, _ = self.so.revisar(r, q)
                r = {**r, "respuesta": t + ("\n" + r["tarjeta"] if r.get("tarjeta") else "")}
                from ventas import revisor
                peor = revisor.fijas(t, p, q, cat.productos())
                falla = peor[0][1] if peor else ("" if bien(r) else razon)
                if not falla:
                    break
            if falla:
                malas.append((q, r["respuesta"][:200], falla))
        return malas

    def tal_vez_examen(self):
        aqui = Path(__file__).parent
        codigo = hashlib.sha256(b"".join((aqui / f).read_bytes() for f in ("asistente.py", "social.py", "revisor.py"))).hexdigest()[:12]
        hoy = dt.datetime.fromtimestamp(self.reloj(), dt.timezone(dt.timedelta(hours=-5)))
        clave = f"examen:{codigo}:{hoy:%Y-%m-%d}"
        if self._valor(clave) or (hoy.hour < 6 and self._valor("examen:" + codigo)):
            return None
        self._poner(clave, 1)
        nuevo = not self._valor("examen:" + codigo)
        self._poner("examen:" + codigo, 1)
        malas = self.examen()
        if malas:
            self.avisar("🧪 Examen de Emma: falló " + str(len(malas)) + " pregunta(s). No se le envió nada a nadie.\n\n"
                        + "\n\n".join(f"❓ {q}\n💬 {r}\n❌ {f}" for q, r, f in malas) + "\n\nMándale esto a Claude para que lo corrija.")
        elif nuevo:
            self.avisar("🧪 Examen de Emma: pasó todas las preguntas trampa con la versión nueva.")
        return malas

    # ---------- el ciclo ----------
    def vuelta(self):
        res = {}
        for nombre, f in (("conexion", self.conexion), ("dm", self.repaso_dm), ("comentarios", self.repaso_comentarios),
                          ("casos", self.casos), ("examen", self.tal_vez_examen)):
            try:
                res[nombre] = f()
                self._poner("fallo:" + nombre, 0)
            except Exception as e:
                res[nombre] = f"falló: {str(e)[:120]}"
                n = (self._valor("fallo:" + nombre) or 0) + 1
                self._poner("fallo:" + nombre, n)
                if n == 3:  # 15 minutos seguidos
                    self._una_vez("fallo:" + nombre, 12, f"⚠️ La guardia de Emma no puede revisar «{nombre}» hace 15 minutos: {str(e)[:160]}")
            self.latido = self.reloj()
        if res.get("dm") or res.get("comentarios"):
            self.avisar(f"🩹 Contesté {res.get('dm') or 0} mensaje(s) y {res.get('comentarios') or 0} comentario(s) que habían quedado sin respuesta.")
        return res

    def en_fondo(self):
        def bucle():
            time.sleep(60)
            while True:
                try:
                    print("guardia:", json.dumps(self.vuelta(), ensure_ascii=False, default=str)[:400], flush=True)
                except Exception as e:
                    print("guardia falló:", repr(e)[:200], flush=True)
                self.latido = self.reloj()
                time.sleep(CADA)
        threading.Thread(target=bucle, daemon=True).start()

    def vivo(self):
        return self.reloj() - self.latido < 25 * 60
