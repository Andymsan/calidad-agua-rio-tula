from __future__ import annotations

import argparse
import csv
import datetime as dt
import statistics as st
import sys
from pathlib import Path

import herramientas as hr

BASE = Path(__file__).resolve().parent
ENTRADA = BASE / "datos" / "gasir"
CANTIDAD = BASE / "datos" / "cantidad"
SALTO_M = 1.0                        # cambio de nivel entre lecturas seguidas que se revisa (m)
HUECO = dt.timedelta(hours=6)        # tiempo sin lecturas que se reporta
TOL_NIVEL = 0.005                    # diferencia de nivel entre bases que se considera conflicto (m)
VENTANA = 6                          # lecturas antes de un salto que definen el nivel previo (1 h)
PERSISTENCIA = dt.timedelta(days=3)  # si el nivel no regresa en este tiempo, el salto puede ser un cambio de referencia
FMT = "%Y-%m-%d %H:%M"


def leer_estaciones() -> dict[str, dict]:
    with open(CANTIDAD / "estaciones.csv", encoding="utf-8-sig", newline="") as fh:
        est = {f["estacion"]: f for f in csv.DictReader(fh)}
    for f in est.values():
        f["desde"] = dt.datetime.strptime(f["referencia_desde"], FMT) if f["referencia_desde"] else None
    return est


def juntar_bases(archivos: list[Path], revision: list[dict]) -> tuple[list[str], dict[dt.datetime, dict[str, float]]]:
    """Une las bases por fecha y hora. Si dos bases difieren en una lectura, gana la que termina después."""
    bases = []
    for p in archivos:
        estaciones, lecturas = hr.leer_niveles_gasir(p)
        bases.append((max(t for t, _ in lecturas), p, estaciones, lecturas))
    bases.sort()
    orden, datos, conflictos = [], {}, {}
    for _, p, estaciones, lecturas in bases:
        orden += [e for e in estaciones if e not in orden]
        for t, valores in lecturas:
            fila = datos.setdefault(t, {})
            for e, v in zip(estaciones, valores):
                if v is None:
                    continue
                if e in fila and abs(fila[e] - v) > TOL_NIVEL:
                    conflictos.setdefault(e, []).append(t)
                fila[e] = v
        print(f"{p.name}: {len(lecturas)} lecturas, {lecturas[0][0]:{FMT}} a {lecturas[-1][0]:{FMT}}")
    for e, ts in conflictos.items():
        revision.append(dict(estacion=e, tipo="Bases con valores distintos", desde=f"{min(ts):{FMT}}",
                             hasta=f"{max(ts):{FMT}}", lecturas=len(ts), detalle="Se tomó el valor de la base más reciente"))
    return orden, datos


def _intervalos(ts: list[dt.datetime], paso=dt.timedelta(minutes=10)) -> list[tuple[dt.datetime, dt.datetime, int]]:
    grupos = []
    for t in ts:
        if grupos and t - grupos[-1][1] <= paso:
            grupos[-1] = (grupos[-1][0], t, grupos[-1][2] + 1)
        else:
            grupos.append((t, t, 1))
    return grupos


def revisar(e: str, conf: dict | None, serie: list[tuple[dt.datetime, float]], curva, revision: list[dict]) -> None:
    def agrega(tipo, desde, hasta, n, detalle):
        revision.append(dict(estacion=e, tipo=tipo, desde=f"{desde:{FMT}}", hasta=f"{hasta:{FMT}}", lecturas=n, detalle=detalle))

    if conf is None or not conf.get("curva"):
        agrega("Sin curva", serie[0][0], serie[-1][0], len(serie),
               "No se calcula caudal. Si es una estación nueva, agréguela a estaciones.csv y curvas.csv")
    desde = conf["desde"] if conf else None
    if desde:
        antes = [t for t, _ in serie if t < desde]
        if antes:
            agrega("Antes de la referencia actual", antes[0], antes[-1], len(antes),
                   f"No se usan; la referencia de nivel vale desde {desde:{FMT}}")
    for i, ((t0, v0), (t1, v1)) in enumerate(zip(serie, serie[1:])):
        if t1 - t0 > HUECO:
            agrega("Hueco", t0, t1, 0, f"{(t1 - t0).total_seconds() / 3600:.1f} h sin lecturas")
        elif abs(v1 - v0) > SALTO_M:
            previo = st.median(v for _, v in serie[max(0, i - VENTANA + 1):i + 1])
            despues = [v for t, v in serie[i + 1:] if t <= t1 + PERSISTENCIA]
            mitad = previo + (v1 - v0) / 2
            se_mantiene = min(despues) > mitad if v1 > v0 else max(despues) < mitad
            rango_previo = [v for t, v in serie[:i + 1] if t >= t0 - PERSISTENCIA]
            if min(rango_previo) - SALTO_M / 2 <= v1 <= max(rango_previo) + SALTO_M / 2:
                se_mantiene = False      # regresa a niveles de los días anteriores: no es un cambio de referencia
            if desde is not None and t1 <= desde:
                tipo, nota = "Salto de nivel anterior a la referencia", ""
            elif se_mantiene:
                tipo, nota = "Cambio de nivel que se mantiene: revisar", ". Posible cambio de referencia del sensor"
            else:
                tipo, nota = "Pico de nivel", ". El nivel regresa en menos de 3 días: crecida o lectura errónea"
            agrega(tipo, t0, t1, 2, f"{v0:.2f} → {v1:.2f} msnm{nota}")
    if curva:
        fondo, caudales = curva
        tope = fondo + (len(caudales) - 1) / 100
        for nombre, cond in (("Debajo del fondo de la curva", lambda v: round(v + 1e-9, 2) < fondo),
                             ("Arriba de la curva", lambda v: round(v + 1e-9, 2) > tope)):
            ts = [t for t, v in serie if (desde is None or t >= desde) and cond(v)]
            for a, b, n in _intervalos(ts):
                agrega(nombre, a, b, n, f"Curva de {fondo:.2f} a {tope:.2f} msnm; no se calcula caudal")


def escribir(ruta: Path, campos: list[str], filas: list) -> None:
    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(campos)
        w.writerows(filas)


def main(argv=None) -> int:
    argparse.ArgumentParser(description="Integra las bases de niveles de datos/gasir/ en datos/cantidad/.").parse_args(argv)
    archivos = sorted(ENTRADA.glob("*.xlsx"))
    if not archivos:
        print("No hay bases en datos/gasir/. Ejecute antes sincronizar_estaciones.py")
        return 1
    conf, curvas, revision = leer_estaciones(), hr.leer_curvas(CANTIDAD / "curvas.csv"), []
    orden, datos = juntar_bases(archivos, revision)
    tiempos = sorted(datos)
    orden = [e for e in conf if e in orden] + [e for e in orden if e not in conf]

    escribir(CANTIDAD / "niveles.csv", ["fecha_hora"] + orden,
             [[f"{t:{FMT}}"] + [f"{datos[t][e]:.2f}" if e in datos[t] else "" for e in orden] for t in tiempos])

    caudal: dict[str, dict[dt.datetime, float]] = {}
    for e in orden:
        serie = [(t, datos[t][e]) for t in tiempos if e in datos[t]]
        c = conf.get(e)
        curva = curvas.get(c["curva"]) if c and c["curva"] else None
        revisar(e, c, serie, curva, revision)
        if curva:
            desde = c["desde"]
            caudal[e] = {t: q for t, v in serie if (desde is None or t >= desde)
                         for q in [hr.nivel_a_caudal(curva, v)] if q is not None}

    diarios = []
    for e in orden:
        por_dia: dict[dt.date, list] = {}
        for t in tiempos:
            if e in datos[t]:
                por_dia.setdefault(t.date(), [0, []])[0] += 1
                if e in caudal and t in caudal[e]:
                    por_dia[t.date()][1].append(caudal[e][t])
        for d, (n, qs) in sorted(por_dia.items()):
            diarios.append([d.isoformat(), e, n, len(qs)] +
                           ([f"{st.mean(qs):.3f}", f"{min(qs):.3f}", f"{max(qs):.3f}"] if qs else ["", "", ""]))
    escribir(CANTIDAD / "caudales_diarios.csv",
             ["fecha", "estacion", "lecturas_nivel", "lecturas_caudal", "caudal_promedio_m3s", "caudal_min_m3s", "caudal_max_m3s"],
             diarios)

    con_curva = [e for e in orden if e in caudal]
    comunes = [t for t in tiempos if all(t in caudal[e] for e in con_curva)]
    resumen = []
    for e in orden:
        n_niv = sum(1 for t in tiempos if e in datos[t])
        qs = [caudal[e][t] for t in comunes] if e in caudal else []
        resumen.append([e, conf.get(e, {}).get("referencia_desde", ""), n_niv, len(caudal.get(e, {})),
                        f"{comunes[0]:{FMT}}" if comunes else "", f"{comunes[-1]:{FMT}}" if comunes else "",
                        len(qs), f"{st.mean(qs):.4f}" if qs else ""])
    escribir(CANTIDAD / "resumen_estaciones.csv",
             ["estacion", "referencia_desde", "lecturas_nivel", "lecturas_caudal", "periodo_comun_desde",
              "periodo_comun_hasta", "lecturas_periodo_comun", "caudal_promedio_periodo_comun_m3s"], resumen)

    periodos = [("Periodo común", comunes)]
    for mes in sorted({(t.year, t.month) for t in comunes}):
        periodos.append((f"{mes[0]}-{mes[1]:02d}", [t for t in comunes if (t.year, t.month) == mes]))
    escribir(CANTIDAD / "balance_periodos.csv",
             ["periodo", "desde", "hasta", "lecturas"] + [f"{e}_m3s" for e in con_curva],
             [[nombre, f"{ts[0]:{FMT}}", f"{ts[-1]:{FMT}}", len(ts)] +
              [f"{st.mean(caudal[e][t] for t in ts):.4f}" for e in con_curva]
              for nombre, ts in periodos if ts])

    revision.sort(key=lambda r: (orden.index(r["estacion"]) if r["estacion"] in orden else 99, r["desde"], r["tipo"]))
    escribir(CANTIDAD / "revision.csv", ["estacion", "tipo", "desde", "hasta", "lecturas", "detalle"],
             [[r[k] for k in ("estacion", "tipo", "desde", "hasta", "lecturas", "detalle")] for r in revision])

    print(f"\n{len(tiempos)} fechas y horas, {tiempos[0]:{FMT}} a {tiempos[-1]:{FMT}}")
    if comunes:
        print(f"Periodo común con caudal en {len(con_curva)} estaciones: {comunes[0]:{FMT}} a {comunes[-1]:{FMT}} ({len(comunes)} lecturas)")
        for f in resumen:
            if f[7]:
                print(f"  {f[0]:<10} {float(f[7]):8.2f} m³/s")
    criticos = [r for r in revision if r["tipo"].endswith("revisar") or r["tipo"] in ("Sin curva", "Bases con valores distintos")]
    print(f"Revisión: {len(revision)} observaciones en revision.csv; {len(criticos)} por revisar")
    for r in criticos:
        print(f"  {r['estacion']:<10} {r['tipo']:<28} {r['desde']}  {r['detalle']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
