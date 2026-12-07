from __future__ import annotations

import argparse
import csv
import hashlib
import html
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

CARPETA_ID = "11bVrt0TpFmuOulOY1lze0myIv94iNP9t"
URL_CARPETA = "https://drive.google.com/embeddedfolderview?id={id}"
URL_ARCHIVO = "https://drive.google.com/uc?export=download&id={id}"
DESTINO = Path(__file__).resolve().parent / "datos" / "gasir"
INDICE = DESTINO / "indice.csv"
AGENTE = {"User-Agent": "Mozilla/5.0 (calidad-agua-rio-tula)"}


def _leer(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=180) as r:
        return r.read()


def listar(carpeta_id: str) -> list[tuple[str, str]]:
    """Archivos .xlsx de una carpeta de Drive compartida con «cualquier persona con el enlace»."""
    pagina = _leer(URL_CARPETA.format(id=carpeta_id)).decode("utf-8", "replace")
    ids = re.findall(r'id="entry-([A-Za-z0-9_-]{20,})"', pagina)
    titulos = [html.unescape(t) for t in re.findall(r'class="flip-entry-title">([^<]+)<', pagina)]
    if len(ids) != len(titulos):
        raise RuntimeError("No se pudo leer la lista de la carpeta de Drive")
    return [(i, t) for i, t in zip(ids, titulos) if t.lower().endswith(".xlsx")]


def _nombre(titulo: str, archivo_id: str) -> str:
    base = re.sub(r"[^\w\-. ()]", "_", titulo[:-5]).strip()
    return f"{base} [{archivo_id[:8]}].xlsx"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Descarga las bases de niveles de la carpeta Estaciones de Drive.")
    ap.add_argument("--carpeta", default=CARPETA_ID)
    args = ap.parse_args(argv)

    DESTINO.mkdir(parents=True, exist_ok=True)
    previo = {}
    if INDICE.exists():
        with open(INDICE, encoding="utf-8-sig", newline="") as fh:
            previo = {f["id"]: f for f in csv.DictReader(fh)}

    archivos = listar(args.carpeta)
    if not archivos:
        raise RuntimeError("La carpeta de Drive no tiene archivos .xlsx")
    indice, nuevos = [], 0
    for archivo_id, titulo in archivos:
        contenido = _leer(URL_ARCHIVO.format(id=archivo_id))
        if not contenido.startswith(b"PK"):
            raise RuntimeError(f"«{titulo}» no se descargó como .xlsx; revise que se pueda ver con el enlace")
        huella = hashlib.sha256(contenido).hexdigest()
        nombre = previo.get(archivo_id, {}).get("archivo") or _nombre(titulo, archivo_id)
        ruta = DESTINO / nombre
        if previo.get(archivo_id, {}).get("sha256") != huella or not ruta.exists():
            temporal = ruta.with_suffix(".tmp")
            temporal.write_bytes(contenido)
            if not zipfile.is_zipfile(temporal):
                temporal.unlink()
                raise RuntimeError(f"«{titulo}» está dañado")
            temporal.replace(ruta)
            nuevos += 1
            print(f"descargado  {titulo} ({len(contenido) / 1e6:.1f} MB)")
        else:
            print(f"sin cambios {titulo}")
        indice.append(dict(id=archivo_id, titulo=titulo, archivo=nombre, sha256=huella, bytes=len(contenido)))

    quitados = [f for i, f in previo.items() if i not in {a for a, _ in archivos}]
    for f in quitados:
        (DESTINO / f["archivo"]).unlink(missing_ok=True)
        print(f"retirado    {f['titulo']} (ya no está en Drive)")
    with open(INDICE, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "titulo", "archivo", "sha256", "bytes"])
        w.writeheader()
        w.writerows(indice)
    print(f"{len(indice)} bases en Drive; {nuevos} nuevas o cambiadas; {len(quitados)} retiradas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
