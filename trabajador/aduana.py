"""17-dic (Luis): "uno no es el producto y plantea un combo de 2 con otro producto y uno es un negocio físico. No
entiendo por qué seguimos repitiendo los mismos errores".

Por qué pasaba: los videos de TikTok Shop se daban por buenos sin mirarlos ("son del mismo modelo sin adivinar"), el
filtro de negocios solo leía el texto (una bodega llena de cajas con un nombre de cuenta normal pasaba) y en los videos
hechos con IA bastaba un producto "parecido".

LA ADUANA: ningún video entra a la cola ni se publica sin que Claude (Sonnet) mire 6 cuadros del video REAL junto a
la foto del producto que vendemos y diga con un sí o un no:
  1. ¿Es el MISMO modelo? (misma forma y estructura; solo puede cambiar el color). Aplica también a los videos de IA.
  2. ¿Muestra otros productos como protagonistas? (combos, sets con otra cosa, varios productos)
  3. ¿Es un negocio? (bodega, local, estantes con mercancía, cajas apiladas, logo de tienda, vendedor con inventario)
Pasa solo si es el mismo modelo, sin otros productos y sin negocio. Si no se pudo mirar, NO se publica (se reintenta).
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

CUADROS = 6

PROMPT = """Vendemos en Colombia este producto: {producto}. Rasgos: {rasgos}.
FOTO 1 (REFERENCIA): el producto exacto que le llega a la clienta.
FOTO 2: {n} cuadros de un video de TikTok que vamos a publicar en la cuenta de nuestra tienda para venderlo.
La clienta verá el video y comprará lo que ve: si el video muestra otra cosa, la estamos engañando. Sé estricto.
Responde SOLO JSON:
{{"mismo_modelo": "si" | "no" | "no_se_ve",
  "otros_productos": true | false,
  "negocio": true | false,
  "ia": true | false,
  "motivo": "máximo 20 palabras, en español"}}
Reglas:
- mismo_modelo "si" SOLO si el producto principal del video es el MISMO modelo de la referencia: misma forma, misma
  estructura y mismas piezas (el color puede cambiar). Si es parecido pero con otra forma, otra estructura, más o menos
  niveles, otras patas, otro mecanismo, o es otro producto que hace lo mismo → "no". "no_se_ve" si los cuadros no lo dejan ver.
- otros_productos true si el video vende o muestra como protagonistas OTROS productos además de este: un combo, un set
  con otra cosa (ej. molino + saleros), varios productos distintos. Los objetos normales de la casa no cuentan.
- negocio true si es un negocio o tienda: bodega o local con estantes de mercancía, cajas del producto apiladas para
  vender, vendedor mostrando su inventario, mostrador, logo o nombre de una tienda en pantalla, precios por mayor.
  Una persona mostrando el producto en su casa NO es negocio.
- ia true si el video se ve generado con IA."""


def _cuadros(url):
    """Los 6 cuadros del video en una sola imagen (o None si no se pudo bajar)."""
    import ojos
    import tiktok
    mp4 = tiktok.bajar_mp4(url)
    if not mp4:
        return None
    fs = ojos.frames(mp4)
    if not fs:
        return None
    if len(fs) > CUADROS:  # repartidos en todo el video, sin el primero y el último (suelen ser texto o logo)
        paso = len(fs) / (CUADROS + 1)
        fs = [fs[int(paso * (k + 1))] for k in range(CUADROS)]
    return ojos.cuadricula(fs, cols=3, lado=320)


def revisar(url, referencia, producto, rasgos=""):
    """Devuelve {"pasa": True|False|None, "mismo_modelo", "otros_productos", "negocio", "ia", "motivo"}.
    pasa None = no se pudo revisar (sin video, sin foto o la IA no respondió): no se publica y se reintenta."""
    import ojos
    if not referencia:
        return {"pasa": None, "motivo": "no tengo la foto del producto para comparar"}
    hoja = _cuadros(url)
    if not hoja:
        return {"pasa": None, "motivo": "no pude bajar el video para mirarlo"}
    o = ojos.ver(PROMPT.format(producto=producto or "producto", rasgos=str(rasgos or "-")[:200], n=CUADROS),
                 ["FOTO 1 (REFERENCIA):", referencia, "FOTO 2 (cuadros del video):", hoja], max_tokens=400)
    if isinstance(o, list) and o and isinstance(o[0], dict):
        o = o[0]
    if not isinstance(o, dict) or o.get("mismo_modelo") not in ("si", "no", "no_se_ve"):
        return {"pasa": None, "motivo": "la IA no respondió claro"}
    return veredicto(o)


def veredicto(o):
    r = {"mismo_modelo": o.get("mismo_modelo"), "otros_productos": bool(o.get("otros_productos")),
         "negocio": bool(o.get("negocio")), "ia": bool(o.get("ia")), "motivo": str(o.get("motivo") or "")[:160]}
    if r["mismo_modelo"] == "no_se_ve":
        r["pasa"] = False
        r["por_que"] = "no se ve el producto"
    elif r["mismo_modelo"] != "si":
        r["pasa"], r["por_que"] = False, "no es el mismo modelo"
    elif r["otros_productos"]:
        r["pasa"], r["por_que"] = False, "muestra otros productos (combo)"
    elif r["negocio"]:
        r["pasa"], r["por_que"] = False, "es un negocio"
    else:
        r["pasa"], r["por_que"] = True, "mismo modelo, solo, sin negocio"
    return r


def referencia_de(datos):
    """La foto del producto que vendemos: la del proveedor (la misma de la tienda); si no, la portada del primer video."""
    import ia
    datos = datos if isinstance(datos, dict) else json.loads(datos or "{}")
    for u in ((datos.get("proveedor") or {}).get("img"), datos.get("foto"), ((datos.get("videos") or [{}])[0]).get("cover")):
        if u:
            b = ia.bajar_imagen(u)
            if b:
                return b
    return None
