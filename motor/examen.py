"""Examen del cerebro: corre el gestor con videos reales cuya respuesta correcta ya conocemos (examen/casos.json)
y dice cuáles acierta. NO toca el tablero ni Shopify. Correrlo antes de activar cualquier cambio."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import gestor  # noqa: E402
import radar  # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")


def main():
    casos = json.load(open(os.path.join(RAIZ, "examen", "casos.json"), encoding="utf-8"))
    solo = os.environ.get("SOLO", "").strip()
    if solo:
        casos = [c for c in casos if solo in c["video"] or solo.lower() in c["producto"].lower()]
    gestor.SOURCING_MAX = 0  # el examen no le pide encargos a CJ
    tok, fx = radar.cj_token(), radar.tasas()
    filas, ok = [], 0
    for c in casos:
        t0 = time.time()
        print(f"\n===== {c['producto']} · {c['video']}", flush=True)
        try:
            r, _ = gestor.procesar(tok, fx, c["video"], set())
        except Exception as e:
            r = {"estado": "error", "motivo": f"el código falló: {e}"}
        bien = r.get("estado") in c["esperado"]
        ok += bien
        filas.append({"producto": c["producto"], "esperado": " o ".join(c["esperado"]), "salio": r.get("estado"),
                      "bien": bien, "motivo": str(r.get("motivo", ""))[:200], "proveedor": r.get("proveedor", ""), "minutos": round((time.time() - t0) / 60, 1)})
    print("\n\n================ RESULTADO DEL EXAMEN ================")
    for f in filas:
        print(f"{'✅' if f['bien'] else '❌'} {f['producto'][:40]:40} esperado: {f['esperado']:22} salió: {str(f['salio']):15} "
              f"({f['minutos']} min) {'' if f['bien'] else '· ' + f['motivo']} {f['proveedor']}")
    print(f"\nNota: {ok}/{len(filas)}")
    json.dump({"nota": f"{ok}/{len(filas)}", "casos": filas}, open("resultado.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as s:
            s.write(f"## Examen del cerebro: {ok}/{len(filas)}\n\n| | Producto | Esperado | Salió | Motivo |\n|---|---|---|---|---|\n")
            for f in filas:
                s.write(f"| {'✅' if f['bien'] else '❌'} | {f['producto']} | {f['esperado']} | {f['salio']} | {f['motivo'][:120]} |\n")
    sys.exit(0 if ok == len(filas) else 1)


if __name__ == "__main__":
    main()
