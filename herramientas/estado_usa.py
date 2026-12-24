"""Lo que Luis pregunta por Telegram cuando no tiene computador (24-dic): cómo va la búsqueda de Estados Unidos. Solo lee."""
import json
import re

PASOS = {"caro": "nos cuesta más de lo que otros lo venden (regla ya quitada)", "ticket": "ticket bajo (regla ya quitada)",
         "respaldos": "ningún vendedor con el producto exacto", "con_proveedor": "con proveedor, esperando sus videos",
         "proveedor": "sin proveedor que cumpla", "videos": "ningún video ganador en TikTok", "variante": "el proveedor no tiene ese modelo",
         "cuentas": "falló stock, envío o precio al final", "marca": "marca de otro", "riesgo": "compradoras dicen que se daña", "final": "ningún video resultó ser el producto exacto",
         "error": "error del sistema"}


def busqueda(db, corridas=3):
    vs = [r[0] for r in db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' GROUP BY 1 ORDER BY 1 DESC LIMIT %s", (corridas,)).fetchall()]
    out = []
    for v in vs:
        d = {c: (json.loads(x) if isinstance(x, str) else x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version = %s", (v,)).fetchall()}
        ps, fin = d.get("__productos__") or [], d.get("__fin__") or {}
        xs = [x for c, x in d.items() if not c.startswith("__") and isinstance(x, dict)]
        cuenta, por_video = {}, {}
        for x in xs:
            for z in x.get("videos") or []:
                if z.get("motivo"):
                    k = re.sub(r"\(.*?\)|:.*", "", re.sub(r"nota \d+", "nota baja", str(z["motivo"]))).strip()
                    por_video[k] = por_video.get(k, 0) + 1
        for x in xs:
            if not x.get("valido"):
                mot = str(x.get("motivo") or "")
                k = ("no aparece en los videos virales de su tipo" if mot.startswith("no aparece en los videos") else
                     "regla vieja de marcas, ya quitada: se vuelven a revisar" if x.get("paso") == "riesgo" and "trae la marca" in mot else PASOS.get(x.get("paso") or "error", x.get("paso")))
                cuenta[k] = cuenta.get(k, 0) + 1
        cerca = sorted((x for x in xs if not x.get("valido") and (x.get("sirven") or x.get("ganadores"))), key=lambda x: -(x.get("sirven") or x.get("ganadores") or 0))
        tipos = [x for c, x in d.items() if c.startswith("__tipo__")]
        out.append({"tipos_mirados": len(tipos), "productos_que_aparecen_en_tiktok": sum(len(x.get("hallados") or {}) for x in tipos), "tipos_que_no_se_pudieron_mirar": sum(1 for x in tipos if x.get("ciego") and x.get("vistos", 0) >= 4),
                    "empezo_utc": v[1:-1], "terminada": bool(fin), "por_que_paro": fin.get("por_que") or "", "en_lista": len(ps), "revisados": len(xs),
                    "validados": [{"producto": x.get("titulo", "")[:60], "videos": x.get("sirven"), "vende_usd": (x.get("proveedor") or {}).get("venta"),
                                   "gana_usd": (x.get("proveedor") or {}).get("ganancia"), "en_la_tienda": bool(x.get("activado"))} for x in xs if x.get("valido")],
                    "descartados": dict(sorted(cuenta.items(), key=lambda z: -z[1])),
                    "estuvieron_cerca": [{"producto": x.get("titulo", "")[:50], "videos": x.get("sirven") or x.get("ganadores"), "motivo": str(x.get("motivo") or "")[:120]} for x in cerca[:5]],
                    "por_que_no_ganaron_los_videos": dict(sorted(por_video.items(), key=lambda z: -z[1])[:7]),
                    "sin_revisar_por_falta_de_ia_vuelven_solos": sum(1 for x in xs if not x.get("valido") and x.get("reintentar")), "creditos": sum(int(x.get("creditos") or 0) for x in xs)})
    return out


def album(db):
    """El especialista en cruces: lo guardado de cada lado y las parejas que encontró."""
    if not db.execute("SELECT to_regclass('bm.cruces')").fetchone()[0]:
        return {"nota": "todavía no ha empezado"}
    f = lambda q: db.execute(q).fetchone()[0]
    return {"productos_cj_guardados": f("SELECT count(*) FROM bm.album_cj"), "videos_guardados": f("SELECT count(*) FROM bm.album_tt WHERE clase='v'"),
            "parejas_miradas": f("SELECT count(*) FROM bm.cruces"), "cruces_encontrados": f("SELECT count(*) FROM bm.cruces WHERE igual<>'no'"),
            "productos_con_cruce": f("SELECT count(DISTINCT cj) FROM bm.cruces WHERE igual<>'no'"), "con_cruce_y_llegan_en_7_dias": f("SELECT count(*) FROM bm.album_cj WHERE envio"), "se_detiene_con_productos_listos": 30,
            "empezo": str(f("SELECT min(creado) FROM bm.album_cj")), "cruces_ultima_hora": f("SELECT count(*) FROM bm.cruces WHERE igual<>'no' AND creado > now() - interval '1 hour'"),
            "parejas_ultima_hora": f("SELECT count(*) FROM bm.cruces WHERE creado > now() - interval '1 hour'")}


def recursos(db):
    """Con qué cuenta el sistema hoy: IA gratis por parte del sistema, créditos de TikTok y puntos de CJ. El reparto vive en motor/presupuesto.py."""
    cupo = {"busqueda_exacta": ("examen final", 450), "cruces": ("cruces", 300), "video_igual": ("juez antes de publicar", 150)}
    if not db.execute("SELECT to_regclass('bm.gasto_gratis')").fetchone()[0]:
        return {"nota": "el control de gasto todavía no ha empezado"}
    hoy = "(now() AT TIME ZONE 'America/Los_Angeles')::date::text"
    g = dict(db.execute(f"SELECT tarea, sum(n)::int FROM bm.gasto_gratis WHERE dia={hoy} AND modelo NOT LIKE 'gemma%' GROUP BY 1").fetchall())
    ia = {n: f"{g.get(t, 0)} de {c}" for t, (n, c) in cupo.items()}
    ia["todo lo demás"] = f"{sum(n for t, n in g.items() if t not in cupo)} de 100"
    try:
        g5 = db.execute("SELECT coalesce(sum(usd), 0)::float, coalesce(sum(usd) FILTER (WHERE (fecha AT TIME ZONE 'America/Los_Angeles')::date = (now() AT TIME ZONE 'America/Los_Angeles')::date), 0)::float, count(*) "
                        "FROM bm.gasto_ia WHERE origen IN ('busqueda_exacta', 'cruces', 'video_igual') AND fecha >= '2026-12-24 17:00+00'").fetchone()
        pago = {"gastado_usd": round(g5[0], 3), "de_usd": 5, "hoy_usd": round(g5[1], 3), "tope_por_dia_usd": 0.25, "miradas_pagadas": g5[2]}
    except Exception:
        pago = {"nota": "sin gasto todavía"}
    out = {"ia_que_mira_fotos_hoy": ia, "ia_de_pago_bolsa": pago, "se_renueva": "3 a. m. de Colombia"}
    for nombre, texto in (("scrapecreators", "creditos_para_buscar_videos"), ("cj", "puntos_de_cj_hoy")):
        fs = db.execute("SELECT queda, mas - queda FROM bm.recursos WHERE nombre=%s ORDER BY dia DESC LIMIT 4", (nombre,)).fetchall()
        if fs:
            gasto = max(x for _, x in fs)
            out[texto] = {"quedan": fs[0][0], "gasto_del_dia_que_mas_gasto": gasto}
            if nombre == "scrapecreators" and gasto:
                out[texto]["alcanzan_para_dias"] = round(fs[0][0] / gasto, 1)
    return out


def videos(db):
    return {"en_cola": db.execute("SELECT count(*) FROM bm.usa_videos WHERE estado = 'pendiente'").fetchone()[0],
            "publicados_24h": db.execute("SELECT count(*) FROM bm.usa_videos WHERE publicado > now() - interval '24 hours'").fetchone()[0],
            "salen_al_dia": 3}
