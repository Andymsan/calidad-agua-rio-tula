# -*- coding: utf-8 -*-
"""Genera el diagrama de Sankey «Calidad de agua – río Tula».

Entradas:  datos/nodos.csv, datos/flujos.csv
Salidas (en salida/):
    calidad-agua-rio-tula.html               interactivo, con cambio de paleta
    calidad-agua-rio-tula.svg / .png         paleta estándar
    calidad-agua-rio-tula_daltonismo.svg/.png paleta para daltonismo
    calidad-agua-rio-tula_tableau.csv        polígonos para Tableau

Uso:
    python generar_sankey.py [--datos DIR] [--salida DIR] [--escala-png N] [--sin-png]
"""

from __future__ import annotations

import argparse
import sys
from html import escape
from pathlib import Path

import herramientas as hr

NOMBRE = "calidad-agua-rio-tula"
TITULO = "Calidad de agua – río Tula"
SUBTITULO = "Caudal (m³/s) en estiaje 2021–2024; el color indica la demanda bioquímica de oxígeno (DBO, mg/L)"
FUENTE = ("Fuente: hoja «Sankey Tula calidad» (TEC y TEO, El Salto, Portal de Salida, PTAR Atotonilco, "
          "DR-003 y río Tula) y lámina de caudales (afluentes).")

FONDO = "#ffffff"
TINTA = "#1b2428"
TINTA_2 = "#4a5459"

ESTILO_SVG = f"""
.sk-l{{opacity:.86}}
.sk-n{{fill:#2b3a40}}
.sk-t{{font:700 16px 'Noto Sans',sans-serif;fill:{TINTA};paint-order:stroke;stroke:{FONDO};stroke-width:3px;stroke-linejoin:round}}
.sk-t .v{{font-weight:500;font-size:14px;fill:{TINTA_2}}}
.sk-t.s{{font-size:13.5px;font-weight:600}}
.sk-tit{{font:700 24px 'Noto Sans',sans-serif;fill:{TINTA}}}
.sk-sub{{font:400 14px 'Noto Sans',sans-serif;fill:{TINTA_2}}}
.sk-ley{{font:600 12px 'Noto Sans',sans-serif;fill:{TINTA_2}}}
.sk-fte{{font:400 11.5px 'Noto Sans',sans-serif;fill:#7a8387}}
"""


def _etiqueta(n: hr.Nodo, lz: hr.Lienzo) -> str:
    nombre, valor = escape(n.nombre), hr.fmt_caudal(n.valor) + " m³/s"
    if n.etiqueta == "arriba":
        return (f'<text class="sk-t" x="{n.x:.1f}" y="{n.y - 24:.1f}"><tspan>{nombre}</tspan>'
                f'<tspan class="v" x="{n.x:.1f}" dy="17">{valor}</tspan></text>')
    if n.etiqueta == "abajo":
        x = n.x + lz.ancho_nodo
        return (f'<text class="sk-t" x="{x:.1f}" y="{n.y + n.h + 20:.1f}" text-anchor="end"><tspan>{nombre}</tspan>'
                f'<tspan class="v" x="{x:.1f}" dy="17">{valor}</tspan></text>')
    if n.etiqueta == "izq":
        x, ancla = n.x - 8, "end"
    else:
        x, ancla = n.x + lz.ancho_nodo + 8, "start"
    if n.compacta:
        return (f'<text class="sk-t s" x="{x:.1f}" y="{n.centro:.1f}" text-anchor="{ancla}" '
                f'dominant-baseline="middle">{nombre} · {valor}</text>')
    return (f'<text class="sk-t" x="{x:.1f}" y="{n.centro - 4:.1f}" text-anchor="{ancla}"><tspan>{nombre}</tspan>'
            f'<tspan class="v" x="{x:.1f}" dy="17">{valor}</tspan></text>')


def _leyenda(paleta: str, lz: hr.Lienzo, pref: str) -> str:
    x, y, ancho, alto = 40, lz.alto - 70, 260, 10
    paradas = "".join(
        f'<stop offset="{hr.posicion_escala(v) * 100:.1f}%" stop-color="{hr.color_dbo(v, paleta)}"/>'
        for v in hr.MARCAS_LEYENDA)
    anclas = {hr.ESCALA_MIN: "start", hr.ESCALA_MAX: "end"}
    marcas = "".join(
        f'<text class="sk-ley" x="{x + hr.posicion_escala(v) * ancho:.1f}" y="{y + alto + 16}" '
        f'text-anchor="{anclas.get(v, "middle")}">{v}</text>'
        for v in hr.MARCAS_LEYENDA)
    xd = x + ancho + 32
    return (f'<defs><linearGradient id="{pref}grad">{paradas}</linearGradient></defs>'
            f'<text class="sk-ley" x="{x}" y="{y - 8}">DBO (mg/L)</text>'
            f'<rect x="{x}" y="{y}" width="{ancho}" height="{alto}" rx="5" fill="url(#{pref}grad)"/>'
            f'{marcas}'
            f'<rect x="{xd}" y="{y}" width="16" height="{alto}" rx="3" fill="{hr.SIN_DATO}"/>'
            f'<text class="sk-ley" x="{xd + 22}" y="{y + alto - 1}">sin dato</text>')


def construir_svg(nodos, flujos, lz: hr.Lienzo, paleta: str, interactivo: bool = False) -> str:
    """SVG completo. En modo interactivo los flujos llevan datos para el tooltip y se omite <title>."""
    pref = f"sk-{paleta}-"
    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="sankey" width="{lz.ancho}" height="{lz.alto}" '
        f'viewBox="0 0 {lz.ancho} {lz.alto}" role="img" aria-label="{escape(TITULO)}. {escape(SUBTITULO)}">',
        f"<style>{ESTILO_SVG}</style>",
        f'<rect width="{lz.ancho}" height="{lz.alto}" fill="{FONDO}"/>',
        f'<text class="sk-tit" x="40" y="46">{escape(TITULO)}</text>',
        f'<text class="sk-sub" x="40" y="72">{escape(SUBTITULO)}</text>',
    ]
    for f in sorted(flujos, key=lambda f: -f.caudal):
        o, d = nodos[f.origen].nombre, nodos[f.destino].nombre
        tip = f"{o} → {d} · {hr.fmt_caudal(f.caudal)} m³/s · {hr.fmt_dbo(f.dbo)}"
        attrs = f'class="sk-l" d="{hr.trayectoria_svg(f, nodos, lz)}" fill="{hr.color_dbo(f.dbo, paleta)}"'
        if interactivo:
            partes.append(f'<path {attrs} tabindex="0" data-tip="{escape(tip)}" '
                          f'data-o="{f.origen}" data-d="{f.destino}"/>')
        else:
            partes.append(f"<path {attrs}><title>{escape(tip)}</title></path>")
    for n in nodos.values():
        partes.append(f'<rect class="sk-n" x="{n.x:.1f}" y="{n.y:.1f}" width="{lz.ancho_nodo}" height="{max(n.h, 3):.1f}"/>')
    for n in nodos.values():
        partes.append(_etiqueta(n, lz))
    partes.append(_leyenda(paleta, lz, pref))
    partes.append(f'<text class="sk-fte" x="40" y="{lz.alto - 18}">{escape(FUENTE)}</text>')
    partes.append("</svg>")
    return "".join(partes)


PLANTILLA_HTML = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
body {{ margin: 0; background: #fff; color: #1b2428; font-family: 'Noto Sans', sans-serif; }}
main {{ max-width: 1280px; margin: 0 auto; padding: 24px 16px 32px; }}
.sk-paleta {{ display: flex; justify-content: flex-end; gap: 6px; margin-bottom: 8px; }}
.sk-paleta button {{ font: 600 12.5px 'Noto Sans', sans-serif; padding: 6px 14px; border-radius: 16px;
  border: 1px solid #c9cfd1; background: #fff; color: #4a5459; cursor: pointer; }}
.sk-paleta button[aria-pressed="true"] {{ background: #2b3a40; border-color: #2b3a40; color: #fff; }}
.sk-marco {{ overflow-x: auto; }}
.sk-marco svg {{ width: 100%; height: auto; min-width: 760px; display: block; }}
.sk-marco svg[hidden] {{ display: none; }}
.sankey .sk-l {{ transition: opacity .2s; cursor: pointer; outline: none; }}
.sankey.dim .sk-l {{ opacity: .22; }}
.sankey.dim .sk-l.hv {{ opacity: 1; }}
.sk-tip {{ position: fixed; z-index: 10; pointer-events: none; background: #1b2428; color: #fff;
  font: 500 12.5px/1.45 'Noto Sans', sans-serif; padding: 8px 12px; border-radius: 8px; opacity: 0;
  transition: opacity .15s; box-shadow: 0 8px 24px rgba(0,0,0,.3); max-width: 340px; }}
.sk-tip.on {{ opacity: 1; }}
</style>
</head>
<body>
<main>
<div class="sk-paleta" role="group" aria-label="Paleta de color">
  <button type="button" data-paleta="estandar" aria-pressed="true">Paleta estándar</button>
  <button type="button" data-paleta="daltonismo" aria-pressed="false">Paleta para daltonismo</button>
</div>
<div class="sk-marco">
{svg_estandar}
{svg_daltonismo}
</div>
</main>
<div class="sk-tip" role="tooltip"></div>
<script>
(function () {{
  var tip = document.querySelector('.sk-tip');
  var svgs = document.querySelectorAll('.sk-marco svg');
  function mostrar(svg, p, x, y) {{
    svg.classList.add('dim');
    p.classList.add('hv');
    tip.textContent = p.getAttribute('data-tip');
    tip.classList.add('on');
    mover(x, y);
  }}
  function mover(x, y) {{
    var w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(x + 14, window.innerWidth - w - 8) + 'px';
    tip.style.top = Math.max(8, y - h - 12) + 'px';
  }}
  function ocultar(svg, p) {{
    svg.classList.remove('dim');
    p.classList.remove('hv');
    tip.classList.remove('on');
  }}
  svgs.forEach(function (svg) {{
    svg.querySelectorAll('.sk-l').forEach(function (p) {{
      p.addEventListener('mouseenter', function (e) {{ mostrar(svg, p, e.clientX, e.clientY); }});
      p.addEventListener('mousemove', function (e) {{ mover(e.clientX, e.clientY); }});
      p.addEventListener('mouseleave', function () {{ ocultar(svg, p); }});
      p.addEventListener('focus', function () {{
        var r = p.getBoundingClientRect();
        mostrar(svg, p, r.left + r.width / 2, r.top + r.height / 2);
      }});
      p.addEventListener('blur', function () {{ ocultar(svg, p); }});
    }});
  }});
  document.querySelectorAll('.sk-paleta button').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var paleta = b.getAttribute('data-paleta');
      document.querySelectorAll('.sk-paleta button').forEach(function (o) {{
        o.setAttribute('aria-pressed', o === b ? 'true' : 'false');
      }});
      svgs.forEach(function (s) {{ s.hidden = s.getAttribute('data-paleta') !== paleta; }});
    }});
  }});
}})();
</script>
</body>
</html>
"""


def construir_html(nodos, flujos, lz: hr.Lienzo) -> str:
    def svg(paleta, oculto):
        s = construir_svg(nodos, flujos, lz, paleta, interactivo=True)
        return s.replace("<svg ", f'<svg data-paleta="{paleta}"{" hidden" if oculto else ""} ', 1)
    return PLANTILLA_HTML.format(titulo=escape(TITULO), svg_estandar=svg("estandar", False),
                                 svg_daltonismo=svg("daltonismo", True))


def main(argv=None) -> int:
    base = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--datos", type=Path, default=base / "datos")
    ap.add_argument("--salida", type=Path, default=base / "salida")
    ap.add_argument("--escala-png", type=int, default=3)
    ap.add_argument("--sin-png", action="store_true")
    args = ap.parse_args(argv)

    nodos = hr.leer_nodos(args.datos / "nodos.csv")
    flujos = hr.leer_flujos(args.datos / "flujos.csv", nodos)

    print("Balance por nodo (m³/s)")
    for nombre, ent, sal, dif in hr.balance_nodos(nodos, flujos):
        estado = "ok" if dif == 0 else f"diferencia {dif:+.4f}"
        print(f"  {nombre:<28} entra {ent:9.4f}  sale {sal:9.4f}  {estado}")

    lz = hr.Lienzo()
    escala = hr.calcular_layout(nodos, flujos, lz)
    print(f"Escala: {escala:.2f} px por m³/s")

    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / f"{NOMBRE}.html").write_text(construir_html(nodos, flujos, lz), encoding="utf-8")
    for paleta, sufijo in (("estandar", ""), ("daltonismo", "_daltonismo")):
        svg = args.salida / f"{NOMBRE}{sufijo}.svg"
        svg.write_text(construir_svg(nodos, flujos, lz, paleta), encoding="utf-8")
        if not args.sin_png:
            hr.exportar_png(svg, svg.with_suffix(".png"), lz.ancho, lz.alto, args.escala_png)
    hr.exportar_tableau(args.salida / f"{NOMBRE}_tableau.csv", nodos, flujos, lz)

    for p in sorted(args.salida.iterdir()):
        print(f"  {p.relative_to(base)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
