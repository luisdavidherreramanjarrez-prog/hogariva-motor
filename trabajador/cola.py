"""Cola de tareas de Hogariva en el servidor.

Toma tareas de bm.tareas (tomar_tarea / fallar_tarea del esquema), corre el script del
motor que corresponde y guarda el resultado. Reemplaza a GitHub Actions: lo que antes era
"correr gestor.yml" ahora es una fila en la cola.
"""
import json, os, socket, subprocess, sys, time, threading, datetime as dt
from pathlib import Path

RAIZ = Path(os.environ.get("MOTOR_DIR", Path(__file__).resolve().parent.parent))
WORKER = f"trabajador:{socket.gethostname()}"

# tipo de tarea -> (script, minutos máximos, campos de "datos" que pasan como variables)
TIPOS = {
    "validar_links":      ("motor/gestor.py", 90, {"links": "LINKS", "publicar": "PUBLICAR",
                                                   "reanalizar": "REANALIZAR", "intento": "INTENTO",
                                                   "busqueda_info": "BUSQUEDA_INFO", "origen": "ORIGEN"}),
    "vigilante":          ("motor/vigilante.py", 30, {}),
    "paises":             ("motor/paises.py", 30, {"productos": "PRODUCTOS"}),
    "aliexpress":         ("motor/aliexpress.py", 30, {}),
    "fotos":              ("motor/fotos.py", 30, {"fotos": "FOTOS", "pids": "PIDS"}),
    "cj_fotos":           ("motor/cj_fotos.py", 30, {"pids": "PIDS"}),
    "verificar_producto": ("motor/verificar_producto.py", 30, {"productos": "PRODUCTOS"}),
    # (15-dic) vigilar_cadena, radar, descubrir y descubrir_videos se ELIMINARON (sistema viejo que gastaba créditos).
    # Los reels los saca el sistema de la semana (semana.py).
    "preparar_video":     ("contenido/cadena_video.py", 30, {"video": "VIDEO", "producto": "PRODUCTO", "link": "LINK"}),
    "publicar_video":     ("contenido/cadena_publicar.py", 20, {"carpeta": "CARPETA"}),
    "aprender":           ("trabajador/aprender.py", 10, {}),
    "aprendizaje":        ("trabajador/aprendizaje.py", 20, {}),   # aprende de NUESTROS reels y ventas (12-dic)
    "especialistas":      ("trabajador/especialistas.py", 10, {}),  # 14-dic: equipo de agentes dueños de cada área
    "retro":              ("trabajador/retro.py", 10, {"avisar": "AVISAR"}),
    "avisar_fichas":      ("trabajador/avisar_fichas.py", 5, {}),
    "medir_videos":       ("trabajador/medir_videos.py", 15, {}),
    "memoria_visual":     ("trabajador/memoria_visual.py", 30, {}),
    "finanzas":           ("trabajador/finanzas.py", 15, {}),
    "pedidos_ae":         ("trabajador/pedidos_ae.py", 10, {}),
    "vigilancia":         ("trabajador/vigilancia.py", 4, {}),
    "publicar_tienda":    ("trabajador/publicar_tienda.py", 10, {}),
    "verificar_precios":  ("trabajador/verificar_precios.py", 30, {"silencioso": "SILENCIOSO"}),
    # El panel "En la tienda" siempre al día: la misma revisión cada 3 horas, sin informe salvo lo importante
    "panel_tienda":       ("trabajador/verificar_precios.py", 30, {}),
    "subnichos":          ("trabajador/subnichos.py", 15, {}),
    "seguimiento":        ("trabajador/seguimiento.py", 15, {}),  # guía de AliExpress → despacho en Shopify   # clasifica productos nuevos + menú Categorías
    "destacadas":         ("trabajador/subnichos.py", 10, {}),   # aviso diario: historias → destacadas
    "ficha_producto":     ("trabajador/ficha_producto.py", 20, {}),
    # 15-dic (Luis): SISTEMA NUEVO. 2 productos ganadores por semana, 6 videos de TikTok cada uno, 2 reels al día
    # (lunes a sábado). Luis elige los 2 productos; lo demás es automático. Ver trabajador/semana.py
    "semana_proponer":    ("trabajador/semana.py", 240, {}),  # una tanda nueva (la lanza semana_vigilar o Luis)
    "semana_preparar":    ("trabajador/semana.py", 60, {}),
    "semana_publicar":    ("trabajador/semana.py", 10, {}),
    "semana_chequeo":     ("trabajador/semana.py", 20, {}),   # prueba cada pieza antes de cada búsqueda
    "semana_vigilar":     ("trabajador/semana.py", 10, {}),
    "ensayo_validacion":  ("trabajador/ensayo.py", 5, {}),    # 17-dic: lanza la prueba de volumen APARTE (no frena la cola)
    "simulacro_semana":   ("trabajador/simulacro.py", 5, {}),  # 17-dic: lanza el simulacro de una semana APARTE
    "ensayo_shop":        ("trabajador/ensayo_shop.py", 5, {}),  # 17-dic: ensayo de TikTok Shop APARTE (una sola vez)
    "ensayo_usa":         ("trabajador/ensayo_usa.py", 5, {}),
    "supervisor_catalogo": ("trabajador/supervisor_catalogo.py", 30, {}),  # 21-dic: fotos, proveedor, promesas, repetidos   # 22-dic: busca solo cuando a la fila le queda 1 semana o menos
    "stock_usa":          ("trabajador/stock_usa.py", 20, {}),
    "respaldos":          ("trabajador/respaldos.py", 40, {}),  # 22-dic: otros proveedores del mismo producto, listos por si se agota
    "rescate":            ("trabajador/rescate.py", 30, {}),
    "rendimiento_usa":    ("trabajador/rendimiento_usa.py", 15, {}),
    "historias_usa":      ("trabajador/historias_usa.py", 10, {}),  # 21-dic: tarjetas de producto con precio en historias  # 21-dic: rendimiento de cada producto en redes  # 21-dic: 7 días buscando proveedor a los archivados  # 21-dic: unidades del proveedor (agota y reabre solo)
    "escucha_usa":        ("trabajador/escucha_usa.py", 25, {}),  # 21-dic: qué dice el mercado de cada producto (IA gratis)
    "pinterest":          ("trabajador/pinterest.py", 15, {}),  # 22-dic: pines del día y listas RSS que lee Pinterest
    "medidas":            ("trabajador/medidas.py", 15, {}),  # 22-dic: medidas y qué trae la caja, comprobado con el proveedor
    "costos_usa":         ("trabajador/costos_usa.py", 15, {}),  # 23-dic: costo total, impuestos y ganancia de cada oferta
    "video_igual":        ("trabajador/video_igual.py", 40, {}),  # 23-dic: el video muestra exactamente lo que vendemos, o no sale
    "busqueda_exacta":    ("trabajador/busqueda_exacta.py", 5, {}),  # 23-dic: LA búsqueda: producto, video y proveedor son lo mismo
    "diagnostico":        ("trabajador/diagnostico.py", 3, {}),  # 24-dic: lo que Claude necesita ver, en un dato privado de la tienda
    "cruces":             ("trabajador/cruces.py", 5, {}),  # 24-dic: el especialista en cruces (producto de CJ con su video)
    "videos_exactos":     ("trabajador/videos_exactos.py", 5, {}),  # 23-dic: videos ganadores del producto exacto que ya vendemos
    "tres_d":             ("trabajador/tres_d.py", 20, {}),  # 22-dic: el mueble en 3D, si entra en un molde y pasa el examen
    "vias":               ("trabajador/vias.py", 10, {}),  # 22-dic: de dónde llegan visitas, leads y compras
    # 18-dic (Luis): "pasemos al gringo". Productos del ensayo → tienda en inglés; calendario → 8 reels al día (A y B)
    "usa_subir":          ("trabajador/usa.py", 20, {}),
    "usa_publicar":       ("trabajador/usa.py", 5, {}),
    "renovar_token_ig":   ("contenido/publicar.py", 5, {}),     # 16-dic: el token de Instagram (repuesto) dura 60 días   # 16-dic: cada 6 h mira la cola; si baja de 12, busca
}
ESPERAR = 75  # código de salida "todavía no se puede (falta un permiso o un dato)": se espera sin contar como error

# Horarios de publicación del CM (hora de Bogotá). Hasta tener datos propios; luego los decide el aprendizaje.
HORARIOS_BOGOTA = [12, 14, 16, 18]  # Luis (11-dic): 4 reels al día entre las 12 y las 6 p. m.
MAX_REINTENTOS_GOOGLE = 3

# Trabajos fijos (hora UTC). vigilante.yml corría 11:07 UTC = 6:07 Bogotá.
# 10:00 UTC (5 a. m. Colombia): la búsqueda automática nueva (descubrir.py, por velocidad) deja candidatos listos antes del resumen de las 7 a. m. (decisión del 7-dic: las dos vías)
# descubrir corre 4 veces al día (5 a. m., 9 a. m., 1 p. m. y 5 p. m. Colombia) y para solo al llegar a 4 validados del día
PROGRAMADAS = [("vigilante", 11, 7), ("aprender", 10, 30), ("retro", 10, 45),
               ("destacadas", 14, 5), ("verificar_precios", 11, 20), ("aprendizaje", 11, 40),
               # 15-dic: sistema de la semana (la búsqueda diaria vieja se eliminó). Reels: 11:30 a. m. y 5:30 p. m.
               # Colombia, lunes a sábado (salen ~30 min después, ya editados).
               # 15-dic (Luis): "llegar el lunes y encontrar opciones ya validadas": el domingo 2 p. m. Colombia se prepara
               # la lista completa (proveedor, presupuesto e Instagram revisado) y el lunes 6 a. m. llega a Telegram.
               # 16-dic (Luis): la búsqueda ya no tiene día fijo: la lanza semana_vigilar cuando la cola baja de 12 videos.
               # 18-dic (Luis): el sistema en español queda EN PAUSA (no se borra): ya no salen sus 2 reels diarios.
               ]
PRIMERA = {("vigilante", 11), ("aprender", 10), ("retro", 10)}
# Trabajos cada N minutos
PERIODICAS = [("finanzas", 60), ("pedidos_ae", 15), ("vigilancia", 5), ("busqueda_exacta", 10), ("cruces", 20), ("diagnostico", 10), ("usa_subir", 60), ("usa_publicar", 5), ("renovar_token_ig", 10080), ("subnichos", 60), ("seguimiento", 60), ("especialistas", 15), ("supervisor_catalogo", 360), ("stock_usa", 60), ("rescate", 1440), ("rendimiento_usa", 180), ("historias_usa", 10), ("escucha_usa", 60), ("pinterest", 240), ("respaldos", 180), ("vias", 180), ("medidas", 30), ("tres_d", 60), ("costos_usa", 60), ("video_igual", 10)]
# 23-dic: en pausa los trabajos de la tienda en español (no se borran: se pueden pedir a mano). Miraban productos que ya no
# existen y le quitaban turno y cupo de IA gratis a la búsqueda y a los videos de Estados Unidos.
EN_PAUSA = ["semana_preparar", "medir_videos", "memoria_visual", "avisar_fichas", "publicar_tienda", "ficha_producto", "panel_tienda"]
# 25-dic: Luis para Hogariva. No se borra nada: con HOGARIVA_ACTIVA=1 en el .env (o quitando esto) vuelve todo como estaba.
# Mientras la tienda siga abierta quedan solo los trabajos que cuidan a una clienta que compre: pedidos, guías, stock y vigilancia.
SIGUEN = ["vigilancia", "pedidos_ae", "seguimiento", "stock_usa"]


def activa():
    return os.environ.get("HOGARIVA_ACTIVA", "0") == "1"


def permitidos(tipos):
    return [t for t in tipos if activa() or t in SIGUEN]


# Van antes que lo demás cuando hay fila: si un trabajo largo atrasa la vuelta, lo que tiene hora no espera detrás de otros diez
URGENTES = ["vigilancia", "diagnostico", "usa_publicar", "preparar_video", "publicar_video", "historias_usa", "pedidos_ae", "seguimiento", "usa_subir", "busqueda_exacta", "video_igual", "cruces"]   # 24-dic: los tres últimos solo lanzan su trabajo aparte; esperaban más de una hora detrás de trabajos largos


def conectar():
    import psycopg
    return psycopg.connect(
        host=os.environ.get("PG_HOST", "postgres"), dbname=os.environ.get("PG_BASE", "hogariva"),
        user=os.environ.get("PG_USUARIO", "hogariva"), password=os.environ["PG_CLAVE"],
        options="-c search_path=bm,public", autocommit=True)


def encolar(db, tipo, datos=None, clave=None, en_minutos=0):
    """Crea una tarea. La misma clave nunca se crea dos veces (idempotente). Devuelve id o None."""
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconocido: {tipo}")
    datos = datos or {}
    clave = clave or f"{tipo}:{dt.datetime.utcnow():%Y%m%d%H%M%S%f}"
    fila = db.execute(
        """INSERT INTO tareas (tipo, clave, datos, proximo_intento)
           VALUES (%s, %s, %s, now() + make_interval(mins => %s))
           ON CONFLICT (clave) DO NOTHING RETURNING id""",
        (tipo, clave, json.dumps(datos), en_minutos)).fetchone()
    return fila[0] if fila else None


def variables(tipo, datos):
    env = dict(os.environ)
    env["TAREA_DATOS"] = json.dumps(datos or {}, ensure_ascii=False)
    env["TIPO_TAREA"] = tipo
    for campo, var in TIPOS[tipo][2].items():
        if datos.get(campo) not in (None, ""):
            v = datos[campo]
            env[var] = " ".join(v) if isinstance(v, list) else str(v)
    return env


def ejecutar(tipo, datos):
    """Corre el script. Devuelve (ok, resultado_dict, mensaje)."""
    script, minutos, _ = TIPOS[tipo]
    salida = RAIZ / "resultado.json"
    salida.unlink(missing_ok=True)
    # 15-dic: lo que escribe el script se ve EN VIVO en el registro (docker compose logs trabajador), no solo al final
    p = subprocess.Popen([sys.executable, script], cwd=RAIZ, env=variables(tipo, datos),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    lineas = []

    def leer():
        for linea in p.stdout:
            lineas.append(linea)
            print(f"  [{tipo}] {linea.rstrip()}"[:300], flush=True)

    hilo = threading.Thread(target=leer, daemon=True)
    hilo.start()
    try:
        p.wait(timeout=minutos * 60)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return False, {"registro": "".join(lineas)[-4000:]}, f"tardó más de {minutos} min"
    hilo.join(timeout=5)
    p.stdout_texto = "".join(lineas)
    resultado = {}
    if salida.exists():
        try:
            resultado = json.loads(salida.read_text(encoding="utf-8"))
        except ValueError:
            pass
    resultado["registro"] = p.stdout_texto[-4000:]
    resultado["codigo"] = p.returncode
    return p.returncode == 0, resultado, p.stdout_texto[-500:]


def reintentos_google(tipo, datos, resultado):
    """gestor.py marca 'reintentar' en los links que Google no dejó revisar: van a otra tarea en 30 min."""
    if tipo != "validar_links":
        return None
    links = [x["link"] for x in resultado.get("gestor", []) if x.get("reintentar")]
    intento = int(datos.get("intento") or 0) + 1
    if not links or intento > MAX_REINTENTOS_GOOGLE:
        return None
    return {**datos, "links": " ".join(links), "reanalizar": "si", "intento": str(intento)}


def una_vuelta(db):
    """Toma y procesa una tarea. Devuelve True si había algo que hacer."""
    t = None
    for tipos in (permitidos([x for x in URGENTES if x in TIPOS]), permitidos(list(TIPOS))):
        t = db.execute("SELECT id, tipo, datos FROM tomar_tarea(%s, %s, %s)", (WORKER, tipos, 100)).fetchone()
        if t:
            break
    if not t:
        return False
    tid, tipo, datos = t
    ok, resultado, mensaje = ejecutar(tipo, datos or {})
    if resultado.get("codigo") == ESPERAR:
        # Todavía no se puede (por ejemplo, falta la app de Meta): esperar sin gastar intentos ni registrar error
        db.execute("UPDATE tareas SET estado='en_espera', intentos=greatest(intentos-1, 0), tomada_por=NULL, tomada_hasta=NULL, "
                   "resultado=%s, proximo_intento=now() + make_interval(mins => %s) WHERE id=%s",
                   (json.dumps(resultado, ensure_ascii=False), int(resultado.get("esperar_min") or 360), tid))
        print(f"[{dt.datetime.utcnow():%H:%M}] tarea {tid} {tipo}: en espera ({resultado.get('nota', '')})", flush=True)
        return True
    if ok:
        db.execute("UPDATE tareas SET estado='hecha', resultado=%s, tomada_por=NULL, tomada_hasta=NULL WHERE id=%s",
                   (json.dumps(resultado, ensure_ascii=False), tid))
        nuevo = reintentos_google(tipo, datos or {}, resultado)
        if nuevo:
            encolar(db, tipo, nuevo, clave=f"{tipo}:reintento:{tid}", en_minutos=30)
        encolar_siguientes(db, resultado.get("siguientes"))
    else:
        db.execute("UPDATE tareas SET resultado=%s WHERE id=%s", (json.dumps(resultado, ensure_ascii=False), tid))
        db.execute("SELECT fallar_tarea(%s, 'temporal', %s)", (tid, mensaje or "falló"))
    print(f"[{dt.datetime.utcnow():%H:%M}] tarea {tid} {tipo}: {'ok' if ok else 'falló'}", flush=True)
    from trabajador import avisar
    avisar.tarea(tipo, ok, resultado, mensaje, datos or {})
    return True


def programar(db, ahora=None):
    ahora = ahora or dt.datetime.utcnow()
    for tipo, h, m in PROGRAMADAS if activa() else []:
        if (ahora.hour, ahora.minute) >= (h, m):
            extra = "" if (tipo, h) in PRIMERA else f":{h:02d}"  # misma clave de siempre para la 1.ª vuelta del día
            encolar(db, tipo, clave=f"{tipo}:diario:{ahora:%Y-%m-%d}{extra}")
    for tipo, cada in [x for x in PERIODICAS if permitidos([x[0]])]:
        encolar(db, tipo, clave=f"{tipo}:{int(ahora.timestamp()) // (cada * 60)}")


def proximo_horario(ocupados, ahora=None, margen_min=10):
    """Minutos hasta el próximo horario de publicación libre (hora de Bogotá = UTC-5)."""
    ahora = ahora or dt.datetime.utcnow()
    base = (ahora - dt.timedelta(hours=5)).replace(minute=0, second=0, microsecond=0)
    for d in range(0, 30):
        for h in HORARIOS_BOGOTA:
            t = base.replace(hour=h) + dt.timedelta(days=d)
            utc = t + dt.timedelta(hours=5)
            if utc >= ahora + dt.timedelta(minutes=margen_min) and utc.strftime("%Y-%m-%d %H") not in ocupados:
                return max(0, int((utc - ahora).total_seconds() // 60))
    return 24 * 60


def encolar_siguientes(db, siguientes):
    """Un paso de la cadena pide el siguiente (resultado.json → "siguientes")."""
    for x in siguientes or []:
        tipo, en = x.get("tipo"), int(x.get("en_minutos") or 0)
        if tipo not in TIPOS:
            continue
        if x.get("en_horario"):
            ocupados = {r[0] for r in db.execute(
                "SELECT to_char(proximo_intento AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24') FROM tareas "
                "WHERE tipo = %s AND estado IN ('pendiente', 'en_espera')", (tipo,)).fetchall()}
            en = proximo_horario(ocupados)
        encolar(db, tipo, x.get("datos") or {}, x.get("clave"), en)


def limpiar_tipos_viejos(db):
    """15-dic (Luis: "elimina el sistema viejo, se me gastan los créditos"): las tareas pendientes de tipos que ya no
    existen (búsqueda vieja, radar, cadena vieja) se cierran al arrancar para que nunca vuelvan a correr."""
    r = db.execute("UPDATE tareas SET estado = 'muerta', tomada_por = NULL, tomada_hasta = NULL "
                   "WHERE estado IN ('pendiente', 'en_espera', 'en_curso', 'error') AND NOT (tipo = ANY(%s)) RETURNING id",
                   (list(TIPOS),)).fetchall()
    # y las validaciones que dejó en cola la búsqueda vieja
    r2 = db.execute("UPDATE tareas SET estado = 'muerta' WHERE tipo = 'validar_links' AND datos->>'origen' = 'descubrir' "
                    "AND estado IN ('pendiente', 'en_espera', 'error') RETURNING id").fetchall()
    if r or r2:
        print(f"{len(r) + len(r2)} tarea(s) del sistema viejo cerradas", flush=True)
    return len(r) + len(r2)


def recuperar_huerfanas(db):
    """Al arrancar: las tareas que un trabajador anterior dejó "en curso" (se reinició el contenedor, por ejemplo
    al actualizar) vuelven a la cola de una vez, sin esperar a que venza su plazo y sin contar como intento fallido.
    Hay un solo trabajador y esto corre cuando recién arranca, así que TODO lo "en curso" está huérfano,
    también lo que quedó con su mismo nombre (15-dic: si el contenedor se reinicia sin recrearse, el nombre no cambia
    y la búsqueda de la semana quedaba "en curso" sin que nadie la corriera)."""
    r = db.execute("UPDATE tareas SET estado = 'pendiente', proximo_intento = now(), intentos = greatest(intentos - 1, 0), "
                   "tomada_por = NULL, tomada_hasta = NULL WHERE estado = 'en_curso' "
                   "RETURNING id, tipo").fetchall()
    for tid, tipo in r:
        print(f"tarea {tid} {tipo}: retomada después de un reinicio", flush=True)
    return len(r)


def bucle():
    recuperadas = False
    while True:
        try:
            with conectar() as db:
                if not recuperadas:
                    limpiar_tipos_viejos(db)
                    recuperar_huerfanas(db)
                    recuperadas = True
                while True:
                    programar(db)
                    if not una_vuelta(db):
                        time.sleep(15)
        except Exception as e:  # base caída o reinicio: esperar y volver a conectar
            print("error de conexión:", e, flush=True)
            time.sleep(30)


if __name__ == "__main__":
    if os.environ.get("COLA_API", "1") == "1":
        import uvicorn
        from trabajador.api import crear_app
        threading.Thread(target=bucle, daemon=True).start()
        uvicorn.run(crear_app(conectar, os.environ["COLA_CLAVE"]), host="0.0.0.0", port=8200, log_level="warning")
    else:
        bucle()
