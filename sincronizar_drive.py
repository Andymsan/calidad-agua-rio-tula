# -*- coding: utf-8 -*-
"""Descarga la hoja «Datos calidad - Tula - Tableau» de Google Drive.

La hoja debe estar compartida como «cualquier persona con el enlace puede ver».
El archivo se guarda en datos/gerencia/datos_calidad_tula_drive.xlsx, que es
la entrada de importar_datos.py.

Uso:
    python sincronizar_drive.py [--id ID_DE_LA_HOJA]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HOJA_ID = "1JmTnOfDZA8GSx9NyVz3s57x9MySb9bF3ZSmLdEv9fjs"
URL_EXPORTAR = "https://docs.google.com/spreadsheets/d/{id}/export?format=xlsx"
URL_EDITAR = "https://docs.google.com/spreadsheets/d/{id}/edit"
DESTINO = Path(__file__).resolve().parent / "datos" / "gerencia" / "datos_calidad_tula_drive.xlsx"
HOJAS_REQUERIDAS = ("Resultados", "Homogéneo", "Diccionario Tableau", "Diccionario completo")


def descargar(hoja_id: str, destino: Path) -> int:
    """Descarga la hoja como .xlsx y reemplaza el destino solo si el archivo es válido."""
    peticion = urllib.request.Request(URL_EXPORTAR.format(id=hoja_id), headers={"User-Agent": "calidad-agua-rio-tula"})
    with urllib.request.urlopen(peticion, timeout=120) as r:
        contenido = r.read()
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False, dir=destino.parent) as tmp:
        tmp.write(contenido)
        temporal = Path(tmp.name)
    try:
        if not zipfile.is_zipfile(temporal):
            raise RuntimeError("La respuesta no es un .xlsx; revise que la hoja se pueda ver con el enlace.")
        import herramientas as hr
        faltantes = [h for h in HOJAS_REQUERIDAS if h not in hr.leer_xlsx(temporal)]
        if faltantes:
            raise RuntimeError(f"Faltan hojas en el archivo descargado: {', '.join(faltantes)}")
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)
    return len(contenido)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", default=HOJA_ID)
    args = ap.parse_args(argv)
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    tam = descargar(args.id, DESTINO)
    print(f"{DESTINO.name}: {tam / 1e6:.1f} MB descargados")
    return 0


if __name__ == "__main__":
    sys.exit(main())
