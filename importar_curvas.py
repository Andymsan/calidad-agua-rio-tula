from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import herramientas as hr

BASE = Path(__file__).resolve().parent
MAESTRO = Path(r"D:\03_Trabajo\01_SEMARNAT\01_Rio Tula\04_Inundaciones\06_Curvas gasto-elevacion"
               r"\Curvas Gasto - Elevacion (maestro).xlsx")
SALIDA = BASE / "datos" / "cantidad" / "curvas.csv"


def _num(x: str) -> float | None:
    try:
        return float(x)
    except ValueError:
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Copia las curvas gasto-elevación del archivo maestro a datos/cantidad/curvas.csv.")
    ap.add_argument("--maestro", type=Path, default=MAESTRO)
    args = ap.parse_args(argv)

    libro = hr.leer_xlsx(args.maestro)
    estaciones = [f[1] for f in libro["Perfil"][1:] if len(f) > 1 and f[1]]
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["curva", "elevacion_msnm", "caudal_m3s"])
        for e in estaciones:
            puntos = sorted((round(_num(f[0]), 2), _num(f[1])) for f in libro[e][1:]
                            if len(f) > 1 and _num(f[0]) and _num(f[1]) is not None)
            saltos = [b[0] - a[0] for a, b in zip(puntos, puntos[1:]) if round((b[0] - a[0]) * 100) != 1]
            if saltos:
                raise ValueError(f"La curva {e} no avanza de centímetro en centímetro")
            for x, q in puntos:
                w.writerow([e, f"{x:.2f}", f"{q:.10g}"])
            print(f"{e:<10} {len(puntos):4d} puntos, {puntos[0][0]:.2f} a {puntos[-1][0]:.2f} msnm")
    return 0


if __name__ == "__main__":
    sys.exit(main())
