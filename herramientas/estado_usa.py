"""Lo que Luis pregunta por Telegram cuando no tiene computador (24-dic): cómo va la búsqueda de Estados Unidos. Solo lee."""
import json

PASOS = {"caro": "nos cuesta más de lo que otros lo venden (regla ya quitada)", "ticket": "ticket bajo (regla ya quitada)",
         "respaldos": "ningún vendedor con el producto exacto", "con_proveedor": "con proveedor, esperando sus videos",
         "proveedor": "sin proveedor que cumpla", "videos": "sin 2 videos ganadores en TikTok", "variante": "el proveedor no tiene ese modelo",
         "cuentas": "falló stock, envío o precio al final", "marca": "marca de otro", "riesgo": "compradoras dicen que se daña", "final": "no quedaron 2 videos exactos",
         "error": "error del sistema"}


def busqueda(db, corridas=3):
    vs = [r[0] for r in db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' GROUP BY 1 ORDER BY 1 DESC LIMIT %s", (corridas,)).fetchall()]
    out = []
    for v in vs:
        d = {c: (json.loads(x) if isinstance(x, str) else x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version = %s", (v,)).fetchall()}
        ps, fin = d.get("__productos__") or [], d.get("__fin__") or {}
        xs = [x for c, x in d.items() if not c.startswith("__") and isinstance(x, dict)]
        cuenta = {}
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
                    "creditos": sum(int(x.get("creditos") or 0) for x in xs)})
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


def videos(db):
    return {"en_cola": db.execute("SELECT count(*) FROM bm.usa_videos WHERE estado = 'pendiente'").fetchone()[0],
            "publicados_24h": db.execute("SELECT count(*) FROM bm.usa_videos WHERE publicado > now() - interval '24 hours'").fetchone()[0],
            "salen_al_dia": 3}
