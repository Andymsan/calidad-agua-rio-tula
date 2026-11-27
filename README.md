# Calidad de agua – río Tula

Diagrama de Sankey de los caudales del río Tula (m³/s, estiaje 2021–2024). El color de cada flujo indica la calidad del agua (DBO, mg/L).

## Estructura

```
datos/
  nodos.csv        id, nombre, columna, orden, etiqueta
  flujos.csv       origen, destino, caudal_m3s, dbo_mgL, periodo, fuente
  gerencia/        bases de la Gerencia de Calidad del Agua (sin procesar)
  calidad/         bases integradas (generadas por importar_datos.py)
herramientas.py    lectura de CSV y Excel, validación, escala de color, geometría y exportación
importar_datos.py  integra las bases de la gerencia
generar_sankey.py  genera el Sankey
salida/            HTML, SVG, PNG y CSV para Tableau
referencia/        versión anterior (sitio rio-tula) y sus estilos
```

## Uso

Requiere Python 3.10 o superior, sin paquetes adicionales. El PNG se genera con Google Chrome o Microsoft Edge.

```
python generar_sankey.py
python generar_sankey.py --sin-png
python generar_sankey.py --escala-png 4
```

El script imprime el balance de entradas y salidas de cada nodo intermedio antes de dibujar.

## Bases de calidad del agua

`python importar_datos.py` integra las bases de `datos/gerencia/` en `datos/calidad/`:

| Archivo | Contenido |
|---|---|
| `sitios.csv` | clave, nombre, cuerpo de agua, municipio, estado y coordenadas |
| `resultados.csv` | formato largo: sitio, fecha, temporada, muestreo, parámetro, signo (`<`, `>`), valor |
| `parametros.csv` | nombre, unidad, categoría, explicación y límite NOM-001 |

Fuentes: histórico 2024–2025 (libro de Tableau) y primera campaña 2026. Un registro se considera duplicado si comparte sitio y fecha con otro y todos sus parámetros coinciden; se conserva una sola vez. Registros del mismo sitio y fecha con valores distintos se conservan como muestras separadas. En la hoja de Drive los duplicados están marcados en amarillo. Estiaje = noviembre a abril; lluvias = mayo a octubre.

## Datos del Sankey

- `columna` va de 1 (izquierda) a 5 (derecha); `orden` fija la posición vertical dentro de la columna.
- `etiqueta` es opcional: `izq`, `der`, `arriba` o `abajo`. Vacía = posición automática.
- `dbo_mgL` vacío = sin dato (flujo en gris).

## Escala de color (DBO)

| DBO (mg/L) | Estándar | Daltonismo |
|---|---|---|
| ≤ 50 | `#6aa84f` | `#56b4e9` |
| 50–100 | degradado a `#e9c46a` | degradado a `#f0e442` |
| 100–150 | degradado a `#c8553d` | degradado a `#d55e00` |
| > 150 | `#c8553d` | `#d55e00` |
| Sin dato | `#b4bcc0` | `#b4bcc0` |

## Salidas

| Archivo | Uso |
|---|---|
| `calidad-agua-rio-tula.html` | interactivo: tooltip por flujo y cambio de paleta |
| `calidad-agua-rio-tula.png` / `_daltonismo.png` | presentaciones (3720 × 2100 px) |
| `calidad-agua-rio-tula.svg` / `_daltonismo.svg` | impresión y edición vectorial |
| `calidad-agua-rio-tula_tableau.csv` | geometría del diagrama para Tableau |

### Tableau

1. Conectar `calidad-agua-rio-tula_tableau.csv` (texto, UTF-8).
2. Marca: **Polígono**.
3. `x` en Columnas y `y` en Filas, ambas como dimensiones continuas.
4. `id_elemento` en Detalle y `orden_punto` en Ruta.
5. `color_estandar` en Color con paleta personalizada, o `dbo_mgL` con degradado.
6. `nombre`, `caudal_m3s` y `dbo_mgL` en Información sobre herramientas.

Los nodos vienen como `tipo = nodo`; los flujos como `tipo = flujo`.

## Fuente

Hoja «Sankey Tula calidad» (TEC y TEO, El Salto, Portal de Salida, PTAR Atotonilco, DR-003 y río Tula) y lámina de caudales (afluentes: Presa Requena, río Tlautla, Cd. de Tula, río Rosas y Pemex).
