"""Módulo de Ventas · núcleo tipo ManyChat hecho a la medida de Hogariva.

Flujo principal ("Comenta PRECIO"):
  1. Meta avisa (webhook) que alguien comentó un Reel.
  2. Si el comentario tiene una palabra clave (PRECIO, INFO, LINK, QUIERO...), se busca qué producto
     muestra ese Reel (lo sabe el módulo de Contenido: manifiesto.json → publicaciones.instagram.id).
  3. Se manda UNA respuesta privada (lo único que Meta permite tras un comentario, dentro de 7 días)
     con el link del producto, y una respuesta pública corta en el comentario.
  4. Se registra el lead: quién, qué video, qué producto, cuándo.
  5. Si la persona escribe de vuelta, se abre la ventana de 24 h y se le puede seguir respondiendo.

Nada de esto inventa datos: el texto sale del título y link reales del producto.
"""
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path

import requests

PALABRAS = [p.strip() for p in os.environ.get("PALABRAS_CLAVE", "PRECIO,INFO,LINK,QUIERO,COSTO,CUANTO").split(",") if p.strip()]


def normalizar(t):
    t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9 ]+", " ", t)


def tiene_palabra(texto, extra=None):
    """PRECIO, INFO, LINK... o la palabra propia del video (la del "Comenta ___" del caption)."""
    palabras = set(normalizar(texto).split())
    return any(normalizar(p).strip() in palabras for p in PALABRAS) or bool(extra and escribio(texto, extra))


def escribio(texto, palabra):
    """22-dic: ¿escribió la palabra del producto? Acepta singular o plural ("sneaker") y separada ("fur baby")."""
    ws, p = normalizar(texto).split(), normalizar(palabra).split()
    if not p:
        return False
    if any(ws[i:i + len(p)] == p for i in range(len(ws))):
        return True
    junta = "".join(p).rstrip("S")
    return len(junta) >= 4 and any("".join(ws[i:i + n]).rstrip("S") == junta for n in (1, 2, 3) for i in range(len(ws) - n + 1))


def firma_valida(cuerpo: bytes, cabecera: str, secreto: str) -> bool:
    """Meta firma cada aviso con el secreto de la app (X-Hub-Signature-256). Sin firma válida, se ignora."""
    if not secreto or not cabecera or not cabecera.startswith("sha256="):
        return False
    esperado = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecera.split("=", 1)[1])


class Almacen:
    """Leads, eventos ya procesados (para no responder dos veces) y conversaciones. SQLite en el servidor."""

    def __init__(self, ruta=":memory:"):
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS eventos(id TEXT PRIMARY KEY, fecha REAL);
        CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, usuario TEXT, nombre TEXT, plataforma TEXT,
            comentario_id TEXT, media_id TEXT, producto TEXT, link TEXT, texto TEXT, estado TEXT, fecha REAL);
        CREATE TABLE IF NOT EXISTS mensajes(id INTEGER PRIMARY KEY, usuario TEXT, sentido TEXT, texto TEXT, fecha REAL);
        CREATE TABLE IF NOT EXISTS con_persona(usuario TEXT PRIMARY KEY, hasta REAL, motivo TEXT);
        CREATE TABLE IF NOT EXISTS contactos(usuario TEXT PRIMARY KEY, red TEXT, nombre TEXT, fecha REAL, ultima REAL);
        CREATE TABLE IF NOT EXISTS marcas(usuario TEXT PRIMARY KEY, marca TEXT UNIQUE, enviado REAL);
        """)
        from ventas import toques
        self.db.executescript(toques.SQL)
        try:  # 22-dic: por qué duda vino
            self.db.execute("ALTER TABLE marcas ADD COLUMN tema TEXT")
        except sqlite3.OperationalError:
            pass
        try:  # 21-dic: traducción al español de cada mensaje (para el panel de Luis)
            self.db.execute("ALTER TABLE mensajes ADD COLUMN es TEXT")
        except sqlite3.OperationalError:
            pass

    def primera_vez(self, evento_id):
        try:
            self.db.execute("INSERT INTO eventos VALUES (?, ?)", (evento_id, time.time()))
            self.db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def lead(self, **d):
        cols = ",".join(d)
        self.db.execute(f"INSERT INTO leads({cols},fecha) VALUES ({','.join('?' * len(d))},?)", (*d.values(), time.time()))
        self.db.commit()

    def ultimo_lead(self, usuario):
        r = self.db.execute("SELECT producto, link FROM leads WHERE usuario=? ORDER BY fecha DESC LIMIT 1", (usuario,)).fetchone()
        return {"producto": r[0], "link": r[1]} if r else None

    def mensaje(self, usuario, sentido, texto, es=""):
        c = self.db.execute("INSERT INTO mensajes(usuario,sentido,texto,fecha,es) VALUES (?,?,?,?,?)",
                            (usuario, sentido, texto, time.time(), es or ""))
        self.db.commit()
        return c.lastrowid

    def traducir(self, mensaje_id, es):
        if mensaje_id and es:
            self.db.execute("UPDATE mensajes SET es=? WHERE id=?", (es, mensaje_id))
            self.db.commit()

    def conversaciones(self, n=30, por_conv=30):
        """Las n conversaciones más recientes, cada una con sus mensajes (y la traducción al español si la hay)."""
        us = self.db.execute("SELECT usuario, max(fecha) f FROM mensajes GROUP BY usuario ORDER BY f DESC LIMIT ?", (n,)).fetchall()
        out = []
        for u, f in us:
            ms = self.db.execute("SELECT sentido, texto, coalesce(es,''), fecha FROM mensajes WHERE usuario=? ORDER BY id DESC LIMIT ?",
                                 (u, por_conv)).fetchall()
            ld = self.db.execute("SELECT nombre, plataforma, producto FROM leads WHERE usuario=? ORDER BY fecha DESC LIMIT 1",
                                 (u,)).fetchone()
            pend = self.db.execute("SELECT hasta, motivo FROM con_persona WHERE usuario=?", (u,)).fetchone()
            out.append({"usuario": u, "ultima": f, "nombre": (ld or [None])[0] or "", "plataforma": (ld or [None, None])[1] or "",
                        "producto": (ld or [None, None, None])[2] or "",
                        "con_persona": bool(pend and pend[0] > time.time()), "motivo": (pend or [None, ""])[1] or "",
                        "mensajes": [{"sentido": a, "texto": b, "es": c, "fecha": d} for a, b, c, d in reversed(ms)]})
        return out

    def contacto(self, usuario, red, nombre=""):
        """22-dic: quien escribe por privado, con la red por la que llegó (antes no se guardaba)."""
        t = time.time()
        self.db.execute("INSERT INTO contactos VALUES (?,?,?,?,?) ON CONFLICT(usuario) DO UPDATE SET ultima=excluded.ultima, "
                        "nombre=coalesce(nullif(excluded.nombre,''), nombre)", (usuario, red, nombre or "", t, t))
        self.db.commit()

    def marca(self, usuario):
        """22-dic: una marca corta y al azar por persona, para saber qué hace en la tienda el link que le mandó Emma."""
        import secrets
        r = self.db.execute("SELECT marca FROM marcas WHERE usuario=?", (usuario,)).fetchone()
        if r or not usuario:
            return r[0] if r else ""
        m = "p" + secrets.token_hex(4)
        self.db.execute("INSERT OR IGNORE INTO marcas(usuario, marca) VALUES (?,?)", (usuario, m))
        self.db.commit()
        return self.db.execute("SELECT marca FROM marcas WHERE usuario=?", (usuario,)).fetchone()[0]

    def link_enviado(self, usuario, texto, tema=""):
        if usuario and "hogariva.shop" in str(texto):
            if tema:
                self.db.execute("UPDATE marcas SET tema=? WHERE usuario=?", (tema, usuario))
            self.db.execute("UPDATE marcas SET enviado=coalesce(enviado, ?) WHERE usuario=?", (time.time(), usuario))
            self.db.commit()

    def personas(self, n=500):
        """Una fila por lead (el más reciente primero): quien pidió el link o escribió por privado. Quien solo dejó un
        comentario en público no cuenta como lead."""
        def tabla(q):
            try:
                return self.db.execute(q).fetchall()
            except sqlite3.OperationalError:  # las crea el módulo de aprendizaje
                return []
        etapas, prueba = {}, {u for (u,) in tabla("SELECT usuario FROM de_prueba")}
        for u, e in tabla("SELECT usuario, etapa FROM etapas ORDER BY fecha"):
            etapas.setdefault(u, []).append(e)
        gente = {}
        for u, f, nom, red, prod in self.db.execute(
                "SELECT usuario, fecha, coalesce(nombre,''), coalesce(plataforma,''), coalesce(producto,'') FROM leads "
                "WHERE coalesce(usuario,'') <> '' ORDER BY fecha").fetchall():
            x = gente.setdefault(u, {"usuario": u, "nombre": "", "red": "", "producto": "", "fecha": f, "ultima": f})
            x.update(nombre=nom or x["nombre"], red=red or x["red"], producto=prod or x["producto"], ultima=max(f, x["ultima"]))
        pidieron = set(gente)
        for u, red, nom, f0, f1 in self.db.execute("SELECT usuario, red, nombre, fecha, ultima FROM contactos").fetchall():
            x = gente.setdefault(u, {"usuario": u, "nombre": "", "red": "", "producto": "", "fecha": f0, "ultima": f1})
            x.update(nombre=x["nombre"] or nom, red=red or x["red"], fecha=min(f0, x["fecha"]), ultima=max(f1, x["ultima"]))
        for u, x in gente.items():
            es = etapas.get(u, [])
            x["prueba"] = u in prueba
            x["marcas"], x["enviado"], x["tema"] = [], None, ""
            r = self.db.execute("SELECT marca, enviado, coalesce(tema,'') FROM marcas WHERE usuario=?", (u,)).fetchone()
            if r:
                x["marcas"], x["enviado"], x["tema"] = [r[0]], r[1], r[2]
            elif u in pidieron and self.db.execute("SELECT 1 FROM leads WHERE usuario=? AND estado='enviado'", (u,)).fetchone():
                x["enviado"] = x["ultima"]  # antes de las marcas: el link salió, pero no se puede seguir en la tienda
            if not x["tema"]:  # todavía sin link: el tema sale de lo que escribió por privado
                x["tema"] = tema_de([t for (t,) in self.db.execute("SELECT texto FROM mensajes WHERE usuario=? AND sentido='entra' ORDER BY id", (u,))])
            ult = self.db.execute("SELECT estado FROM leads WHERE usuario=? ORDER BY fecha DESC LIMIT 1", (u,)).fetchone()
            x["fallo"] = bool(ult and str(ult[0]).startswith("error") and not x["enviado"])
            x["estado"] = ("espera tu respuesta" if self.con_persona(u) else "lista para comprar" if "lista" in es
                           else "pidió el link" if u in pidieron else "conversando")
        # la misma clienta comenta con un número y escribe por privado con otro: se junta por su nombre de usuario
        orden, juntas = {"conversando": 0, "pidió el link": 1, "lista para comprar": 2, "espera tu respuesta": 3}, {}
        for u, x in gente.items():
            k = (x["red"], x["nombre"].lower()) if x["nombre"] else u
            y = juntas.setdefault(k, x)
            if y is not x:
                y["marcas"] += x["marcas"]
                y["tema"] = next((t for t in (x["tema"], y["tema"]) if t not in ("", "ready")), x["tema"] or y["tema"])
                y.update(fecha=min(y["fecha"], x["fecha"]), producto=(x if x["ultima"] > y["ultima"] and x["producto"] else y)["producto"] or x["producto"],
                         ultima=max(y["ultima"], x["ultima"]), enviado=y["enviado"] or x["enviado"], prueba=y["prueba"] or x["prueba"],
                         estado=max(y["estado"], x["estado"], key=orden.get))
                y["fallo"] = (y["fallo"] or x["fallo"]) and not y["enviado"]
        return sorted(juntas.values(), key=lambda x: -x["ultima"])[:n]

    def historial(self, usuario, n=10):
        rs = self.db.execute("SELECT sentido, texto FROM mensajes WHERE usuario=? ORDER BY id DESC LIMIT ?", (usuario, n)).fetchall()
        return list(reversed(rs))

    def respuestas_hoy(self, usuario):
        return self.db.execute("SELECT count(*) FROM mensajes WHERE usuario=? AND sentido='sale' AND fecha > ?",
                               (usuario, time.time() - 86400)).fetchone()[0]

    def pasar_a_persona(self, usuario, motivo, horas=12):
        self.db.execute("INSERT OR REPLACE INTO con_persona VALUES (?, ?, ?)", (usuario, time.time() + horas * 3600, motivo))
        self.db.commit()

    def con_persona(self, usuario):
        r = self.db.execute("SELECT hasta FROM con_persona WHERE usuario=?", (usuario,)).fetchone()
        return bool(r and r[0] > time.time())

    def contar(self, tabla):
        return self.db.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]


class Productos:
    """Qué producto muestra cada publicación. Lo lee de las carpetas del módulo de Contenido."""

    def __init__(self, carpeta_medios):
        self.carpeta = Path(carpeta_medios) if carpeta_medios else None

    def por_media(self, media_id):
        if not self.carpeta or not media_id:
            return None
        for m in self.carpeta.glob("*/manifiesto.json"):
            try:
                man = json.loads(m.read_text(encoding="utf-8"))
                pubs = man.get("publicaciones") or {}
                if any(str(media_id) in (str((p or {}).get("id")), str((p or {}).get("id_red"))) for p in pubs.values()
                       if isinstance(p, dict)):  # "historial" es una lista
                    t = json.loads((m.parent / "textos.json").read_text(encoding="utf-8"))
                    if t.get("link"):
                        return {"titulo": man.get("producto") or "este producto", "link": t["link"],
                                "palabra": (man.get("edicion") or {}).get("palabra") or t.get("palabra")}
            except Exception:
                continue
        return None


class Instagram:
    """Envíos a Instagram por la API oficial. `sesion` se cambia en las pruebas."""

    def __init__(self, token, ig_id, version="v25.0", host="https://graph.instagram.com", sesion=None):
        self.token, self.ig_id, self.version, self.host = token, ig_id, version, host
        self.s = sesion or requests.Session()

    def _post(self, ruta, cuerpo):
        r = self.s.request("POST", f"{self.host}/{self.version}/{ruta}", json=cuerpo, timeout=30,
                           headers={"Authorization": f"Bearer {self.token}"})
        d = r.json() if r.content else {}
        if r.status_code >= 400 or (isinstance(d, dict) and d.get("error")):
            raise RuntimeError((d.get("error") or {}).get("message") or f"HTTP {r.status_code}")
        return d

    def respuesta_privada(self, comentario_id, texto):
        return self._post(f"{self.ig_id}/messages", {"recipient": {"comment_id": comentario_id}, "message": {"text": texto}})

    def mensaje(self, usuario_id, texto):
        return self._post(f"{self.ig_id}/messages", {"recipient": {"id": usuario_id}, "message": {"text": texto}})

    def responder_comentario(self, comentario_id, texto):
        return self._post(f"{comentario_id}/replies", {"message": texto})


def texto_privado(nombre, producto):
    saludo = f"¡Hola {nombre}! 👋" if nombre else "¡Hola! 👋"
    return (f"{saludo} Gracias por escribirnos.\n\n"
            f"Aquí tienes {producto['titulo']} con el precio de tu país y envío gratis 👇\n{producto['link']}\n\n"
            "Si tienes alguna duda, respóndeme por aquí y te ayudo 💛")


TEXTO_SIN_PRODUCTO = ("¡Hola! 👋 Gracias por tu comentario. Ya te estamos buscando el link de este producto; "
                      "respóndeme por aquí y te lo paso enseguida 💛")
# 21-dic (Luis: nada de fraude): si el producto del video ya no se vende, se dice la verdad y no se manda un link muerto
TIENDA = os.environ.get("TIENDA_URL", "https://hogariva.shop")
# 22-dic (Luis): Emma atiende dos tipos de persona: la que ya quiere comprar y la que tiene una duda. El link le dice a la
# página cuál es, para que lo primero que vea sea la respuesta a lo que la frena.
TEMAS = [
    ("trust", r"\b(?:legit\w*|scam\w*|trust\w*|fake|fraud|where are (?:you|u|y'?all)|located|based in|estafa|confiable|son reales|secure|sketchy)\b|\breal (?:site|store|company|business|website)\b|\bis (?:this|it) (?:for )?real\b(?!\s+[a-z])|\bsafe to (?:buy|order|pay)\b|\breal reviews?\b"),
    ("returns", r"\b(?:returns?|returned|returning|refund\w*|money back|exchange|devol\w+|reembols\w+)\b"),
    ("size", r"\b(?:sizes?|dimensions?|measure\w*|fits?|inches|height|width|medidas?|tamaño|cabe)\b|\bhow (?:big|tall|wide|deep|high|large)\b|\bhow long is (?:it|the|this)\b(?!.*(?:ship|deliver|arriv|take))"),
    ("ship", r"\b(?:ship\w*|deliver\w*|arriv\w*|tracking|get here|env[ií]\w*|llega\w*)\b|\bhow long\b"),
    ("price", r"\b(?:expensive|pricey|cheap(?:er)?|afford|discount|coupon|prices?|cost|caro|cara|precio|descuento)\b|\bhow much\b|\btoo much\b"),
]


def tema_de(mensajes, lista=False):
    """El último tema por el que preguntó (textos de ella, del más viejo al más nuevo). "ready" = ya lo quiere, sin dudas."""
    import re
    for t in reversed(list(mensajes)):
        for tema, patron in TEMAS:
            if re.search(patron, str(t or ""), re.I):
                return tema
    return "ready" if lista else ""


def medible(texto, red, persona="", tema=""):
    """22-dic (Luis: saber de dónde viene cada compra): el link que manda Emma lleva una marca corta. Se pone al enviar:
    la conversación guardada y la revisión siguen viendo el link limpio."""
    import re
    marca = {"instagram": "emma-ig", "facebook": "emma-fb"}.get(str(red or "").lower())
    if not marca or not texto:
        return texto
    return re.sub(r"(https://(?:www\.)?hogariva\.shop(?:/[\w\-/]*)?)(?:\?[\w=&%+.\-]*[\w=&%+\-])?",
                  lambda m: f"{m.group(1)}?utm_source={marca}" + (f"&utm_campaign={persona}" if persona else "") + (f"&utm_content={tema}" if tema else ""), texto)


TEXTO_AGOTADO = ("Hi{nombre}! 👋 Thanks for your comment 💛 This one is sold out right now and we only sell what we can "
                 "ship fast. You can see what's available here: {tienda} — reply here and I'll help you 😊")
TEXTO_PUBLICO = "¡Te escribimos por mensaje privado! 📩"
# Varias respuestas públicas: la misma frase repetida cientos de veces parece spam para Instagram
PUBLICOS = ["¡Te escribimos por mensaje privado! 📩", "¡Listo! Revisa tu DM 💌", "Te mandé la info por privado 😊",
            "¡Ya te escribí! Mira tus mensajes 📩", "Te llegó el link por mensaje privado 💛", "¡Revisa tu bandeja de mensajes! ✨"]
# 22-dic: Estados Unidos. Sin las palabras clave (LINK, INFO…): así nuestra propia respuesta nunca se contesta sola
PUBLICOS_EN = ["Just sent you a message! 📩", "Done! Check your DMs 💌", "Sent! Take a look at your messages 😊",
               "It's in your inbox 💛", "Check your messages, it's there! ✨"]
ENTRADAS_EN = ["Hi{nombre}! 👋 So glad this one caught your eye. Here's everything:", "Hey{nombre}! Good pick 💛 Here are the details:",
               "Hi{nombre}! You asked, here it is 👇", "Hey{nombre}! 👋 Here's the one from the video:",
               "Hi{nombre}! 😊 All the info, plus the link:"]
PALABRAS_EN = ("PRICE", "LINKS", "COST", "DETAILS")
SIN_PRODUCTO_EN = "Hi{nombre}! 👋 Thanks for your comment 💛 You can see all our products here: {tienda}"
MAX_RESPUESTAS_DIA = 25  # por persona: evita conversaciones infinitas con otro bot


class Ventas:
    def __init__(self, almacen, productos, instagram, responder_publico=True, asistente=None):
        self.a, self.p, self.ig, self.publico, self.asis = almacen, productos, instagram, responder_publico, asistente

    def procesar(self, aviso: dict):
        """Recibe el aviso completo de Meta y devuelve qué hizo con cada cambio."""
        hechos = []
        for entrada in aviso.get("entry") or []:
            for c in entrada.get("changes") or []:
                if c.get("field") in ("comments", "live_comments"):
                    hechos.append(self._comentario(c.get("value") or {}))
            for m in entrada.get("messaging") or []:
                hechos.append(self._mensaje(m))
        return hechos

    def es_propio(self, v):
        """¿Lo escribió la misma cuenta que publicó? 22-dic: solo ella. Luis probó desde @hogariva.shop (su cuenta vieja) y
        no le llegó nada porque estaba en una lista fija de "cuentas propias"."""
        quien = v.get("from") or {}
        if v.get("propio") or (quien.get("id") and quien.get("id") == getattr(self.ig, "ig_id", None)):
            return True
        limpio = lambda u: str(u or "").lower().strip("@. ")
        cuenta = limpio((v.get("_zernio") or {}).get("usuario"))
        propios = {cuenta} if cuenta else {limpio(u) for u in os.environ.get("MARCA_USUARIOS", "hogariva").split(",") if u.strip()}
        return bool(quien.get("username")) and limpio(quien["username"]) in propios

    def producto_de(self, v):
        """El producto del video comentado; si no se reconoce, el de la palabra clave que escribió (EE. UU.)."""
        z = v.get("_zernio") or {}
        prod = self.p.por_media((v.get("media") or {}).get("id")) or self.p.por_media(z.get("post"))  # el id de la red puede faltar
        cat = getattr(self.asis, "cat", None) if self.asis else None
        if os.environ.get("MERCADO", "US").upper() == "US" and cat and not prod:
            pp = cat.por_palabra(v.get("text", ""))
            prod = {"titulo": pp["titulo"], "link": pp["url"], "palabra": pp["palabra"]} if pp else None
        return prod

    def pide_link(self, texto, prod):
        en = os.environ.get("MERCADO", "US").upper() == "US"
        palabra = (prod or {}).get("palabra")
        if en and len(normalizar(texto).split()) > 5:
            palabra = None  # "my old cart broke last week…" es una charla, no está pidiendo el link
        return tiene_palabra(texto, palabra) or (en and any(tiene_palabra(texto, p) for p in PALABRAS_EN))

    def _comentario(self, v):
        cid, texto = v.get("id"), v.get("text", "")
        quien = (v.get("from") or {})
        if not cid or not self.a.primera_vez("c:" + cid):
            return {"accion": "repetido"}
        if self.es_propio(v):
            return {"accion": "es de la marca"}
        media = (v.get("media") or {}).get("id")
        z = v.get("_zernio") or {}
        red = z.get("plataforma") or "instagram"
        prod = self.producto_de(v)
        en = os.environ.get("MERCADO", "US").upper() == "US"
        if not v.get("_forzar") and not self.pide_link(texto, prod):
            return {"accion": "sin palabra clave"}
        mensaje = texto_privado(quien.get("username"), prod) if prod else TEXTO_SIN_PRODUCTO
        ficha = self.asis.cat.por_link(prod.get("link")) if (prod and self.asis and getattr(self.asis, "cat", None)) else None
        if prod and self.asis and getattr(self.asis, "cat", None) and (not ficha or ficha.get("disponible") is False):
            nombre = quien.get("username")
            mensaje = TEXTO_AGOTADO.format(nombre=" " + nombre if nombre else "", tienda=TIENDA)
            prod = {**prod, "link": TIENDA, "agotado": True}
        if ficha and not (prod or {}).get("agotado"):  # 14-dic: la tarjeta completa (beneficios, precios, envío gratis y link con foto), no solo el link
            from ventas.asistente import tarjeta
            nombre = quien.get("username")
            mensaje = (f"¡Hola{' ' + nombre if nombre else ''}! 👋 Gracias por comentar 💛 Aquí tienes toda la info:\n\n"
                       + tarjeta(ficha) + "\n\n¿Te ayudo con el color o con algo más? Escríbeme por aquí 😊")
        if en and not (ficha or {}).get("paises"):  # 22-dic: antes salía en español y prometía "Envío GRATIS a toda Colombia"
            nombre = " " + v["_nombre"] if v.get("_nombre") else ""  # 22-dic: "Hi hogariva.shop!" no es un nombre
            if not prod:
                mensaje = SIN_PRODUCTO_EN.format(nombre=nombre, tienda=TIENDA)
            elif not prod.get("agotado"):
                from ventas.asistente import tarjeta_en
                import random
                mensaje = (random.choice(ENTRADAS_EN).format(nombre=nombre) + "\n\n"
                           + (tarjeta_en(ficha) if ficha else f"✨ {prod['titulo']}\n👉 {prod['link']}"))
                if red == "instagram":
                    mensaje += "\n\nAny questions? Reply right here 😊"
                if v.get("_apertura"):  # 22-dic: la entrada escrita para ella, no la misma para todas
                    mensaje = v["_apertura"] + "\n\n" + (tarjeta_en(ficha) if ficha else f"✨ {prod['titulo']}\n👉 {prod['link']}")
        if hasattr(self.ig, "recordar"):
            self.ig.recordar(v)
        estado, publico = "enviado", ""
        try:
            tema = tema_de([texto], lista=True)
            self.ig.respuesta_privada(cid, medible(mensaje, red, self.a.marca(str(quien.get("id") or "")), tema))
            self.a.link_enviado(str(quien.get("id") or ""), mensaje, tema)
            if self.publico:
                try:
                    import random
                    t_pub = v.get("_publico") or random.choice(PUBLICOS_EN if en else PUBLICOS)
                    self.ig.responder_comentario(v.get("_raiz") or cid, t_pub)
                    publico = t_pub
                except Exception:
                    pass  # la respuesta pública es un extra; si falla, no importa
        except Exception as e:
            estado = f"error: {e}"
        self.a.lead(usuario=quien.get("id"), nombre=quien.get("username"), plataforma=red,
                    comentario_id=cid, media_id=media, producto=(prod or {}).get("titulo"),
                    link=(prod or {}).get("link"), texto=texto, estado=estado)
        return {"accion": "respuesta privada", "estado": estado, "producto": (prod or {}).get("titulo"), "mensaje": mensaje, "publico": publico}

    def _mensaje(self, m):
        msg = m.get("message") or {}
        mid = msg.get("mid")
        usuario = (m.get("sender") or {}).get("id")
        if msg.get("is_echo") or not usuario:
            return {"accion": "eco"}
        if not mid or not self.a.primera_vez("m:" + mid):
            return {"accion": "repetido"}
        texto = msg.get("text", "") or ("[foto o audio]" if msg.get("attachments") else "")
        self.a.mensaje(usuario, "entra", texto)
        lead = self.a.ultimo_lead(usuario)
        if self.a.con_persona(usuario):
            return {"accion": "lo atiende Luis"}
        if self.a.respuestas_hoy(usuario) >= MAX_RESPUESTAS_DIA:
            return {"accion": "tope del día"}
        escalar, motivo = False, ""
        pide_link = bool({"LINK", "ENLACE", "LINKS"} & set(normalizar(texto).split()))
        vigente = not (self.asis and getattr(self.asis, "cat", None) and lead and lead.get("link")
                       and lead["link"] != TIENDA and (self.asis.cat.por_link(lead["link"]) or {}).get("disponible", True) is not False
                       and self.asis.cat.por_link(lead["link"]))
        if lead and lead.get("link") and (pide_link or (not self.asis and tiene_palabra(texto))):
            respuesta = (f"Of course 😊 Here it is again: {lead['link']}" if vigente else
                         f"That one is sold out right now 😔 Here's everything available: {TIENDA}")
        elif self.asis:
            r = self.asis.responder(texto, self.a.historial(usuario)[:-1], lead)
            respuesta, escalar, motivo = r["respuesta"], r["escalar"], r["motivo"]
        else:
            # Sin asistente no se improvisa: lo responde una persona
            respuesta, escalar, motivo = "¡Gracias por escribir! 💛 Ya te respondemos por aquí en un momento.", True, "sin asistente"
        try:
            self.ig.mensaje(usuario, respuesta)
            self.a.mensaje(usuario, "sale", respuesta)
            estado = "ok"
        except Exception as e:
            estado = f"error: {e}"
        if escalar:
            self.a.pasar_a_persona(usuario, motivo)
            if self.asis:
                conv = "\n".join(f"{'👩' if s == 'entra' else '🤖'} {t}" for s, t in self.a.historial(usuario, 8))
                self.asis.avisar(f"💬 Una clienta necesita que le respondas TÚ en Instagram ({motivo or 'sin motivo'}).\n"
                                 f"Producto: {(lead or {}).get('producto') or 'no se sabe'}\n\n{conv}\n\n"
                                 "Respóndele en la app de Instagram (Mensajes). El asistente no le escribe en 12 horas.")
        return {"accion": "respuesta", "texto": respuesta, "escalar": escalar, "estado": estado}
