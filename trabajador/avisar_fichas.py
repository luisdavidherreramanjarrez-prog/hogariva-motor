"""Cada 3 minutos: manda por Telegram la tarjeta de cada producto nuevo en Revisar (foto, proveedor, presupuesto por
país y botones para decidir), venga de la búsqueda automática, de Hermes o del formulario del panel."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    from trabajador import avisar, limpiar_repetidos
    try:  # primero: lo que Luis ya rechazó no vuelve, y no hay dos tarjetas del mismo producto
        c = limpiar_repetidos.main()
    except Exception as e:
        c = 0
        print("no pude limpiar repetidos:", str(e)[:120])
    n = avisar.mandar_fichas_nuevas()
    json.dump({"nota": f"{n} tarjetas nuevas enviadas" + (f" · {c} repetidas o ya rechazadas cerradas" if c else "")},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
