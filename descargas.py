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
COLUMNAS_CATALOGO = ["slug", "nombre", "unidad", "frecuencia", "desde", "hasta", "fuente", "pagina", "csv", "nota",
                     "tema", "codigo", "calculo", "descripcion"]
# Diccionario de series (Bloque 5): qué hace cada `calculo:` del yaml, en una línea (ver CLAUDE.md).
CALCULOS = {
    "suma": "suma de series", "resta": "resta de dos series", "ratio": "cociente de dos series",
    "real": "deflactada por el IPC", "brecha": "brecha entre dos cotizaciones (%)",
    "interanual": "variación % interanual", "mensual": "variación % mensual", "acumulado_12m": "suma móvil de 12 meses",
    "deuda_pbi": "deuda bruta sobre PBI, ambos en dólares", "variacion_real_mensual": "variación % mensual real",
    "tasa_real_expost": "tasa nominal menos inflación interanual", "tasa_real_fisher": "tasa real (ecuación de Fisher)",
    "reservas_ajustadas": "reservas brutas menos swap con China y organismos internacionales",
    "combinado": "promedio ponderado de índices", "spread_bono_ust": "TIR del bono menos el Treasury de igual duración",
    "itcrm": "tipo de cambio real del BCRA hasta el último mes con precios y estimación propia después",
    "pct_pbi": "porcentaje del PBI nominal anual (últimos 4 trimestres)",
    "empalme": "empalme hacia atrás de una serie vieja con la nueva (variaciones de la vieja antes del año de enlace)",
    "contribucion_ia": "contribución al crecimiento interanual del PBI (puntos porcentuales)",
    "promedio_historico": "promedio de toda la historia de la serie (línea de referencia)",
}
_IDS_COMPONENTES = ("base_id", "nominal_id", "deflactor_id", "numerador_id", "denominador_id", "minuendo_id",
                    "sustraendo_id", "pbi_id", "ipc_base_id", "nueva_id", "vieja_id")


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
    return {s: slug_card(ind) for s, ind in card_de_serie(indicadores, series_de_card).items()}


def card_de_serie(indicadores: list[dict], series_de_card) -> dict[str, dict]:
    """{nombre de serie: indicador (card) que la dibuja}, con el mismo criterio que pagina_de_serie."""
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
                out[s] = ind
    return out


def tema_de_series(indicadores: list[dict], series_de_card, temas_cfg: list[dict]) -> dict[str, str]:
    """{nombre de serie: título del tema}: el tema de la card que la dibuja; si no tiene card, el de su `tabla:`, su
    `pagina_serie:` o, por último, el tema de su bloque (temas.TEMA_DE_BLOQUE, el mismo que "Sin tema asignado")."""
    import temas
    slug_item = temas.tema_de_item(temas_cfg)
    titulo = {t["slug"]: t["titulo"] for t in temas_cfg}
    cards = card_de_serie(indicadores, series_de_card)
    out = {}
    for ind in series_publicables(indicadores):
        card = cards.get(ind["nombre"])
        slug = (slug_item.get(temas.item_de(card)) if card else None) or slug_item.get(ind.get("tabla"))             or ind.get("pagina_serie") or temas.TEMA_DE_BLOQUE.get(ind.get("bloque"))
        out[ind["nombre"]] = titulo.get(slug, "")
    return out


def codigo(ind: dict, equivalencias: dict | None = None) -> str:
    """Identificador de la serie en su fuente (id de datos.gob.ar, idVariable del BCRA, tabla de la API del
    INDEC, ticker...), tal como está en el yaml. En un `calculo:`, los ids de sus componentes."""
    eq = equivalencias or {}
    partes = []
    if ind.get("id"):
        partes.append(f"datos.gob.ar {ind['id']}")
        if ind.get("fuente_primaria") == "indec_api" and ind["id"] in eq:
            partes.insert(0, f"API INDEC {eq[ind['id']]['tabla']}")
    if isinstance(ind.get("indec"), dict) and ind["indec"].get("tabla"):
        partes.append(f"API INDEC {ind['indec']['tabla']}")
    if ind.get("fuente") == "bcra" or ind.get("id_variable"):
        if ind.get("id_variable"):
            partes.append(f"BCRA idVariable {ind['id_variable']}")
        if ind.get("id_variables"):
            partes.append(f"BCRA idVariable {', '.join(str(x) for x in ind['id_variables'])}")
    for k in ("pesos", "dolares"):
        if isinstance(ind.get(k), list):
            partes.append(f"BCRA idVariable {', '.join(str(x) for x in ind[k])}")
    if ind.get("fuente") == "bcra_cambiario":
        partes.append(f"BCRA {ind['cuadro']} cambiario, código {', '.join(str(c) for c in ind['codigos'])}")
    for k in ("ticker", "symbol", "casa", "endpoint", "serie", "campo", "plazo", "variable", "pais", "ciiu", "moneda"):
        if ind.get(k) and not ind.get("calculo"):
            partes.append(f"{k}: {ind[k]}")
    ids = [ind[k] for k in _IDS_COMPONENTES if ind.get(k)]
    ids += [c["id"] if isinstance(c, dict) else c for c in ind.get("componentes") or []]
    for k in ("numerador_ids", "denominador_ids", "nominal_ids"):
        ids += list(ind.get(k) or [])
    for k in ("numerador", "denominador", "nominal", "base"):   # sub-indicador (`numerador: {fuente: ...}`)
        sub = ind.get(k)
        if isinstance(sub, dict):
            if sub.get("id_variable") or sub.get("id_variables"):
                v = sub.get("id_variables") or [sub["id_variable"]]
                partes.append(f"BCRA idVariable {', '.join(str(x) for x in v)}")
            if isinstance(sub.get("indec"), dict):
                partes.append(f"API INDEC {sub['indec']['tabla']}")
            if sub.get("id"):
                ids.append(sub["id"])
            if sub.get("campo"):
                partes.append(f"{sub.get('fuente', '')} campo: {sub['campo']}".strip())
    if ind.get("tasa_id_variable"):
        partes.append(f"BCRA idVariable {ind['tasa_id_variable']}")
    if ids:
        partes.append("datos.gob.ar " + ", ".join(str(x) for x in ids))
    for k in ("casa_alta", "casa_base", "ticker_bono"):
        if ind.get(k):
            partes.append(f"{k}: {ind[k]}")
    if not partes:   # fuentes sin identificador propio (ej. deuda_bruta, rem_12m) o cálculos sin ids
        partes.append(f"cálculo: {ind['calculo']}" if ind.get("calculo") else f"fuente: {ind.get('fuente', '')}")
    return " · ".join(dict.fromkeys(partes))


def calculo_txt(ind: dict) -> str:
    c = ind.get("calculo")
    return CALCULOS.get(c, c) if c else ""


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
             paginas: dict[str, str], tema_de: dict[str, str] | None = None,
             equivalencias: dict | None = None) -> list[dict]:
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
                      "csv": f"{CARPETA}/{slug}.csv", "nota": _sin_html(ind.get("nota", "")),
                      "tema": (tema_de or {}).get(ind["nombre"], ""), "codigo": codigo(ind, equivalencias),
                      "calculo": calculo_txt(ind),
                      "descripcion": _sin_html(ind.get("descripcion") or ind.get("subtitulo") or ""),
                      "_nota_html": ind.get("nota", "")})
    return filas


def csv_catalogo(filas: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS_CATALOGO, lineterminator="\n", extrasaction="ignore")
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


def _diccionario(f: dict) -> str:
    """Ficha desplegable de la serie (diccionario): descripción, código en la fuente, cálculo y nota."""
    items = []
    if f.get("descripcion"):
        items.append(f'<dt>Descripción</dt><dd>{escape(f["descripcion"])}</dd>')
    if f.get("codigo"):
        items.append(f'<dt>Código en la fuente</dt><dd data-no-i18n><code>{escape(f["codigo"])}</code></dd>')
    if f.get("calculo"):
        items.append(f'<dt>Cálculo</dt><dd>{escape(f["calculo"])}</dd>')
    nota = f.get("_nota_html") or ""
    if nota:
        items.append(f'<dt>Nota</dt><dd{i18n.attr_en_html(i18n.nota_en(nota))}>{nota}</dd>')
    if not items:
        return ""
    return f'<details class="dic"><summary>Diccionario</summary><dl>{"".join(items)}</dl></details>'


JS_FILTRO = """(function () {
  var q = document.getElementById('dic-buscar'), t = document.getElementById('dic-tema');
  var filas = [].slice.call(document.querySelectorAll('table.tabla tbody tr'));
  var cuenta = document.getElementById('dic-cuenta');
  function norm(x) { return (x || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  function filtrar() {
    var txt = norm(q.value), tema = t.value, n = 0;
    filas.forEach(function (tr) {
      var ok = (!tema || tr.dataset.tema === tema) && (!txt || norm(tr.textContent).indexOf(txt) >= 0);
      tr.hidden = !ok; if (ok) n++;
    });
    cuenta.textContent = n;
  }
  q.addEventListener('input', filtrar); t.addEventListener('change', filtrar);
})();"""


def html_pagina(filas: list[dict], ahora: str, temas_nav) -> str:
    cuerpo = []
    for f in filas:
        nombre = (f'<a href="../{f["pagina"]}">{escape(f["nombre"])}</a>' if f["pagina"] else escape(f["nombre"]))
        rango_en = i18n.attr_en(f'{f["desde"]} to {f["hasta"]}')
        cuerpo.append(f'<tr data-tema="{escape(f.get("tema", ""))}"><td>{nombre}{_diccionario(f)}</td>'
                      f'<td>{escape(f.get("tema", ""))}</td><td>{escape(f["unidad"])}</td><td>{escape(f["frecuencia"])}</td>'
                      f'<td{rango_en}>{f["desde"]} a {f["hasta"]}</td><td>{escape(f["fuente"])}</td>'
                      f'<td><a href="../{f["csv"]}" download>CSV</a></td></tr>')
    tabla = ('<div class="tabla-scroll"><table class="tabla"><thead><tr><th>Serie</th><th>Tema</th><th>Unidad</th>'
             '<th>Frecuencia</th><th>Período</th><th>Fuente</th><th></th></tr></thead><tbody>' + "".join(cuerpo)
             + '</tbody></table></div>')
    temas = list(dict.fromkeys(f.get("tema", "") for f in filas if f.get("tema")))
    orden = [t for t, _ in (temas_nav or [])]
    temas.sort(key=lambda t: orden.index(t) if t in orden else len(orden))
    filtros = ('<div class="dic-filtros" id="diccionario"><label>Buscar <input id="dic-buscar" type="search" aria-label="Buscar"></label>'
               '<label>Tema <select id="dic-tema"><option value="">Todos</option>'
               + "".join(f'<option value="{escape(t)}">{escape(t)}</option>' for t in temas)
               + f'</select></label> <span class="dic-n"><span id="dic-cuenta">{len(filas)}</span> series</span></div>')
    intro_en = (f'{len(filas)} series in CSV: ISO date, decimal point, UTF-8 (for monthly and quarterly series, the date '
                'is the first day of the period). Each series has its dictionary entry (description, code at the '
                'source, calculation and methodology note); the <a href="../datos/catalogo.csv" download>catalog</a> '
                '(CSV) has all of it in one file. The original data belong to '
                'each agency; the series calculated by the monitor carry their methodology in the note. To cite: Argentina '
                f'{sitio.NOMBRE_SITIO}, by {escape(sitio.AUTOR)}, with data from the series\' source agency and the period of '
                'the figure.')
    intro = (f'<h2>Datos</h2><p class="bajada"{i18n.attr_en_html(intro_en)}>{len(filas)} series en CSV: fecha ISO, '
             'punto decimal, UTF-8 (en las mensuales y trimestrales, la fecha es el primer día del período). Cada serie '
             'tiene su ficha en el diccionario (descripción, código en la fuente, cálculo y nota metodológica); el '
             '<a href="../datos/catalogo.csv" download>catálogo</a> (CSV) la trae completa en un solo archivo. '
             'Los datos originales son de cada organismo; las series calculadas por el monitor llevan su metodología '
             f'en la nota. Para citar: {sitio.NOMBRE_SITIO}, de {escape(sitio.AUTOR)}, con datos del '
             'organismo de la serie y el período del dato.</p>')
    css = (".tabla-scroll { overflow-x:auto; margin-top:16px; } .tabla td:nth-child(5) { white-space:nowrap; }"
           " main h2 { font-family:var(--fuente-titulares, inherit); font-size:24px; margin:22px 0 4px; }"
           " .dic-filtros { display:flex; flex-wrap:wrap; gap:14px; align-items:center; margin-top:14px; font-size:14px; }"
           " .dic-filtros input, .dic-filtros select { font:inherit; margin-left:6px; padding:3px 6px; }"
           " .dic-n { color:var(--texto-3, #677987); }"
           " details.dic summary { cursor:pointer; font-size:12px; color:var(--texto-3, #677987); margin-top:2px; }"
           " details.dic dl { margin:6px 0 4px; font-size:12px; max-width:560px; }"
           " details.dic dt { font-weight:600; margin-top:4px; } details.dic dd { margin:0; }"
           " details.dic code { font-size:11px; word-break:break-all; }")
    return sitio.pagina(f"Datos · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO,
                        f"Actualizado el {escape(ahora)}", sitio.nav_sitio("../", sitio.NAV_DATOS, temas_nav),
                        intro + filtros + tabla, css=css, js=JS_FILTRO, pie=sitio.pie_sitio("../"), inicio="../",
                        ruta="descargas/",
                        descripcion=f"{len(filas)} series de la economía argentina en CSV, con diccionario de series y metodología.")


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
