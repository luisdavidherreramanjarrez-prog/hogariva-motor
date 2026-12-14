"""Parámetros por FASE del negocio (ticket medio). Decisión de Luis, 10-dic-2026:

- TESTEO: menos exigente, para llegar al volumen de 4 productos al día. Aquí se descubre qué vende.
- ESCALAMIENTO: más exigente, porque ahí se invierte más en el producto (cuenta monoproducto, más videos).

Un solo lugar para cambiar los números. Cada producto se evalúa con los de su fase.
Hoy la búsqueda y la validación trabajan en TESTEO; ESCALAMIENTO se usa para decidir qué producto escalar.
"""
import os

FASES = {
    "testeo": {
        # Reforma 10-dic (Luis): testeo FÁCIL para llegar a 4 al día. El filtro fino es la validación
        # (mismo producto en el proveedor + margen en 9 países) y la venta real; aquí no se descarta por poco.
        "productos_dia": 4,            # meta del Blueprint (2.1)
        # Luis (14-dic): "hazlo lo más flexible para que valide 4 al día... la única regla que queda es que no esté en
        # Instagram". Los comentarios, la intención y el puntaje se siguen midiendo (para aprender) pero ya no descartan.
        "solo_instagram": True,
        "min_ahorro_lleva2": 25,       # % de ahorro del Lleva 2 por debajo del cual se AVISA (no descarta: Luis decide)
        # Tendencia del producto
        "e1_dias": None,                # sin ventana: en testeo cuentan todos los videos del producto (Luis, 10-dic)
        "e1_min_creadores": 1,          # Luis (12-dic): 1 creador basta en testeo
        "e1_un_creador_vel": 1500,      # 1 solo creador sirve si su video crece (vistas/día). 12-dic: 5000 dejaba 14 por fuera
        "e1_min_vel_mediana": 300,      # vistas por día (mediana de todos sus videos, viejos incluidos)
        "e1_max_saturacion": 0.70,      # % de videos con +1 millón
        "relleno": True,                # si no llegan 6, completa con los mejores que quedaron cerca
        # Video ganador
        "e3_max_dias": 90,              # Luis (12-dic)
        "e3_min_comentarios": 20,       # Luis (12-dic): los comentarios separan el video que VENDE del que entretiene
        "e3_min_coment_por_vista": 0.001,  # y en proporción a las vistas: 1 comentario por cada 1.000 vistas
        "e3_viejo_dias": 60, "e3_viejo_max_vistas": 50000, "e3_viejo_min_comentarios": 3,
        # Clientas (comentarios)
        # Balance (Luis, 10-dic): ni tan flojo que pierda el sentido del negocio ni tan exigente que no llegue nada.
        "min_comentarios_clientas": 20,
        "min_intencion": 20,            # % que quiere comprar (precio, link, dónde lo compro)
        "min_intencion_icp": 15,        # % de comentarios de mujeres 30+ hispanohablantes que quieren comprar (lo mide la IA)
        "max_quejas": 10,               # % de quejas
        "min_paises": 3,                # se debe poder vender (envío ≤12 USD y ≤35 días) en al menos 3 de los 9 países
        # Puntaje final mínimo para llegar a Revisar (búsqueda automática)
        "min_puntaje_final": 50,
        # Carril FLEXIBLE (Luis, 12-dic): prueba A/B. Hasta 2 productos al día entran con estos mínimos más bajos y se
        # marcan "flexible"; los que cumplen todo lo de arriba son "estricto". Con las ventas y leads de cada carril se
        # sabe si cada parámetro de verdad importa.
        "flexible": {"cupo_dia": 2, "e3_min_comentarios": 10, "e3_min_coment_por_vista": 0.0005,
                     "min_comentarios_clientas": 10, "min_intencion": 12, "min_intencion_icp": 8, "max_quejas": 15,
                     "min_puntaje_final": 40},
    },
    "escalamiento": {
        "productos_dia": None,          # no busca productos nuevos: trabaja los que ya vendieron
        "e1_dias": 14,
        "e1_min_creadores": 5,
        "e1_un_creador_vel": None,
        "e1_min_vel_mediana": 10000,
        "e1_max_saturacion": 0.30,
        "relleno": False,
        "e3_max_dias": 21,
        "e3_min_comentarios": 100,
        "e3_viejo_dias": 60, "e3_viejo_max_vistas": 30000, "e3_viejo_min_comentarios": 30,
        "min_comentarios_clientas": 50,
        "min_ahorro_lleva2": 25,
        "min_intencion": 30,
        "min_intencion_icp": 25,
        "max_quejas": 5,
        "min_paises": 3,
        "min_puntaje_final": 70,
    },
}


def fase_actual():
    f = os.environ.get("FASE", "testeo").strip().lower()
    return f if f in FASES else "testeo"


def P(fase=None):
    return dict(FASES[fase or fase_actual()])
