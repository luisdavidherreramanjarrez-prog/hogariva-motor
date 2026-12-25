"""El especialista en cruces (24-dic, Luis: "un sistema inteligente que vaya encontrando cruces, hasta ciertos cruces se detiene y guarda
esos cruces… que no sean el mismo; lo que pueda cambiar es el mismo producto pero cruzado con otro video").

Un álbum con memoria, de dos lados, que crece cada día:
Todo trabaja encima de las condiciones de Luis: envío de 7 días o menos y videos con buenos números. Lo que no cumple no entra ni cuenta.
  A. bm.album_cj: productos de CJ en bodega de EE. UU. con 100 unidades o más, cada uno con la huella de su foto.
  B. bm.album_tt: videos virales que pueden llegar a la nota de ganador y publicaciones de TikTok, con la huella de su portada (y de 2 cuadros si la portada no muestra el producto).
  C. bm.cruces: cada pareja (producto, video) se mira UNA sola vez y se guarda: igual, probable o no.
Lo nuevo de un lado se compara con TODO lo que ya hay del otro, así que no importa cuál apareció primero. Con META_CRUCES productos listos se
detiene y los guarda; cuando la búsqueda los usa, sigue. Un producto ya aprobado que aparece en otro video suma ese video a la fila.
Esto solo PROPONE parejas: el proveedor, la nota de los videos y el juez estricto de busqueda_exacta deciden después.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

META_CRUCES = int(os.environ.get("CRUCES_META", "30"))      # productos con cruce esperando: con esto se detiene
CREDITOS_DIA = int(os.environ.get("CRUCES_CREDITOS_DIA", "500"))   # 24-dic: quedaban 23.292 y el día que más se gastó fueron 98: lo que falta es material, no créditos
CREDITOS_MIN = 300
DIRECTO_DIA = int(os.environ.get("CRUCES_DIRECTO_DIA", "2000"))   # productos de CJ que se buscan uno por uno en TikTok Shop al día (1 crédito cada uno)
MIRADAS = 120             # preguntas a la IA por vuelta, de POR_PREGUNTA parejas cada una
MIRADAS_DIA_BOLSA = 700   # con la bolsa de pago encendida
POR_PREGUNTA = 8          # medido el 24-dic: 38 parejas en 5 preguntas, 31 aciertos y ningún falso igual
CANDIDATOS = 5            # productos de CJ que se comparan con cada video: los que más se parecen
MIRADAS_DIA = int(os.environ.get("CRUCES_MIRADAS_DIA", "300"))   # el reparto completo está en motor/presupuesto.py
PAGINAS_TIPO = 25         # todo lo que CJ tenga del tipo: se sigue hasta que una página venga vacía (24-dic, antes paraba en 5)
REPETIR_DIAS = 3          # cada cuánto se vuelven a traer los videos de un tipo
MINUTOS = 32
SE_PARECE = {"p": 0.72, "v": 0.57}
DUDAS = 90                # parejas dudosas que se miran otra vez por vuelta, de a una y en grande
MIN_LOTE, LOTE = 3, 40
HILOS = 6                 # preguntas a la vez cuando contesta la IA de pago (la gratis tiene tope por minuto: de a una)
CANDADO_LLENAR = 771227   # traer material corre aparte: antes gastaba 8 minutos de cada vuelta con 1.500 fotos esperando
CANDADO = 771226   # uno propio: con el del juez de videos (771224) se frenaban entre los dos

SQL = """
CREATE TABLE IF NOT EXISTS bm.album_cj (id text PRIMARY KEY, tipo text, img text, pais text, costo real, datos jsonb NOT NULL, vec real[],
  estado text NOT NULL DEFAULT '', envio boolean, dias text, enviado timestamptz, creado timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE IF NOT EXISTS bm.album_tt (id text PRIMARY KEY, clase text NOT NULL, tipo text, url text, vistas bigint, datos jsonb NOT NULL, foto bytea, vecs real[],
  mirado timestamptz, cuadros boolean NOT NULL DEFAULT false, creado timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE IF NOT EXISTS bm.album_avance (tipo text, lado text, pagina int NOT NULL DEFAULT 0, fin boolean NOT NULL DEFAULT false, creditos int NOT NULL DEFAULT 0,
  visto timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY (tipo, lado));
ALTER TABLE bm.album_cj ADD COLUMN IF NOT EXISTS vueltas int NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS bm.cruces (cj text, tt text, igual text NOT NULL, parecido real, creado timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY (cj, tt));
"""
PROMPT = """Each image is one numbered PAIR. Left: a TikTok Shop photo or a video frame. Right: a supplier's catalog photo.
For each pair decide if BOTH sides show exactly the same product model: same shape, same design, same parts, same number of tiers or pieces.
Different angle, background, light or color is fine. A similar product that does the same job but looks different is NOT the same.
If the left side does not clearly show a product, it is NOT the same.
Answer ONLY JSON: {"same": [pair numbers], "unsure": [pair numbers]}"""

PROMPT_DUDA = """The image is PAIR 1. Left: a TikTok Shop photo or a video frame. Right: a supplier's catalog photo. A first look was not sure they are the same.
Look carefully: silhouette, parts, number of tiers or pieces, pattern or print, closures, edges, material. Different angle, light, background or a plain
color change is fine; a different print, pattern, shape or number of parts is NOT the same. If you cannot tell, it is NOT the same.
Answer ONLY JSON: {"same": [1]} if both sides are exactly the same product model, otherwise {"same": []}"""


def _j(x):
    return x if isinstance(x, (dict, list)) else json.loads(x)


def tipos():
    from trabajador import busqueda_exacta as be
    return list(dict.fromkeys(be.CONSULTAS_MAS + be.CONSULTAS_35 + be.CONSULTAS_CERCA))


# ---------- lado A: productos de CJ ----------
def llenar_cj(db, hasta, catalogo=None, huellas=None, bajar=None, libres=None):
    """Una página de CJ por tipo y vuelta (60 puntos traen 40 productos). Cuántos productos nuevos entraron."""
    import clip_memoria
    import ia
    import radar
    from concurrent.futures import ThreadPoolExecutor
    from trabajador import proveedores
    if catalogo is None:
        tok = radar.cj_token()
        catalogo = lambda q, pag: proveedores.catalogo([q], tok, cj_get=radar.cj_get, pagina={q: pag}, paises=("US",))
    db.execute("UPDATE bm.album_avance SET fin=false WHERE lado='cj' AND fin AND pagina=5")   # los que pararon en el tope viejo siguen
    av = {t: (p, f) for t, p, f in db.execute("SELECT tipo, pagina, fin FROM bm.album_avance WHERE lado='cj'").fetchall()}
    nuevos = 0
    for q in sorted((t for t in tipos() if not av.get(t, (0, False))[1]), key=lambda t: av.get(t, (0, False))[0]):
        quedan = (libres or radar.cj_libres)()
        if time.time() > hasta or quedan is not None and quedan < 12_000:   # lo demás es para comprobar proveedores
            break
        pag = av.get(q, (0, False))[0] + 1
        ps = catalogo(q, pag)
        ya = {r[0] for r in db.execute("SELECT id FROM bm.album_cj WHERE id = ANY(%s)", ([p["id"] for p in ps],)).fetchall()}
        otros = [p for p in ps if p["id"] not in ya]
        with ThreadPoolExecutor(8) as ex:
            fotos = list(ex.map(lambda p: (bajar or ia.bajar_imagen)(p["img"]), otros))
        con = [(p, b) for p, b in zip(otros, fotos) if b]
        vs = (huellas or clip_memoria.huellas)([b for _, b in con]) if con else []
        if vs is None:
            print("cruces: el comparador de fotos no contesta", flush=True)
            break
        for (p, _), v in zip(con, vs):
            if v:
                nuevos += 1
                db.execute("INSERT INTO bm.album_cj (id, tipo, img, pais, costo, datos, vec) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                           (p["id"], q, p["img"], p["fijo"].get("pais"), p["fijo"].get("costo_lista"), json.dumps(p, ensure_ascii=False, default=str), v))
        db.execute("INSERT INTO bm.album_avance (tipo, lado, pagina, fin) VALUES (%s,'cj',%s,%s) ON CONFLICT (tipo, lado) DO UPDATE SET pagina=EXCLUDED.pagina, fin=EXCLUDED.fin, visto=clock_timestamp()",
                   (q, pag, not ps or pag >= PAGINAS_TIPO))
    return nuevos


def puede_ganar(v):
    """Regla de Luis (24-dic): el álbum trabaja ENCIMA de los parámetros. Un video entra solo si, con lo que ya se sabe gratis (vistas,
    compartidos, fecha), todavía puede llegar a la nota de ganador; lo que falta por medir se supone perfecto."""
    from trabajador import nota_video as nv
    m = {"vistas": v.get("play_count") or 0, "compartidos": v.get("share_count"), "seguidores": 100, "guardados": 10**9, "duracion": 15, "hd": True,
         "dias": round((time.time() - v["create_time"]) / 86400) if v.get("create_time") else None}
    return not nv.piso(m) and nv.techo(m) >= nv.GANADOR


def comprobar_envio(db, hasta, llega=None, maximo=60):
    """Llega en 7 días o menos, o su cruce no cuenta. Se pregunta a CJ solo por los que ya tienen pareja (40 puntos cada uno)."""
    import radar
    n = 0
    for (cj,) in db.execute("SELECT id FROM bm.album_cj c WHERE envio IS NULL AND estado='' AND EXISTS (SELECT 1 FROM bm.cruces x WHERE x.cj=c.id AND x.igual<>'no') LIMIT %s", (maximo,)).fetchall():
        if time.time() > hasta or llega is None and radar.cj_sin_cupo():
            break
        dias = (llega or _dias_de)(cj.split(":", 1)[1])
        if dias is None:
            continue   # CJ no contestó: se pregunta en la otra vuelta
        n += 1
        db.execute("UPDATE bm.album_cj SET envio=%s, dias=%s WHERE id=%s", (bool(dias) and _max(dias) <= 7, dias, cj))
    return n


def _max(dias):
    from trabajador import ensayo_usa as eu
    return eu._dias_max(dias)


def _dias_de(pid):
    """"3-5": el envío más rápido de CJ dentro de EE. UU. "" si no envía; None si no se supo."""
    import radar
    tok = radar.cj_token()
    vs = ((radar.cj_get(tok, "/product/query", pid=pid) or {}).get("data") or {}).get("variants") or []
    if not vs:
        return None
    d = (radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US", "endCountryCode": "US", "products": [{"quantity": 1, "vid": vs[0].get("vid")}]}) or {}).get("data")
    if d is None:
        return None
    return min((str(m["logisticAging"]) for m in d if m.get("logisticAging")), key=_max, default="")


# ---------- lado B: videos y publicaciones de TikTok ----------
def tipo_que_toca(db):
    """Un tipo con productos en el álbum. Primero los que nunca se han traído; luego, donde más cruces han salido."""
    r = db.execute("SELECT c.tipo FROM (SELECT tipo, count(*) n FROM bm.album_cj GROUP BY 1) c LEFT JOIN bm.album_avance a ON a.tipo=c.tipo AND a.lado='tt' "
                   "LEFT JOIN (SELECT t.tipo, count(DISTINCT x.cj) k FROM bm.cruces x JOIN bm.album_tt t ON t.id=x.tt WHERE x.igual<>'no' GROUP BY 1) k ON k.tipo=c.tipo "
                   "WHERE c.n >= 4 AND (a.visto IS NULL OR a.visto < now() - make_interval(days => %s)) ORDER BY a.visto IS NOT NULL, coalesce(k.k, 0) DESC, c.n DESC LIMIT 1", (REPETIR_DIAS,)).fetchone()
    return r[0] if r else None


def creditos_hoy(db):
    return db.execute("SELECT coalesce(sum(creditos), 0) FROM bm.album_avance WHERE lado IN ('tt', 'pub') AND visto > now() - interval '24 hours'").fetchone()[0]


def llenar_tt(db, hasta, traer=None, huellas=None, bajar=None):
    import clip_memoria
    import ia
    from concurrent.futures import ThreadPoolExecutor
    from trabajador import por_tipo, video_del_producto as vdp
    nuevos = 0
    while time.time() < hasta and creditos_hoy(db) < CREDITOS_DIA:
        quedan = vdp.DETALLE.get("créditos que quedan")
        q = tipo_que_toca(db)
        if not q or quedan is not None and quedan < CREDITOS_MIN:
            break
        antes = vdp.DETALLE.get("créditos usados", 0)
        pubs, vids = (traer or por_tipo.traer)(q)
        vids = [v for v in vids if puede_ganar(v)]
        gasto = vdp.DETALLE.get("créditos usados", 0) - antes if traer is None else 4
        cosas = [("p", f"p:{x['id']}", x["url"], x["img"], x.get("vendidos") or 0, x) for x in pubs] + \
                [("v", f"v:{x.get('id') or x.get('video_id') or x['url']}", x["url"], x.get("cover"), x["play_count"], x) for x in vids]
        ya = {r[0] for r in db.execute("SELECT id FROM bm.album_tt WHERE id = ANY(%s)", ([c[1] for c in cosas],)).fetchall()}
        cosas = [c for c in cosas if c[1] not in ya]
        with ThreadPoolExecutor(8) as ex:
            fotos = list(ex.map(lambda c: (bajar or ia.bajar_imagen)(c[3]) if c[3] else None, cosas))
        con = [(c, b) for c, b in zip(cosas, fotos) if b]
        vs = (huellas or clip_memoria.huellas)([b for _, b in con]) if con else []
        for ((clase, i, url, _, n, x), b), v in zip(con, vs or []):
            if v:   # la foto se guarda: las portadas de TikTok se vencen
                nuevos += 1
                db.execute("INSERT INTO bm.album_tt (id, clase, tipo, url, vistas, datos, foto, vecs) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                           (i, clase, q, url, n, json.dumps(x, ensure_ascii=False, default=str), clip_memoria.chica(b, 512), v))
        db.execute("INSERT INTO bm.album_avance (tipo, lado, creditos) VALUES (%s,'tt',%s) ON CONFLICT (tipo, lado) DO UPDATE SET creditos=EXCLUDED.creditos, visto=clock_timestamp()", (q, gasto))
        if vs is None or traer is None and not pubs and not vids:
            break   # algo no contesta: no seguir gastando
    return nuevos


def frase_directa(titulo):
    """El título de CJ sin relleno: lo que va antes de la primera coma o guion, 8 palabras como mucho."""
    import re
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", str(titulo or ""))
    partes = [x.strip() for x in re.split(r"[,;:|]| - | – ", t) if x.strip()]
    t = partes[0] if partes and len(partes[0].split()) >= 3 else " ".join(partes[:2])
    return " ".join(re.sub(r"[^\w\s&'/.-]", " ", t).split()[:8])


def directo(db, hasta, buscar=None, huellas=None, bajar=None):
    """El camino corto (24-dic, Luis: "que busque directamente"): cada producto de CJ se busca por su nombre en TikTok Shop. Allá la publicación ya trae
    sus videos, así que si la foto es del mismo producto, los videos también. Solo se guardan las publicaciones que se parecen a ESE producto y venden.
    (productos buscados, publicaciones guardadas)."""
    import clip_memoria
    import ia
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    from trabajador import video_del_producto as vdp
    n = entran = 0
    libres = DIRECTO_DIA - db.execute("SELECT count(*) FROM bm.album_avance WHERE lado='dir' AND visto > now() - interval '24 hours'").fetchone()[0]
    filas = db.execute("SELECT c.id, c.datos->>'titulo', c.vec FROM bm.album_cj c WHERE c.estado='' AND c.vec IS NOT NULL AND c.envio IS NOT FALSE "
                       "AND NOT EXISTS (SELECT 1 FROM bm.album_avance a WHERE a.lado='dir' AND a.tipo=c.id) "
                       "ORDER BY coalesce(c.costo, 99) > 25, coalesce((c.datos->'fijo'->>'tiendas')::int, 0) DESC, c.id LIMIT %s", (max(0, libres),)).fetchall()
    vistas = set()
    for cj, titulo, vec in filas:
        quedan = vdp.DETALLE.get("créditos que quedan")
        if time.time() > hasta or quedan is not None and quedan < CREDITOS_MIN:
            break
        q = frase_directa(titulo)
        pubs = []
        if q.lower() not in vistas and len(q.split()) >= 2:   # dos vendedores con el mismo nombre: una sola búsqueda
            vistas.add(q.lower())
            try:
                pubs = (buscar or vdp.shop_buscar)(q, "US")
            except Exception as e:
                print("directo:", str(e)[:120], flush=True)
                break
        n += 1
        pubs = [x for x in pubs if (x.get("vendidos") or 0) >= 200]
        ya = {i for (i,) in db.execute("SELECT id FROM bm.album_tt WHERE id = ANY(%s)", ([f"p:{x['id']}" for x in pubs],)).fetchall()}
        pubs = [x for x in pubs if f"p:{x['id']}" not in ya]
        if pubs:
            with ThreadPoolExecutor(8) as ex:
                fotos = list(ex.map(lambda x: (bajar or ia.bajar_imagen)(x["img"]), pubs))
            con = [(x, b) for x, b in zip(pubs, fotos) if b]
            vs = (huellas or clip_memoria.huellas)([b for _, b in con]) if con else []
            if vs is None:
                break
            for (x, b), v in zip(con, vs):
                if v and float(np.dot(np.array(v, dtype=np.float32), np.array(vec, dtype=np.float32))) >= SE_PARECE["p"]:
                    entran += 1
                    db.execute("INSERT INTO bm.album_tt (id, clase, tipo, url, vistas, datos, foto, vecs) VALUES (%s,'p',%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                               (f"p:{x['id']}", q, x["url"], x.get("vendidos") or 0, json.dumps(x, ensure_ascii=False, default=str), clip_memoria.chica(b, 512), v))
        db.execute("INSERT INTO bm.album_avance (tipo, lado, creditos) VALUES (%s,'dir',1) ON CONFLICT DO NOTHING", (cj,))
    return n, entran


def rescatar(db, maximo=80):
    """Una sola vez (24-dic): los productos de CJ de corridas anteriores que cayeron teniendo videos buenos, porque antes se pedían 2 o 3, o calidad 7 aun
    con más de un millón de vistas. Entran al álbum con esos videos y vuelven al examen."""
    from trabajador import ensayo_usa as eu, nota_video as nv
    if not db.execute("INSERT INTO bm.album_avance (tipo, lado) VALUES ('rescate-24dic', 'nota') ON CONFLICT DO NOTHING RETURNING 1").fetchone():
        return 0
    hall = {}
    for (v,) in db.execute("SELECT DISTINCT version FROM bm.ensayo_shop WHERE version LIKE 'x202612%%' AND clave='__productos__'").fetchall():
        d = {c: _j(x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s", (v,)).fetchall()}
        for p in d["__productos__"]:
            x = d.get(p.get("nombre")) or {}
            if (p.get("fijo") or {}).get("fuente") != "CJ" or x.get("valido") or not isinstance(x, dict):
                continue
            for z in x.get("videos") or []:
                m, vistas, motivo = z.get("medidas") or {}, z.get("vistas") or 0, str(z.get("motivo") or "")
                calidad = motivo.startswith("calidad visual") and (m.get("calidad_visual") or 0) >= nv.piso_calidad(vistas)
                if vistas >= nv.PISO_VISTAS and z.get("igual") != "no" and z.get("url") and (z.get("ganador") or not motivo or calidad or motivo.startswith((eu.A_MEDIAS, "no se pudo"))):
                    hall.setdefault(str(p["id"]), (p, {}))[1][z["url"]] = z
    n = 0
    for cj, (p, vs) in sorted(hall.items(), key=lambda h: (-max(z.get("igual") == "si" for z in h[1][1].values()), -max(z.get("vistas") or 0 for z in h[1][1].values())))[:maximo]:
        f = p["fijo"]
        db.execute("INSERT INTO bm.album_cj (id, tipo, img, pais, costo, datos) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                   (cj, p.get("consulta"), p["img"], f.get("pais"), f.get("costo_lista"), json.dumps({k: x for k, x in p.items() if k not in ("ops", "hermanos_tipo", "videos_tipo", "intento")}, ensure_ascii=False, default=str)))
        n += 1
        for u, z in vs.items():
            m = z.get("medidas") or {}
            vid = u.rstrip("/").rsplit("/", 1)[-1]
            dato = {"id": vid, "video_id": vid, "url": u, "play_count": z.get("vistas") or 0, "share_count": m.get("compartidos"), "title": z.get("texto") or "", "author": {"unique_id": z.get("autor") or ""},
                    "create_time": int(time.time() - m["dias"] * 86400) if m.get("dias") is not None else 0}
            db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos, mirado, cuadros) VALUES (%s,'v',%s,%s,%s,clock_timestamp(),true) ON CONFLICT DO NOTHING",
                       (f"v:{vid}", u, dato["play_count"], json.dumps(dato, ensure_ascii=False)))
            db.execute("INSERT INTO bm.cruces (cj, tt, igual) VALUES (%s,%s,'igual') ON CONFLICT (cj, tt) DO UPDATE SET igual='igual', creado=clock_timestamp()", (cj, f"v:{vid}"))
    return n


def mas_cuadros(db, hasta, maximo=15, cuadros=None, huellas=None):
    """Videos cuya portada no cruzó con nada (muchas ponen la cara): 2 cuadros del video. Gratis."""
    import clip_memoria
    import ojos
    from trabajador import simulacro
    n = 0
    for i, url in db.execute("SELECT t.id, t.url FROM bm.album_tt t WHERE clase='v' AND NOT cuadros AND mirado IS NOT NULL AND NOT EXISTS "
                             "(SELECT 1 FROM bm.cruces x WHERE x.tt=t.id AND x.igual<>'no') ORDER BY vistas DESC LIMIT %s", (maximo,)).fetchall():
        if time.time() > hasta:
            break
        try:
            fs = cuadros(url) if cuadros else ojos.frames(simulacro._mp4(url))
            simulacro.MP4S.clear()
        except Exception as e:
            print("cuadros:", str(e)[:100], flush=True)
            fs = []
        fs = [fs[len(fs) // 3], fs[2 * len(fs) // 3]] if len(fs) >= 3 else fs
        vs = [v for v in ((huellas or clip_memoria.huellas)(fs) or []) if v] if fs else []
        if vs:
            n += 1
            db.execute("UPDATE bm.album_tt SET cuadros=true, mirado=NULL, foto=%s, vecs=%s WHERE id=%s", (clip_memoria.chica(fs[0], 512), sum(vs, []), i))
        else:
            db.execute("UPDATE bm.album_tt SET cuadros=true WHERE id=%s", (i,))
    return n


# ---------- C: los cruces ----------
def _dia_ia():
    """El día de la IA gratis: Google renueva el cupo a medianoche del Pacífico (3 a. m. en Colombia)."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    return f"{dt.datetime.now(ZoneInfo('America/Los_Angeles')):%Y-%m-%d}"


def miradas_hoy(db):
    r = db.execute("SELECT creditos FROM bm.album_avance WHERE lado='ia' AND tipo=%s", (_dia_ia(),)).fetchone()
    return r[0] if r else 0


def cruzar(db, hasta, mismos=None, bajar=None, maximo=MIRADAS, pausa=45):
    """Lo nuevo de cada lado contra todo lo del otro. (miradas, cruces nuevos). Una pareja ya mirada no se vuelve a mirar."""
    import numpy as np
    import ia
    from concurrent.futures import ThreadPoolExecutor
    cj = db.execute("SELECT id, img, vec, extract(epoch FROM creado)::float8 FROM bm.album_cj WHERE estado='' AND vec IS NOT NULL ORDER BY id").fetchall()
    ult = max((c[3] for c in cj), default=0)
    tt = db.execute("SELECT id, clase, vecs, coalesce(extract(epoch FROM mirado)::float8, 0) FROM bm.album_tt WHERE vecs IS NOT NULL AND (clase='v' OR vistas >= 200) AND (mirado IS NULL OR extract(epoch FROM mirado)::float8 < %s)", (ult,)).fetchall()
    if not cj or not tt:
        return 0, 0
    A, creado = np.array([c[2] for c in cj], dtype=np.float32), np.array([c[3] for c in cj])
    pend = []
    for i, clase, vecs, mirado in tt:
        s = (np.array(vecs, dtype=np.float32).reshape(-1, A.shape[1]) @ A.T).max(axis=0)
        s = np.where(creado > mirado, s, 0)   # contra lo que llegó antes ya se comparó
        top = [int(k) for k in np.argsort(-s)[:16] if s[k] >= SE_PARECE[clase]]
        if top:
            pend.append((float(s[top[0]]), i, clase, top, s))
        else:
            db.execute("UPDATE bm.album_tt SET mirado=clock_timestamp() WHERE id=%s", (i,))
    maximo = min(maximo, (MIRADAS_DIA_BOLSA if ia.puede_pagar() else MIRADAS_DIA) - miradas_hoy(db))
    cuenta = {"miradas": 0, "nuevos": 0, "fallas": 0}
    fotos_cj, cola, faltan = {}, [], {}

    def guarda(i, k, igual, s):
        cuenta["nuevos"] += igual != "no"
        db.execute("INSERT INTO bm.cruces (cj, tt, igual, parecido) VALUES (%s,%s,%s,%s) ON CONFLICT (cj, tt) DO UPDATE SET igual=EXCLUDED.igual, parecido=EXCLUDED.parecido, creado=clock_timestamp()",
                   (cj[k][0], i, igual, float(s)))

    def listo(i):
        db.execute("UPDATE bm.album_tt SET mirado=clock_timestamp() WHERE id=%s", (i,))

    def una(grupo):
        for _ in range(3):
            r = (mismos or parejas)([(x[2], x[3]) for x in grupo])
            if r is not None or ia.sin_vista() or time.time() + pausa > hasta:
                return r
            time.sleep(pausa)
        return None

    def preguntar():
        """Las parejas que esperan, de a POR_PREGUNTA (varias preguntas a la vez si paga la bolsa). Lo que la IA no contesta no se guarda: queda para
        después. False = ninguna contestó."""
        n = max(1, min(hilos(), maximo - cuenta["miradas"]))
        grupos = [cola[k:k + POR_PREGUNTA] for k in range(0, min(len(cola), n * POR_PREGUNTA), POR_PREGUNTA)]
        del cola[:sum(len(g) for g in grupos)]
        if len(grupos) == 1:
            rs = [una(grupos[0])]
        else:
            with ThreadPoolExecutor(len(grupos)) as ex:
                rs = list(ex.map(una, grupos))
        for grupo, r in zip(grupos, rs):
            if r is None:
                cola.extend(grupo)
                continue
            cuenta["miradas"] += 1
            db.execute("INSERT INTO bm.album_avance (tipo, lado, creditos) VALUES (%s,'ia',1) ON CONFLICT (tipo, lado) DO UPDATE SET creditos=bm.album_avance.creditos + 1", (_dia_ia(),))
            for n, (i, k, _, _, sk) in enumerate(grupo):
                guarda(i, k, r.get(n, "no"), sk)
                faltan[i] -= 1
                if not faltan[i]:
                    listo(i)
        return any(r is not None for r in rs)
    hilos = lambda: HILOS if ia.buenos_agotados() and ia.puede_pagar() else 1
    vivo = True
    # primero los videos, que ya tienen las vistas; después las publicaciones de tienda, y en cada clase las que más se parecen
    for _, i, clase, top, s in sorted(pend, key=lambda x: (not (x[2] == "p" and x[0] >= 0.85), x[2] != "v", -x[0])):   # una publicación casi idéntica trae todos sus videos: va antes
       
        if cuenta["miradas"] >= maximo or time.time() > hasta or ia.sin_vista():
            break
        ya = {r[0] for r in db.execute("SELECT cj FROM bm.cruces WHERE tt=%s" + ("" if clase == "p" else " AND igual<>'no'"), (i,)).fetchall()}   # con cuadros nuevos sí se mira otra vez
        top = [k for k in top if cj[k][0] not in ya][:CANDIDATOS]
        foto = bytes(db.execute("SELECT foto FROM bm.album_tt WHERE id=%s", (i,)).fetchone()[0])
        sin = [k for k in top if k not in fotos_cj]
        if sin:
            with ThreadPoolExecutor(len(sin)) as ex:
                fotos_cj.update(zip(sin, ex.map(lambda k: (bajar or ia.bajar_imagen)(cj[k][1]), sin)))
        top = [k for k in top if fotos_cj[k]]
        gemela = next((k for k in top if misma_foto(foto, fotos_cj[k])), None)
        if gemela is not None:   # es literalmente la misma foto del fabricante: no hace falta preguntarle a nadie
            guarda(i, gemela, "igual", s[gemela])
            top = []
        if not top:
            listo(i)
            continue
        faltan[i] = len(top)
        cola += [(i, k, foto, fotos_cj[k], s[k]) for k in top]
        while len(cola) >= POR_PREGUNTA * hilos() and vivo and cuenta["miradas"] < maximo:
            vivo = preguntar()
        if not vivo:
            break
    while cola and vivo and cuenta["miradas"] < maximo and time.time() < hasta:
        vivo = preguntar()
    return cuenta["miradas"], cuenta["nuevos"]


def expandir(db, hasta, videos_de=None, maximo=40, huellas=None, bajar=None):
    """Una publicación de tienda igual a un producto de CJ: se traen sus videos (1 crédito) y solo quedan guardados, ya cruzados, los que tienen
    números para ganar. Primero las que más venden. Cuántos videos entraron.
    24-dic, visto a ojo en 8 productos: TikTok Shop llama "relacionados" a videos de OTROS modelos (un escurridor plástico traía videos de uno metálico). Por
    eso el video no hereda el "igual" de la publicación: entra como duda, con su portada, y se compara con la foto de CJ antes de gastar un examen."""
    import clip_memoria
    import ia
    from trabajador import producto_primero as pp, video_del_producto as vdp
    n = 0
    for i, url in db.execute("SELECT t.id, t.url FROM bm.album_tt t WHERE t.clase='p' AND NOT t.cuadros AND EXISTS (SELECT 1 FROM bm.cruces x JOIN bm.album_cj c ON c.id=x.cj "
                             "WHERE x.tt=t.id AND x.igual='igual' AND c.estado='' AND c.envio IS NOT FALSE) ORDER BY t.vistas DESC NULLS LAST LIMIT %s", (maximo,)).fetchall():
        if time.time() > hasta or creditos_hoy(db) >= CREDITOS_DIA:
            break
        vs = (videos_de or vdp.shop_videos)(url, "US")
        db.execute("INSERT INTO bm.album_avance (tipo, lado, creditos) VALUES (%s,'pub',1) ON CONFLICT (tipo, lado) DO UPDATE SET creditos=bm.album_avance.creditos + 1, visto=clock_timestamp()", (_dia_ia(),))
        for v in vs:
            if not puede_ganar({**v, "share_count": v.get("share_count") or None}) or pp.es_negocio(v):   # la tienda no dice los compartidos: se miden en el examen
                continue
            vid = f"v:{v['id']}"
            if db.execute("SELECT 1 FROM bm.album_tt WHERE id=%s", (vid,)).fetchone():
                continue
            foto = (bajar or ia.bajar_imagen)(v["cover"]) if v.get("cover") else None
            hs = (huellas or clip_memoria.huellas)([foto]) if foto else None
            hs = hs[0] if hs else None
            n += 1
            # sin portada: queda como ya mirado y mas_cuadros le saca dos cuadros en la siguiente vuelta
            db.execute("INSERT INTO bm.album_tt (id, clase, url, vistas, datos, foto, vecs, mirado) VALUES (%s,'v',%s,%s,%s,%s,%s, CASE WHEN %s THEN NULL ELSE clock_timestamp() END) ON CONFLICT DO NOTHING",
                       (vid, v["url"], v["play_count"], json.dumps(v, ensure_ascii=False, default=str), clip_memoria.chica(foto, 512) if hs else None, hs, bool(hs)))
            if hs:
                db.execute("INSERT INTO bm.cruces (cj, tt, igual) SELECT cj, %s, 'probable' FROM bm.cruces WHERE tt=%s AND igual='igual' ON CONFLICT DO NOTHING", (vid, i))
        db.execute("UPDATE bm.album_tt SET cuadros=true WHERE id=%s", (i,))
    return n


def soltar(db):
    """Una sola vez (24-dic): vuelven al examen los que se cayeron por algo que ya se corrigió: CJ no entregó los datos, la regla vieja de 2 videos, o el
    silencio de la IA y las tallas contados como "ningún proveedor tiene el mismo"."""
    if not db.execute("INSERT INTO bm.album_avance (tipo, lado) VALUES ('soltados-24dic', 'nota') ON CONFLICT DO NOTHING RETURNING 1").fetchone():
        return 0
    ids = set()
    for (v,) in db.execute("SELECT version FROM bm.ensayo_shop WHERE clave='__album__'").fetchall():
        d = {c: _j(x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s", (v,)).fetchall()}
        for p in d.get("__productos__") or []:
            x = d.get(p["nombre"]) or {}
            motivos = [str(x.get("motivo") or "")] + [str(z.get("motivo") or "") for z in x.get("videos") or []]
            if not x.get("valido") and any("nadie tiene este producto" in m or "hacen falta 2" in m or "no se gastó más" in m or "tiene exactamente el de los videos" in m for m in motivos):
                ids.add(str(p["id"]))
    return len(db.execute("UPDATE bm.album_cj SET enviado=NULL WHERE id = ANY(%s) AND estado='' RETURNING 1", (list(ids),)).fetchall())


def soltar_idioma(db):
    """Una sola vez (24-dic): vuelven los que cayeron por "habla en otro idioma" cuando era solo música."""
    if not db.execute("INSERT INTO bm.album_avance (tipo, lado) VALUES ('idioma-24dic', 'nota') ON CONFLICT DO NOTHING RETURNING 1").fetchone():
        return 0
    ids = set()
    for (v,) in db.execute("SELECT version FROM bm.ensayo_shop WHERE clave='__album__'").fetchall():
        d = {c: _j(x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s", (v,)).fetchall()}
        for p in d.get("__productos__") or []:
            x = d.get(p["nombre"]) or {}
            if not x.get("valido") and any(str(z.get("motivo") or "").startswith("habla en otro idioma") for z in x.get("videos") or []):
                ids.add(str(p["id"]))
    return len(db.execute("UPDATE bm.album_cj SET enviado=NULL WHERE id = ANY(%s) AND estado='' RETURNING 1", (list(ids),)).fetchall())


def aclarar(db, hasta, mirar=None, bajar=None, maximo=DUDAS):
    """Las parejas dudosas se miran otra vez, solas y en grande: quedan en sí o en no. Con dudas llegaban al examen productos que no eran (un mismo video
    salía con ganchos, sábanas y edredones). (miradas, cuántas eran iguales)."""
    import ia
    from concurrent.futures import ThreadPoolExecutor
    n = si = 0
    maximo = min(maximo, (MIRADAS_DIA_BOLSA if ia.puede_pagar() else MIRADAS_DIA) - miradas_hoy(db))
    filas = db.execute("SELECT x.cj, x.tt, c.img, t.foto FROM bm.cruces x JOIN bm.album_cj c ON c.id=x.cj JOIN bm.album_tt t ON t.id=x.tt WHERE x.igual='probable' "
                                        "AND t.foto IS NOT NULL AND c.estado='' AND c.envio IS NOT FALSE ORDER BY t.clase DESC, t.vistas DESC NULLS LAST LIMIT %s", (max(0, maximo),)).fetchall()
    una = mirar or (lambda ps: parejas(ps, PROMPT_DUDA, 640))

    def mira(f):
        otra = (bajar or ia.bajar_imagen)(f[2])
        return una([(bytes(f[3]), otra)]) if otra else False
    while filas and time.time() < hasta and not ia.sin_vista():
        k = HILOS if ia.buenos_agotados() and ia.puede_pagar() else 1
        tanda, filas = filas[:k], filas[k:]
        if len(tanda) == 1:
            rs = [mira(tanda[0])]
        else:
            with ThreadPoolExecutor(len(tanda)) as ex:
                rs = list(ex.map(mira, tanda))
        for (cj, tt, _, _), r in zip(tanda, rs):
            if r is None or r is False:   # sin respuesta o sin foto: la duda sigue
                continue
            n += 1
            si += r.get(0) == "igual"
            db.execute("INSERT INTO bm.album_avance (tipo, lado, creditos) VALUES (%s,'ia',1) ON CONFLICT (tipo, lado) DO UPDATE SET creditos=bm.album_avance.creditos + 1", (_dia_ia(),))
            db.execute("UPDATE bm.cruces SET igual=%s, creado=clock_timestamp() WHERE cj=%s AND tt=%s", ("igual" if r.get(0) == "igual" else "no", cj, tt))
        if all(r is None for r in rs):
            break
    return n, si


def _huella_foto(b):
    """64 bits de la foto: dos copias de la misma imagen, aunque cambien de tamaño o compresión, dan casi los mismos."""
    import io
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(b)).convert("L").resize((9, 8)), dtype=np.int16)
    return a[:, 1:] > a[:, :-1], float(a.std())


def misma_foto(a, b):
    """¿Es la misma foto? Las tiendas de TikTok suelen usar la del fabricante. Una imagen lisa no cuenta."""
    try:
        (x, sx), (y, sy) = _huella_foto(a), _huella_foto(b)
        return sx > 12 and sy > 12 and int((x != y).sum()) <= 3
    except Exception:
        return False


def _pareja(a, b, n, lado=384):
    import io
    from PIL import Image, ImageDraw
    c = Image.new("RGB", (lado * 2 + 12, lado + 40), "white")
    for k, x in enumerate((a, b)):
        im = Image.open(io.BytesIO(x)).convert("RGB")
        im.thumbnail((lado, lado))
        c.paste(im, (k * (lado + 12) + (lado - im.width) // 2, 40 + (lado - im.height) // 2))
    ImageDraw.Draw(c).text((6, 4), f"PAIR {n}", fill="red", font_size=30)
    o = io.BytesIO()
    c.save(o, "JPEG", quality=88)
    return o.getvalue()


def parejas(ps, prompt=PROMPT, lado=384):
    """{índice: 'igual' | 'probable'} de varias parejas en UNA pregunta; None si ninguna IA contestó."""
    import base64
    import ia
    fotos = [_pareja(a, b, n + 1, lado) for n, (a, b) in enumerate(ps)]
    partes = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(f).decode()}} for f in fotos]
    def gratis_y_luego_bolsa():
        if ia.buenos_agotados():
            yield ia.ver_pagando(prompt, fotos)
        for m in ia.turno(ia.GEMINI_VISION):
            yield ia.limpiar_json(ia._gemini(m, partes, timeout=90))
        yield ia.ver_pagando(prompt, fotos)
    for o in gratis_y_luego_bolsa():
        if isinstance(o, dict) and ("same" in o or "unsure" in o):
            num = lambda xs: {int(x) - 1 for x in xs or [] if str(x).strip().isdigit() and 0 < int(x) <= len(ps)}
            return {**{n: "probable" for n in num(o.get("unsure"))}, **{n: "igual" for n in num(o.get("same"))}}
    return None


# ---------- los cruces guardados ----------
# Solo cuenta el cruce que YA tiene un video con vistas (24-dic: 19 de 20 videos del examen tenían menos de 50 mil; venían de publicaciones
# iguales cuyos videos nadie había mirado)
LISTO = ("SELECT x.cj FROM bm.cruces x JOIN bm.album_tt t ON t.id=x.tt JOIN bm.album_cj c ON c.id=x.cj WHERE c.estado='' AND c.envio AND x.igual='igual' GROUP BY x.cj, c.enviado "
         "HAVING count(*) FILTER (WHERE t.clase='v') >= 1 AND (c.enviado IS NULL OR max(x.creado) > c.enviado)")


def cuantos(db):
    return db.execute(f"SELECT count(*) FROM ({LISTO}) z").fetchone()[0]


def cuantos_directos(db):
    """Los listos que además tienen su propia publicación en TikTok Shop. Son los que deciden cuándo parar: 66 del método viejo, casi todos de otro
    modelo, tuvieron detenido el camino directo toda la tarde (24-dic)."""
    return db.execute(f"SELECT count(*) FROM ({LISTO}) z WHERE EXISTS (SELECT 1 FROM bm.cruces x JOIN bm.album_tt t ON t.id=x.tt WHERE x.cj=z.cj AND (t.clase='p' OR t.id LIKE 'v:cj%') AND x.igual='igual')").fetchone()[0]


def _con_que(db, cj):
    fs = db.execute("SELECT t.clase, t.datos, x.igual FROM bm.cruces x JOIN bm.album_tt t ON t.id=x.tt WHERE x.cj=%s AND x.igual<>'no' ORDER BY t.vistas DESC", (cj,)).fetchall()
    return [_j(d) for c, d, i in fs if c == "p" and i == "igual"][:5], [_j(d) for c, d, i in fs if c == "v" and i == "igual"][:15]


def listos(db, filtrar=None, maximo=LOTE):
    """Los productos con cruce para la revisión completa, en el orden de Luis (EE. UU. baratos primero). Quedan marcados: no vuelven hasta que
    aparezca OTRO video u otra publicación del mismo producto."""
    from trabajador import busqueda_exacta as be, ensayo_usa as eu
    ids = [r[0] for r in db.execute(LISTO).fetchall()]
    # 24-dic (Luis: "en TikTok Shop te dicen el producto del video"): primero los que tienen SU publicación en TikTok Shop; sus videos son de ese producto.
    # Los que salieron solo de comparar portadas caían casi la mitad por ser otro modelo
    directos = {c for (c,) in db.execute("SELECT DISTINCT x.cj FROM bm.cruces x JOIN bm.album_tt t ON t.id=x.tt WHERE t.clase='p' AND x.igual='igual' AND x.cj = ANY(%s)", (ids,)).fetchall()}
    con_video = {c for (c,) in db.execute("SELECT DISTINCT cj FROM bm.cruces WHERE tt LIKE 'v:cj%%' AND cj = ANY(%s)", (ids,)).fetchall()}   # 25-dic: su propio video, del proveedor
    ps = sorted((_j(d) for (d,) in db.execute("SELECT datos FROM bm.album_cj WHERE id = ANY(%s)", (ids,)).fetchall()), key=lambda p: (p["id"] not in directos and p["id"] not in con_video, be.turno_de(p)))[:maximo]
    if not ps:
        return []
    if filtrar is None:
        import ojos
        filtrar = lambda xs: eu._filtrar(ojos, xs)
    pasan = filtrar(ps)
    if not pasan and len(ps) >= 4:
        return []   # lo más probable es que la IA no contestó: no se descarta nada
    quedan = {p["id"] for p in pasan}
    db.execute("UPDATE bm.album_cj SET estado='fuera' WHERE id = ANY(%s)", ([p["id"] for p in ps if p["id"] not in quedan],))   # químicos, marcas, fuera del nicho
    db.execute("UPDATE bm.album_cj SET enviado=clock_timestamp() WHERE id = ANY(%s)", (list(quedan),))
    out, nombres = [], set()
    for p in pasan:
        _, v = _con_que(db, p["id"])
        while p["nombre"].lower() in nombres:
            p = {**p, "nombre": p["nombre"] + " bis"}
        nombres.add(p["nombre"].lower())
        out.append({**p, "hermanos_tipo": [], "videos_tipo": v})   # los de sus publicaciones ya se trajeron y se filtraron (expandir)
    return out


def manda(db):
    """¿El álbum ya alimenta la búsqueda? Mientras se llena, o si pasan 3 días sin un cruce, la búsqueda sigue como antes."""
    db.execute(SQL)
    return bool(db.execute("SELECT (SELECT count(*) FROM bm.album_cj) >= 300 AND EXISTS (SELECT 1 FROM bm.cruces WHERE igual<>'no' AND creado > now() - interval '3 days')").fetchone()[0])


def sumar_videos(db, medir=None, promesas=None):
    """El mismo producto, ya aprobado y en la tienda, cruzado con otro video: el video gana su nota y entra a la fila. El juez de video_igual
    lo compara entero antes de publicarlo."""
    from trabajador import ensayo_usa as eu, usa
    db.execute(usa.SQL)
    n = 0
    for (d,) in db.execute("SELECT e.datos FROM bm.ensayo_shop e JOIN bm.usa_productos p ON p.producto=e.clave WHERE e.version LIKE 'ux%%' AND left(e.clave, 2) <> '__' "
                           "AND NOT coalesce((p.datos->>'archivado')::boolean, false)").fetchall():
        x = _j(d)
        cj = f"cj:{(x.get('proveedor') or {}).get('pid')}"
        vs = [_j(v) for (v,) in db.execute("SELECT t.datos FROM bm.cruces c JOIN bm.album_tt t ON t.id=c.tt JOIN bm.album_cj a ON a.id=c.cj WHERE c.cj=%s AND c.igual='igual' AND t.clase='v' "
                                           "AND (a.enviado IS NULL OR c.creado > a.enviado) AND NOT EXISTS (SELECT 1 FROM bm.usa_videos u WHERE u.video=t.url)", (cj,)).fetchall()]
        ya = {v.get("url") for v in x.get("videos_fuera") or []}
        vs = [v for v in vs if v.get("url") not in ya]
        if not vs:
            continue
        p = {"nombre": x["producto"], "titulo": x["titulo"], "en": x.get("en") or x["titulo"][:60], "url": x.get("url"), "img": x["proveedor"].get("img") or x.get("img")}
        vids, _ = (medir or eu.medir_videos)(p, {}, vids=vs, minimo=1, portada=False)
        if promesas or medir is None:   # 24-dic: el video que el examen sacó por prometer de más volvía a entrar por aquí
            y = {"proveedor": dict(x["proveedor"])}
            (promesas or eu.revisar_promesas)(p, y, vids)
            if str(y["proveedor"].get("pid")) != str(x["proveedor"].get("pid")):   # solo lo cumple otro proveedor: la página ya vende el de este
                vids = []
        for v in vids:
            if v.get("ganador"):
                n += bool(db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, vende) SELECT coalesce(max(orden), 0) + 1, 'A', %s, %s, %s FROM bm.usa_videos "
                                     "ON CONFLICT (video) DO NOTHING RETURNING id", (x["producto"], v["url"], bool(v.get("vende")))).fetchone())
        db.execute("UPDATE bm.album_cj SET enviado=clock_timestamp() WHERE id=%s", (cj,))
    return n


def estado(db):
    db.execute(SQL)
    f = lambda q: db.execute(q).fetchone()[0]
    return {"productos_cj_guardados": f("SELECT count(*) FROM bm.album_cj"), "videos_guardados": f("SELECT count(*) FROM bm.album_tt WHERE clase='v'"),
            "publicaciones_guardadas": f("SELECT count(*) FROM bm.album_tt WHERE clase='p'"), "parejas_miradas": f("SELECT count(*) FROM bm.cruces"),
            "cruces_encontrados": f("SELECT count(*) FROM bm.cruces WHERE igual<>'no'"), "productos_con_cruce": f("SELECT count(DISTINCT cj) FROM bm.cruces WHERE igual<>'no'"),
            "llegan_en_7_dias": f("SELECT count(*) FROM bm.album_cj WHERE envio"), "miradas_hoy": miradas_hoy(db), "por_mirar": f("SELECT count(*) FROM bm.album_tt WHERE mirado IS NULL AND vecs IS NOT NULL"),
            "buscados_directo": f("SELECT count(*) FROM bm.album_avance WHERE lado='dir'"), "dudosas": f("SELECT count(*) FROM bm.cruces WHERE igual='probable'"), "listos_esperando_revision": cuantos(db), "listos_con_publicacion": cuantos_directos(db), "se_detiene_con": META_CRUCES}


def devolver(db):
    """Un producto cruzado cuyo examen no se pudo hacer (sin IA, error nuestro) vuelve al álbum: no se pierde el cruce. Máximo 3 veces."""
    n = 0
    for v, fin in db.execute("SELECT a.version, f.version IS NOT NULL FROM bm.ensayo_shop a LEFT JOIN bm.ensayo_shop f ON f.version=a.version AND f.clave='__fin__' WHERE a.clave='__album__' "
                             "AND NOT EXISTS (SELECT 1 FROM bm.ensayo_shop d WHERE d.version=a.version AND d.clave='__devueltos2__')").fetchall():
        if not fin:
            continue
        d = {c: _j(x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s", (v,)).fetchall()}
        no_se_supo = lambda x: not x or x.get("paso") in (None, "error") or not x.get("valido") and x.get("reintentar")   # sin IA para mirar sus videos no es "no sirve"
        ids = [str(p["id"]) for p in d.get("__productos__") or [] if no_se_supo(d.get(p["nombre"]))]
        n += len(db.execute("UPDATE bm.album_cj SET enviado=NULL, vueltas=vueltas + 1 WHERE id = ANY(%s) AND vueltas < 3 RETURNING 1", (ids,)).fetchall())
        db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,'__devueltos2__',9998,%s) ON CONFLICT DO NOTHING", (v, json.dumps(ids)))
    return n


def _alto(db):
    """Por qué no hace falta seguir buscando, o ""."""
    from trabajador import busqueda_exacta as be, ensayo_usa as eu
    n = cuantos_directos(db)   # solo cuentan los que ya tienen el envío confirmado
    if n >= META_CRUCES or cuantos(db) >= 5 * META_CRUCES:
        return f"{n} productos con cruce guardados: me detengo hasta que la búsqueda los use"
    return "la fila está llena: me detengo" if be.videos_por_delante(db) >= be.META_DIAS * eu.POR_DIA_REAL else ""


def vuelta(db):
    """Una vuelta mirando parejas. Todo queda guardado: si el servidor se reinicia, sigue desde ahí."""
    db.execute(SQL)
    t0 = time.time()
    fin = t0 + MINUTOS * 60
    devolver(db)
    soltar(db)
    rescatar(db)
    soltar_idioma(db)
    comprobar_envio(db, time.time() + 240)
    r = {"videos_sumados": sumar_videos(db), "miradas": 0, "cruces": 0}
    if _alto(db):
        return {**r, "nota": _alto(db)}
    r["dudas"] = aclarar(db, min(fin, time.time() + 300))
    while time.time() < fin and not _alto(db):
        a, b = cruzar(db, fin)
        r["miradas"], r["cruces"] = r["miradas"] + a, r["cruces"] + b
        r["videos_de_publicaciones"] = expandir(db, min(fin, time.time() + 240))
        x = aclarar(db, min(fin, time.time() + 300))
        r["dudas"] = (r["dudas"][0] + x[0], r["dudas"][1] + x[1])
        r["envios"] = comprobar_envio(db, time.time() + 240)
        cuadros = mas_cuadros(db, min(fin, time.time() + 240))
        if not a and not cuadros:
            break   # nada nuevo que mirar, o la IA no contesta
    r["dudas2"] = aclarar(db, min(fin, time.time() + 300))
    r["minutos"] = round((time.time() - t0) / 60, 1)
    return {**r, **estado(db)}


def llenar(db):
    """Traer material nuevo de TikTok y de CJ, sin frenar al que mira."""
    db.execute(SQL)
    if _alto(db):
        return {"nota": _alto(db)}
    from trabajador import videos_cj
    return {"videos_de_cj": videos_cj.llenar(db, time.time() + 600), "directo": directo(db, time.time() + 900), "tiktok": llenar_tt(db, time.time() + 300), "cj": llenar_cj(db, time.time() + 480)}


def fondo(que=None, candado=None):
    from trabajador import busqueda_exacta as be, ensayo_usa as eu
    be._solo_gratis()
    db = eu.conectar()
    if db.execute("SELECT pg_try_advisory_lock(%s)", (candado or CANDADO,)).fetchone()[0]:
        print((que or vuelta)(db), flush=True)


def lanzar():
    from trabajador import ensayo_usa as eu
    db = eu.conectar()
    libres = []
    for modo, candado in (("--fondo", CANDADO), ("--llenar", CANDADO_LLENAR)):
        if db.execute("SELECT pg_try_advisory_lock(%s)", (candado,)).fetchone()[0]:
            db.execute("SELECT pg_advisory_unlock(%s)", (candado,))
            libres.append(modo)
    if not libres:
        return {"nota": "el especialista en cruces ya está trabajando"}
    try:
        import presupuesto
        from trabajador import avisar
        presupuesto.avisar_si_no_alcanza(db, avisar.enviar)
    except Exception as e:
        print("recursos:", str(e)[:100], flush=True)
    for modo in libres:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), modo], cwd=str(RAIZ), stdout=open("/tmp/cruces.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "cruces lanzados aparte", **estado(db)}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        fondo()
    elif "--llenar" in sys.argv:
        fondo(llenar, CANDADO_LLENAR)
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
