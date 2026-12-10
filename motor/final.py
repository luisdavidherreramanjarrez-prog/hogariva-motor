"""Mejora 8 · Puntaje final único (Blueprint E6): tendencia E1 25 · proveedor E2 20 · video E3 30 · clientas E5 25.

Cada etapa se califica de 0 a 100 y se pondera. Si una etapa no tiene datos (por ejemplo, un link que pegó Luis no
pasó por la búsqueda, así que no tiene tendencia E1), su peso se reparte entre las demás y se dice cuál faltó.
"""
import time

PESOS = {"e1": 25, "e2": 20, "e3": 30, "e5": 25}
NOMBRES = {"e1": "Tendencia del producto", "e2": "Proveedor y ganancia", "e3": "Video ganador", "e5": "Lo que dicen las clientas"}


def e2_proveedor(p):
    """0-100: margen, envío y días (México si se vende allá; si no, el país con mejor margen), países y ventas."""
    ps = p.get("paises") or {}
    mx = ps.get("MX") or max(ps.values(), key=lambda x: (x["gana1"] / x["venta"]) if x.get("venta") else 0, default=None)
    if not mx:
        return None, "sin cotización en ningún país"
    margen = mx["gana1"] / mx["venta"] if mx.get("venta") else 0
    env = float(mx.get("envio") or 99)
    try:
        dias = int(str(mx.get("dias") or "40").split("-")[-1])
    except ValueError:
        dias = 40
    ventas = int(p.get("tiendas") or 0)
    s = (40 * min(1, margen / 0.5) + 25 * (1 if env <= 8 else 0.6 if env <= 12 else 0.2)
         + 20 * (1 if dias <= 15 else 0.6 if dias <= 25 else 0.3) + 15 * min(1, ventas / 1000))
    quien = "pedidos en AliExpress" if p.get("proveedor") == "AliExpress" else "tiendas en CJ"
    donde = mx.get("nom") or "México"
    return round(s), f"margen {margen:.0%} en {donde} · envío {env} USD · {dias} días · {len(ps)} países · {ventas} {quien}"


def e3_video(v, prediccion=None):
    """La predicción de la búsqueda si existe; si no, la misma fórmula con los números del video."""
    if prediccion is not None:
        return round(float(prediccion)), "predicción de la búsqueda nueva"
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from trabajador import tendencias
    d = {"play_count": v.get("views"), "share_count": v.get("shares"), "comment_count": v.get("comments"),
         "collect_count": v.get("saves"), "create_time": v.get("t") or time.time() - 86400 * 30}
    return round(tendencias.prediccion(d)), f"{v.get('views', 0):,} vistas · {v.get('shares', 0):,} compartidos".replace(",", ".")


def e5_clientas(pq):
    """0-100 desde el paquete de venta (escucha.py). None si hubo muy pocos comentarios."""
    c = (pq or {}).get("conteo") or {}
    import fases
    minimo = fases.P()["min_comentarios_clientas"]
    total = int(c.get("total", 0) or 0)
    if total == 0:
        return None, "sin comentarios"
    inten = float(pq.get("intencion_compra_porcentaje", c.get("intencion", 0)) or 0)
    s = min(100, inten * 2.5) - 5 * float(c.get("queja", 0))
    if total < minimo:
        # Pocos comentarios = la intención no es confiable (90% de 5 son 4 personas). Antes se ignoraba y el puntaje
        # no bajaba; ahora cuenta en proporción a cuántos comentarios hay frente al mínimo.
        s *= total / minimo
        return round(max(0, s)), f"{inten:.0f}% de solo {total} comentarios (mínimo {minimo}): poco confiable"
    if pq.get("veredicto") == "DESCARTADO":
        s *= 0.3
    if pq.get("alerta"):
        s *= 0.5
    return round(max(0, s)), f"{inten:.0f}% quieren comprar · {c.get('queja', 0)}% quejas · {c.get('total')} comentarios"


def calcular(etapas):
    """etapas = {"e1": (puntaje o None, por qué), ...} → {"total", "partes" (formato del panel), "faltan"}."""
    hay = {k: v for k, v in etapas.items() if v and v[0] is not None}
    peso_total = sum(PESOS[k] for k in hay) or 1
    partes, total = [], 0.0
    for k in ("e1", "e2", "e3", "e5"):
        if k in hay:
            m = PESOS[k] * 100 / peso_total
            pts = hay[k][0] * m / 100
            total += pts
            partes.append({"n": NOMBRES[k], "p": round(pts), "m": round(m), "t": f"{hay[k][0]}/100 · {hay[k][1]}"})
        else:
            motivo = (etapas.get(k) or (None, "no pasó por la búsqueda nueva"))[1]
            partes.append({"n": NOMBRES[k], "p": 0, "m": 0, "t": f"sin dato ({motivo}); su peso se repartió"})
    return {"total": max(1, min(100, round(total))), "partes": partes, "faltan": [k for k in PESOS if k not in hay]}
