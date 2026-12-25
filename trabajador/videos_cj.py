"""25-dic: la otra puerta. Buscar en TikTok un video viral del producto EXACTO de CJ dio 1 producto bueno en más de 70 revisados. CJ también publica
videos hechos con el mismo producto que manda (gratis para quien lo vende): ahí el video y el proveedor coinciden desde el principio.
Lo que NO traen es la prueba de viralidad: por eso se marcan "video del proveedor" y se les exige verse bien.
Entran al álbum ya cruzados y pasan el MISMO examen: envío en 7 días, stock, cuentas, idioma, promesas, calidad y el juez que compara con la foto."""
import json
import re
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(RAIZ), str(RAIZ / "motor")) if p not in sys.path]
COSTO = (6, 30)
PAGINAS = 10
CALIDAD = 7
DURACION = (7, 60)
REFERER = {"Referer": "https://developers.cjdropshipping.com/"}
# Barato y antes de gastar una consulta: lo que Luis no vende (químicos, cosméticos, comida, bebés y niños, eléctricos) y ropa. Lo dudoso lo decide el filtro de siempre
FUERA = re.compile(r"\b(led|lights?|lamps?|electr\w+|usb|recharg\w+|batter\w+|bluetooth|wireless|charg\w+|heat(er|ed|ing)|vacuum|motor\w*|kids?|baby|child\w*|toddlers?|toys?|cosmetic\w*|"
                   r"serum|cream|perfume|massag\w+|therapy|gun|christmas|xmas|halloween|dress(es)?|shirts?|hoodies?|sweaters?|jeans|leggings|pants|trousers|sandals|slippers|sneakers|"
                   r"jewelry|necklaces?|rings?|earrings?|phones?|cameras?|smart|sensor|solar|speakers?|fans?|humidifier|diffuser|vape|costumes?|shampoos?|toothpaste|sprays?|liquid|cleaner|"
                   r"detergent|lotion|gel|mousse|drops|supplements?|capsules|tablets?|oral|polish\w*|coating|repair|wax|foam|wipes|soap|makeup|concealer|nail|eyelash\w*|dice|vitamin\w*)\b", re.I)


def sirve(v):
    """Un video que se puede publicar: gratis, vertical o cuadrado, y de duración de reel."""
    try:
        an, al = int(v.get("width") or 0), int(v.get("height") or 0)
        d = float(v.get("duration") or 0)
    except (TypeError, ValueError):
        return False
    return (str(v.get("isFree")) == "1" and str(v.get("videoUrl") or "").startswith("https://") and str(v.get("videoState") or "ON_STATE") == "ON_STATE"
            and al >= an > 0 and min(an, al) >= 540 and DURACION[0] <= d <= DURACION[1])


def videos_de(tok, pid, post=None):
    """Los videos de un producto, tal como los da CJ; None si no contestó."""
    import radar
    r = (post or radar.cj_post)(tok, "/product/queryVideosByProductId", {"productId": pid}) or {}
    return None if r.get("sin_cupo") or "data" not in r else r["data"] or []


def url_de(pid, vid):
    # todos los códigos de CJ terminan casi igual y la carpeta de cada video usa las últimas 6 letras: se repite el comienzo al final
    return f"https://cjdropshipping.com/product/v-p-{pid}.html?video={vid}-{vid[:8]}"


def es(url):
    return bool(re.match(r"https://cjdropshipping\.com/product/v-p-[\w-]+\.html\?video=\w+-\w+$", str(url or "")))


def bajar(url, tok=None, post=None, traer=None):
    """El mp4. El enlace directo cambia: se pide en el momento."""
    import radar
    import requests
    pid, vid = re.match(r".*/v-p-([\w-]+)\.html\?video=(\w+)-\w+$", url).groups()
    try:
        v = next((v for v in videos_de(tok or radar.cj_token(), pid, post) or [] if str(v.get("videoId") or v.get("id")) == vid and sirve(v)), None)
        b = (traer or (lambda u: requests.get(u, headers=REFERER, timeout=120).content))(v["videoUrl"]) if v else None
    except Exception as e:
        print("video de CJ:", str(e)[:100], flush=True)
        return None
    return b if b and 50_000 < len(b) < 60 * 1024 * 1024 else None


def llenar(db, hasta, listar=None, post=None, libres=None, tok=None):
    """Productos con bodega en EE. UU. y video propio → álbum, ya cruzados con sus videos. (productos mirados, videos que entraron)."""
    import radar
    from trabajador import cruces
    if tok is None and not (listar and post):
        tok = radar.cj_token()
    listar = listar or (lambda q, pag: (radar.cj_get(tok, "/product/listV2", page=pag, size=60, keyWord=q, countryCode="US", startWarehouseInventory=100, productFlag=2, features="enable_video",
                                                     startSellPrice=COSTO[0], endSellPrice=COSTO[1]) or {}).get("data"))
    av = {t: (p, f) for t, p, f in db.execute("SELECT tipo, pagina, fin FROM bm.album_avance WHERE lado='vcj'").fetchall()}
    n = entran = 0
    for q in sorted((t for t in cruces.tipos() if not av.get(t, (0, False))[1]), key=lambda t: av.get(t, (0, False))[0]):
        quedan = (libres or radar.cj_libres)()
        if time.time() > hasta or quedan is not None and quedan < 9_000:
            break
        pag = av.get(q, (0, False))[0] + 1
        d = listar(q, pag)
        if d is None:
            break
        xs = [x for g in d.get("content") or [] for x in g.get("productList") or []]
        completa = True
        for x in xs:
            pid, t = str(x["id"]), x.get("nameEn") or ""
            costo = float(str(x.get("sellPrice") or "0").split("-")[0].strip() or 0)
            if not x.get("videoList") or not x.get("bigImage") or not COSTO[0] <= costo <= COSTO[1] or FUERA.search(t):
                continue
            if db.execute("SELECT 1 FROM bm.album_avance WHERE lado='vcjp' AND tipo=%s", (pid,)).fetchone():
                continue
            if time.time() > hasta:
                completa = False
                break
            vs = videos_de(tok, pid, post)
            if vs is None:
                completa = False
                break
            n += 1
            buenos = [v for v in vs if sirve(v)]
            if buenos:
                p = {"id": f"cj:{pid}", "consulta": q, "titulo": t, "img": x["bigImage"], "url": f"https://cjdropshipping.com/product/producto-p-{pid}.html", "precio": 0.0, "vendidos": int(x.get("listedNum") or 0),
                     "fijo": {"fuente": "CJ", "pid": pid, "img": x["bigImage"], "nombre": t, "tiendas": int(x.get("listedNum") or 0), "pais": "US", "costo_lista": costo}}
                db.execute("INSERT INTO bm.album_cj (id, tipo, img, pais, costo, datos) VALUES (%s,%s,%s,'US',%s,%s) ON CONFLICT DO NOTHING", (p["id"], q, p["img"], costo, json.dumps(p, ensure_ascii=False)))
            for v in buenos[:4]:
                vid = str(v.get("videoId") or v.get("id"))
                dato = {"url": url_de(pid, vid), "origen": "cj", "play_count": 0, "title": "", "author": {"unique_id": "video del proveedor"}, "duracion": float(v["duration"])}
                db.execute("INSERT INTO bm.album_tt (id, clase, tipo, url, vistas, datos, mirado, cuadros) VALUES (%s,'v',%s,%s,0,%s,clock_timestamp(),true) ON CONFLICT DO NOTHING",
                           (f"v:cj{vid}", q, dato["url"], json.dumps(dato, ensure_ascii=False)))
                db.execute("INSERT INTO bm.cruces (cj, tt, igual, parecido) VALUES (%s,%s,'igual',1) ON CONFLICT DO NOTHING", (f"cj:{pid}", f"v:cj{vid}"))
                entran += 1
            db.execute("INSERT INTO bm.album_avance (tipo, lado) VALUES (%s,'vcjp') ON CONFLICT DO NOTHING", (pid,))
        if not completa:
            break
        db.execute("INSERT INTO bm.album_avance (tipo, lado, pagina, fin) VALUES (%s,'vcj',%s,%s) ON CONFLICT (tipo, lado) DO UPDATE SET pagina=EXCLUDED.pagina, fin=EXCLUDED.fin, visto=clock_timestamp()",
                   (q, pag, len(xs) < 40 or pag >= PAGINAS))
    return n, entran


def medir(p, vids, ref=None, oir=None, mirar=None):
    """Sin vistas que medir: se escucha (inglés o sin voz) y se mira. Ganador = se ve bien y muestra el producto en uso o su resultado."""
    from trabajador import ensayo_usa as eu, nota_video as nv, simulacro
    for v in vids:
        v["motivo"], v["ganador"], m = None, False, {"vistas": 0, "duracion": v.get("duracion"), "proveedor": True}
        v["medidas"] = m
        v["idioma"] = (oir or eu.idioma_audio)(v)
        if v["idioma"] == "otro":
            v["motivo"] = "habla en otro idioma"
        elif v["idioma"] is None:
            v["motivo"] = "no se pudo escuchar"
        if v["motivo"]:
            continue
        m["demo"], m["calidad_visual"], por_que = (mirar or nv.mirar)(simulacro._mp4(v["url"]), ref, p.get("en") or p["nombre"])
        c = m["calidad_visual"]
        if c is None or c < CALIDAD:
            v["motivo"] = f"calidad visual {c if c is not None else 'sin revisar'}: {por_que}"
        else:
            m["nota"], v["ganador"] = min(100, c * 10), True   # orden entre ellos; no es una nota de viralidad
    return vids
