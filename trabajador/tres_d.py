"""El producto en 3D, solo (22-dic, Luis: "tenerlo todo automatizado en el sistema").

Cada mueble con medidas COMPROBADAS (metacampo `talla`, ver medidas.py) que entre en uno de los moldes sale con su 3D en
"Will it fit?": baúl o puff con tapa, cajonera y estante. Pasos:
  1. La IA (gratis) mira las fotos y dice qué molde es, cuántos cajones/niveles tiene y dónde se ve cada color. Se pregunta
     dos veces: si no contesta lo mismo, no hay 3D.
  2. El código mide los colores en la foto y arma el modelo a tamaño real (nada de "inventar" la forma: solo moldes).
  3. EXAMEN: se dibuja el modelo y la IA lo compara con la foto real, dos veces. Si alguna dice que no es igual, no se publica.
  4. Se sube a Shopify (que crea la versión para iPhone) y se conecta al producto. Se avisa por Telegram con el dibujo.
  5. Si no entra en un molde, se arma PIEZA POR PIEZA (cajas y cilindros): la IA describe las partes, el código revisa que estén
     unidas y que el total dé la medida real, y el mismo examen decide. Si falla, se corrige con lo que dijo el examen (3 intentos).
Lo que ni así queda igual se queda con el dibujo a escala, y se avisa por qué. Una vez por producto y proveedor (`tres_d_rev`). Costo: 0.
"""
import io
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
IN = .0254
MATERIALES = ("tela", "madera", "metal", "plastico")


# ---------- piezas ----------
class Modelo:
    def __init__(self):
        self.mallas, self.mats = [], []

    def mat(self, color, tipo):
        m = (tuple(int(c) for c in color), tipo if tipo in MATERIALES else "plastico")
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def rejilla(self, p, uv, m, luz=None, n=None):
        a, b = p.shape[:2]
        i = np.arange(a * b).reshape(a, b)
        q = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
        t = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
        P = p.reshape(-1, 3)
        if n is None:
            f = np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]])
            n = np.zeros_like(P)
            for k in range(3):
                np.add.at(n, t[:, k], f)
        n = n.reshape(-1, 3)
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        self.mallas.append((P.astype("f4"), n.astype("f4"), uv.reshape(-1, 2).astype("f4"), t.astype("u4"), m,
                            (np.ones(a * b) if luz is None else np.asarray(luz)).reshape(-1).astype("f4")))

    def caja(self, x0, x1, y0, y1, z0, z1, m, r=.003, luz=None):
        """Caja de esquinas redondeadas. luz(puntos) = sombra por punto."""
        c, h = np.array([x0 + x1, y0 + y1, z0 + z1]) / 2, np.array([x1 - x0, y1 - y0, z1 - z0]) / 2
        r = min(r, *(h * .9))
        eje = [np.concatenate([-h[k] + r * (1 - np.cos(np.linspace(0, np.pi / 2, 4))), h[k] - r * (1 - np.cos(np.linspace(np.pi / 2, 0, 4)))]) for k in range(3)]
        for k in range(3):
            u, v = (k + 1) % 3, (k + 2) % 3
            for s in (1, -1):
                U, V = np.meshgrid(eje[u], eje[v], indexing="ij")
                p = np.zeros(U.shape + (3,))
                p[..., u], p[..., v], p[..., k] = U, V, s * h[k]
                dentro = np.clip(p, -(h - r), h - r)
                d = p - dentro
                d = d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12)
                q = dentro + d * r + c
                uv = np.stack([q[..., 0] + q[..., 2], q[..., 1]], -1) if k != 1 else np.stack([q[..., 0], q[..., 2]], -1)
                if s < 0:
                    q, uv, d = q[:, ::-1], uv[:, ::-1], d[:, ::-1]
                self.rejilla(q, uv, m, luz(q.reshape(-1, 3)) if luz else None, d)

    def cilindro(self, x0, x1, y0, y1, z0, z1, eje, m, lados=28):
        """Cilindro acostado o parado (eje x, y o z) dentro de esa caja: patas, tubos, ruedas, canecas."""
        k = "xyz".index(eje)
        u, v = (k + 1) % 3, (k + 2) % 3
        c, h = np.array([x0 + x1, y0 + y1, z0 + z1]) / 2, np.array([x1 - x0, y1 - y0, z1 - z0]) / 2
        a = np.linspace(0, 2 * np.pi, lados + 1)
        n = np.zeros((lados + 1, 2, 3))
        n[..., u], n[..., v] = np.cos(a)[:, None] / h[u], np.sin(a)[:, None] / h[v]
        p = np.zeros_like(n)
        p[..., u], p[..., v], p[..., k] = np.cos(a)[:, None] * h[u], np.sin(a)[:, None] * h[v], np.array([-h[k], h[k]])[None]
        largo = a * (h[u] + h[v]) / 2
        self.rejilla(p + c, np.stack(np.broadcast_arrays(largo[:, None], p[..., k]), -1), m, None, n)
        for s in (1, -1):
            t = np.stack([np.zeros((lados + 1, 3)), p[:, 0]], 1)
            t[..., k] = s * h[k]
            t = t[::-1] if s > 0 else t
            nn = np.zeros_like(t)
            nn[..., k] = s
            self.rejilla(t + c, t[..., [u, v]], m, None, nn)

    def medidas(self):
        P = np.concatenate([x[0] for x in self.mallas])
        return (P.max(0) - P.min(0)) / IN


def baul(t, f):
    """Puff o baúl con tapa. f: color, material, tapa (alto en proporción), cols y filas del acolchado (0 = lisa), franjas."""
    W, H, D = t["w"] * IN, t["h"] * IN, t["d"] * IN
    o, m = Modelo(), None
    m = o.mat(f["color"], f["material"])
    alto, sal, tela = H * min(max(f.get("tapa") or .16, .06), .3), .010, f["material"] == "tela"
    y = H - alto
    hondo = lambda q: np.clip(1 - .55 * np.exp(-np.maximum(y - q[:, 1], 0) / .012) - .2 * np.exp(-q[:, 1] / .02), .3, 1)
    n = int(f.get("franjas") or 0)
    o.caja(-W / 2 + sal, W / 2 - sal, 0, y + .002, -D / 2 + sal, D / 2 - sal, m, .005, hondo)
    if n > 1:  # panel de franjas verticales
        paso = (W - 2 * sal) / n
        for i in range(n):
            x = -W / 2 + sal + paso * i
            o.caja(x + paso * .06, x + paso * .94, .01, y - .004, D / 2 - sal - .004, D / 2 - sal + .005, m, .003, hondo)
        k = max(2, round(n * D / W))
        paso = (D - 2 * sal) / k
        for i in range(k):
            z = -D / 2 + sal + paso * i
            for s in (1, -1):
                a, b = sorted((s * (W / 2 - sal - .004), s * (W / 2 - sal + .005)))
                o.caja(a, b, .01, y - .004, z + paso * .06, z + paso * .94, m, .003, hondo)
    cols, filas = int(f.get("cols") or 0), int(f.get("filas") or 0)
    if not (cols and filas):
        o.caja(-W / 2, W / 2, y, H, -D / 2, D / 2, m, .012 if tela else .005)
        return o
    r, a, b = .017, W / 2, D / 2
    o.caja(-a, a, y, H - .012, -b, b, m, .006)

    def eje(l, k):
        e = (l - r) + r * np.sin(np.linspace(0, np.pi / 2, 8))[1:]
        return np.concatenate([-e[::-1], np.linspace(-(l - r), l - r, k), e])
    X, Y = np.meshgrid(eje(a, 34 * cols), eje(b, 24 * filas))
    dist = np.minimum(a - np.abs(X), b - np.abs(Y))
    px, py = np.arange(1, cols) * W / cols - a, np.arange(1, filas) * D / filas - b
    hx = np.min(np.abs(X[..., None] - px), -1) if cols > 1 else np.full(X.shape, 9.)
    hy = np.min(np.abs(Y[..., None] - py), -1) if filas > 1 else np.full(X.shape, 9.)
    bot, bo = np.hypot(hx, hy), np.clip(dist / .05, 0, 1)
    z = -.0055 * np.exp(-(hx / .01) ** 2) * (.45 + .55 * bo) - .003 * np.exp(-(hx / .0025) ** 2) - .0045 * np.exp(-(hy / .009) ** 2) * (.45 + .55 * bo) \
        - .0026 * np.exp(-(hy / .0025) ** 2) - .0085 * np.exp(-(bot / .017) ** 2) - .0045 * np.exp(-(bot / .0055) ** 2) + .0045 * np.minimum(1, dist / .03)
    borde = np.where(dist < r, r - np.sqrt(np.maximum(r * r - (r - dist) ** 2, 0)), 0)
    luz = np.clip(1 - .42 * np.exp(-(hx / .0055) ** 2) * (.5 + .5 * bo) - .36 * np.exp(-(hy / .005) ** 2) * (.5 + .5 * bo) - .45 * np.exp(-(bot / .013) ** 2), .3, 1)
    G = np.stack([X, H - .0045 + z - borde, -Y], -1)
    o.rejilla(G, np.stack([X, Y], -1), m, luz)
    return o


def cajonera(t, f):
    """f: filas (cajones por fila, de arriba a abajo), color, color_marco, color_tapa, material y material_tapa, manija."""
    W, H, D = t["w"] * IN, t["h"] * IN, t["d"] * IN
    o = Modelo()
    mc, mm, mt = o.mat(f["color"], f["material"]), o.mat(f["color_marco"], "metal"), o.mat(f["color_tapa"], f.get("material_tapa") or "madera")
    p, tapa, pata = .018, .016, min(.055, H * .08)
    o.caja(-W / 2, W / 2, H - tapa, H, -D / 2, D / 2, mt, .003)
    a, b, y1 = W / 2 - .008, D / 2 - .006, H - tapa
    for x in (-a, a - p):
        for z in (-b, b - p):
            o.caja(x, x + p, 0, y1, z, z + p, mm, .002)
    fs = [max(1, int(k)) for k in f["filas"]]
    alto = (y1 - pata) / len(fs)
    for i, k in enumerate(fs):
        y = pata + alto * (len(fs) - 1 - i)
        for z in (-b, b - p):
            o.caja(-a + p, a - p, y, y + .014, z, z + p, mm, .002)
        for x in (-a, a - p):
            o.caja(x, x + p, y, y + .014, -b + p, b - p, mm, .002)
        paso = (2 * a - 2 * p) / k
        for j in range(k):
            x0 = -a + p + paso * j
            if j:
                o.caja(x0 - .006, x0 + .006, y + .014, y + alto, b - p, b - .002, mm, .002)
            s0, s1 = x0 + (.008 if j else .003), x0 + paso - (.008 if j < k - 1 else .003)
            yc0, yc1 = y + .016, y + alto - .010
            o.caja(s0, s1, yc0, yc1, -b + .006, b - .003, mc, .006, lambda q, yc1=yc1: np.clip(1 - .3 * np.exp(-np.maximum(yc1 - q[:, 1], 0) / .012), .4, 1))
            if f.get("manija", True):
                an, yy = min(.12, (s1 - s0) * .4), (yc0 + yc1) / 2 + .01
                xc = (s0 + s1) / 2
                o.caja(xc - an / 2, xc + an / 2, yy - .011, yy + .011, b - .004, b + .006 if b + .006 < D / 2 else D / 2 - .0005, mc, .003, lambda q: np.full(len(q), .82))
    return o


def estante(t, f):
    """f: niveles (huecos de alto), columnas, color, fondo (tiene tabla atrás)."""
    W, H, D = t["w"] * IN, t["h"] * IN, t["d"] * IN
    o, g = Modelo(), .018
    m = o.mat(f["color"], f["material"])
    n, k = max(1, int(f["niveles"])), max(1, int(f.get("columnas") or 1))
    hueco = lambda q: np.clip(.62 + .38 * (q[:, 2] + D / 2) / D, .5, 1)
    for x in (-W / 2, W / 2 - g):
        o.caja(x, x + g, 0, H, -D / 2, D / 2, m, .0015, lambda q: np.where(np.abs(q[:, 0]) > W / 2 - g / 2, 1, hueco(q)))
    alto = (H - g) / n
    for i in range(n + 1):
        y = alto * i
        o.caja(-W / 2 + g, W / 2 - g, y, y + g, -D / 2 + .001, D / 2 - (.001 if 0 < i < n else 0), m, .0015, None if i == n else hueco)
    for j in range(1, k):
        x = -W / 2 + W * j / k
        o.caja(x - g / 2, x + g / 2, g, H - g, -D / 2 + .001, D / 2 - .001, m, .0015, hueco)
    if f.get("fondo", True):
        o.caja(-W / 2 + g, W / 2 - g, g, H - g, -D / 2, -D / 2 + .005, m, .001, lambda q: np.full(len(q), .72))
    return o


def piezas(t, f):
    """Armado libre: f["piezas"] = [{forma, x0..z1 de 0 a 1 (x izquierda-derecha, y piso-arriba, z atrás-adelante), eje, color, material}]."""
    W, H, D = t["w"] * IN, t["h"] * IN, t["d"] * IN
    o = Modelo()
    for q in f["piezas"]:
        c = (q["x0"] * W - W / 2, q["x1"] * W - W / 2, q["y0"] * H, q["y1"] * H, q["z0"] * D - D / 2, q["z1"] * D - D / 2)
        m = o.mat(q["color"], q["material"])
        if q["forma"] == "cilindro":
            o.cilindro(*c, q["eje"], m)
        else:
            o.caja(*c, m, .004 if q["material"] != "tela" else .010)
    return o


def unidas(ps, talla, aire=.012):
    """¿Todas las piezas forman un solo cuerpo? (ninguna flotando: se tocan o casi, a menos de 1.2 cm)."""
    e = np.array([talla["w"], talla["h"], talla["d"]], float) * IN
    B = np.array([[[q["x0"], q["y0"], q["z0"]], [q["x1"], q["y1"], q["z1"]]] for q in ps]) * e
    vistas, cola = {0}, [0]
    while cola:
        i = cola.pop()
        for j in range(len(B)):
            if j not in vistas and np.all(B[i, 0] - aire <= B[j, 1]) and np.all(B[j, 0] - aire <= B[i, 1]):
                vistas.add(j)
                cola.append(j)
    return len(vistas) == len(B)


MOLDES = {"baul": baul, "cajonera": cajonera, "estante": estante, "piezas": piezas}


def armar(talla, ficha):
    if ficha.get("molde") not in MOLDES or not all(talla.get(k) for k in ("w", "d", "h")):
        return None
    o = MOLDES[ficha["molde"]](talla, ficha)
    real = np.array([talla["w"], talla["h"], talla["d"]], float)
    return o if np.all(np.abs(o.medidas() - real) <= np.maximum(.02 * real, .15)) else None  # tamaño real o nada


# ---------- archivo GLB ----------
def _lin(c):
    c = np.clip(np.asarray(c, float) / 255, 0, 1)
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def textura(tipo, n=512):
    """Textura neutra del material (la tiñe el color medido). None = liso."""
    from PIL import Image
    rng = np.random.default_rng(7)

    def hilos(largo, fino):
        a = np.fft.rfft2(rng.normal(size=(n, n)))
        fy, fx = np.fft.fftfreq(n)[:, None], np.fft.rfftfreq(n)[None]
        a = np.fft.irfft2(a * np.exp(-2 * np.pi ** 2 * ((fx * largo) ** 2 + (fy * fino) ** 2)), s=(n, n))
        return a / a.std()
    if tipo == "tela":
        x = np.sin(2 * np.pi * np.arange(n) * 64 / n)
        im = 1 + .05 * hilos(12, .7) + .05 * hilos(12, .7).T + .07 * np.maximum(x[None], x[:, None]) - .04
    elif tipo == "madera":
        im = 1 + .045 * hilos(70, 1.6) + .035 * hilos(160, 7)
    else:
        return None
    b = io.BytesIO()
    Image.fromarray((np.clip(im * 225, 0, 255)).astype("u1")).convert("RGB").save(b, "JPEG", quality=82)
    return b.getvalue()


def glb(o, nombre=""):
    datos, vistas, acc, prim, imgs, mats = bytearray(), [], [], [], [], []

    def pon(d, t=None):
        datos.extend(b"\0" * (-len(datos) % 4))
        v = {"buffer": 0, "byteOffset": len(datos), "byteLength": len(d)}
        if t:
            v["target"] = t
        vistas.append(v)
        datos.extend(d)
        return len(vistas) - 1
    tex = {}
    for i, (color, tipo) in enumerate(o.mats):
        if tipo not in tex:
            j = textura(tipo)
            tex[tipo] = None if j is None else len(imgs)
            if j is not None:
                imgs.append({"mimeType": "image/jpeg", "bufferView": pon(j)})
        base = _lin(color) / (_lin([225] * 3) if tex[tipo] is not None else 1)
        pbr = {"baseColorFactor": [round(float(c), 4) for c in np.minimum(base, 1)] + [1], "metallicFactor": .25 if tipo == "metal" else 0,
               "roughnessFactor": {"tela": .96, "madera": .6, "metal": .5, "plastico": .55}[tipo]}
        if tex[tipo] is not None:
            pbr["baseColorTexture"] = {"index": tex[tipo]}
        mats.append({"name": tipo, "pbrMetallicRoughness": pbr, "doubleSided": True})
        P, N, U, T, L, s = [], [], [], [], [], 0
        esc = {"tela": .10, "madera": .5}.get(tipo, 1)
        for p, n, u, t, m, l in o.mallas:
            if m == i:
                P.append(p), N.append(n), U.append(u / esc), T.append(t + s), L.append(l)
                s += len(p)
        P, N, U, T, L = map(np.concatenate, (P, N, U, T, L))
        C = np.repeat((np.clip(L, 0, 1) * 65535).astype("<u2")[:, None], 4, 1)
        C[:, 3] = 65535
        ix = len(acc)
        for d, ty, c, k in ((P, "VEC3", 5126, "<f4"), (N, "VEC3", 5126, "<f4"), (U, "VEC2", 5126, "<f4"), (C, "VEC4", 5123, "<u2"), (T.reshape(-1), "SCALAR", 5125, "<u4")):
            a = {"bufferView": pon(d.astype(k).tobytes(), 34963 if ty == "SCALAR" else 34962), "componentType": c, "count": len(d), "type": ty}
            if d is P:
                a["min"], a["max"] = [float(x) for x in P.min(0)], [float(x) for x in P.max(0)]
            if ty == "VEC4":
                a["normalized"] = True
            acc.append(a)
        prim.append({"attributes": {"POSITION": ix, "NORMAL": ix + 1, "TEXCOORD_0": ix + 2, "COLOR_0": ix + 3}, "indices": ix + 4, "material": i})
    j = {"asset": {"version": "2.0", "generator": "Hogariva"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": nombre[:80]}],
         "meshes": [{"primitives": prim}], "materials": mats, "accessors": acc, "bufferViews": vistas, "buffers": [{"byteLength": len(datos)}]}
    if imgs:
        j.update(images=imgs, samplers=[{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
                 textures=[{"source": k, "sampler": 0} for k in range(len(imgs))])
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    datos.extend(b"\0" * (-len(datos) % 4))
    j["buffers"][0]["byteLength"] = len(datos)
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    return struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(datos)) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(datos), 0x4E4942) + bytes(datos)


def dibujo(o, lado=640, giro=28, alto=22):
    """JPEG del modelo (para el examen y para Telegram), sin tarjeta gráfica."""
    from PIL import Image
    g, e = np.radians(giro), np.radians(alto)
    R = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]]) @ np.array([[np.cos(g), 0, -np.sin(g)], [0, 1, 0], [np.sin(g), 0, np.cos(g)]])
    T = np.concatenate([p for p, *_ in o.mallas]) @ R.T
    c, k = (T.max(0) + T.min(0)) / 2, lado * .84 / max(np.ptp(T[:, 0]), np.ptp(T[:, 1]))
    im, Z = np.full((lado, lado, 3), 250.), np.full((lado, lado), -1e9)
    sol = np.array([-.35, .75, .56])
    for p, n, u, t, m, l in o.mallas:
        q, nn = (p @ R.T - c) * k, n @ R.T
        x, y = q[:, 0] + lado / 2, lado / 2 - q[:, 1]
        claro = l * (.78 + .36 * np.clip(nn @ sol, 0, 1))
        col = np.array(o.mats[m][0], float)
        for a, b, d in t:
            xs, ys = x[[a, b, d]], y[[a, b, d]]
            x0, x1, y0, y1 = int(max(0, xs.min())), int(min(lado - 1, np.ceil(xs.max()))), int(max(0, ys.min())), int(min(lado - 1, np.ceil(ys.max())))
            ar = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
            if abs(ar) < 1e-9 or x1 < x0 or y1 < y0:
                continue
            X, Y = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            w1 = ((X - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (Y - ys[0])) / ar
            w2 = ((xs[1] - xs[0]) * (Y - ys[0]) - (X - xs[0]) * (ys[1] - ys[0])) / ar
            w0 = 1 - w1 - w2
            z = w0 * q[a, 2] + w1 * q[b, 2] + w2 * q[d, 2]
            v = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6) & (z > Z[y0:y1 + 1, x0:x1 + 1])
            if v.any():
                Z[y0:y1 + 1, x0:x1 + 1][v] = z[v]
                im[y0:y1 + 1, x0:x1 + 1][v] = np.clip(col * (w0 * claro[a] + w1 * claro[b] + w2 * claro[d])[..., None], 0, 255)[v]
    b = io.BytesIO()
    Image.fromarray(im.astype("u1")).save(b, "JPEG", quality=88)
    return b.getvalue()


# ---------- entender el producto ----------
ENTENDER = """These are the photos of ONE product sold as "{titulo}" (model: "{modelo}"). It measures {w} in wide, {d} in deep, {h} in tall.
Decide if a simple 3D mold can represent it FAITHFULLY. Look at the product only, not at decoration or things placed on it or in it.
Molds:
- "baul": a closed rectangular box or ottoman with a flat lid on top. cols and filas = padded squares on the lid (columns along the
  width x rows along the depth; 0 and 0 if the lid is smooth). franjas = vertical panels on the front (0 if smooth). tapa = lid height / total height.
- "cajonera": open metal frame with a flat top, short straight legs and fabric drawers, each with a small pull. filas_cajones = drawers per row, top row first, for example [3,2].
- "estante": rectangular open bookcase with straight boards. niveles = open spaces from top to bottom, columnas = spaces side by side,
  fondo = true if it has a back board.
- "otro": anything else: round, curved, soft, with doors, baskets, wheels, visible side handles, slanted legs, folding arms, a glove, a bag, a tree...
diferencias = every visible part of the product that the chosen mold does not have (wheels, handles, doors, feet, curves). Empty list only if there are none.
colores = for each part, a clean spot of that color in one photo, without shadows or objects: photo number (from 1) and its position from
0 to 1. Parts: "principal" always; "marco" and "tapa" only for cajonera.
material of each part: tela, madera, metal or plastico.
Answer ONLY JSON: {{"molde": "otro", "cols": 0, "filas": 0, "franjas": 0, "tapa": 0.15, "filas_cajones": [], "niveles": 0, "columnas": 1,
"fondo": true, "diferencias": [], "colores": {{"principal": {{"foto": 1, "x": 0.5, "y": 0.5, "material": "tela"}}}}}}"""
EXAMEN = """Image A is the real product photo ("{titulo}"). Image B is our 3D model of it. A customer will use B to picture the product at home.
Compare SHAPE, NUMBER of parts (drawers, shelves, panels), PROPORTIONS and COLOR. Ignore background, decoration, light and camera angle.
A customer who received A after seeing B must not feel misled. List every difference that she would notice.
Answer ONLY JSON: {{"igual": true/false, "diferencias": ["..."]}}"""


def _color(img, x, y):
    """Color medido en la foto alrededor de un punto. None si el punto es una mezcla (borde, sombra, estampado)."""
    from PIL import Image
    im = np.asarray(Image.open(io.BytesIO(img)).convert("RGB"), float)
    h, w = im.shape[:2]
    k = max(3, int(min(h, w) * .015))
    cx, cy = int(np.clip(float(x), 0, 1) * (w - 1)), int(np.clip(float(y), 0, 1) * (h - 1))
    r = im[max(0, cy - k):cy + k + 1, max(0, cx - k):cx + k + 1].reshape(-1, 3)
    return None if r.std(0).max() > 26 else tuple(int(v) for v in np.median(r, 0))


def _leer(o, fotos):
    """De lo que dijo la IA a la ficha del molde. {} si no entra en ninguno."""
    if not isinstance(o, dict):
        return None
    m = o.get("molde")
    if m not in MOLDES or m == "piezas" or o.get("diferencias"):
        return {}
    try:
        f = {"molde": m}
        for parte, dest in (("principal", "color"), ("marco", "color_marco"), ("tapa", "color_tapa")):
            if parte != "principal" and m != "cajonera":
                continue
            c = o["colores"][parte]
            f[dest] = _color(fotos[int(c["foto"]) - 1], c["x"], c["y"])
            if f[dest] is None or int(c["foto"]) < 1:
                return {}
            f["material" if parte == "principal" else "material_" + parte] = c.get("material") if c.get("material") in MATERIALES else "plastico"
        if m == "baul":
            f.update(cols=int(o.get("cols") or 0), filas=int(o.get("filas") or 0), franjas=int(o.get("franjas") or 0), tapa=float(o.get("tapa") or .15))
            ok = f["cols"] <= 12 and f["filas"] <= 8 and f["franjas"] <= 40 and not (f["cols"] and f["franjas"])
        elif m == "cajonera":
            f["filas"] = [int(x) for x in o.get("filas_cajones") or []]
            ok = 1 <= len(f["filas"]) <= 8 and all(1 <= x <= 6 for x in f["filas"])
        else:
            f.update(niveles=int(o.get("niveles") or 0), columnas=int(o.get("columnas") or 1), fondo=bool(o.get("fondo")))
            ok = 1 <= f["niveles"] <= 12 and 1 <= f["columnas"] <= 8
        return f if ok else {}
    except (KeyError, IndexError, TypeError, ValueError):
        return {}


def entender(p, talla, fotos, ver=None):
    """La ficha del molde si DOS lecturas dicen lo mismo; {} si el producto no entra en un molde; None si la IA no contestó."""
    if ver is None:
        import ojos
        ver = ojos.ver
    pide = ENTENDER.format(titulo=p["titulo"][:120], modelo=str(p["mf"].get("variante") or "")[:100], **{k: talla[k] for k in "wdh"})
    bloques = [x for i, f in enumerate(fotos, 1) for x in (f"Photo {i}:", f)]
    a = _leer(ver(pide, bloques, max_tokens=700), fotos)
    if not a:
        return a
    b = _leer(ver(pide + "\nCount the parts carefully, one by one.", bloques, max_tokens=700), fotos)
    if not b:
        return b
    for k in set(a) | set(b):
        x, y = a.get(k), b.get(k)
        if k.startswith("color"):
            if max(abs(i - j) for i, j in zip(x, y)) > 38:
                return {}
        elif k == "tapa":
            if abs(x - y) > .08:
                return {}
        elif k == "franjas":
            if abs(x - y) > 2 or bool(x) != bool(y):
                return {}
        elif x != y:
            return {}
    return a


LIBRE = """These are the photos of ONE product sold as "{titulo}" (model: "{modelo}"). It measures {w} in wide, {d} in deep, {h} in tall.
Rebuild ONLY the product as a 3D model made of simple parts, like a carpenter's parts list: boxes and cylinders (legs, tubes, wheels).
Ignore decoration and things placed on it or in it. Coordinates go from 0 to 1 of the total size: x0,x1 left to right seen from the front, y0,y1 from
floor to top, z0,z1 from the back to the front. Parts must touch each other and together fill the whole size (0 to 1 on the three axes).
Open baskets or trays = a thin floor plus thin walls. Boards and walls need their real thickness. Repeat every repeated part (4 legs = 4 parts).
color = a clean spot of that part's color in one photo, without shadow: photo number (from 1) and position from 0 to 1.
material: tela, madera, metal or plastico. Maximum 60 parts.
posible = false if the product is soft, irregular, woven, a plant, a garment, a tool with curved shapes, or cannot be recognized when built like this.
{corrige}Answer ONLY JSON: {{"posible": true, "piezas": [{{"nombre": "left leg", "forma": "caja", "eje": "y", "x0": 0, "x1": 0.05, "y0": 0, "y1": 1, "z0": 0, "z1": 0.1,
"foto": 1, "x": 0.5, "y": 0.5, "material": "metal"}}]}}"""


def leer_piezas(o, talla, fotos):
    """(ficha o {}, qué está mal). El código no deja pasar piezas flotando, fuera de la medida o con un color que no se pudo medir."""
    if o.get("posible") is not True:
        return {}, "no se puede armar con piezas simples"
    ls = o.get("piezas") if isinstance(o.get("piezas"), list) else []
    if not 2 <= len(ls) <= 60:
        return {}, f"The list has {len(ls)} parts; it must have 2 to 60."
    ps, colores = [], []
    for i, q in enumerate(ls, 1):
        try:
            v = {k: float(q[k]) for k in ("x0", "x1", "y0", "y1", "z0", "z1")}
            if not all(-.02 <= x <= 1.02 for x in v.values()) or any(v[k + "1"] - v[k + "0"] < .002 for k in "xyz"):
                return {}, f"Part {i} ({q.get('nombre')}) is outside 0-1 or has no thickness."
            v = {k: min(1., max(0., x)) for k, x in v.items()}
            c = _color(fotos[max(1, int(q["foto"])) - 1], q["x"], q["y"])
        except (KeyError, IndexError, TypeError, ValueError):
            return {}, f"Part {i} is incomplete."
        if c is None:
            return {}, f"The color spot of part {i} ({q.get('nombre')}) is on an edge or shadow; choose a cleaner spot."
        c = next((x for x in colores if max(abs(a - b) for a, b in zip(x, c)) <= 14), c)  # el mismo color en todas sus piezas
        colores.append(c)
        ps.append({**v, "forma": "cilindro" if q.get("forma") == "cilindro" else "caja", "eje": q.get("eje") if q.get("eje") in ("x", "y", "z") else "y",
                   "color": c, "material": q.get("material") if q.get("material") in MATERIALES else "plastico"})
    for k, n in (("x", "width"), ("y", "height"), ("z", "depth")):
        a, b = min(q[k + "0"] for q in ps), max(q[k + "1"] for q in ps)
        if a > .03 or b < .97:
            return {}, f"Together the parts do not fill the whole {n} (they go from {a:.2f} to {b:.2f})."
        for q in ps:  # el total da la medida exacta
            q[k + "0"], q[k + "1"] = (q[k + "0"] - a) / (b - a), (q[k + "1"] - a) / (b - a)
    if not unidas(ps, talla):
        return {}, "Some parts are floating: every part must touch another one."
    return {"molde": "piezas", "piezas": ps}, ""


def libre(p, talla, fotos, ver=None, intentos=3):
    """(modelo, dibujo, nota) armado pieza por pieza y aprobado en el examen. (None, None, nota) si no quedó igual; None si la IA no contestó."""
    if ver is None:
        import ojos
        ver = ojos.ver
    bloques, corrige, nota = [x for i, f in enumerate(fotos, 1) for x in (f"Photo {i}:", f)], "", ""
    for _ in range(intentos):
        o = ver(LIBRE.format(titulo=p["titulo"][:120], modelo=str(p["mf"].get("variante") or "")[:100], corrige=corrige, **{k: talla[k] for k in "wdh"}), bloques, max_tokens=6000)
        if not isinstance(o, dict):
            return None
        ficha, nota = leer_piezas(o, talla, fotos)
        if not ficha and o.get("posible") is not True:
            break
        if ficha:
            m = armar(talla, ficha)
            if m:
                jpg = dibujo(m)
                ok, nota = examen(p["titulo"], fotos[0], jpg, ver)
                if ok is None:
                    return None
                if ok:
                    return m, jpg, ""
        corrige = f"Your previous attempt was rejected: {nota or 'it did not look like the product'}. Fix exactly that.\n"
    return None, None, nota


def examen(titulo, foto, jpg, ver=None):
    """¿El modelo es igual al producto real? Las dos revisiones tienen que decir que sí. None = la IA no contestó."""
    if ver is None:
        import ojos
        ver = ojos.ver
    for orden in (["Image A:", foto, "Image B:", jpg], ["Image B:", jpg, "Image A:", foto]):
        o = ver(EXAMEN.format(titulo=titulo[:120]), orden, max_tokens=300)
        if not isinstance(o, dict) or "igual" not in o:
            return None, ""
        if o["igual"] is not True:
            return False, "; ".join(str(x) for x in o.get("diferencias") or [])[:200]
    return True, ""


# ---------- Shopify ----------
def subir(gql, tok, producto_id, nombre, titulo, datos, enviar_http=None, espera=4):
    """Sube el GLB, espera a que Shopify lo procese y lo conecta. Devuelve el id del archivo o lanza error."""
    import time
    d = gql(tok, "mutation($i: [StagedUploadInput!]!) { stagedUploadsCreate(input: $i) { stagedTargets { url resourceUrl parameters { name value } } "
                 "userErrors { message } } }", {"i": [{"filename": nombre, "mimeType": "model/gltf-binary", "resource": "MODEL_3D", "fileSize": str(len(datos)), "httpMethod": "POST"}]})
    t = d.get("data", d)["stagedUploadsCreate"]["stagedTargets"][0]
    if enviar_http is None:
        import requests
        enviar_http = requests.post
    r = enviar_http(t["url"].split("/models/")[0].split("?")[0] + "/", data={x["name"]: x["value"] for x in t["parameters"]},
                    files={"file": (nombre, datos, "model/gltf-binary")}, timeout=90)
    if r.status_code not in (200, 201, 204):
        raise RuntimeError(f"Shopify no recibió el archivo ({r.status_code})")
    d = gql(tok, "mutation($f: [FileCreateInput!]!) { fileCreate(files: $f) { files { id } userErrors { message } } }",
            {"f": [{"alt": f"3D model of the {titulo}"[:120], "contentType": "MODEL_3D", "originalSource": t["resourceUrl"]}]})
    d = d.get("data", d)["fileCreate"]
    if d["userErrors"]:
        raise RuntimeError(d["userErrors"][0]["message"])
    fid = d["files"][0]["id"]
    for _ in range(30):
        x = gql(tok, "query($i: ID!) { node(id: $i) { ... on Model3d { fileStatus sources { url } } } }", {"i": fid})
        x = x.get("data", x)["node"] or {}
        if x.get("fileStatus") == "FAILED":
            raise RuntimeError("Shopify no pudo procesar el 3D")
        if x.get("fileStatus") == "READY" and x.get("sources"):
            return fid
        time.sleep(espera)
    raise RuntimeError("Shopify se demoró procesando el 3D")


MAX_POR_VUELTA = 2
VERSION = "|2"  # si el fabricante aprende algo nuevo, se sube el número y vuelve a mirar los que quedaron sin 3D


def correr(db=None, gql=None, tok=None, enviar=None, ver=None, bajar=None, subir_fn=None):
    from trabajador import supervisor_catalogo as sc
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    if bajar is None:
        from trabajador import coherencia
        bajar = coherencia._imagen
    n, puestos = 0, 0
    for p in sc.productos(gql, tok):
        mf = p["mf"]
        actual = mf.get("cj_pid") or mf.get("ae_pid")
        if not actual or mf.get("tres_d_rev") == actual + VERSION or mf.get("tres_d"):
            continue
        try:
            talla = json.loads(mf.get("talla") or "{}")
        except ValueError:
            talla = {}
        if not all(talla.get(k) for k in "wdh"):
            continue  # sin las tres medidas comprobadas no hay 3D (un guante, una bolsa, un árbol…)
        if n >= MAX_POR_VUELTA:
            break
        n += 1
        fid, nota = None, ""
        try:
            fotos = [f for f in (bajar(u) for u in p["fotos"][:6]) if f]
            ficha = entender(p, talla, fotos, ver) if fotos else None
            if ficha is None:
                continue
            o = armar(talla, ficha) if ficha else None
            if o:
                ok, nota = examen(p["titulo"], fotos[0], dibujo(o), ver)
                if ok is None:
                    continue
                o = o if ok else None
            if not o:  # no entra en un molde (o no quedó igual): pieza por pieza
                x = libre(p, talla, fotos, ver)
                if x is None:
                    continue
                o, _, nota = x
            if o:
                fid = (subir_fn or subir)(gql, tok, p["id"], f"hogariva-{p['handle'][:40]}-3d.glb", p["titulo"], glb(o, p["titulo"]))
        except Exception as e:
            print("3D:", p["handle"], str(e)[:200], flush=True)
            continue  # se intenta en la próxima vuelta
        m = [("tres_d_rev", "single_line_text_field", actual + VERSION)] + ([("tres_d", "file_reference", fid)] if fid else [])
        r = gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                {"m": [{"ownerId": p["id"], "namespace": "hogariva", "key": k, "type": t, "value": v} for k, t, v in m]}) or {}
        if (r.get("data", r).get("metafieldsSet") or {}).get("userErrors"):
            print("3D:", p["handle"], str(r)[:200], flush=True)
        elif fid:
            puestos += 1
            enviar(f"🧊 Puse el 3D de «{p['titulo'][:60]}» en su página (a tamaño real y comparado con la foto).\nMíralo: {p['url']}\n"
                   "Si no te convence, dímelo y lo quito.")
        else:
            print("3D:", p["handle"], "sin 3D:", nota, flush=True)
            enviar(f"🧊 «{p['titulo'][:60]}» se queda sin 3D: lo intenté y no quedó igual al real. Su página muestra el dibujo a escala. No tienes que hacer nada.")
    return {"revisados": n, "puestos": puestos}


def main():
    json.dump(correr(), open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
