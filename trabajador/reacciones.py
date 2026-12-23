"""SI PASA ESTO, HAZ ESTO (23-dic, Luis: "un flujo como: si pasa esto, entonces que haga esto… la inteligencia la colocamos nosotros
bajo la lógica de sus procesos").

Cada problema conocido de la búsqueda tiene su salida, en orden, y queda anotado qué pasó, qué hizo y si sirvió. Lo que se repite sin
arreglo se le avisa a Luis una vez, con el dato concreto.

Dos clases de reglas, y no se mezclan:
- FIJAS: las que cuidan a la clienta y el dinero. Ninguna reacción las toca: producto, video y proveedor exactamente iguales; 3 videos
  ganadores; 20 USD de ganancia; China en 7 días o menos; nota 70; calidad 7.
- AJUSTABLES: por dónde buscar, en qué orden, cuántos vendedores mirar, cuándo reintentar. Esas sí se mueven solas según los resultados.

Principio: NO PODER MIRAR no es lo mismo que NO SERVIR. Lo que no se pudo revisar se reintenta; solo se descarta lo que se vio y no sirve.
"""
import datetime as dt
import json

SQL = """CREATE TABLE IF NOT EXISTS bm.reacciones (
  id bigserial PRIMARY KEY, regla text NOT NULL, detalle text, sirvio boolean, creado timestamptz NOT NULL DEFAULT now())"""

# clave: (si pasa esto, hace esto)
REGLAS = {
    "no_contesta": ("AliExpress deja de contestar unos segundos", "Insiste hasta 5 veces con pausas; nunca lo cuenta como «sin stock»"),
    "segunda_puerta": ("Lo más vendido de TikTok no siempre tiene proveedor", "Busca también al revés: parte de lo que ya está en bodegas de EE. UU. y le busca los videos"),
    "cambio_de_rumbo": ("De los primeros 18 productos ninguno valida y 3 de cada 4 no tienen proveedor", "No termina esa lista: arranca otra que parte de proveedores que ya cumplen"),
    "sin_eeuu": ("El producto existe, pero nadie lo tiene en EE. UU. y desde China tarda más de 7 días",
                 "Vuelve a buscar solo en bodegas de EE. UU. con el nombre que le ponen los vendedores"),
    "pocos_vendedores": ("Los primeros vendedores no tienen stock o salen caros", "Mira a los siguientes 12 vendedores, del más barato al más caro"),
    "video_manda": ("Hay videos ganadores, pero muestran otro modelo o color", "Recorta el producto del video y busca al proveedor que tiene exactamente ese"),
    "faltan_videos": ("Hay menos de 6 videos ganadores", "Los busca en otras tiendas que venden lo mismo y en la búsqueda de TikTok"),
    "no_se_pudo_mirar": ("La IA, el audio o el proveedor no contestó", "No lo descarta: lo deja pendiente y lo revisa otra vez, hasta 3 veces"),
    "casi": ("Se quedó en 1 o 2 videos ganadores", "Lo vuelve a mirar en 7 días, porque salen videos nuevos"),
    "sin_cupo_cj": ("Se acabó el cupo diario de consultas de CJ", "Guarda una reserva para el stock de la tienda, deja los productos pendientes y vuelve cada 2 horas hasta que se renueve"),
    "sin_ia": ("Se acabó el cupo gratis de la IA", "Para y sigue sola cuando Google renueva el cupo, a las 3 a. m. de Colombia"),
    "proveedores_caidos": ("AliExpress y CJ no responden", "Para y reintenta en 30 minutos"),
    "medicion_danada": ("No se pueden leer los números de los videos", "Para antes de descartar productos buenos, reintenta en 3 horas y avisa"),
    "falta_proveedor": ("Casi todo se cae en el proveedor", "La siguiente corrida busca productos de más precio y fáciles de enviar"),
    "falta_video": ("Hay proveedor, pero casi todo se cae en los videos", "La siguiente corrida empieza por los productos más vendidos de las búsquedas que sí dieron ganadores"),
    "se_repite": ("La misma falla paró la búsqueda 3 veces en un día", "Avisa a Luis con el dato exacto para mostrárselo a Claude"),
}
CUPO_IA_UTC = 8          # el cupo gratis de Google se renueva a medianoche del Pacífico (8:00 UTC en invierno)


def anotar(db, regla, detalle="", sirvio=None):
    """Nunca frena el trabajo: si no se puede anotar, sigue."""
    try:
        db.execute(SQL)
        db.execute("INSERT INTO bm.reacciones (regla, detalle, sirvio) VALUES (%s,%s,%s)", (regla, str(detalle)[:300], sirvio))
    except Exception as e:
        print("reacciones:", str(e)[:120], flush=True)


def clase_de_falla(motivo):
    m = str(motivo or "")
    if "cupo de CJ" in m:
        return "sin_cupo_cj"
    if "IA" in m:
        return "sin_ia"
    if "proveedores no responden" in m:
        return "proveedores_caidos"
    return "medicion_danada"


def cuando_volver(motivo, desde):
    """Hora desde la que se puede volver a buscar después de una falla."""
    c = clase_de_falla(motivo)
    if c == "sin_ia":
        t = desde.astimezone(dt.timezone.utc).replace(hour=CUPO_IA_UTC, minute=5, second=0, microsecond=0)
        return t if t > desde else t + dt.timedelta(days=1)
    return desde + {"proveedores_caidos": dt.timedelta(minutes=30), "sin_cupo_cj": dt.timedelta(hours=2)}.get(c, dt.timedelta(hours=3))


def repetida(db, motivo, enviar, veces=3):
    """Avisa una sola vez al día si la misma falla ya paró la búsqueda `veces` veces."""
    c = clase_de_falla(motivo)
    if c in ("sin_cupo_cj", "sin_ia"):  # esperar un cupo no es una falla que haya que mostrarle a nadie
        return False
    n = db.execute("SELECT count(*) FROM bm.reacciones WHERE regla=%s AND creado > now() - interval '24 hours'", (c,)).fetchone()[0]
    if n < veces or db.execute("SELECT 1 FROM bm.reacciones WHERE regla='se_repite' AND detalle LIKE %s AND creado > now() - interval '24 hours'", (c + "%",)).fetchone():
        return False
    anotar(db, "se_repite", f"{c}: {motivo}")
    enviar(f"🆘 La búsqueda se ha parado {n} veces hoy por lo mismo: {motivo}.\nYa hice lo que sé hacer ({REGLAS[c][1].lower()}) y no alcanzó. Muéstrale este mensaje a Claude.")
    return True


def ajustes(resumenes):
    """Qué cambiar en la próxima corrida según dónde se cayeron los productos de la última. Solo mueve lo AJUSTABLE.
    resumenes: [{paso: cuántos}] de las últimas corridas, la más reciente primero."""
    out = {"precio_min": 11.0, "primero": "", "regla": ""}
    if not resumenes:
        return out
    r = resumenes[0]
    total, validos = sum(r.values()), r.get("valido", 0)
    if total < 15 or validos >= 0.15 * total:  # con pocos datos, o si va bien, no se toca nada
        return out
    if r.get("proveedor", 0) + r.get("cuentas", 0) >= 0.6 * total:
        seguidas = 0
        for x in resumenes:
            if x.get("proveedor", 0) + x.get("cuentas", 0) < 0.6 * max(1, sum(x.values())):
                break
            seguidas += 1
        return {**out, "precio_min": min(25.0, 11.0 + 5 * seguidas), "regla": "falta_proveedor"}
    if r.get("videos", 0) >= 0.5 * total:
        return {**out, "primero": "videos", "regla": "falta_video"}
    return out


def pagina(db, e):
    """Panel: las reglas, cuántas veces actuó cada una esta semana y cuántas sirvió."""
    try:
        db.execute(SQL)
        n = {r: (a, b or 0) for r, a, b in db.execute("SELECT regla, count(*), count(*) FILTER (WHERE sirvio) FROM bm.reacciones "
                                                      "WHERE creado > now() - interval '7 days' GROUP BY 1").fetchall()}
        ult = db.execute("SELECT regla, detalle, sirvio, to_char(creado AT TIME ZONE 'America/Bogota', 'DD/MM HH24:MI') FROM bm.reacciones ORDER BY id DESC LIMIT 12").fetchall()
    except Exception:
        return ""
    filas = "".join(f"<tr><td>{e(si)}</td><td>{e(hace)}</td><td>{n.get(k, (0, 0))[0]}</td><td>{n.get(k, (0, 0))[1]}</td></tr>" for k, (si, hace) in REGLAS.items())
    hechos = "".join(f"<li>{e(f)} · {e(REGLAS.get(r, (r, ''))[0])}{': ' + e(d) if d else ''} {'✅' if s else '➖' if s is False else ''}</li>" for r, d, s, f in ult)
    return ("<div class=c><h3>🛠 Si pasa esto, hace esto</h3><p>Lo que resuelve solo. Las reglas que cuidan a la clienta y tu ganancia nunca las cambia.</p>"
            f"<table><tr><td><b>Si pasa esto</b></td><td><b>Hace esto</b></td><td><b>Veces (7 días)</b></td><td><b>Sirvió</b></td></tr>{filas}</table>"
            + (f"<p><b>Últimas</b></p><ul>{hechos}</ul>" if hechos else "") + "</div>")


def resumen_de(xs):
    out = {}
    for x in xs:
        k = "valido" if x.get("valido") else x.get("paso") or "error"
        out[k] = out.get(k, 0) + 1
    return out


def cargar(d):
    return d if isinstance(d, (dict, list)) else json.loads(d)
