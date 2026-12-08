from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import shutil
import statistics as st
import sys
from html import escape
from pathlib import Path

import herramientas as hr
import sankey as sk

BASE = Path(__file__).resolve().parent
SITIO = BASE / "sitio"
CALIDAD = BASE / "datos" / "calidad"
CANTIDAD = BASE / "datos" / "cantidad"
HOJA_CALIDAD = "https://docs.google.com/spreadsheets/d/1JmTnOfDZA8GSx9NyVz3s57x9MySb9bF3ZSmLdEv9fjs/edit"
CARPETA_ESTACIONES = "https://drive.google.com/drive/folders/11bVrt0TpFmuOulOY1lze0myIv94iNP9t"
REPOSITORIO = "https://github.com/Andymsan/calidad-agua-rio-tula"
# Con False la página publica solo cantidad: quita la sección de calidad, el Sankey y la DBO del diagrama de flujo.
MOSTRAR_CALIDAD = False
PARAMETROS = ["DBO_TOT", "DQO_TOT", "SST", "E_COLI", "COLI_FEC", "N_TOT", "P_TOT", "N_NH3", "OD_MG/L"]
DESCARGAS = [
    (CALIDAD / "sitios.csv", "Sitios de monitoreo de calidad"),
    (CALIDAD / "resultados.csv", "Resultados de calidad (formato largo)"),
    (CALIDAD / "parametros.csv", "Parámetros y límites NOM-001"),
    (CANTIDAD / "caudales_diarios.csv", "Caudal diario por estación"),
    (CANTIDAD / "niveles.csv", "Niveles cada 10 minutos"),
    (CANTIDAD / "resumen_estaciones.csv", "Resumen de estaciones"),
    (CANTIDAD / "balance_periodos.csv", "Caudal promedio por periodo (periodo común)"),
    (CANTIDAD / "referencias_balance.csv", "Presa Requena y PTAR Atotonilco, agosto–octubre 2018–2025"),
    (CANTIDAD / "revision.csv", "Revisión de niveles"),
    (CANTIDAD / "curvas.csv", "Curvas gasto-elevación"),
    (CANTIDAD / "estaciones.csv", "Estaciones y referencia de nivel"),
]


def _csv(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def datos_calidad() -> dict:
    sitios = _csv(CALIDAD / "sitios.csv")
    idx = {s["clave_sitio"]: i for i, s in enumerate(sitios)}
    params = {p["parametro"]: p for p in _csv(CALIDAD / "parametros.csv")}
    resultados = [r for r in _csv(CALIDAD / "resultados.csv") if r["parametro"] in PARAMETROS and r["valor"]]
    fechas = {}
    for r in resultados:
        fechas.setdefault(r["muestreo"], []).append(r["fecha"])
    muestreos = sorted(fechas, key=lambda m: (st.median(dt.date.fromisoformat(f).toordinal() for f in fechas[m]), m))
    valores = {p: [] for p in PARAMETROS}
    for r in resultados:
        if r["clave_sitio"] in idx:
            valores[r["parametro"]].append([idx[r["clave_sitio"]], muestreos.index(r["muestreo"]), r["fecha"],
                                            float(r["valor"]), r["signo"]])
    return dict(
        sitios=[dict(c=s["clave_sitio"], n=s["nombre"], cu=s["cuerpo_agua"], mu=s["municipio"], ed=s["estado"],
                     lat=float(s["latitud"]) if s["latitud"] else None, lon=float(s["longitud"]) if s["longitud"] else None)
                for s in sitios],
        parametros=[dict(id=p, n=params.get(p, {}).get("nombre", p), u=params.get(p, {}).get("unidad", ""),
                         lim=float(params[p]["limite_nom001"]) if params.get(p, {}).get("limite_nom001") else None,
                         ex=params.get(p, {}).get("explicacion_corta", ""))
                    for p in PARAMETROS if valores[p]],
        muestreos=muestreos,
        valores={p: v for p, v in valores.items() if v})


def datos_cantidad() -> dict:
    estaciones = [e for e in _csv(CANTIDAD / "estaciones.csv")]
    diarios = {}
    for r in _csv(CANTIDAD / "caudales_diarios.csv"):
        if r["caudal_promedio_m3s"]:
            diarios.setdefault(r["estacion"], []).append([r["fecha"], float(r["caudal_promedio_m3s"]),
                                                          int(r["lecturas_caudal"])])
    resumen = _csv(CANTIDAD / "resumen_estaciones.csv")
    revision = _csv(CANTIDAD / "revision.csv")
    niveles = _csv(CANTIDAD / "niveles.csv")
    return dict(
        estaciones=[dict(e=e["estacion"], curva=e["curva"], orden=int(e["orden_rio"]) if e["orden_rio"] else None,
                         tramo=e["tramo"], lat=float(e["latitud"]) if e["latitud"] else None,
                         lon=float(e["longitud"]) if e["longitud"] else None, desde=e["referencia_desde"], nota=e["nota"])
                    for e in estaciones],
        diarios=diarios,
        resumen=resumen,
        revision=revision,
        lecturas=dict(desde=niveles[0]["fecha_hora"], hasta=niveles[-1]["fecha_hora"], n=len(niveles)))


def _km(a: float, b: float, c: float, d: float) -> float:
    import math
    a, b, c, d = map(math.radians, (a, b, c, d))
    return 2 * 6371 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


def datos_flujo() -> dict:
    """Caudal por periodo y DBO más reciente del sitio de calidad ligado a cada estación."""
    sitios = {s["clave_sitio"]: s for s in _csv(CALIDAD / "sitios.csv")}
    dbo = {}
    for r in _csv(CALIDAD / "resultados.csv"):
        if r["parametro"] == "DBO_TOT" and r["valor"]:
            if r["clave_sitio"] not in dbo or r["fecha"] > dbo[r["clave_sitio"]]["fecha"]:
                dbo[r["clave_sitio"]] = dict(fecha=r["fecha"], valor=float(r["valor"]), signo=r["signo"], muestreo=r["muestreo"])
    estaciones = {}
    for e in _csv(CANTIDAD / "estaciones.csv"):
        s = sitios.get(e.get("sitio_calidad", ""))
        estaciones[e["estacion"]] = dict(
            tramo=e["tramo"],
            sitio=e.get("sitio_calidad", ""),
            nombre_sitio=s["nombre"] if s else "",
            km=round(_km(float(e["latitud"]), float(e["longitud"]), float(s["latitud"]), float(s["longitud"])), 2)
            if s and e["latitud"] and s["latitud"] else None,
            dbo=dbo.get(e.get("sitio_calidad", "")))
    periodos = []
    for r in _csv(CANTIDAD / "balance_periodos.csv"):
        periodos.append(dict(nombre=r["periodo"], desde=r["desde"], hasta=r["hasta"], lecturas=int(r["lecturas"]),
                             q={k[:-4]: float(v) for k, v in r.items() if k.endswith("_m3s") and v}))
    return dict(estaciones=estaciones, periodos=periodos, referencias=referencias_balance())


def referencias_balance() -> dict:
    """Promedio de Requena y Atotonilco por mes (8, 9, 10) y para todo agosto–octubre, en los años con dato."""
    ruta = CANTIDAD / "referencias_balance.csv"
    if not ruta.exists():
        return {}
    filas = _csv(ruta)
    salida = {}
    for clave, meses in (("comun", (8, 9, 10)), ("8", (8,)), ("9", (9,)), ("10", (10,))):
        sel = [r for r in filas if int(r["fecha"][5:7]) in meses]
        ref = {}
        for campo in ("requena", "atotonilco_recibida", "atotonilco_regreso"):
            v = [float(r[campo]) for r in sel if r[campo]]
            anios = sorted({r["fecha"][:4] for r in sel if r[campo]})
            ref[campo] = dict(valor=round(st.mean(v), 3), desde=anios[0], hasta=anios[-1], dias=len(v)) if v else None
        salida[clave] = ref
    return salida


def sankey_html() -> str:
    nodos = hr.leer_nodos(BASE / "datos" / "nodos.csv")
    flujos = hr.leer_flujos(BASE / "datos" / "flujos.csv", nodos)
    lz = hr.Lienzo()
    hr.calcular_layout(nodos, flujos, lz)
    partes = []
    for paleta, oculto in (("estandar", False), ("daltonismo", True)):
        s = sk.construir_svg(nodos, flujos, lz, paleta, interactivo=True)
        partes.append(s.replace("<svg ", f'<svg data-paleta="{paleta}"{" hidden" if oculto else ""} ', 1))
    return "\n".join(partes)


PLANTILLA = Path(__file__).resolve().parent / "pagina" / "plantilla.html"


def filtrar_calidad(html: str, mostrar: bool) -> str:
    """Deja o quita los bloques marcados de calidad (<!--calidad-->, /*calidad*/) y su alternativa (<!--sin-calidad-->)."""
    quitar, dejar = (("sin-calidad",), ("calidad",)) if mostrar else (("calidad",), ("sin-calidad",))
    for marca in quitar:
        html = re.sub(rf"<!--{marca}-->.*?<!--/{marca}-->", "", html, flags=re.S)
        html = re.sub(rf"/\*{marca}\*/.*?/\*/{marca}\*/", "", html, flags=re.S)
    for marca in dejar:
        html = re.sub(rf"<!--/?{marca}-->|/\*/?{marca}\*/", "", html)
    return html


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Genera la página pública en sitio/.")
    ap.add_argument("--salida", type=Path, default=SITIO)
    args = ap.parse_args(argv)
    salida = args.salida
    if salida.exists():
        shutil.rmtree(salida)
    (salida / "datos").mkdir(parents=True)
    (salida / "img").mkdir()

    ahora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-6)))
    flujo = datos_flujo()
    if not MOSTRAR_CALIDAD:
        flujo["calidad"] = False
        flujo["estaciones"] = {e: dict(tramo=v["tramo"]) for e, v in flujo["estaciones"].items()}
    datos = dict(calidad=datos_calidad() if MOSTRAR_CALIDAD else {}, cantidad=datos_cantidad(), flujo=flujo,
                 generado=ahora.strftime("%d/%m/%Y %H:%M"),
                 enlaces=dict(hoja=HOJA_CALIDAD, estaciones=CARPETA_ESTACIONES, repo=REPOSITORIO))
    descargas = []
    for ruta, nombre in DESCARGAS:
        if ruta.exists() and (MOSTRAR_CALIDAD or ruta.parent != CALIDAD):
            shutil.copy2(ruta, salida / "datos" / ruta.name)
            descargas.append(f'<li><a href="datos/{escape(ruta.name)}" download>{escape(nombre)}</a>'
                             f' <span class="tenue">{ruta.stat().st_size / 1e6:.1f} MB</span></li>')
    for img in ("calidad-agua-rio-tula.png", "calidad-agua-rio-tula_daltonismo.png", "calidad-agua-rio-tula.svg"):
        if MOSTRAR_CALIDAD and (BASE / "salida" / img).exists():
            shutil.copy2(BASE / "salida" / img, salida / "img" / img)
            descargas.append(f'<li><a href="img/{img}" download>Sankey: {img}</a></li>')

    js = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = PLANTILLA.read_text(encoding="utf-8")
    html = filtrar_calidad(html, MOSTRAR_CALIDAD)
    titulo = "Río Tula: calidad y cantidad del agua" if MOSTRAR_CALIDAD else "Río Tula: caudales"
    for clave, valor in (("{{TITULO}}", titulo), ("{{SANKEY}}", sankey_html() if MOSTRAR_CALIDAD else ""), ("{{DATOS}}", js), ("{{DESCARGAS}}", "\n".join(descargas)),
                         ("{{GENERADO}}", datos["generado"]), ("{{ESTILO_SANKEY}}", sk.ESTILO_SVG)):
        html = html.replace(clave, valor)
    (salida / "index.html").write_text(html, encoding="utf-8")
    (salida / ".nojekyll").write_text("", encoding="utf-8")
    c, q = datos["calidad"], datos["cantidad"]
    cal = f"{len(c['sitios'])} sitios, {sum(len(v) for v in c['valores'].values())} valores, " if c else "sin calidad, "
    print(f"sitio/index.html: {len(html) / 1e6:.2f} MB | {cal}{len(q['diarios'])} estaciones con caudal")
    return 0


if __name__ == "__main__":
    sys.exit(main())
