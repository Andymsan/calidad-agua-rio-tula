# Calidad de agua – río Tula

Diagrama de Sankey de los caudales del río Tula (m³/s, estiaje 2021–2024). El color de cada flujo indica la calidad del agua (DBO, mg/L).

## Estructura

```
datos/
  nodos.csv        id, nombre, columna, orden, etiqueta
  flujos.csv       origen, destino, caudal_m3s, dbo_mgL, periodo, fuente
  gerencia/        bases de la Gerencia de Calidad del Agua (sin procesar)
  calidad/         bases integradas (generadas por importar_datos.py)
  gasir/           bases de niveles de las estaciones automáticas, descargadas de Drive
  cantidad/        estaciones, curvas, niveles, caudales y revisión (importar_estaciones.py)
herramientas.py    lectura de CSV y Excel, validación, escala de color, geometría y exportación
importar_datos.py  integra las bases de la gerencia
sincronizar_estaciones.py, importar_estaciones.py, importar_curvas.py  estaciones de cantidad
sincronizar_balance.py  referencias de Requena y Atotonilco desde la hoja del balance
sankey.py          genera el Sankey
generar_pagina.py  genera la página pública (sitio/) con pagina/plantilla.html
salida/            HTML, SVG, PNG y CSV para Tableau
referencia/        versión anterior (sitio rio-tula) y sus estilos
```

## Uso

Requiere Python 3.10 o superior, sin paquetes adicionales. El PNG se genera con Google Chrome o Microsoft Edge.

```
python sankey.py
python sankey.py --sin-png
python sankey.py --escala-png 4
```

El script imprime el balance de entradas y salidas de cada nodo intermedio antes de dibujar.

## Bases de calidad del agua

`python importar_datos.py` integra las bases de `datos/gerencia/` en `datos/calidad/`:

| Archivo | Contenido |
|---|---|
| `sitios.csv` | clave, nombre, cuerpo de agua, municipio, estado y coordenadas |
| `resultados.csv` | formato largo: sitio, fecha, temporada, muestreo, parámetro, signo (`<`, `>`), valor |
| `parametros.csv` | nombre, unidad, categoría, explicación y límite NOM-001 |

Fuentes: histórico 2024–2025 (libro de Tableau) y primera campaña 2026. Un registro se considera duplicado si comparte sitio y fecha con otro y coinciden todos los parámetros medidos en ambos; los dos se combinan en una sola muestra, sin perder los parámetros medidos en uno solo. Registros del mismo sitio y fecha con valores distintos se conservan como muestras separadas. Estiaje = noviembre a abril; lluvias = mayo a octubre.

## Página

`python generar_pagina.py` arma la página pública en `sitio/`: diagrama de flujo del río (caudal de las estaciones por periodo, color según la DBO del sitio de calidad ligado a cada estación en la columna `sitio_calidad` de `estaciones.csv`), Sankey de referencia 2021–2024, mapa de sitios de calidad con selector de parámetro y muestreo, cambio en el tiempo por sitio, caudal diario de las estaciones, balance del periodo común, revisión de niveles y descargas. La plantilla está en `pagina/plantilla.html`. Con `MOSTRAR_CALIDAD = False` en `generar_pagina.py` la página publica solo caudales: quita la sección de calidad, el Sankey, la DBO del diagrama de flujo y las descargas de calidad. En la plantilla, lo que depende de calidad va entre `<!--calidad-->` y `<!--/calidad-->` (HTML) o `/*calidad*/` y `/*/calidad*/` (JavaScript).

La página se publica con GitHub Pages. El flujo `.github/workflows/pagina.yml` corre cada día a las 06:00 (hora del centro de México), con cada cambio en `main` y a mano desde la pestaña Actions de GitHub («Actualizar página» › «Run workflow»). Descarga las bases de Drive, regenera tablas, Sankey y página, y publica. Los datos que descarga no se guardan en el repositorio; para actualizarlos aquí, se corren los mismos scripts y se suben los cambios.

## Estaciones automáticas de cantidad (SPR-GASIR)

Cada base nueva de niveles se deja en la carpeta de Drive **Insumos › Estaciones**, con el mismo formato que «Historico Niveles Tula» (hoja Registro, una lectura cada 10 minutos). Después:

```
python sincronizar_estaciones.py
python importar_estaciones.py
```

`sincronizar_estaciones.py` descarga las bases nuevas o cambiadas a `datos/gasir/` y quita las que ya no están en Drive. `importar_estaciones.py` las une por fecha y hora sin duplicar lecturas (si dos bases difieren, gana la que termina después) y genera en `datos/cantidad/`:

| Archivo | Contenido |
|---|---|
| `niveles.csv` | nivel de cada estación cada 10 minutos (msnm) |
| `caudales_diarios.csv` | caudal promedio, mínimo y máximo por día y estación, con el número de lecturas |
| `resumen_estaciones.csv` | lecturas por estación y caudal promedio en el periodo común de todas las estaciones con curva |
| `revision.csv` | huecos, saltos de nivel, picos, niveles fuera de la curva y lecturas anteriores a la referencia |
| `balance_periodos.csv` | caudal promedio por estación en el periodo común y en cada mes |

El caudal se estima con las curvas gasto-elevación de `curvas.csv` (nivel redondeado al centímetro). Solo se calcula desde la fecha `referencia_desde` de `estaciones.csv`, porque antes de esa fecha la referencia de nivel de la estación era otra.

Al terminar, el importador lista lo que hay que revisar:

- **Cambio de nivel que se mantiene**: el nivel salta más de 1 m y no regresa en 3 días. Si es un cambio de referencia del sensor, se actualiza `referencia_desde` de esa estación.
- **Sin curva**: estación sin curva gasto-elevación. Si es nueva, se agrega a `estaciones.csv`; su curva, a `curvas.csv`.

Los picos que regresan en menos de 3 días se registran en `revision.csv` sin detener el proceso. `python importar_curvas.py` vuelve a copiar las curvas desde el archivo maestro cuando cambien.

`python sincronizar_balance.py` descarga de la hoja «Balance preliminar de caudales - río Tula» la pestaña «Referencias 2018-2025» (salida de la presa Requena y agua recibida y devuelta por la PTAR Atotonilco, agosto a octubre) a `datos/cantidad/referencias_balance.csv`. El diagrama de flujo usa sus promedios mientras no haya dato de 2026.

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
