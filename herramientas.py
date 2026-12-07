from __future__ import annotations

import csv
import datetime
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET
import zipfile

# ─── Datos ───────────────────────────────────────────────────────────────────


@dataclass
class Nodo:
    id: str
    nombre: str
    columna: int
    orden: int
    valor: float = 0.0
    x: float = 0.0
    y: float = 0.0
    h: float = 0.0
    etiqueta: str = "der"          # izq | der | arriba | abajo
    etiqueta_fija: str = ""        # posición indicada en nodos.csv; vacía = automática
    compacta: bool = False         # etiqueta en una sola línea
    entradas: list = field(default_factory=list)
    salidas: list = field(default_factory=list)

    @property
    def centro(self) -> float:
        return self.y + self.h / 2


@dataclass
class Flujo:
    origen: str
    destino: str
    caudal: float
    dbo: float | None
    periodo: str = ""
    fuente: str = ""
    y0: float = 0.0                # borde superior en el nodo de origen
    y1: float = 0.0                # borde superior en el nodo de destino
    grosor: float = 0.0


def _leer_csv(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return [{k.strip(): (v or "").strip() for k, v in fila.items()} for fila in csv.DictReader(f)]


def leer_nodos(ruta: Path) -> dict[str, Nodo]:
    """Lee nodos.csv (id, nombre, columna, orden[, etiqueta]). Las columnas empiezan en 1.

    etiqueta (opcional): izq, der, arriba o abajo; vacía = posición automática.
    """
    nodos = {}
    for fila in _leer_csv(ruta):
        fija = fila.get("etiqueta", "")
        if fija not in ("", "izq", "der", "arriba", "abajo"):
            raise ValueError(f"{ruta.name}: etiqueta '{fija}' no válida para '{fila['id']}' (izq, der, arriba o abajo)")
        nodos[fila["id"]] = Nodo(fila["id"], fila["nombre"], int(fila["columna"]) - 1, int(fila["orden"]),
                                 etiqueta_fija=fija)
    return nodos


def leer_flujos(ruta: Path, nodos: dict[str, Nodo]) -> list[Flujo]:
    """Lee flujos.csv (origen, destino, caudal_m3s, dbo_mgL, periodo, fuente).

    Un dbo_mgL vacío o "—" se interpreta como sin dato.
    """
    flujos = []
    for n, fila in enumerate(_leer_csv(ruta), start=2):
        for clave in ("origen", "destino"):
            if fila[clave] not in nodos:
                raise ValueError(f"{ruta.name}, fila {n}: el nodo '{fila[clave]}' no existe en nodos.csv")
        dbo = fila.get("dbo_mgL", "")
        flujos.append(Flujo(
            origen=fila["origen"],
            destino=fila["destino"],
            caudal=float(fila["caudal_m3s"]),
            dbo=None if dbo in ("", "—", "-") else float(dbo),
            periodo=fila.get("periodo", ""),
            fuente=fila.get("fuente", ""),
        ))
    return flujos


# ─── Validación ──────────────────────────────────────────────────────────────


def balance_nodos(nodos: dict[str, Nodo], flujos: list[Flujo], tolerancia: float = 1e-3) -> list[tuple]:
    """Compara entradas y salidas de cada nodo intermedio.

    Devuelve una lista de (nombre, entrada, salida, diferencia) para todos los nodos
    que tienen entradas y salidas; la diferencia se redondea a cero bajo la tolerancia.
    """
    filas = []
    for nodo in nodos.values():
        ent = sum(f.caudal for f in flujos if f.destino == nodo.id)
        sal = sum(f.caudal for f in flujos if f.origen == nodo.id)
        if ent and sal:
            dif = ent - sal
            filas.append((nodo.nombre, ent, sal, 0.0 if abs(dif) < tolerancia else dif))
    return filas


# ─── Color ───────────────────────────────────────────────────────────────────

SIN_DATO = "#b4bcc0"

# Colores en los quiebres de la escala: ≤50, 100 y ≥150 mg/L.
PALETAS = {
    "estandar":   ("#6aa84f", "#e9c46a", "#c8553d"),
    "daltonismo": ("#56b4e9", "#f0e442", "#d55e00"),
}

ESCALA_MIN, ESCALA_MAX = 20, 150          # dominio de la barra de leyenda
MARCAS_LEYENDA = (20, 50, 100, 150)


def _rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _mezcla(a: str, b: str, t: float) -> str:
    ca, cb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(ca[i] + (cb[i] - ca[i]) * t) for i in range(3))


def color_dbo(dbo: float | None, paleta: str = "estandar") -> str:
    """Color de un flujo según su DBO (mg/L).

    ≤50 color bajo; 50–100 degradado bajo→medio; 100–150 degradado medio→alto;
    >150 color alto; sin dato gris.
    """
    if dbo is None:
        return SIN_DATO
    bajo, medio, alto = PALETAS[paleta]
    if dbo <= 50:
        return bajo
    if dbo <= 100:
        return _mezcla(bajo, medio, (dbo - 50) / 50)
    return _mezcla(medio, alto, min(1.0, (dbo - 100) / 50))


def categoria_dbo(dbo: float | None) -> str:
    if dbo is None:
        return "Sin dato"
    if dbo <= 50:
        return "≤50"
    if dbo <= 100:
        return "50–100"
    if dbo <= 150:
        return "100–150"
    return ">150"


def posicion_escala(dbo: float) -> float:
    """Posición relativa (0–1) de un valor de DBO en la barra de leyenda."""
    return (dbo - ESCALA_MIN) / (ESCALA_MAX - ESCALA_MIN)


# ─── Formato ─────────────────────────────────────────────────────────────────


def fmt_caudal(q: float) -> str:
    """Caudal con dos decimales; un cero final se omite (33.0, 2.1, 1.17, 0.07)."""
    s = "%.2f" % q
    return s[:-1] if s.endswith("0") else s


def fmt_dbo(dbo: float | None) -> str:
    return "DBO sin dato" if dbo is None else "DBO %g mg/L" % dbo


# ─── Geometría ───────────────────────────────────────────────────────────────


@dataclass
class Lienzo:
    ancho: int = 1240
    alto: int = 700
    ancho_nodo: int = 14
    x_inicio: int = 190            # x de la primera columna
    x_fin: int = 1010              # x de la última columna
    y_min: int = 104               # tope de la zona de nodos (incluye etiquetas superiores)
    y_max: int = 590               # base de la zona de nodos (incluye etiquetas inferiores)
    separacion: int = 10           # entre nodos de una misma columna
    espacio_etiqueta: int = 46     # sobre nodos con etiqueta superior
    alto_min_compacto: int = 17    # alto reservado para etiquetas de una línea
    umbral_compacto: float = 0.05  # fracción del nodo mayor bajo la cual la etiqueta es de una línea


def _asignar_etiquetas(nodos: dict[str, Nodo], ultima: int, lz: Lienzo) -> None:
    mayor = max(n.valor for n in nodos.values())
    for n in nodos.values():
        n.compacta = n.valor < lz.umbral_compacto * mayor
        if n.etiqueta_fija:
            n.etiqueta = n.etiqueta_fija
        elif n.columna == 0:
            n.etiqueta = "izq"
        elif n.columna == ultima or not n.salidas or n.compacta:
            n.etiqueta = "der"
        else:
            n.etiqueta = "arriba"


def _reserva(n: Nodo, lz: Lienzo) -> tuple[float, float]:
    """Espacio vertical (arriba, alto ocupado) que necesita un nodo con su etiqueta."""
    arriba = lz.espacio_etiqueta if n.etiqueta == "arriba" else lz.separacion
    ocupado = max(n.h, lz.alto_min_compacto if n.compacta else n.h, 3)
    if n.etiqueta in ("izq", "der") and not n.compacta:
        ocupado = max(ocupado, 36)
    if n.etiqueta == "abajo":
        ocupado += lz.espacio_etiqueta
    return arriba, ocupado


def _acomodar(col: list[Nodo], lz: Lienzo) -> None:
    """Separa los nodos de una columna respetando su orden y los límites del lienzo."""
    y = lz.y_min
    for i, n in enumerate(col):
        arriba, ocupado = _reserva(n, lz)
        minimo = y + (arriba if (i or n.etiqueta == "arriba") else 0)
        n.y = max(n.y, minimo)
        y = n.y + ocupado
    y = lz.y_max
    for n in reversed(col):
        arriba, ocupado = _reserva(n, lz)
        if n.y + ocupado > y:
            n.y = y - ocupado
        y = n.y - arriba


def calcular_layout(nodos: dict[str, Nodo], flujos: list[Flujo], lz: Lienzo) -> float:
    """Calcula posición y tamaño de nodos y flujos. Devuelve la escala (px por m³/s).

    El orden vertical dentro de cada columna lo fija nodos.csv; la altura de cada
    nodo es proporcional al mayor de sus caudales de entrada o salida.
    """
    for n in nodos.values():
        n.entradas = [f for f in flujos if f.destino == n.id]
        n.salidas = [f for f in flujos if f.origen == n.id]
        n.valor = max(sum(f.caudal for f in n.entradas), sum(f.caudal for f in n.salidas))

    ultima = max(n.columna for n in nodos.values())
    columnas = [sorted((n for n in nodos.values() if n.columna == c), key=lambda n: n.orden)
                for c in range(ultima + 1)]
    _asignar_etiquetas(nodos, ultima, lz)

    escala = _escala_inicial(columnas, lz)
    for _ in range(40):
        _posicionar(nodos, columnas, escala, lz)
        if not cruces(nodos, flujos, lz):
            break
        escala *= 0.97
    return escala


def _escala_inicial(columnas: list[list[Nodo]], lz: Lienzo) -> float:
    """Escala con la que la columna más cargada ocupa todo el alto disponible."""
    escala = float("inf")
    for col in columnas:
        if not col:
            continue
        fijo = sum(_reserva(n, lz)[0] for n in col)
        if col[0].etiqueta != "arriba":
            fijo -= lz.separacion
        fijo += sum(lz.alto_min_compacto for n in col if n.compacta)
        fijo += sum(lz.espacio_etiqueta for n in col if n.etiqueta == "abajo")
        variable = sum(n.valor for n in col if not n.compacta)
        if variable:
            escala = min(escala, (lz.y_max - lz.y_min - fijo) / variable)
    return escala


def _apilar_flujos(nodos: dict[str, Nodo], escala: float) -> None:
    """Posición de cada flujo dentro de sus nodos de origen y destino."""
    for n in nodos.values():
        y = n.y
        for f in sorted(n.salidas, key=lambda f: (nodos[f.destino].centro, nodos[f.destino].orden)):
            f.y0, f.grosor = y, f.caudal * escala
            y += f.grosor
        y = n.y
        for f in sorted(n.entradas, key=lambda f: (nodos[f.origen].centro, nodos[f.origen].orden)):
            f.y1 = y
            y += f.caudal * escala


def _posicionar(nodos: dict[str, Nodo], columnas: list[list[Nodo]], escala: float, lz: Lienzo) -> None:
    """Coloca los nodos columna por columna, de izquierda a derecha.

    Cada nodo se centra en el promedio, ponderado por caudal, de sus nodos de origen;
    los nodos sin origen se apilan desde arriba. Si un flujo que salta columnas pasa
    sobre un nodo intermedio, ese nodo recibe un piso bajo la banda y se recalcula.
    """
    ultima = len(columnas) - 1
    paso = (lz.x_fin - lz.x_inicio) / max(ultima, 1)
    piso = {n.id: float(lz.y_min) for n in nodos.values()}
    flujos = [f for n in nodos.values() for f in n.salidas]
    for _ in range(6):
        for c, col in enumerate(columnas):
            for n in col:
                n.x = lz.x_inicio + c * paso
                n.h = max(n.valor * escala, 1.5)
                if n.entradas:
                    meta = sum(f.caudal * nodos[f.origen].centro for f in n.entradas) / sum(f.caudal for f in n.entradas)
                    n.y = meta - n.h / 2
                else:
                    n.y = lz.y_min
                n.y = max(n.y, piso[n.id])
            _acomodar(col, lz)
        _apilar_flujos(nodos, escala)
        choques = cruces(nodos, flujos, lz)
        if not choques:
            return
        for f, n, y_inf in choques:
            arriba = lz.espacio_etiqueta if n.etiqueta == "arriba" else 0
            piso[n.id] = max(piso[n.id], y_inf + lz.separacion + arriba)


def _banda_en_x(f: Flujo, nodos: dict[str, Nodo], lz: Lienzo, x: float) -> tuple[float, float]:
    """Borde superior e inferior de la banda de un flujo en la abscisa x."""
    x0, x1, xm, y0, y1, g = contorno_flujo(f, nodos, lz)
    a, b = 0.0, 1.0
    for _ in range(40):
        t = (a + b) / 2
        if _bezier(x0, xm, xm, x1, t) < x:
            a = t
        else:
            b = t
    y = _bezier(y0, y0, y1, y1, (a + b) / 2)
    return y, y + g


def cruces(nodos: dict[str, Nodo], flujos: list[Flujo], lz: Lienzo) -> list[tuple]:
    """Flujos que saltan columnas y pasan sobre un nodo intermedio o su etiqueta.

    Devuelve (flujo, nodo, borde inferior de la banda) por cada cruce.
    """
    choques = []
    for f in flujos:
        c0, c1 = nodos[f.origen].columna, nodos[f.destino].columna
        if c1 - c0 < 2:
            continue
        for n in nodos.values():
            if not c0 < n.columna < c1:
                continue
            arriba = lz.espacio_etiqueta if n.etiqueta == "arriba" else 0
            abajo = lz.espacio_etiqueta if n.etiqueta == "abajo" else 0
            sup, inf = n.y - arriba, n.y + n.h + abajo
            for x in (n.x, n.x + lz.ancho_nodo):
                b_sup, b_inf = _banda_en_x(f, nodos, lz, x)
                if b_inf + lz.separacion / 2 > sup and b_sup < inf:
                    choques.append((f, n, b_inf))
                    break
    return choques


def contorno_flujo(f: Flujo, nodos: dict[str, Nodo], lz: Lienzo, grosor_min: float = 1.2) -> tuple:
    """Puntos de control de la banda: (x0, x1, xm, y0, y1, grosor dibujado)."""
    x0 = nodos[f.origen].x + lz.ancho_nodo
    x1 = nodos[f.destino].x
    return x0, x1, (x0 + x1) / 2, f.y0, f.y1, max(f.grosor, grosor_min)


def trayectoria_svg(f: Flujo, nodos: dict[str, Nodo], lz: Lienzo) -> str:
    x0, x1, xm, y0, y1, g = contorno_flujo(f, nodos, lz)
    return ("M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f L%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f Z"
            % (x0, y0, xm, y0, xm, y1, x1, y1, x1, y1 + g, xm, y1 + g, xm, y0 + g, x0, y0 + g))


def _bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return u**3 * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t**3 * p3


def poligono_flujo(f: Flujo, nodos: dict[str, Nodo], lz: Lienzo, pasos: int = 24) -> list[tuple]:
    """Contorno de la banda como lista de puntos (borde superior y luego inferior)."""
    x0, x1, xm, y0, y1, g = contorno_flujo(f, nodos, lz)
    ts = [i / pasos for i in range(pasos + 1)]
    sup = [(_bezier(x0, xm, xm, x1, t), _bezier(y0, y0, y1, y1, t)) for t in ts]
    inf = [(_bezier(x0, xm, xm, x1, t), _bezier(y0, y0, y1, y1, t) + g) for t in reversed(ts)]
    return sup + inf


# ─── Exportación ─────────────────────────────────────────────────────────────

_NAVEGADORES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def buscar_navegador() -> str | None:
    for ruta in _NAVEGADORES:
        if Path(ruta).exists():
            return ruta
    for nombre in ("chrome", "google-chrome", "chromium", "msedge"):
        if shutil.which(nombre):
            return shutil.which(nombre)
    return None


def exportar_png(svg: Path, png: Path, ancho: int, alto: int, escala: int = 3) -> None:
    """Rasteriza un SVG con Chrome o Edge sin interfaz (escala 3 ≈ 3700 px de ancho)."""
    navegador = buscar_navegador()
    if not navegador:
        raise RuntimeError("No se encontró Chrome ni Edge para exportar el PNG.")
    with tempfile.TemporaryDirectory() as perfil:
        subprocess.run([
            navegador, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--no-first-run", "--no-default-browser-check", f"--user-data-dir={perfil}",
            f"--force-device-scale-factor={escala}", f"--window-size={ancho},{alto}",
            f"--screenshot={png.resolve()}", svg.resolve().as_uri(),
        ] + (["--no-sandbox"] if os.name != "nt" else []), check=True, capture_output=True, timeout=120)
    if not png.exists():
        raise RuntimeError(f"El navegador no generó {png}")


def exportar_tableau(ruta: Path, nodos: dict[str, Nodo], flujos: list[Flujo], lz: Lienzo) -> None:
    """Escribe la geometría del Sankey como polígonos para Tableau.

    Uso en Tableau: marca Polígono; x en Columnas; y en Filas (dimensiones continuas);
    id_elemento en Detalle; orden_punto en Ruta; color_estandar o dbo_mgL en Color.
    El eje y ya está invertido (crece hacia arriba).
    """
    campos = ["tipo", "id_elemento", "nombre", "origen", "destino", "caudal_m3s", "dbo_mgL",
              "categoria_dbo", "color_estandar", "color_daltonismo", "periodo", "fuente",
              "orden_punto", "x", "y"]
    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(campos)
        for i, f in enumerate(flujos, start=1):
            o, d = nodos[f.origen].nombre, nodos[f.destino].nombre
            base = ["flujo", f"F{i:02d}", f"{o} → {d}", o, d, round(f.caudal, 5),
                    "" if f.dbo is None else f.dbo, categoria_dbo(f.dbo),
                    color_dbo(f.dbo, "estandar"), color_dbo(f.dbo, "daltonismo"), f.periodo, f.fuente]
            for k, (x, y) in enumerate(poligono_flujo(f, nodos, lz), start=1):
                w.writerow(base + [k, round(x, 2), round(lz.alto - y, 2)])
        for n in sorted(nodos.values(), key=lambda n: (n.columna, n.orden)):
            base = ["nodo", f"N_{n.id}", n.nombre, "", "", round(n.valor, 5), "", "", "#2b3a40", "#2b3a40", "", ""]
            esquinas = [(n.x, n.y), (n.x + lz.ancho_nodo, n.y), (n.x + lz.ancho_nodo, n.y + n.h), (n.x, n.y + n.h)]
            for k, (x, y) in enumerate(esquinas, start=1):
                w.writerow(base + [k, round(x, 2), round(lz.alto - y, 2)])


# ─── Excel ───────────────────────────────────────────────────────────────────

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _indice_columna(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def leer_xlsx(ruta: Path) -> dict[str, list[list[str]]]:
    """Lee todas las hojas de un .xlsx como listas de filas de texto (sin dependencias).

    Devuelve valores tal como están guardados: números como texto, fechas como
    número de serie de Excel (ver fecha_excel). Las celdas vacías quedan como "".
    """
    with zipfile.ZipFile(ruta) as z:
        textos = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
                textos.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        libro = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        hojas = {}
        for h in libro.find("m:sheets", _NS):
            destino = rels[h.get(f"{{{_NS['r']}}}id")].lstrip("/")
            destino = destino if destino.startswith("xl/") else "xl/" + destino
            filas = []
            for fila in ET.fromstring(z.read(destino)).find("m:sheetData", _NS):
                valores = {}
                for c in fila:
                    v = c.find("m:v", _NS)
                    if v is not None:
                        valores[_indice_columna(c.get("r"))] = textos[int(v.text)] if c.get("t") == "s" else v.text
                    elif c.find("m:is", _NS) is not None:
                        valores[_indice_columna(c.get("r"))] = "".join(
                            t.text or "" for t in c.find("m:is", _NS).iter(f"{{{_NS['m']}}}t"))
                ancho = max(valores, default=-1) + 1
                filas.append([(valores.get(i) or "").replace(" ", " ").strip() for i in range(ancho)])
            hojas[h.get("name")] = filas
    return hojas


def fecha_excel(serie: str) -> str:
    """Número de serie de Excel a fecha ISO (AAAA-MM-DD). Devuelve "" si no es válido."""
    try:
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(serie)))).isoformat()
    except ValueError:
        return ""


def valor_censurado(texto: str) -> tuple[float | None, str]:
    """Separa un resultado de laboratorio en (valor, signo).

    "< 0.05" → (0.05, "<"); ">2419600" → (2419600.0, ">"); "12.6" → (12.6, "");
    "", "-" o texto no numérico → (None, "").
    """
    m = re.fullmatch(r"\s*([<>])?\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*", texto or "")
    if not m:
        return None, ""
    return float(m.group(2)), m.group(1) or ""


# ─── Estaciones automáticas (SPR-GASIR) ──────────────────────────────────────


def leer_niveles_gasir(ruta: Path) -> tuple[list[str], list[tuple[datetime.datetime, list[float | None]]]]:
    """Lee la hoja Registro de una base de niveles del SPR-GASIR.

    Fila 1: nombre de cada estación. Fila 2: «Fecha» y unidades. Desde la fila 3:
    fecha y hora (número de serie de Excel) y el nivel de cada estación.
    Devuelve (estaciones, [(fecha_hora, niveles)]); un nivel vacío o no numérico es None.
    """
    libro = leer_xlsx(ruta)
    if "Registro" not in libro:
        raise ValueError(f"{Path(ruta).name}: no tiene la hoja Registro")
    filas = libro["Registro"]
    if len(filas) < 3 or not filas[1] or filas[1][0].strip().lower() != "fecha":
        raise ValueError(f"{Path(ruta).name}: la hoja Registro no tiene el formato esperado (fila 2 debe empezar con «Fecha»)")
    estaciones = [x.strip() for x in filas[0][1:]]
    while estaciones and not estaciones[-1]:
        estaciones.pop()
    origen = datetime.datetime(1899, 12, 30)
    lecturas = []
    for f in filas[2:]:
        if not f or not f[0]:
            continue
        t = origen + datetime.timedelta(days=float(f[0]), seconds=30)
        t = t.replace(second=0, microsecond=0)
        f = f + [""] * (len(estaciones) + 1)
        lecturas.append((t, [valor_censurado(x)[0] if not valor_censurado(x)[1] else None
                             for x in f[1:len(estaciones) + 1]]))
    return estaciones, lecturas


def leer_curvas(ruta: Path) -> dict[str, tuple[float, list[float]]]:
    """Lee curvas.csv (curva, elevacion_msnm, caudal_m3s) con un punto por centímetro.

    Devuelve {curva: (elevación del fondo, [caudal en cada centímetro desde el fondo])}.
    """
    puntos: dict[str, list[tuple[float, float]]] = {}
    for f in _leer_csv(ruta):
        puntos.setdefault(f["curva"], []).append((float(f["elevacion_msnm"]), float(f["caudal_m3s"])))
    curvas = {}
    for c, p in puntos.items():
        p.sort()
        curvas[c] = (p[0][0], [q for _, q in p])
    return curvas


def nivel_a_caudal(curva: tuple[float, list[float]], nivel: float | None) -> float | None:
    """Caudal de la curva para un nivel (msnm), redondeado al centímetro.

    Devuelve None si el nivel falta o queda fuera de la curva.
    """
    if nivel is None:
        return None
    fondo, caudales = curva
    i = int(round((round(nivel + 1e-9, 2) - fondo) * 100))
    return caudales[i] if 0 <= i < len(caudales) else None
