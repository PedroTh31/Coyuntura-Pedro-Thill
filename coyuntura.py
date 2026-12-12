"""
coyuntura.py
------------
Página Coyuntura (Bloque 5 de la ronda Twitter): mapa de calor de indicadores tempranos. Filas = indicadores
(bloque `coyuntura:` de indicadores.yaml), columnas = los últimos `MESES` meses, color = variación mensual de la
serie desestacionalizada.

- Desestacionalizada OFICIAL donde la fuente la publica (`oficial: true` en el yaml: IPI, ISAC, supermercados,
  mayoristas, centros de compras, IPI minero, trabajo registrado del SIPA); si no, la propia del monitor (desest.py,
  STL), marcada en la fila. Ver docs_internos/DESEST_VALIDACION.md.
- Selector m/m · 3m/3m (promedio de 3 meses contra los 3 anteriores): la variación de un solo mes desestacionalizada
  es ruidosa (la validación lo muestra); los 3 meses son la lectura más estable.
- i.a. (Bloque 10d.4 post-Twitter): variación interanual de la serie ORIGINAL (`ia_serie:` en el yaml cuando la fila
  usa la desestacionalizada oficial; si no, la serie de la fila), sin desestacionalizar.
- El color es la variación dividida por el desvío de las variaciones de esa misma fila en los 5 años anteriores a
  la ventana (desvío robusto, 1,4826 × MAD: la pandemia no aplana la escala) (cada indicador contra su propia volatilidad: un 2% en centros de compras no es lo mismo
  que en el IPI minero), recortado a ±2 desvíos. El número de la celda es la variación en %. Azul = sube, bordó =
  baja (sin juicio, como el resto del monitor).

Funciones puras (sin red) salvo `generar`, que escribe docs/coyuntura/index.html.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import numpy as np
import pandas as pd

import desest
import i18n
import sitio
from tema import TEMA

MESES = 13
ANIOS_VOLATILIDAD = 5
TOPE_DESVIOS = 2.0
MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _mensual(historico: pd.DataFrame, nombre: str) -> pd.Series:
    g = historico[historico["indicador"] == nombre].dropna(subset=["valor"]).sort_values("fecha")
    s = pd.Series(g["valor"].to_numpy(dtype=float), index=pd.DatetimeIndex(g["fecha"]).to_period("M"))
    return s[~s.index.duplicated(keep="last")]


def tramo_positivo(s: pd.Series) -> pd.Series:
    """El último tramo continuo de la serie (sin huecos) con todos los valores > 0: la STL sobre el log no admite
    ceros (ej. la producción automotriz de abr-2020) ni huecos."""
    malo = s.isna() | (s <= 0)
    if malo.any():
        s = s.loc[malo[malo].index.max() + 1:]
    return s


def desvio_robusto(v: pd.Series) -> float | None:
    """1,4826 × mediana de |v − mediana|: el desvío estándar equivalente que no se deja arrastrar por los atípicos
    (2020). Sin dispersión, None."""
    d = float(1.4826 * (v - v.median()).abs().median())
    return d if d > 0 else None


def fila(historico: pd.DataFrame, cfg: dict) -> dict | None:
    """Una fila del mapa: {"etiqueta", "serie", "oficial", "mm": {per: v}, "t3": {per: v}, "z_mm", "z_t3"} o None
    si la serie no alcanza (sin datos, o sin historia para la desestacionalización propia)."""
    s = _mensual(historico, cfg["serie"])
    if len(s) < 25:
        return None
    s = s.reindex(pd.period_range(s.index.min(), s.index.max(), freq="M"))
    if cfg.get("oficial"):
        sa = s
    else:
        tramo = tramo_positivo(s)
        ts = pd.Series(tramo.to_numpy(), index=tramo.index.to_timestamp())
        if not desest.aplicable(ts):
            return None
        sa = pd.Series(desest.desestacionalizar(ts).to_numpy(), index=tramo.index).reindex(s.index)
    mm = (sa / sa.shift(1) - 1) * 100
    orig = _mensual(historico, cfg["ia_serie"]) if cfg.get("ia_serie") else s
    orig = orig.reindex(pd.period_range(orig.index.min(), orig.index.max(), freq="M")) if len(orig) else orig
    ia = (orig / orig.shift(12) - 1) * 100
    prom = sa.rolling(3, min_periods=3).mean()
    t3 = (prom / prom.shift(3) - 1) * 100
    ultimo = sa.dropna().index.max()

    def z(v):
        hist = v[(v.index <= ultimo - MESES) & (v.index > ultimo - MESES - 12 * ANIOS_VOLATILIDAD)].dropna()
        return desvio_robusto(hist) if len(hist) >= 24 else None
    return {"etiqueta": cfg.get("etiqueta") or cfg["serie"], "serie": cfg["serie"], "grupo": cfg.get("grupo", ""),
            "oficial": bool(cfg.get("oficial")), "card": cfg.get("card"),
            "mm": {p: float(v) for p, v in mm.dropna().items()}, "t3": {p: float(v) for p, v in t3.dropna().items()},
            "ia": {p: float(v) for p, v in ia.replace([np.inf, -np.inf], np.nan).dropna().items()},
            "desvio_mm": z(mm), "desvio_t3": z(t3), "desvio_ia": z(ia), "ultimo": ultimo}


def columnas(filas: list[dict], meses: int = MESES) -> list[pd.Period]:
    """Los últimos `meses` meses hasta el último mes con dato en alguna fila."""
    fin = max(f["ultimo"] for f in filas)
    return list(pd.period_range(fin - (meses - 1), fin, freq="M"))


def intensidad(v: float | None, desvio: float | None) -> float | None:
    """-1..1: variación / desvío de la fila, recortada a ±TOPE_DESVIOS y llevada a ±1."""
    if v is None or desvio is None or desvio == 0 or np.isnan(v):
        return None
    return float(np.clip(v / desvio, -TOPE_DESVIOS, TOPE_DESVIOS) / TOPE_DESVIOS)


def _color(x: float | None) -> str:
    if x is None:
        return "transparent"
    base = TEMA["principal_1"] if x > 0 else TEMA["negativo"]
    n = int(base[1:], 16)
    a = 0.12 + 0.78 * abs(x)
    return f"rgba({n >> 16},{(n >> 8) & 255},{n & 255},{a:.2f})"


def _num(v: float | None) -> str:
    if v is None:
        return ""
    t = f"{abs(v):.1f}".replace(".", ",")
    return ("−" if v < 0 and t != "0,0" else "") + t


def tabla(filas: list[dict], cols: list[pd.Period], medida: str, raiz: str = "../") -> str:
    """<table> del mapa para una medida ('mm', 't3' o 'ia'): el número va en la celda; el color, por intensidad."""
    enc = "".join(f'<th>{MESES_CORTOS[p.month - 1]}<br>{p.year % 100:02d}</th>' for p in cols)
    cuerpo, grupo = [], None
    for f in filas:
        if f["grupo"] != grupo:
            grupo = f["grupo"]
            cuerpo.append(f'<tr class="hm-grupo"><th colspan="{len(cols) + 1}"><span>{escape(grupo)}</span></th></tr>')
        celdas = []
        for p in cols:
            v = f[medida].get(p)
            x = intensidad(v, f["desvio_" + medida])
            claro = x is not None and abs(x) > 0.7
            celdas.append(f'<td style="background:{_color(x)}"{" class=claro" if claro else ""}>{_num(v)}</td>')
        nombre = escape(f["etiqueta"])
        if f.get("card"):
            nombre = f'<a href="{raiz}serie/{f["card"]}/">{nombre}</a>'
        marca = "" if f["oficial"] or medida == "ia" else ' <span class="hm-propia" title="desestacionalización propia (STL)">†</span>'
        cuerpo.append(f'<tr><th class="hm-fila">{nombre}{marca}</th>{"".join(celdas)}</tr>')
    return (f'<div class="tabla-scroll"><table class="hm" data-medida="{medida}"'
            f'{"" if medida == "mm" else " hidden"}><thead><tr><th></th>{enc}</tr></thead>'
            f'<tbody>{"".join(cuerpo)}</tbody></table></div>')


CSS = """
.hm { border-collapse:collapse; font-size:12px; margin-top:10px; }
.hm th, .hm td { padding:5px 6px; text-align:right; white-space:nowrap; }
.hm thead th { font-weight:600; color:var(--texto-3, #677987); font-size:11px; line-height:1.2; text-align:center; }
.hm td { min-width:38px; font-variant-numeric:tabular-nums; color:var(--texto, #1d2833); border:1px solid #fff; }
.hm td.claro { color:#fff; }
.hm th.hm-fila { text-align:left; font-weight:400; padding-right:12px; max-width:260px; white-space:normal;
  position:sticky; left:0; background:#fff; z-index:1; }
.hm thead th:first-child { position:sticky; left:0; background:#fff; z-index:1; }
/* La tabla arranca corrida a los meses recientes: la sombra muestra que las celdas pasan por debajo de los nombres. */
.tabla-scroll .hm th.hm-fila, .tabla-scroll .hm thead th:first-child { box-shadow:1px 0 0 var(--linea, #e3e8ec), 6px 0 6px -5px rgba(0,0,0,.22); }
main h2 { font-family:var(--fuente-titulares, inherit); font-size:24px; margin:22px 0 4px; }
.hm tr.hm-grupo th { text-align:left; padding-top:14px; font-size:11px; letter-spacing:.06em; text-transform:uppercase;
  color:var(--texto-3, #677987); }
.hm tr.hm-grupo th span { position:sticky; left:6px; }
.hm-propia { color:var(--texto-3, #677987); }
.hm-sel { margin:14px 0 4px; }
.hm-sel .filtro { background:none; border:0; border-bottom:2px solid transparent; padding:3px 6px; cursor:pointer;
  font:inherit; color:var(--texto-2, #3d4b57); }
.hm-sel .filtro.active { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
.hm-ley { font-size:12px; color:var(--texto-3, #677987); margin-top:8px; }
.hm-ley span { display:inline-block; width:22px; height:10px; vertical-align:middle; margin:0 2px; }
"""

JS = """document.querySelectorAll('.hm-sel .filtro').forEach(b => b.addEventListener('click', function () {
  document.querySelectorAll('.hm-sel .filtro').forEach(x => x.classList.remove('active'));
  this.classList.add('active');
  document.querySelectorAll('table.hm').forEach(t => { t.hidden = t.dataset.medida !== this.dataset.medida; });
  alFinal();
}));
// En pantallas angostas la tabla arranca mostrando los meses más recientes (la columna de nombres queda fija).
function alFinal() { document.querySelectorAll('.tabla-scroll').forEach(d => { d.scrollLeft = d.scrollWidth; }); }
alFinal();"""


def html_pagina(filas: list[dict], ahora: str, temas_nav) -> str:
    cols = columnas(filas)
    leyenda = (f'<p class="hm-ley">baja <span style="background:{_color(-1)}"></span><span style="background:{_color(-.5)}">'
               f'</span><span style="background:{_color(.5)}"></span><span style="background:{_color(1)}"></span> sube · '
               'intensidad: la variación contra la volatilidad habitual de esa misma serie (desvío robusto de sus '
               f'variaciones en los {ANIOS_VOLATILIDAD} años anteriores), hasta ±{TOPE_DESVIOS:.0f} desvíos · '
               '† desestacionalización propia (STL); el resto, la desestacionalizada oficial de la fuente.</p>')
    leyenda_en = (f'falls <span style="background:{_color(-1)}"></span><span style="background:{_color(-.5)}">'
                  f'</span><span style="background:{_color(.5)}"></span><span style="background:{_color(1)}"></span> '
                  f'rises · intensity: the change relative to the usual volatility of that same series '
                  f'(robust standard deviation of its changes in the previous {ANIOS_VOLATILIDAD} years), up to '
                  f'±{TOPE_DESVIOS:.0f} standard deviations · † own seasonal adjustment (STL); the rest, the official seasonally adjusted series of the source.')
    intro_en = ('Leading indicators of activity: the change in each seasonally adjusted series, month by month. The number '
                'is the change in %; the color, how large it is for that series. The one-month change of a seasonally '
                'adjusted series is noisy: the 3-month change (average of the last 3 months against the previous 3) is '
                'the most stable reading. y/y: change against the same month a year earlier, on the original series.')
    intro = (f'<h2>Coyuntura</h2><p class="bajada"{i18n.attr_en(intro_en)}>Indicadores tempranos de la actividad: variación de cada serie '
             'desestacionalizada, mes por mes. El número es la variación en %; el color, qué tan grande es para '
             'esa serie. La variación de un solo mes desestacionalizada es ruidosa: la de 3 meses (promedio de los '
             'últimos 3 contra los 3 anteriores) es la lectura más estable. i.a.: variación contra el mismo mes del año '
             'anterior, sobre la serie original.</p>')
    sel = ('<div class="hm-sel"><span class="vista">Ver:</span>'
           '<button class="filtro active" data-medida="mm">m/m desest.</button>'
           '<button class="filtro" data-medida="t3">3m/3m desest.</button>'
           '<button class="filtro" data-medida="ia">i.a.</button></div>')
    leyenda = leyenda.replace('<p class="hm-ley">', f'<p class="hm-ley"{i18n.attr_en_html(leyenda_en)}>', 1)
    cuerpo = intro + sel + tabla(filas, cols, "mm") + tabla(filas, cols, "t3") + tabla(filas, cols, "ia") + leyenda
    return sitio.pagina(f"Coyuntura · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO,
                        f"Actualizado el {escape(ahora)}", sitio.nav_sitio("../", sitio.NAV_COYUNTURA, temas_nav), cuerpo,
                        css=CSS, js=JS, pie=sitio.pie_sitio("../"), inicio="../", ruta="coyuntura/",
                        descripcion="Mapa de calor de los indicadores tempranos de la actividad argentina, "
                                    "desestacionalizados, mes por mes.")


def generar(historico: pd.DataFrame, config: list[dict], ahora: str, temas_nav, docs: Path) -> list[dict]:
    filas = []
    for cfg in config:
        try:
            f = fila(historico, cfg)
        except Exception as e:   # noqa: BLE001 -- una fila que falla no tira la página
            print(f"::warning title=Coyuntura::{cfg.get('serie')}: {type(e).__name__}: {e}")
            continue
        if f is None:
            print(f"::warning title=Coyuntura::{cfg.get('serie')}: sin datos suficientes, fuera del mapa")
            continue
        filas.append(f)
    if not filas:
        raise RuntimeError("Coyuntura: ninguna fila con datos")
    (docs / "coyuntura").mkdir(parents=True, exist_ok=True)
    (docs / "coyuntura" / "index.html").write_text(html_pagina(filas, ahora, temas_nav), encoding="utf-8")
    return filas
