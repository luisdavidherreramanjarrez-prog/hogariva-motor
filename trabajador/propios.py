"""Nuestros videos (22-dic, Luis: "un video al día y agregarlo al calendario… que ese video ayude como prueba para recibir
feedback y cada vez hacer mejores videos. Ojo que solo tome en cuenta nuestros videos creados").

  1. SUBIR: Luis sube el MP4 en el panel y escoge producto, formato y gancho (bm.propios; el archivo queda en la base).
  2. PUBLICAR: en los horarios de PROPIOS_HORAS (2 p. m. y 7 p. m. del este) sale el siguiente video propio en vez de uno
     normal. Si no hay, o su producto está agotado, sale uno normal. No se borra ni se mueve nada de la fila normal.
  3. MEDIR: a las 48 horas y a los 7 días. Nota viral = (3 x compartidos + guardados + personas que piden el link) por cada 1.000
     personas alcanzadas. Se compara SOLO contra los otros videos propios.
  4. APRENDER: por etapas y cambiando una sola cosa: formato → gancho → duración. Con menos de 6 videos es una pista.
No usa IA de pago.
"""
import datetime as dt
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

FORMATOS = {"inusual": "Algo inusual (efecto wow)", "meme": "Meme de la casa", "queja": "Objeto que se queja", "pov": "POV: ella vive el momento",
            "historia": "Mini historia con remate", "error": "El error que todas cometen", "antes": "Antes y después", "asmr": "ASMR (manos y sonido real)",
            "demo": "Demostración: problema y solución", "usos": "3 usos que no esperabas"}
# 22-dic (Luis): "variar mucho en formato, para saber cuál rinde mejor". El producto manda: no todos sirven para todo.
SIRVE = {"queja": "mueble adorno", "asmr": "limpieza", "antes": "mueble limpieza", "error": "mueble limpieza", "usos": "mueble limpieza"}
# Lo que Luis ya aprobó o rechazó: es el primer aprendizaje, antes de tener números
LECCIONES = ["Lo primero es la viralidad: que alguien se lo mande a una amiga. La venta va dentro: el producto causa o resuelve lo raro, y al final 'Comment LINK'.",
             "Aprobado: la silla de la ropa que se queja (17 s, cómoda). Un objeto con voz propia y un remate.",
             "Rechazado: ASMR del cepillo de baño. Los movimientos no eran reales y el sonido no satisfacía.",
             "Rechazado: videos armados con fotos o imágenes quietas, ni siquiera como borrador.",
             "El sonido empieza y termina con la acción: una pasada, un raspado.",
             "El video tiene que estar completo y con una historia que se entienda.",
             "No se copia el video ganador: se hacen variaciones para nuestra clienta."]
GANCHOS = {"identificacion": "Identificación (“todo cuarto tiene esta silla”)", "dolor": "Problema o dolor",
           "curiosidad": "Curiosidad", "pregunta": "Pregunta"}
MAX_MB = 80
CONFIABLE = 6      # videos por grupo para que deje de ser una pista
ETAPAS = ((20, "formato"), (28, "gancho"), (36, "duracion"))  # 10 formatos x 2 videos primero

SQL = """
CREATE TABLE IF NOT EXISTS bm.propios (
  id serial PRIMARY KEY, producto text NOT NULL, titulo text NOT NULL, formato text NOT NULL, gancho text NOT NULL,
  texto text DEFAULT '', duracion numeric DEFAULT 0, ia boolean DEFAULT true, bytes bigint DEFAULT 0,
  estado text NOT NULL DEFAULT 'subiendo', carpeta text, franja text, publicado timestamptz, creado timestamptz DEFAULT now());
ALTER TABLE bm.propios ADD COLUMN IF NOT EXISTS igual text;
ALTER TABLE bm.propios ADD COLUMN IF NOT EXISTS igual_firma text;
ALTER TABLE bm.propios ADD COLUMN IF NOT EXISTS igual_motivo text;
ALTER TABLE bm.propios ADD COLUMN IF NOT EXISTS igual_visto timestamptz;
CREATE TABLE IF NOT EXISTS bm.propios_archivo (
  propio int NOT NULL REFERENCES bm.propios(id) ON DELETE CASCADE, n int NOT NULL, datos bytea NOT NULL, PRIMARY KEY (propio, n));
CREATE TABLE IF NOT EXISTS bm.propios_medidas (
  propio int NOT NULL REFERENCES bm.propios(id) ON DELETE CASCADE, hito text NOT NULL, vistas int, alcance int, likes int,
  comentarios int, compartidos int, guardados int, piden int, nota numeric, medido timestamptz DEFAULT now(),
  PRIMARY KEY (propio, hito));
"""


def horas():
    return [int(h) for h in os.environ.get("PROPIOS_HORAS", "14,19").split(",") if h.strip().isdigit()]


# ---------- subir ----------
def crear(db, producto, titulo, formato, gancho, texto="", duracion=0, ia=True):
    db.execute(SQL)
    if formato not in FORMATOS or gancho not in GANCHOS:
        raise ValueError("escoge el formato y el gancho")
    if not db.execute("SELECT 1 FROM bm.usa_productos WHERE producto=%s AND handle IS NOT NULL", (producto,)).fetchone():
        raise ValueError("ese producto no está en la tienda")
    if not 5 <= float(duracion or 0) <= 60:
        raise ValueError("el video tiene que durar entre 5 y 60 segundos")
    return db.execute("INSERT INTO bm.propios (producto, titulo, formato, gancho, texto, duracion, ia) "
                      "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                      (producto, (titulo or "Video").strip()[:80], formato, gancho, (texto or "").strip()[:600],
                       round(float(duracion), 1), bool(ia))).fetchone()[0]


def guardar_parte(db, pid, n, datos):
    db.execute("INSERT INTO bm.propios_archivo (propio, n, datos) VALUES (%s,%s,%s)", (pid, n, datos))


def terminar(db, pid):
    """Revisa que llegó un MP4 completo y lo pone en la fila. Si no, lo borra (no queda a medias)."""
    total = db.execute("SELECT coalesce(sum(length(datos)),0) FROM bm.propios_archivo WHERE propio=%s", (pid,)).fetchone()[0]
    ini = db.execute("SELECT substring(datos from 5 for 4) FROM bm.propios_archivo WHERE propio=%s AND n=0", (pid,)).fetchone()
    if not ini or bytes(ini[0]) != b"ftyp" or total < 50_000 or total > MAX_MB * 1_000_000:
        db.execute("DELETE FROM bm.propios WHERE id=%s", (pid,))
        raise ValueError(f"no es un video MP4 completo (máximo {MAX_MB} MB)")
    db.execute("UPDATE bm.propios SET estado='en fila', bytes=%s WHERE id=%s", (total, pid))
    return int(total)


def retirar(db, pid):
    """Luis lo saca de la fila antes de que salga (queda anotado; no se publica)."""
    return bool(db.execute("UPDATE bm.propios SET estado='retirado' WHERE id=%s AND estado='en fila' RETURNING id", (pid,)).fetchone())


# ---------- publicar ----------
def siguiente(db, hay_stock=None):
    db.execute(SQL)
    for pid, producto, titulo, url, tprod in db.execute(
            "SELECT o.id, o.producto, o.titulo, p.url, p.titulo FROM bm.propios o JOIN bm.usa_productos p ON p.producto = o.producto "
            "AND p.handle IS NOT NULL AND NOT coalesce((p.datos->>'archivado')::boolean, false) "
            "AND NOT coalesce((p.datos->>'agotado')::boolean, false) WHERE o.estado = 'en fila' AND o.igual = 'si' ORDER BY o.id").fetchall():  # 23-dic: también los nuestros se comprueban
        if hay_stock is None or hay_stock(db, producto) is not False:
            return {"id": pid, "producto": producto, "titulo": titulo, "url": url, "nombre": tprod}
    return None


def clave_video(pid):
    return f"propio:{9000000 + int(pid)}"   # sus 6 últimos dígitos son los de la carpeta: así el panel los une


def armar(db, o, palabra="", medios=None, textos=None):
    """Deja la carpeta como la espera el publicador (reel, portada, textos y manifiesto). El video no se toca."""
    medios = Path(medios or os.environ.get("MEDIOS_DIR", "/medios"))
    texto, dur, ia, formato, gancho = db.execute("SELECT texto, duracion, ia, formato, gancho FROM bm.propios WHERE id=%s",
                                                 (o["id"],)).fetchone()
    carpeta = f"propio-{clave_video(o['id'])[-6:]}"
    d = medios / carpeta
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "reel.tmp"
    with open(tmp, "wb") as f:
        for (n,) in db.execute("SELECT n FROM bm.propios_archivo WHERE propio=%s ORDER BY n", (o["id"],)).fetchall():
            f.write(bytes(db.execute("SELECT datos FROM bm.propios_archivo WHERE propio=%s AND n=%s", (o["id"], n)).fetchone()[0]))
    tmp.replace(d / "reel.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "0.6", "-i", str(d / "reel.mp4"), "-frames:v", "1", "-q:v", "3",
                    str(d / "portada.jpg")], check=True, timeout=120)
    palabra = palabra or os.environ.get("PALABRA_USA", "LINK")
    if textos is None:
        sys.path.insert(0, str(RAIZ / "contenido"))
        sys.path.insert(0, str(RAIZ / "motor"))
        from preparar import escribir_textos_en
        textos = escribir_textos_en
    t = dict(textos({"titulo": o["nombre"], "url": o["url"], "idioma": "en"}))
    if texto:
        t["descripcion"] = texto
    # el video dice "Comment LINK": esa es la que se pide. La palabra del producto también le sirve a Emma.
    t.update(cta="Comment LINK and we'll DM you the link 💬", palabra=palabra, link=o["url"])
    (d / "textos.json").write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")
    viejo = d / "manifiesto.json"
    pubs = json.loads(viejo.read_text(encoding="utf-8")).get("publicaciones") or {} if viejo.exists() else {}
    m = {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "producto": o["nombre"], "propio": o["id"], "formato": formato, "gancho": gancho,
         "tiene_ia": bool(ia), "ia_motivo": "video propio hecho con IA" if ia else "", "pasos": {"origen": "video propio"},
         "avisos": [], "publicaciones": pubs, "estado": "listo"}
    viejo.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return carpeta


def publicar(db, marca, cuentas, hay_stock=None, palabras=None, medios=None, textos=None):
    """En su horario: el siguiente video propio, o None para que salga uno normal."""
    if int(marca[-2:]) not in horas():
        return None
    o = siguiente(db, hay_stock)
    if not o:
        return None
    from trabajador import cola, video_igual
    if not video_igual.vigente(db, "propios", o["id"]):
        return None
    try:
        carpeta = armar(db, o, (palabras or {}).get(o["producto"]) or "", medios, textos)
    except Exception as e:  # un video dañado no puede dejar el horario vacío: sale uno normal y se avisa
        db.execute("UPDATE bm.propios SET estado='con problema' WHERE id=%s", (o["id"],))
        from trabajador import avisar
        avisar.enviar(f"⚠️ No pude preparar tu video propio «{o['titulo']}» ({str(e)[:140]}). En su lugar sale uno normal. Vuelve a subirlo.")
        return None
    db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, vende, estado, franja, publicado) "
               "VALUES (0, 'A', %s, %s, true, 'en_cola', %s, now()) ON CONFLICT (video) DO UPDATE SET franja = EXCLUDED.franja",
               (o["producto"], clave_video(o["id"]), marca))
    db.execute("UPDATE bm.propios SET estado='publicado', carpeta=%s, franja=%s, publicado=now() WHERE id=%s", (carpeta, marca, o["id"]))
    cola.encolar(db, "publicar_video", {"carpeta": carpeta, "semana": True, "usa": True, "cuenta": cuentas},
                 clave=f"cm:publicar:{carpeta}:{cuentas}")
    return o


# ---------- medir ----------
def nota(m):
    """Nota VIRAL por cada 1.000 alcanzadas; None si casi nadie lo vio. 22-dic (Luis): "todo enfocado en viralidad, que venda también":
    compartir vale el triple (es lo que lleva el video a gente nueva); guardar y pedir el link valen uno."""
    alc = int(m.get("alcance") or 0) or int(m.get("vistas") or 0)
    if alc < 50:
        return None
    return round(1000 * (3 * int(m.get("compartidos") or 0) + int(m.get("guardados") or 0) + int(m.get("piden") or 0)) / alc, 1)


def _piden():
    """{id de la publicación en la red: personas que pidieron el link} (del asistente)."""
    url, clave = os.environ.get("VENTAS_URL", ""), os.environ.get("REVISAR_CLAVE", "")
    if not (url and clave):
        return {}
    import requests
    r = requests.get(url.rstrip("/") + "/panel/leads", headers={"x-clave": clave}, timeout=10)
    return (r.json() or {}).get("videos") or {} if r.status_code == 200 else {}


def medir(db, medios=None, metricas=None, piden=None, enviar=None, ahora=None):
    """A las 48 h y a los 7 días de cada video propio. Si una red no contesta, se intenta en la próxima vuelta."""
    db.execute(SQL)
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    medios = Path(medios or os.environ.get("MEDIOS_DIR", "/medios"))
    if metricas is None:
        sys.path.insert(0, str(RAIZ / "contenido"))
        import zernio
        metricas = zernio.metricas
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    hechos = []
    for pid, titulo, carpeta, pub in db.execute("SELECT id, titulo, carpeta, publicado FROM bm.propios WHERE estado='publicado' "
                                                "AND publicado < %s ORDER BY id", (ahora - dt.timedelta(hours=48),)).fetchall():
        ya = {h for (h,) in db.execute("SELECT hito FROM bm.propios_medidas WHERE propio=%s", (pid,)).fetchall()}
        edad = ahora - pub
        hito = "7d" if edad >= dt.timedelta(days=7) else "48h"
        if hito in ya:
            continue
        try:
            pubs = json.loads((medios / carpeta / "manifiesto.json").read_text(encoding="utf-8")).get("publicaciones") or {}
            redes = [p for k, p in pubs.items() if k in ("usa_A", "usa_B") and (p or {}).get("estado") == "publicado" and p.get("id")]
            if not redes:
                continue
            ms = [metricas(str(p["id"])) for p in redes]
            leads = _piden() if piden is None else piden
        except Exception:
            continue
        s = lambda k: sum(int(m.get(k) or 0) for m in ms)
        x = {"vistas": s("views"), "alcance": s("reach"), "likes": s("likes"), "comentarios": s("comments"), "compartidos": s("shares"),
             "guardados": s("saved"), "piden": sum(int(leads.get(str(i)) or 0) for i in {str(p.get("id_red") or "") for p in redes} if i)}
        x["nota"] = nota(x)
        db.execute("INSERT INTO bm.propios_medidas (propio, hito, vistas, alcance, likes, comentarios, compartidos, guardados, piden, nota) "
                   "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                   (pid, hito, x["vistas"], x["alcance"], x["likes"], x["comentarios"], x["compartidos"], x["guardados"], x["piden"], x["nota"]))
        hechos.append(pid)
        if hito == "7d":  # ya salió y se midió: el archivo de la base sobra (queda en la carpeta de videos)
            db.execute("DELETE FROM bm.propios_archivo WHERE propio=%s", (pid,))
        otros = [float(v["nota"]) for v in lista(db) if v["id"] != pid and v["nota"] is not None]
        cmp_ = ("Todavía casi nadie lo vio: no sirve para sacar conclusiones." if x["nota"] is None else
                "Es el primero que medimos: queda como punto de comparación." if not otros else
                f"La mitad de nuestros otros videos está por debajo de {statistics.median(otros):g}.")
        enviar(f"🎬 Tu video «{titulo}» a {'los 7 días' if hito == '7d' else 'las 48 horas'}:\n"
               f"👀 {x['vistas']} vistas · 👥 {x['alcance']} personas\n↗️ {x['compartidos']} compartidos · 🔖 {x['guardados']} guardados · "
               f"💬 {x['comentarios']} comentarios · 🔗 {x['piden']} pidieron el link\n"
               f"Nota viral: {'—' if x['nota'] is None else x['nota']} por cada 1.000 personas. {cmp_}")
    return hechos


# ---------- aprender (solo con videos propios) ----------
def lista(db):
    """Los videos propios con su medida más reciente (7 días si ya la tiene; si no, 48 horas)."""
    db.execute(SQL)
    cols = ("id", "producto", "titulo", "formato", "gancho", "duracion", "estado", "carpeta", "franja", "nombre", "imagen", "ia",
            "hito", "vistas", "alcance", "comentarios", "compartidos", "guardados", "piden", "nota", "igual", "igual_motivo")
    return [dict(zip(cols, f)) for f in db.execute(
        "SELECT o.id, o.producto, o.titulo, o.formato, o.gancho, o.duracion, o.estado, o.carpeta, o.franja, coalesce(p.titulo, o.producto), "
        "coalesce(p.datos->>'imagen', ''), o.ia, m.hito, m.vistas, m.alcance, m.comentarios, m.compartidos, m.guardados, m.piden, m.nota, o.igual, o.igual_motivo "
        "FROM bm.propios o LEFT JOIN bm.usa_productos p ON p.producto = o.producto LEFT JOIN LATERAL (SELECT * FROM bm.propios_medidas x "
        "WHERE x.propio = o.id ORDER BY (x.hito = '7d') DESC LIMIT 1) m ON true WHERE o.estado <> 'subiendo' ORDER BY o.id").fetchall()]


def _largo(v):
    d = float(v["duracion"] or 0)
    return "hasta 18 s" if d <= 18 else "19 a 25 s" if d <= 25 else "más de 25 s"


def aprendido(vs):
    """{"etapa", "n", "grupos": {tema: [(nombre, mediana, cuántos, confiable)]}, "sigue"} con los videos propios medidos."""
    medidos = [v for v in vs if v["nota"] is not None]
    temas = {"formato": lambda v: FORMATOS.get(v["formato"], v["formato"]), "gancho": lambda v: GANCHOS.get(v["gancho"], v["gancho"]),
             "duracion": _largo}
    grupos = {}
    for tema, f in temas.items():
        g = {}
        for v in medidos:
            g.setdefault(f(v), []).append(float(v["nota"]))
        grupos[tema] = sorted(((k, round(statistics.median(x), 1), len(x), len(x) >= CONFIABLE) for k, x in g.items()),
                              key=lambda t: -t[1])
    hechos = [v for v in vs if v["estado"] in ("en fila", "publicado")]
    etapa = next((t for n, t in ETAPAS if len(hechos) < n), "mejorar")
    cuenta = lambda campo, ops: min(ops, key=lambda k: (sum(1 for v in hechos if v[campo] == k), list(ops).index(k)))
    mejor = grupos["formato"][0][0] if grupos["formato"] else ""
    if etapa == "formato":
        sigue = f"Haz uno de «{FORMATOS[cuenta('formato', FORMATOS)]}»: es el que menos hemos probado."
    elif etapa == "gancho":
        sigue = f"Deja el formato que va mejor ({mejor or 'el que quieras'}) y prueba el gancho «{GANCHOS[cuenta('gancho', GANCHOS)]}»."
    elif etapa == "duracion":
        sigue = f"Deja el formato {mejor or 'que va mejor'} y su gancho, y cambia solo la duración."
    else:
        sigue = f"7 de cada 10 con lo que mejor va ({mejor or 'por medir'}) y 3 con ideas nuevas."
    return {"etapa": etapa, "n": len(hechos), "medidos": len(medidos), "grupos": grupos, "sigue": sigue}


def clase(titulo):
    """mueble, limpieza o adorno: decide qué formatos le quedan bien."""
    import re
    t = str(titulo or "").lower()
    if re.search(r"brush|scrub|mop|clean|wash|soap|dispenser|glove|lint|hair remover|sponge|squeegee|vacuum", t):
        return "limpieza"
    return "adorno" if re.search(r"\btree|plant|lamp|\blight|decor|mirror|vase|artificial", t) else "mueble"


def quedan_bien(titulo):
    return [k for k in FORMATOS if clase(titulo) in SIRVE.get(k, clase(titulo)).split()]


def ruta(productos, vs, escucha=None):
    """22-dic (Luis): "hacerle por lo menos uno a cada uno… ordenarnos para los que ya se les hizo y los que se vayan agregando".
    productos: [{"producto", "titulo", "agotado"}] de la tienda. Devuelve la lista ordenada: primero los que no tienen video, los más
    escuchados; los agotados al final. A cada uno le toca el formato MENOS probado que le quede bien y que ese producto no haya usado."""
    vivos = [v for v in vs if v["estado"] in ("en fila", "publicado")]
    uso = {k: sum(1 for v in vivos if v["formato"] == k) for k in FORMATOS}
    out = []
    for p in productos:
        suyos = [v for v in vivos if v.get("producto") == p["producto"]]
        e = (escucha or {}).get(p["producto"]) or {}
        out.append({**p, "videos": len(suyos), "usados": {v["formato"] for v in suyos}, "escucha": e,
                    "estado": "agotado" if p.get("agotado") else "hecho" if suyos else "falta"})
    out.sort(key=lambda x: (x["estado"] == "agotado", x["videos"], -int(x["escucha"].get("utiles") or 0), x["titulo"]))
    for x in out:
        ops = [k for k in quedan_bien(x["titulo"]) if k not in x["usados"]] or quedan_bien(x["titulo"])
        x["formato"] = "" if x["estado"] == "agotado" else min(ops, key=lambda k: (uso[k], list(FORMATOS).index(k)))
        if x["formato"]:
            uso[x["formato"]] += 1
    return out


def ficha(x, aprendido_=None):
    """Texto para pegarle a Claude: la clienta en sus palabras (comentarios reales) y lo aprendido. Si no hay datos, lo dice."""
    e = x["escucha"]
    ls = [f"VIDEO NUEVO: {x['titulo']}", f"Formato que toca: {FORMATOS.get(x['formato'], 'agotado: no hacer')}", ""]
    if e.get("estado") == "listo":
        ls.append(f"La clienta, en {e.get('utiles', 0)} comentarios reales:")
        for k, tx in (("deseos", "Qué quiere"), ("quejas", "Qué le molesta"), ("objeciones", "Qué la frena"), ("usos", "Dónde o cuándo lo usa")):
            for t in e.get(k) or []:
                ls.append(f"- {tx}: {t['es']} ({t['n']}). Lo dijo así: “{t['cita']}”")
    else:
        ls.append("La clienta: todavía no hay comentarios suficientes de este producto. Hay que buscarlos antes de escribir el gancho.")
    ls += ["", "Lo aprendido:"] + [f"- {t}" for t in LECCIONES]
    for tema, tx in (("formato", "Formato"), ("gancho", "Gancho"), ("duracion", "Duración")):
        g = ((aprendido_ or {}).get("grupos") or {}).get(tema) or []
        if g:
            ls.append(f"- {tx} que va mejor: {g[0][0]} (nota {g[0][1]:g}, {g[0][2]} videos{'' if g[0][3] else ', solo una pista'})")
    return "\n".join(ls)


def resumen_semanal(db, enviar=None, ahora=None):
    """Los domingos desde las 6 p. m. de Colombia, una sola vez."""
    b = (ahora or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone(dt.timedelta(hours=-5)))
    if b.weekday() != 6 or b.hour < 18:
        return False
    vs = lista(db)
    a = aprendido(vs)
    if not a["medidos"]:
        return False
    db.execute("CREATE TABLE IF NOT EXISTS bm.semana_marcas (clave text PRIMARY KEY, creado timestamptz DEFAULT now())")
    if not db.execute("INSERT INTO bm.semana_marcas (clave) VALUES (%s) ON CONFLICT DO NOTHING RETURNING clave", (f"propios:{b:%Y-%m-%d}",)).fetchone():
        return False
    mejor = max((v for v in vs if v["nota"] is not None), key=lambda v: float(v["nota"]))
    lineas = [f"🎬 Nuestros videos: {a['medidos']} medidos", f"El mejor: «{mejor['titulo']}» (nota {float(mejor['nota']):g})", ""]
    for tema, tx in (("formato", "Por formato"), ("gancho", "Por gancho"), ("duracion", "Por duración")):
        if len(a["grupos"][tema]) > 1:
            lineas += [tx + ":"] + [f"• {k}: {m:g} ({n} video{'s' if n > 1 else ''}, {'confiable' if ok else 'solo una pista'})"
                                    for k, m, n, ok in a["grupos"][tema]] + [""]
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    enviar("\n".join(lineas + ["➡️ " + a["sigue"]]))
    return True
