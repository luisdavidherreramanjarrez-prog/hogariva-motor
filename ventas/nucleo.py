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


def tiene_palabra(texto):
    palabras = set(normalizar(texto).split())
    return any(normalizar(p).strip() in palabras for p in PALABRAS)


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
        """)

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

    def mensaje(self, usuario, sentido, texto):
        self.db.execute("INSERT INTO mensajes(usuario,sentido,texto,fecha) VALUES (?,?,?,?)", (usuario, sentido, texto, time.time()))
        self.db.commit()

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
                if any(str((p or {}).get("id")) == str(media_id) for p in pubs.values()):
                    t = json.loads((m.parent / "textos.json").read_text(encoding="utf-8"))
                    if t.get("link"):
                        return {"titulo": man.get("producto") or "este producto", "link": t["link"]}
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
TEXTO_PUBLICO = "¡Te escribimos por mensaje privado! 📩"


class Ventas:
    def __init__(self, almacen, productos, instagram, responder_publico=True):
        self.a, self.p, self.ig, self.publico = almacen, productos, instagram, responder_publico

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

    def _comentario(self, v):
        cid, texto = v.get("id"), v.get("text", "")
        quien = (v.get("from") or {})
        if not cid or not self.a.primera_vez("c:" + cid):
            return {"accion": "repetido"}
        if quien.get("id") and quien.get("id") == getattr(self.ig, "ig_id", None):
            return {"accion": "es de la marca"}
        if not tiene_palabra(texto):
            return {"accion": "sin palabra clave"}
        media = (v.get("media") or {}).get("id")
        prod = self.p.por_media(media)
        mensaje = texto_privado(quien.get("username"), prod) if prod else TEXTO_SIN_PRODUCTO
        estado = "enviado"
        try:
            self.ig.respuesta_privada(cid, mensaje)
            if self.publico:
                try:
                    self.ig.responder_comentario(cid, TEXTO_PUBLICO)
                except Exception:
                    pass  # la respuesta pública es un extra; si falla, no importa
        except Exception as e:
            estado = f"error: {e}"
        self.a.lead(usuario=quien.get("id"), nombre=quien.get("username"), plataforma="instagram",
                    comentario_id=cid, media_id=media, producto=(prod or {}).get("titulo"),
                    link=(prod or {}).get("link"), texto=texto, estado=estado)
        return {"accion": "respuesta privada", "estado": estado, "producto": (prod or {}).get("titulo")}

    def _mensaje(self, m):
        msg = m.get("message") or {}
        mid = msg.get("mid")
        usuario = (m.get("sender") or {}).get("id")
        if msg.get("is_echo") or not usuario:
            return {"accion": "eco"}
        if not mid or not self.a.primera_vez("m:" + mid):
            return {"accion": "repetido"}
        texto = msg.get("text", "")
        self.a.mensaje(usuario, "entra", texto)
        lead = self.a.ultimo_lead(usuario)
        if lead and lead.get("link") and tiene_palabra(texto):
            respuesta = f"Claro 😊 Aquí está otra vez: {lead['link']}"
        else:
            # Lo que no se sabe responder con datos reales queda para una persona (o el agente, más adelante)
            respuesta = "¡Gracias por escribir! 💛 Ya te respondemos por aquí en un momento."
        try:
            self.ig.mensaje(usuario, respuesta)
            self.a.mensaje(usuario, "sale", respuesta)
            return {"accion": "respuesta", "texto": respuesta}
        except Exception as e:
            return {"accion": "respuesta", "estado": f"error: {e}"}
