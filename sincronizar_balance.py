from __future__ import annotations

import argparse
import csv
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import herramientas as hr

HOJA_ID = "1r5Z7RbGeWAXI4C97aFJV5pqCrqonXo0qn27zY4D_R4o"
URL_EXPORTAR = "https://docs.google.com/spreadsheets/d/{id}/export?format=xlsx"
HOJA_REFERENCIAS = "Referencias 2018-2025"
COLUMNAS = {"Requena: salida total": "requena",
            "Atotonilco: agua recibida": "atotonilco_recibida",
            "Atotonilco: regreso al río": "atotonilco_regreso"}
DESTINO = Path(__file__).resolve().parent / "datos" / "cantidad" / "referencias_balance.csv"


def _fecha(texto: str) -> str:
    """Convierte dd/mm/aaaa o número de serie de Excel a aaaa-mm-dd."""
    if "/" in texto:
        d, m, a = texto.split("/")
        return f"{a}-{int(m):02d}-{int(d):02d}"
    return hr.fecha_excel(float(texto))[:10]


def descargar(hoja_id: str) -> dict[str, list[list[str]]]:
    peticion = urllib.request.Request(URL_EXPORTAR.format(id=hoja_id), headers={"User-Agent": "calidad-agua-rio-tula"})
    with urllib.request.urlopen(peticion, timeout=120) as r:
        contenido = r.read()
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "balance.xlsx"
        ruta.write_bytes(contenido)
        if not zipfile.is_zipfile(ruta):
            raise RuntimeError("La respuesta no es un .xlsx; revise que la hoja se pueda ver con el enlace.")
        return hr.leer_xlsx(ruta)


def extraer_referencias(hojas: dict[str, list[list[str]]]) -> list[list[str]]:
    if HOJA_REFERENCIAS not in hojas:
        raise RuntimeError(f"Falta la hoja «{HOJA_REFERENCIAS}».")
    filas = hojas[HOJA_REFERENCIAS]
    i = next(n for n, f in enumerate(filas) if f and f[0].strip() == "Fecha")
    encabezado = [c.strip() for c in filas[i]]
    idx = {COLUMNAS[c]: encabezado.index(c) for c in COLUMNAS}
    salida = []
    for f in filas[i + 1:]:
        if not f or not f[0].strip():
            continue
        valores = []
        for clave in COLUMNAS.values():
            c = f[idx[clave]].strip() if idx[clave] < len(f) else ""
            valores.append(f"{float(c):.3f}" if c else "")
        salida.append([_fecha(f[0].strip())] + valores)
    return sorted(salida)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Descarga de Google Drive los caudales de referencia de Requena y Atotonilco.")
    ap.add_argument("--id", default=HOJA_ID)
    args = ap.parse_args(argv)
    filas = extraer_referencias(descargar(args.id))
    with DESTINO.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fecha"] + list(COLUMNAS.values()))
        w.writerows(filas)
    print(f"{DESTINO.name}: {len(filas)} días, {filas[0][0]} a {filas[-1][0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
