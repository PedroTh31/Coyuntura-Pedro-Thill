"""Descargas (Bloque 1 de PROMPT_ronda_twitter.md): un CSV por serie, el catálogo y la página /descargas/.

- docs/datos/<slug>.csv: `fecha,valor` (fecha ISO, punto decimal, UTF-8), una fila por dato del histórico.
- docs/datos/catalogo.csv: una fila por serie (slug, nombre, unidad, frecuencia, desde, hasta, fuente,
  página de la serie, CSV, nota sin HTML).
- docs/descargas/index.html: la misma tabla, con links.

Sólo series que hoy define el yaml (`indicadores` + `indicadores_financiera`, sin `solo_referencia`): las
huérfanas del histórico (PENDIENTES #25) no se publican. Los extras de run.py (muro, dólar futuro) no
están en el histórico y no tienen CSV. Funciones puras salvo `generar`.
"""
from __future__ import annotations

import csv
import io
import re
from html import escape
from pathlib import Path

import pandas as pd

import i18n
import sitio

DOCS = Path(__file__).parent / "docs"
CARPETA = "datos"
COLUMNAS_CATALOGO = ["slug", "nombre", "unidad", "frecuencia", "desde", "hasta", "fuente", "pagina", "csv", "nota"]


def slug_serie(nombre: str) -> str:
    """Slug del CSV de una serie: el de sitio.slug, pero sin sacar lo que va entre paréntesis (dos series
    pueden diferir sólo en eso, ej. "Inflación mensual (IPC)" vs. "Inflación mensual (REM)")."""
    s = nombre.lower()
    for a, b in zip("áéíóúñü", "aeiounu"):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:80]


def series_publicables(indicadores: list[dict]) -> list[dict]:
    """Indicadores con dato propio en el histórico, en el orden del yaml, sin repetir nombre."""
    vistos, out = set(), []
    for ind in indicadores:
        propia = ind.get("fuente") or ind.get("calculo") or ind.get("id") or ind.get("fuente_primaria")
        if ind.get("solo_referencia") or (ind.get("vista") and not propia) or ind["nombre"] in vistos:
            continue   # una `vista:` sin fuente propia sólo dibuja series de otros indicadores
        vistos.add(ind["nombre"])
        out.append(ind)
    return out


def pagina_de_serie(indicadores: list[dict], series_de_card, slug_card) -> dict[str, str]:
    """{nombre de serie: slug de la página de serie (card) que la dibuja}. Si una serie está en varias cards,
    gana la card cuyo nombre es la propia serie; si no, la primera del yaml."""
    out = {}
    for ind in indicadores:
        if ind.get("solo_referencia") or ind.get("semaforo") or ind.get("tabla"):
            continue
        if ind.get("solo_componente") and not ind.get("pagina_serie"):
            continue
        nombres = (series_de_card(ind) if ind.get("vista") != "sectores_bar"
                   else [x for sec in ind.get("sectores", []) for x in (sec.get("emae"), sec.get("empleo")) if x])
        for s in nombres:
            if s == ind["nombre"] or s not in out:
                out[s] = slug_card(ind)
    return out


def _sin_html(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", texto or "")).strip()


def csv_serie(serie: pd.DataFrame, frecuencia: str = "") -> str:
    """`fecha,valor` ordenado por fecha, sin nulos, con el valor tal como está guardado. Mensuales y
    trimestrales con la fecha del PRIMER día del período (algunas series se guardan a fin de mes, ej. la
    inflación mensual: en el CSV van todas igual); las diarias, con su fecha."""
    s = serie.dropna(subset=["valor"]).sort_values("fecha")
    fechas = pd.to_datetime(s["fecha"])
    if frecuencia in ("mensual", "trimestral", "semestral"):
        fechas = fechas.dt.to_period("M" if frecuencia == "mensual" else "Q").dt.start_time
        if frecuencia == "semestral":   # primer día del semestre (ene o jul)
            fechas = pd.to_datetime([pd.Timestamp(f.year, 1 if f.month <= 6 else 7, 1) for f in fechas])
    elif frecuencia == "anual":
        fechas = fechas.dt.to_period("Y").dt.start_time
    datos = pd.Series(s["valor"].to_numpy(), index=fechas.to_numpy())
    datos = datos[~datos.index.duplicated(keep="last")]
    buf = io.StringIO()
    buf.write("fecha,valor\n")
    for f, v in datos.items():
        buf.write(f"{pd.Timestamp(f).date().isoformat()},{repr(float(v))}\n")
    return buf.getvalue()


def _inicio(f: pd.Timestamp, frec: str) -> str:
    if frec in ("mensual", "trimestral", "semestral"):
        f = f.to_period("M" if frec == "mensual" else "Q").start_time
        if frec == "semestral":
            f = pd.Timestamp(f.year, 1 if f.month <= 6 else 7, 1)
    elif frec == "anual":
        f = pd.Timestamp(f.year, 1, 1)
    return f.date().isoformat()


def catalogo(historico: pd.DataFrame, indicadores: list[dict], fuente_de, frecuencia_de,
             paginas: dict[str, str]) -> list[dict]:
    """Una fila por serie publicable con datos. `fuente_de(ind)` y `frecuencia_de(ind, fechas)`: los mismos
    criterios que el resto del sitio (dashboard.fuentes_de_pagina, frescura.frecuencia_de)."""
    filas = []
    for ind in series_publicables(indicadores):
        h = historico[historico["indicador"] == ind["nombre"]].dropna(subset=["valor"])
        if h.empty:
            continue
        fechas = pd.to_datetime(h["fecha"])
        try:
            frec = frecuencia_de(ind, fechas) or ""
        except Exception:
            frec = ""
        unidad = ind.get("unidad") or (h["unidad"].dropna().iloc[-1] if "unidad" in h and h["unidad"].notna().any() else "")
        slug = slug_serie(ind["nombre"])
        pag = paginas.get(ind["nombre"])
        filas.append({"slug": slug, "nombre": ind["nombre"], "unidad": unidad, "frecuencia": frec,
                      "desde": _inicio(fechas.min(), frec), "hasta": _inicio(fechas.max(), frec),
                      "fuente": fuente_de(ind), "pagina": f"serie/{pag}/" if pag else "",
                      "csv": f"{CARPETA}/{slug}.csv", "nota": _sin_html(ind.get("nota", ""))})
    return filas


def csv_catalogo(filas: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS_CATALOGO, lineterminator="\n")
    w.writeheader()
    w.writerows(filas)
    return buf.getvalue()


def links_serie(nombres: list[str], raiz: str, publicadas: set[str]) -> str:
    """Bloque "Descargar datos" de la página de una serie: un CSV por serie de la card que se publica."""
    items = [f'<li><a href="{raiz}{CARPETA}/{slug_serie(n)}.csv" download>{escape(n)}</a> (CSV)</li>'
             for n in nombres if n in publicadas]
    if not items:
        return ""
    return (f'<h3 class="grupo">Descargar datos</h3><ul class="s-desc-csv">{"".join(items)}</ul>'
            f'<p class="bajada">Fecha ISO (primer día del período en mensuales y trimestrales), punto decimal, UTF-8. '
            f'<a href="{raiz}descargas/">Todas las series</a></p>')


def html_pagina(filas: list[dict], ahora: str, temas_nav) -> str:
    cuerpo = []
    for f in filas:
        nombre = (f'<a href="../{f["pagina"]}">{escape(f["nombre"])}</a>' if f["pagina"] else escape(f["nombre"]))
        rango_en = i18n.attr_en(f'{f["desde"]} to {f["hasta"]}')
        cuerpo.append(f'<tr><td>{nombre}</td><td>{escape(f["unidad"])}</td><td>{escape(f["frecuencia"])}</td>'
                      f'<td{rango_en}>{f["desde"]} a {f["hasta"]}</td><td>{escape(f["fuente"])}</td>'
                      f'<td><a href="../{f["csv"]}" download>CSV</a></td></tr>')
    tabla = ('<div class="tabla-scroll"><table class="tabla"><thead><tr><th>Serie</th><th>Unidad</th><th>Frecuencia</th>'
             '<th>Período</th><th>Fuente</th><th></th></tr></thead><tbody>' + "".join(cuerpo) + '</tbody></table></div>')
    intro_en = (f'{len(filas)} series in CSV: ISO date, decimal point, UTF-8 (for monthly and quarterly series, the date '
                'is the first day of the period). The <a href="../datos/catalogo.csv" download>catalog</a> (CSV) lists, for '
                'each series, the unit, frequency, period, source, page and methodology note. The original data belong to '
                'each agency; the series calculated by the monitor carry their methodology in the note. To cite: Argentina '
                f'Economic Monitor, by {escape(sitio.AUTOR)}, with data from the series\' source agency and the period of '
                'the figure.')
    intro = (f'<h2>Descargas</h2><p class="bajada"{i18n.attr_en_html(intro_en)}>{len(filas)} series en CSV: fecha ISO, '
             'punto decimal, UTF-8 (en las mensuales y trimestrales, la fecha es el primer día del período). El <a href="../datos/catalogo.csv" download>catálogo</a> (CSV) trae, por serie, la '
             'unidad, la frecuencia, el período, la fuente, la página y la nota metodológica. Los datos originales '
             'son de cada organismo; las series calculadas por el monitor llevan su metodología en la nota. '
             f'Para citar: Monitor de coyuntura · Argentina, de {escape(sitio.AUTOR)}, con datos del organismo '
             'de la serie y el período del dato.</p>')
    css = (".tabla-scroll { overflow-x:auto; margin-top:16px; } .tabla td:nth-child(4) { white-space:nowrap; }"
           " main h2 { font-family:var(--fuente-titulares, inherit); font-size:24px; margin:22px 0 4px; }")
    return sitio.pagina("Descargas · Monitor de coyuntura", "Monitor de coyuntura · Argentina",
                        f"Actualizado el {escape(ahora)}", sitio.nav_sitio("../", "Descargas", temas_nav),
                        intro + tabla, css=css, pie=sitio.pie_sitio("../"), inicio="../",
                        ruta="descargas/", descripcion=f"{len(filas)} series de la economía argentina en CSV, con catálogo y metodología.")


def generar(historico: pd.DataFrame, filas: list[dict], ahora: str, temas_nav, docs: Path = DOCS) -> None:
    """Escribe los CSV, el catálogo y la página. Borra los CSV de series que ya no se publican."""
    carpeta = docs / CARPETA
    carpeta.mkdir(parents=True, exist_ok=True)
    vigentes = set()
    for f in filas:
        h = historico[historico["indicador"] == f["nombre"]]
        ruta = carpeta / f"{f['slug']}.csv"
        ruta.write_text(csv_serie(h, f["frecuencia"]), encoding="utf-8", newline="\n")
        vigentes.add(ruta.name)
    (carpeta / "catalogo.csv").write_text(csv_catalogo(filas), encoding="utf-8", newline="\n")
    vigentes.add("catalogo.csv")
    for viejo in carpeta.glob("*.csv"):
        if viejo.name not in vigentes:
            viejo.unlink()
    (docs / "descargas").mkdir(parents=True, exist_ok=True)
    (docs / "descargas" / "index.html").write_text(html_pagina(filas, ahora, temas_nav), encoding="utf-8")
