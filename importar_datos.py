# -*- coding: utf-8 -*-
"""Integra las bases de calidad del agua en tablas homogéneas.

Entradas (datos/gerencia/):
    datos_calidad_tula_drive.xlsx        hojas Resultados, Homogéneo, Diccionario Tableau,
                                            Diccionario completo
    campana_2026-1_sitios_resultados.xlsx   hojas Sitios, Resultados, Simbología

Salidas (datos/calidad/):
    sitios.csv       un registro por sitio de monitoreo
    resultados.csv   formato largo: un registro por sitio, fecha y parámetro
    parametros.csv   nombre, unidad, categoría, explicación y límite NOM-001

Uso:
    python importar_datos.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import herramientas as hr

BASE = Path(__file__).resolve().parent
ENTRADA = BASE / "datos" / "gerencia"
SALIDA = BASE / "datos" / "calidad"

HISTORICO = "datos_calidad_tula_drive.xlsx"
CAMPANA = "campana_2026-1_sitios_resultados.xlsx"

# Claves de la campaña 2026 que en el histórico tienen otro nombre.
EQUIVALENCIAS = {
    "TOX V. fischeri (5 min)": "TOX_V_5_UT",
    "TOX V. fischeri (15 min)": "TOX_V_15_UT",
    "TOX V. fischeri (30 min)": "TOX_V_30_UT",
    "N_NO3-N_NO2": "N_NO2_N_NO3",
    "CLORURO_DE_VINILO": "CL_VINILO",
    "METILTERBUTILETER_MTBE_": "MTBE",
    "1,3_DICLBEN": "1,3_DICLBENC",
    "1,4_DICLBEN": "1,4_DICLBENC",
    "CIS-CLORDANO": "CISCLORDANO",
    "TRANS-CLORDANO": "TRANSCLORDANO",
}

# Columnas calculadas en el histórico que no son mediciones.
DERIVADOS = {"DQO/DBO"}

CAMPOS_SITIOS = ["clave_sitio", "nombre", "cuerpo_agua", "municipio", "estado", "latitud", "longitud"]
CAMPOS_RESULTADOS = ["clave_sitio", "clave_monitoreo", "fecha", "temporada", "muestreo", "parametro",
                     "signo", "valor", "valor_texto", "fuente"]
CAMPOS_PARAMETROS = ["parametro", "nombre", "unidad", "categoria", "explicacion_corta", "limite_nom001"]


def _clave(texto: str) -> str:
    texto = texto.strip()
    return EQUIVALENCIAS.get(texto, texto.upper().replace(" ", "_"))


def _num(texto: str) -> str:
    """Número con 10 cifras significativas, sin residuos de punto flotante."""
    valor, _ = hr.valor_censurado(texto)
    return "" if valor is None else f"{valor:.10g}"


def _temporada(fecha: str) -> str:
    """Estiaje de noviembre a abril; lluvias de mayo a octubre (criterio del histórico)."""
    return "Estiaje" if int(fecha[5:7]) in (11, 12, 1, 2, 3, 4) else "Lluvias"


def _registros(fila: list[str], encabezado: list[str], desde: int, base: dict) -> list[dict]:
    salida = []
    for i in range(desde, min(len(fila), len(encabezado))):
        texto, codigo = fila[i], _clave(encabezado[i])
        if not texto or texto == "-" or not encabezado[i] or codigo in DERIVADOS:
            continue
        valor, signo = hr.valor_censurado(texto)
        salida.append(dict(base, parametro=codigo, signo=signo,
                           valor="" if valor is None else f"{valor:.10g}",
                           valor_texto="" if valor is not None else texto))
    return salida


def _preferencia(f: list[str]) -> tuple:
    """Entre registros duplicados se conserva el de clave con guion (AAAA-ddmmaa) y más datos."""
    return ("-" in f[8], sum(1 for v in f[13:] if v))


def _mismos_valores(a: list[str], b: list[str], tolerancia: float = 0.01) -> bool:
    """True si todos los parámetros medidos en ambos registros coinciden (tolerancia relativa)."""
    for x, y in zip(a[13:], b[13:]):
        if not x or not y or x == y:
            continue
        vx, vy = hr.valor_censurado(x)[0], hr.valor_censurado(y)[0]
        if vx is None or vy is None or abs(vx - vy) > tolerancia * max(1.0, abs(vx)):
            return False
    return True


def leer_historico(ruta: Path, sitios: dict, resultados: list) -> int:
    """Agrega el histórico. Devuelve cuántos registros duplicados se omitieron.

    Un registro es duplicado si comparte sitio y fecha con otro y todos sus parámetros
    coinciden. Registros del mismo sitio y fecha con valores distintos se conservan.
    """
    filas = hr.leer_xlsx(ruta)["Resultados"]
    enc = filas[0]
    unicos = []
    for f in filas[1:]:
        if not f or not f[0]:
            continue
        f = f + [""] * (len(enc) - len(f))
        clave = (f[0], hr.fecha_excel(f[9]))
        for i, (c, g) in enumerate(unicos):
            if c == clave and _mismos_valores(f, g):
                if _preferencia(f) > _preferencia(g):
                    unicos[i] = (c, f)
                break
        else:
            unicos.append((clave, f))
    total = sum(1 for f in filas[1:] if f and f[0])
    unicos = [f for _, f in unicos]
    for f in unicos:
        sitios.setdefault(f[0], dict(clave_sitio=f[0], nombre=f[1], cuerpo_agua=f[2], municipio=f[5],
                                     estado=f[4].upper(), latitud=_num(f[6]), longitud=_num(f[7])))
        fecha = hr.fecha_excel(f[9])
        base = dict(clave_sitio=f[0], clave_monitoreo=f[8], fecha=fecha, temporada=f[11],
                    muestreo=f[12], fuente=HISTORICO)
        resultados.extend(_registros(f, enc, 13, base))
    return total - len(unicos)


def leer_campana(ruta: Path, sitios: dict, resultados: list) -> None:
    libro = hr.leer_xlsx(ruta)
    for f in libro["Sitios"][1:]:
        if f and f[0]:
            f = f + [""] * 16
            sitios[f[0]] = dict(clave_sitio=f[0], nombre=f[1], cuerpo_agua=f[9], municipio=f[8],
                                estado=f[7].upper(), latitud=_num(f[12]), longitud=_num(f[13]))
    filas = libro["Resultados"]
    enc = filas[0]
    for f in filas[2:]:
        if len(f) < 2 or not f[1]:
            continue
        fecha = hr.fecha_excel(f[4])
        temporada = _temporada(fecha)
        base = dict(clave_sitio=f[0], clave_monitoreo=f[1], fecha=fecha, temporada=temporada,
                    muestreo=f"{temporada} - {fecha[:4]}", fuente=CAMPANA)
        resultados.extend(_registros(f, enc, 6, base))
        if f[0] not in sitios:
            sitios[f[0]] = dict(clave_sitio=f[0], nombre=f[2], cuerpo_agua="", municipio="", estado="",
                                latitud="", longitud="")


def leer_parametros(historico: Path, campana: Path) -> dict:
    h = hr.leer_xlsx(historico)
    params = {}
    for f in hr.leer_xlsx(campana)["Simbología"][1:]:
        if f and f[0]:
            f = f + [""] * 3
            params[_clave(f[0])] = dict(parametro=_clave(f[0]), nombre=f[1], unidad=f[2])
    for f in h["Diccionario completo"][1:]:
        if f and f[0]:
            f = f + [""] * 5
            p = params.setdefault(_clave(f[0]), dict(parametro=_clave(f[0]), nombre=f[1], unidad=f[2]))
            if f[4]:
                p["limite_nom001"] = _num(f[4])
    for f in h["Diccionario Tableau"][1:]:
        if f and f[0]:
            f = f + [""] * 5
            p = params.setdefault(_clave(f[0]), dict(parametro=_clave(f[0]), nombre=f[1], unidad=f[2]))
            p.update(categoria=f[3], explicacion_corta=f[4])
            p["nombre"] = p.get("nombre") or f[1]
    for f in h["Homogéneo"][1:]:
        if len(f) > 6 and f[1] and f[3] == "NOM001" and f[6]:
            p = params.setdefault(_clave(f[1]), dict(parametro=_clave(f[1]), nombre=f[2]))
            p["limite_nom001"] = _num(f[6])
            p.setdefault("categoria", f[4])
    return params


def _escribir(ruta: Path, campos: list[str], filas) -> int:
    n = 0
    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for fila in filas:
            w.writerow({k: fila.get(k, "") for k in campos})
            n += 1
    return n


def main() -> int:
    sitios, resultados = {}, []
    duplicados = leer_historico(ENTRADA / HISTORICO, sitios, resultados)
    leer_campana(ENTRADA / CAMPANA, sitios, resultados)
    params = leer_parametros(ENTRADA / HISTORICO, ENTRADA / CAMPANA)

    # Una muestra capturada en ambas fuentes se toma de la campaña (archivo original de la gerencia).
    en_campana = {(r["clave_sitio"], r["fecha"]) for r in resultados if r["fuente"] == CAMPANA}
    antes = len({(r["clave_sitio"], r["fecha"]) for r in resultados if r["fuente"] == HISTORICO})
    resultados = [r for r in resultados
                  if r["fuente"] == CAMPANA or (r["clave_sitio"], r["fecha"]) not in en_campana]
    repetidas = antes - len({(r["clave_sitio"], r["fecha"]) for r in resultados if r["fuente"] == HISTORICO})

    sin_definir = sorted({r["parametro"] for r in resultados} - set(params))
    for codigo in sin_definir:
        params[codigo] = dict(parametro=codigo)

    SALIDA.mkdir(parents=True, exist_ok=True)
    resultados.sort(key=lambda r: (r["clave_sitio"], r["fecha"], r["parametro"]))
    ns = _escribir(SALIDA / "sitios.csv", CAMPOS_SITIOS, sorted(sitios.values(), key=lambda s: s["clave_sitio"]))
    nr = _escribir(SALIDA / "resultados.csv", CAMPOS_RESULTADOS, resultados)
    np_ = _escribir(SALIDA / "parametros.csv", CAMPOS_PARAMETROS, sorted(params.values(), key=lambda p: p["parametro"]))

    muestreos = {}
    for r in resultados:
        muestreos.setdefault(r["muestreo"], set()).add((r["clave_sitio"], r["fecha"]))
    print(f"sitios.csv       {ns} sitios")
    print(f"resultados.csv   {nr} resultados")
    print(f"parametros.csv   {np_} parámetros")
    for m in sorted(muestreos):
        print(f"  {m:<16} {len(muestreos[m]):4d} muestras")
    if duplicados:
        print(f"Histórico: {duplicados} registros duplicados (mismo sitio, fecha y valores) omitidos")
    if repetidas:
        print(f"Histórico: {repetidas} muestras que también están en la campaña se tomaron de la campaña")
    if sin_definir:
        print(f"Parámetros sin descripción: {', '.join(sin_definir)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
