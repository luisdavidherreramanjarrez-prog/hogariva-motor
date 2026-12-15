"""Equipo de agentes especialistas (Luis, 14-dic): "especialistas en una cosa concreta de todo lo que necesitamos, y
agentes que usen las herramientas, se encarguen de usarlas lo mejor posible y, si hay algún problema, lo solucionen".

Cada especialista es DUEÑO de una parte del negocio y de sus herramientas. Cada 15 minutos:
  1. REVISA su parte con datos (no supone): ¿hizo lo que tenía que hacer? ¿su herramienta responde?
  2. ARREGLA solo lo que tiene arreglo seguro y conocido (reintentar lo pasajero, volver a correr lo que se quedó
     atrás, renovar un token). Cada arreglo queda anotado.
  3. Si no puede, DIAGNOSTICA con IA (gratis) a partir de los errores reales y ESCALA a Luis por Telegram una sola vez,
     con qué falla, a qué afecta y qué necesita de él.
Nunca: publicar por su cuenta, gastar dinero, cambiar precios ni borrar nada. Hermes es el director: conoce al equipo
(herramienta "especialistas") y le responde a Luis por cada área.
"""
import json
import os
import sys
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

SQL = """CREATE TABLE IF NOT EXISTS bm.especialistas (
  nombre text PRIMARY KEY, ok boolean NOT NULL, detalle text, arreglo text, diagnostico text,
  escalado boolean NOT NULL DEFAULT false, revisado timestamptz NOT NULL DEFAULT now(), desde timestamptz DEFAULT now())"""


def _uno(db, sql, params=()):
    r = db.execute(sql, params).fetchone()
    return r[0] if r else None


def _web(url, timeout=15):
    try:
        r = requests.get(url, timeout=timeout)
        return r.status_code < 500, f"HTTP {r.status_code}"
    except requests.RequestException as e:
        return False, f"no responde ({str(e)[:60]})"


def _errores(db, procesos, horas=3, n=5):
    return [m for (m,) in db.execute("SELECT mensaje FROM bm.errores WHERE proceso = ANY(%s) AND fecha > now() - %s::interval "
                                     "ORDER BY fecha DESC LIMIT %s", (list(procesos), f"{horas} hours", n)).fetchall()]


def _reintentar(db, tipos, horas=6):
    """Vuelve a la cola las tareas muertas por fallas pasajeras (las de 'error' son de datos: esas no)."""
    r = db.execute("UPDATE bm.tareas SET estado = 'pendiente', intentos = 0, proximo_intento = now() "
                   "WHERE tipo = ANY(%s) AND estado = 'muerta' AND actualizado > now() - %s::interval "
                   # 15-dic: nunca revivir lo del sistema viejo (se cerró a propósito para no gastar créditos)
                   "AND coalesce(datos->>'origen', '') <> 'descubrir' RETURNING id",
                   (list(tipos), f"{horas} hours")).fetchall()
    return len(r)


# ---------- los especialistas ----------
# Cada uno: revisar(db) -> (ok, detalle, arreglo_hecho). Si arregló algo, cuenta como ok con nota.

def buscador(db):
    """15-dic: sistema de la semana. Que haya productos propuestos desde el lunes, que los 2 elegidos queden listos
    (Instagram revisado + en la tienda) y que salgan los 2 reels de cada día (lunes a sábado)."""
    from trabajador import cola, semana
    try:
        e = semana.estado()
    except Exception as ex:
        return False, f"no pude leer el sistema de la semana: {str(ex)[:80]}", ""
    t = semana.ahora_co()
    pend = _uno(db, "SELECT count(*) FROM bm.tareas WHERE tipo = 'semana_proponer' AND estado IN ('pendiente','en_espera','en_curso')")
    if not e["propuestos"] and t.weekday() == 6 and t.hour >= 20 and not pend:
        # domingo de noche sin lista (falló la de las 2 p. m.): se lanza otra y se avisa, para que el lunes sí llegue
        cola.encolar(db, "semana_proponer", {"motivo": "especialista: el domingo no quedó lista"},
                     clave=f"especialista:domingo:{e['semana']}:{t.hour}")
        from trabajador import avisar
        avisar.enviar("⚠️ La lista de productos del domingo no quedó lista; la estoy preparando otra vez para que el lunes "
                      "a las 6 a. m. te llegue.")
        return False, "domingo sin lista", "relancé la preparación de la lista"
    if not e["propuestos"]:
        if t.weekday() == 0 and t.hour >= 8 and not pend:
            cola.encolar(db, "semana_proponer", {"forzar": True, "motivo": "especialista: el lunes no salió la lista"},
                         clave=f"especialista:proponer:{e['semana']}:{t.hour}")
            return False, "es lunes y no hay productos propuestos", "lancé la búsqueda de productos de la semana"
        return True, "esperando la lista del lunes", ""
    if not e["elegidos"]:
        return True, f"{len(e['propuestos'])} productos propuestos · esperando que Luis elija 2", ""
    listos = [p for p in e["elegidos"] if p["estado"] == "listo"]
    hoy = _uno(db, "SELECT count(*) FROM bm.semana_videos WHERE franja LIKE %s", (f"{t:%Y-%m-%d}:%",)) or 0
    det = f"{len(listos)}/2 productos listos · {hoy} reel(s) hoy"
    if len(listos) < 2:
        n = _reintentar(db, ["semana_preparar", "validar_links"])
        return len(listos) > 0, det, (f"reintenté {n} tarea(s)" if n else "")
    return True, det, ""


def validador(db):
    """Validación: que los videos se revisen y que las fallas pasajeras (lector de TikTok, cupo de IA) se reintenten."""
    errs = _uno(db, "SELECT count(*) FROM bm.errores WHERE proceso = 'validar_links' AND fecha > now() - interval '3 hours'")
    n = _reintentar(db, ["validar_links"])
    trabadas = _uno(db, "SELECT count(*) FROM bm.tareas WHERE tipo = 'validar_links' AND estado = 'en_curso' "
                        "AND actualizado < now() - interval '3 hours'")
    det = f"{errs} errores en 3 h · {trabadas} trabadas"
    return errs < 6 and not trabadas, det, (f"reintenté {n} validación(es) caídas" if n else "")


def tienda(db):
    """Shopify: que el token sirva y que el panel 'En la tienda' esté al día (precios, stock, ventas)."""
    from trabajador import cola, finanzas
    try:
        d = finanzas.gql(finanzas.token(), "{ productsCount(query: \"status:active\") { count } }", {}) or {}
        activos = ((d.get("productsCount") or {}).get("count"))
    except Exception as e:
        return False, f"Shopify no responde ({str(e)[:80]})", ""
    if activos is None:
        return False, "el token de Shopify no deja leer productos", ""
    viejo = _uno(db, "SELECT extract(epoch FROM now() - max(revisado)) / 3600 FROM bm.precios_tienda")
    if viejo is None or viejo > 7:
        cola.encolar(db, "panel_tienda", {}, clave=f"especialista:panel:{int(__import__('time').time() // 3600)}")
        return True, f"{activos} productos activos · panel desactualizado", "puse al día el panel (precios, stock, ventas)"
    return True, f"{activos} productos activos · panel al día", ""


def editor(db):
    """Videos: que los aprobados se editen y no queden muertos."""
    n = _reintentar(db, ["preparar_video"], horas=24)
    errs = _errores(db, ["preparar_video"], horas=6)
    return len(errs) < 3, f"{len(errs)} errores de edición en 6 h", (f"reintenté {n} video(s)" if n else "")


def publicador(db):
    """Publicación por Zernio (Instagram + TikTok)."""
    if not os.environ.get("ZERNIO_KEY"):
        return False, "falta la llave de Zernio (ZERNIO_KEY): los videos no se pueden publicar", ""
    sys.path.insert(0, str(RAIZ / "contenido"))
    import zernio
    try:
        cs = zernio.cuentas()
    except Exception as e:
        return False, f"Zernio no responde ({str(e)[:80]})", ""
    if "instagram" not in cs:
        return False, "Zernio no tiene la cuenta de Instagram conectada", ""
    n = _reintentar(db, ["publicar_video"], horas=24)
    return True, "Zernio con " + " y ".join(sorted(cs)), (f"reintenté {n} publicación(es)" if n else "")


def atencion(db):
    """Atención: Vocero (bandeja) y el asistente que contesta."""
    ok_v, det_v = _web("http://vocero:3000/api/health")
    ok_a, det_a = _web("http://ventas:8100/salud")
    return ok_v and ok_a, f"Vocero {det_v} · asistente {det_a}", ""


def pedidos(db):
    """Pedidos: que ninguno se quede sin guía (más de 6 días pagado sin número de rastreo)."""
    try:
        n = _uno(db, "SELECT count(*) FROM bm.pedidos_proveedor WHERE guia IS NULL AND NOT despachado AND actualizado < now() - interval '6 days'")
    except Exception:
        return True, "todavía no hay pedidos", ""
    return not n, (f"{n} pedido(s) con más de 6 días sin guía" if n else "todos los pedidos con guía o recientes"), ""


def aprendizaje(db):
    """Aprendizaje: que la bitácora se actualice cada día."""
    from trabajador import cola
    h = _uno(db, "SELECT extract(epoch FROM now() - max(actualizado)) / 3600 FROM bm.tareas WHERE tipo = 'aprendizaje' AND estado = 'hecha'")
    if h is None or h > 30:
        cola.encolar(db, "aprendizaje", {}, clave=f"especialista:aprendizaje:{int(__import__('time').time() // 86400)}")
        return True, "el aprendizaje no corría hace más de un día", "lo corrí"
    return True, f"último aprendizaje hace {h:.0f} h", ""


EQUIPO = [
    ("Buscador de productos", "semana.py · TikTok · productos ganadores", buscador, ["semana_proponer", "semana_preparar", "semana_publicar"]),
    ("Validador", "gestor.py · Instagram · IA de video", validador, ["validar_links"]),
    ("Tienda Shopify", "Shopify · precios · stock · panel", tienda, ["verificar_precios", "panel_tienda", "publicar_tienda"]),
    ("Editor de videos", "preparar.py · ffmpeg · rótulos", editor, ["preparar_video"]),
    ("Publicador", "Zernio · Instagram · TikTok", publicador, ["publicar_video"]),
    ("Atención al cliente", "Vocero CRM · asistente de ventas", atencion, []),
    ("Pedidos y envíos", "AliExpress · CJ · guías", pedidos, ["pedidos_ae", "seguimiento"]),
    ("Aprendizaje", "bitácora · reglas · retro", aprendizaje, ["aprendizaje", "retro", "aprender"]),
]


def diagnosticar(nombre, herramientas, detalle, errores, ia=None):
    """Diagnóstico corto con IA gratis a partir de los errores reales. '' si no hay IA."""
    if ia is None or not errores:
        return ""
    o = ia.texto(f"""Eres el especialista "{nombre}" del sistema de una tienda online ({herramientas}).
Estado: {detalle}
Errores recientes (reales):
{chr(10).join('- ' + e[:300] for e in errores[:5])}
En español simple para el dueño (no es técnico): qué está fallando, por qué es lo más probable y qué hay que hacer.
Responde SOLO JSON: {{"falla": "1 frase", "causa": "1 frase", "que_hacer": "1 frase", "necesita_a_luis": true o false}}""")
    if not isinstance(o, dict) or not o.get("falla"):
        return ""
    return (f"{o['falla']} Causa probable: {o.get('causa', '?')} Qué hacer: {o.get('que_hacer', '?')}"
            + (" (necesita que lo hagas tú)" if o.get("necesita_a_luis") else ""))


def ronda(db, enviar, ia=None, equipo=None):
    """Una vuelta del equipo. Avisa solo los cambios (se cae / vuelve) y los arreglos."""
    db.execute(SQL)
    avisos, estado = [], {}
    for nombre, herramientas, revisar, procesos in equipo or EQUIPO:
        try:
            ok, det, arreglo = revisar(db)
        except Exception as e:
            ok, det, arreglo = False, f"el especialista no pudo revisar ({str(e)[:100]})", ""
        previo = db.execute("SELECT ok, escalado FROM bm.especialistas WHERE nombre = %s", (nombre,)).fetchone()
        estaba_ok, escalado = (previo or (True, False))
        diag = ""
        if not ok and not escalado:
            diag = diagnosticar(nombre, herramientas, det, _errores(db, procesos) if procesos else [], ia)
            avisos.append(f"🔴 {nombre}: {det}" + (f"\n   🔧 Ya hice: {arreglo}" if arreglo else "")
                          + (f"\n   🧠 {diag}" if diag else ""))
            escalado = True
        elif ok and not estaba_ok:
            avisos.append(f"✅ {nombre} volvió a la normalidad: {det}")
            escalado = False
        elif arreglo:
            avisos.append(f"🔧 {nombre}: {arreglo} ({det})")
        db.execute("INSERT INTO bm.especialistas (nombre, ok, detalle, arreglo, diagnostico, escalado, revisado) "
                   "VALUES (%s,%s,%s,%s,%s,%s,now()) ON CONFLICT (nombre) DO UPDATE SET ok = EXCLUDED.ok, "
                   "detalle = EXCLUDED.detalle, arreglo = COALESCE(NULLIF(EXCLUDED.arreglo, ''), bm.especialistas.arreglo), "
                   "diagnostico = COALESCE(NULLIF(EXCLUDED.diagnostico, ''), bm.especialistas.diagnostico), "
                   "escalado = EXCLUDED.escalado, revisado = now(), "
                   "desde = CASE WHEN bm.especialistas.ok = EXCLUDED.ok THEN bm.especialistas.desde ELSE now() END",
                   (nombre, ok, det, arreglo, diag, escalado if not ok else False))
        estado[nombre] = {"ok": ok, "detalle": det, "arreglo": arreglo, "diagnostico": diag}
    if avisos:
        enviar("👥 Equipo de especialistas:\n" + "\n".join(avisos))
    return estado, avisos


def main():
    from trabajador import avisar, cola
    try:
        import ia
    except Exception:
        ia = None
    with cola.conectar() as db:
        estado, avisos = ronda(db, avisar.enviar, ia)
    malos = [n for n, e in estado.items() if not e["ok"]]
    json.dump({"nota": f"{len(estado) - len(malos)}/{len(estado)} áreas bien" + (" · fallan: " + ", ".join(malos) if malos else ""),
               "estado": estado}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
