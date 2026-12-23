"""
dashboard.py  ·  genera docs/index.html (gráficos interactivos con Chart.js)

Diseño:
  - Cada indicador = una CELDA: tarjeta (valor, variación, máx/mín) ARRIBA y
    su gráfico interactivo DEBAJO. Al pasar el cursor, el gráfico muestra el valor.
  - Agrupado por subtítulos; orden fijo de bloques.
  - Semáforo del EMAE y desagregado de comercio exterior como tablas.
No genera imágenes: embebe los datos como JSON y los dibuja Chart.js en el navegador.
"""
from __future__ import annotations
from pathlib import Path
from datetime import date, datetime
from html import escape
from zoneinfo import ZoneInfo
from collections import defaultdict
import json
import pandas as pd

import frescura
import dataclasses
import titulares
import transformaciones
import gobiernos
import base_indice
import sitio
import descargas
import i18n
from tema import NOMBRE_COLOR, TEMA

DESDE_GENERAL = "2024-01-01"
OUT = Path(__file__).resolve().parent / "docs"
MAX_PUNTOS_VIEJOS = 600  # tope de puntos para el tramo >2 años en series diarias largas
UMBRAL_DISCONTINUADA_DIAS = frescura.UMBRAL_DISCONTINUADA_DIAS  # días sin datos para "sin datos nuevos" (una sola fuente de verdad)
UMBRAL_HISTORIA_MINIMA = 30  # por debajo de esto, no se muestra gráfico de línea (ver "acumulando historia")

# Colores: TODOS salen de tema.py (Bloque C, paleta de prensa económica; protagonista azul marino desde el bloque
# de identidad visual, `negativo` para los negativos y los nombres de color de las leyendas de NOMBRE_COLOR) y
# los aplica el tema único de Chart.js del template (ver _escribir_html): ningún gráfico se estiliza por separado. Las cards y series ya no llevan un campo 'color' (el de cada bloque se borró en el
# bloque de identidad visual: no lo leía nada).
# NOTA: "mercados" alimenta docs/financiera.html (ver dashboard_financiera vía run.py,
# generar() con archivo_salida="financiera.html"). Convive en las mismas listas que los
# bloques macro porque generar()/_escribir_html() son genéricos: un bloque sin tarjetas
# para el config_indicadores que se le pasó simplemente no imprime sección (ver el "continue"
# en _escribir_html), así que agregarlo acá no afecta a docs/index.html.
ORDEN_BLOQUES = ["precios", "monetario_financiero", "externo", "real", "social", "fiscal", "mercados"]
TITULO_BLOQUE = {"precios": "Precios", "monetario_financiero": "Monetario y financiero",
                 "real": "Actividad real", "externo": "Sector externo",
                 "social": "Social y empleo", "fiscal": "Fiscal", "mercados": "Mercados"}
ORDEN_GRUPOS = ["Precios", "Dólar", "Brecha y TCR", "Riesgo país", "Reservas",
                "Agregados monetarios", "Tasas de interés", "Crédito",
                "Comercio exterior", "Exportaciones por rubro", "Importaciones por uso",
                "Actividad", "Social", "Fiscal",
                "Tipo de cambio y brechas", "Tasas y CER", "Acciones", "Dólar futuro", "Renta fija"]


def _punto(v: float) -> float:
    """Valor de un punto del gráfico. Con 4 decimales (2 desde 1.000) la etiqueta y el tooltip redondean una
    sola vez, igual que la card: con 2, 65,846 pasaba a 65,85 y el gráfico mostraba 65,9 contra 65,8."""
    return round(v, 2 if abs(v) >= 1000 else 4)


def _fmt_num(v) -> str:
    if v is None or pd.isna(v):
        return "s/d"
    if abs(v) >= 1000:
        return f"{v:,.0f}".replace(",", ".")
    s = f"{v:,.1f}" if abs(v) >= 10 else f"{v:,.2f}"
    return s.replace(",", "@").replace(".", ",").replace("@", ".")


def _slug(s: str) -> str:
    import re
    s = s.lower()
    for a, b in [("á","a"),("é","e"),("í","i"),("ó","o"),("ú","u"),("ñ","n")]:
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _interanual(serie):
    s = serie.sort_values("fecha").copy()
    prev = s.rename(columns={"valor": "valor_prev"})[["fecha", "valor_prev"]].copy()
    prev["fecha"] = prev["fecha"] + pd.DateOffset(years=1)
    m = pd.merge_asof(s, prev, on="fecha", direction="nearest", tolerance=pd.Timedelta(days=20))
    m = m.dropna(subset=["valor_prev"]); m = m[m["valor_prev"] != 0]
    m["valor"] = (m["valor"] / m["valor_prev"] - 1) * 100
    return m[["fecha", "valor"]].dropna().reset_index(drop=True)


def _metricas_sector(serie):
    s = serie.sort_values("fecha").reset_index(drop=True)
    ia = _interanual(s); v_ia = ia["valor"].iloc[-1] if not ia.empty else None
    v_men = (s["valor"].iloc[-1] / s["valor"].iloc[-2] - 1) * 100 if len(s) >= 2 and s["valor"].iloc[-2] else None
    v_acum = None
    u = s["fecha"].iloc[-1]
    este = s[(s["fecha"].dt.year == u.year) & (s["fecha"].dt.month <= u.month)]
    prev = s[(s["fecha"].dt.year == u.year - 1) & (s["fecha"].dt.month <= u.month)]
    if len(este) and len(prev) and prev["valor"].mean():
        v_acum = (este["valor"].mean() / prev["valor"].mean() - 1) * 100
    return v_ia, v_men, v_acum


def _variacion(serie):
    if len(serie) < 2:
        return (serie["valor"].iloc[-1] if len(serie) else None), None
    ult, prev = serie["valor"].iloc[-1], serie["valor"].iloc[-2]
    return ult, (((ult - prev) / prev * 100) if prev else None)


def _serie_reservas_combo(idx, unidad, serie, desde):
    """
    Arma los datos para el gráfico combo de reservas: barras = variación
    mensual del stock, línea = stock. Ambas series comparten el mismo eje
    de fechas (fin de cada mes) para poder graficarse juntas en Chart.js.
    """
    sm_full = serie.sort_values("fecha").set_index("fecha")["valor"].resample("MS").last()
    flujo_full = sm_full.diff()

    sm_s = sm_full[sm_full.index >= pd.to_datetime(desde)]
    if len(sm_s) < 2:
        sm_s = sm_full
    flujo_s = flujo_full.reindex(sm_s.index)

    def _vals(serie_valores):
        return [_punto(float(v)) if pd.notna(v) else None for v in serie_valores]

    return dict(i=idx, unidad=unidad, kind="combo",
        x=[d.strftime("%m/%y") for d in sm_s.index], y=_vals(sm_s), flujo=_vals(flujo_s),
        full_x=[d.strftime("%m/%y") for d in sm_full.index], full_y=_vals(sm_full),
        full_flujo=_vals(flujo_full), full_dates=[d.isoformat() for d in sm_full.index],
        min_date=serie["fecha"].min().isoformat(), max_date=serie["fecha"].max().isoformat())


def _serie_balance_cambiario(idx, ind, historico):
    """
    Combo de DOS indicadores YA presentes en 'historico' (a diferencia de
    _serie_reservas_combo, que deriva barras y línea de una sola serie propia):
    barras = ind['series'][0] (ej. compras netas de divisas del BCRA, ya
    mensual), línea = ind['series'][1] (ej. stock de reservas brutas, diario
    -> resampleado a fin de mes para poder graficarlo junto a la serie
    mensual). Reusa el mismo formato 'combo' que ya entiende el JS.
    """
    nombre_barras, nombre_linea = ind["series"]
    g_barras = historico[historico["indicador"] == nombre_barras].sort_values("fecha")
    g_linea = historico[historico["indicador"] == nombre_linea].sort_values("fecha")
    if g_barras.empty or g_linea.empty:
        return None

    linea_full = g_linea.set_index("fecha")["valor"].resample("MS").last()
    barras_full = g_barras.set_index("fecha")["valor"].resample("MS").last()
    fechas_full = linea_full.index.union(barras_full.index).sort_values()
    linea_full = linea_full.reindex(fechas_full)
    barras_full = barras_full.reindex(fechas_full)

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_s = fechas_full[fechas_full >= pd.to_datetime(desde)]
    if len(fechas_s) < 2:
        fechas_s = fechas_full
    linea_s = linea_full.reindex(fechas_s)
    barras_s = barras_full.reindex(fechas_s)

    def _vals(s):
        return [_punto(float(v)) if pd.notna(v) else None for v in s]

    ult, pct = _variacion(g_linea)
    # El valor de la card es el de la LÍNEA: si la línea tiene otra unidad que las barras (ej. reservas en
    # USD vs. compras netas en pesos), `unidad_linea` del yaml rotula el valor y el tooltip de la línea.
    unidad_linea = ind.get("unidad_linea", ind.get("unidad", ""))
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=unidad_linea,
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_linea["valor"].max()), minv=_fmt_num(g_linea["valor"].min()), nota_num=None,
        subtitulo=ind.get("subtitulo"),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, unidad=ind.get("unidad", ""),
        unidad_linea=unidad_linea, kind="combo",
        # Rótulo de las barras: acá son las compras netas del BCRA, no la variación del stock (que es lo
        # que dibuja el combo de 'Reservas internacionales', mismo kind "combo").
        label_barras="Compras netas", titulo_barras=f"Compras netas ({ind.get('unidad', '')})",
        x=[d.strftime("%m/%y") for d in fechas_s], y=_vals(linea_s), flujo=_vals(barras_s),
        full_x=[d.strftime("%m/%y") for d in fechas_full], full_y=_vals(linea_full),
        full_flujo=_vals(barras_full), full_dates=[d.isoformat() for d in fechas_full],
        min_date=fechas_full.min().isoformat(), max_date=fechas_full.max().isoformat())
    return card, serie_js


def _serie_comercio_espejo(idx, ind, historico):
    """
    Gráfico espejo (mirror / diverging bars) de comercio exterior: exportaciones
    como barras positivas (arriba), importaciones como barras negativas (abajo
    -- mismo valor, sólo se invierte el signo PARA EL GRÁFICO, el dato guardado
    en el histórico no cambia), saldo comercial superpuesto como línea sobre el
    mismo eje. ind['series'] = [exportaciones, importaciones, saldo].
    """
    nombre_expo, nombre_impo, nombre_saldo = ind["series"]
    g_expo = historico[historico["indicador"] == nombre_expo].sort_values("fecha")
    g_impo = historico[historico["indicador"] == nombre_impo].sort_values("fecha")
    g_saldo = historico[historico["indicador"] == nombre_saldo].sort_values("fecha")
    if g_expo.empty or g_impo.empty:
        return None

    fechas_full = sorted(set(g_expo["fecha"]) | set(g_impo["fecha"]) | set(g_saldo["fecha"]))
    desde = ind.get("desde", DESDE_GENERAL)
    fechas_default = [d for d in fechas_full if d >= pd.to_datetime(desde)]
    if len(fechas_default) < 2:
        fechas_default = fechas_full

    expo_por_fecha = dict(zip(g_expo["fecha"], g_expo["valor"]))
    impo_por_fecha = dict(zip(g_impo["fecha"], g_impo["valor"]))
    saldo_por_fecha = dict(zip(g_saldo["fecha"], g_saldo["valor"]))

    def _en(fechas_, vpf, signo=1):
        return [_punto(float(vpf[d]) * signo) if d in vpf else None for d in fechas_]

    ult, pct = _variacion(g_saldo if not g_saldo.empty else g_expo)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=ind.get("unidad", ""),
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_expo["valor"].max()), minv=_fmt_num(-g_impo["valor"].max()), nota_num=None,
        subtitulo=ind.get("subtitulo"),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="espejo", unidad=ind.get("unidad", ""),
        x=[d.strftime("%m/%y") for d in fechas_default],
        full_x=[d.strftime("%m/%y") for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        expo=_en(fechas_default, expo_por_fecha), impo=_en(fechas_default, impo_por_fecha, signo=-1),
        saldo=_en(fechas_default, saldo_por_fecha),
        full_expo=_en(fechas_full, expo_por_fecha), full_impo=_en(fechas_full, impo_por_fecha, signo=-1),
        full_saldo=_en(fechas_full, saldo_por_fecha))
    return card, serie_js


def _serie_combo_2lineas(idx, ind, historico):
    """
    Combo genérico de DOS líneas ya existentes en dos ejes (izquierda/derecha), para
    cuando sus magnitudes no son comparables en un mismo eje compartido (ej. un
    índice base 100 vs. un nivel concreto en otra unidad) -- a diferencia de
    'overlay', que comparte un solo eje y sólo tiene sentido cuando las series son
    de magnitud parecida. ind['linea_izq']/ind['linea_der'] son nombres de
    indicadores ya existentes; unidad_izq/unidad_der etiquetan cada eje. Todo se
    resamplea a fin de mes antes de unir fechas (mismo criterio que
    _serie_combo_barras_linea), por si las dos series tienen frecuencias distintas.
    """
    nombre_izq, nombre_der = ind["linea_izq"], ind["linea_der"]
    g_izq = historico[historico["indicador"] == nombre_izq].sort_values("fecha")
    g_der = historico[historico["indicador"] == nombre_der].sort_values("fecha")
    if g_izq.empty or g_der.empty:
        return None
    izq_m = g_izq.set_index("fecha")["valor"].resample("MS").last()
    der_m = g_der.set_index("fecha")["valor"].resample("MS").last()
    fechas_full = izq_m.index.union(der_m.index).sort_values()
    izq_full = izq_m.reindex(fechas_full)
    der_full = der_m.reindex(fechas_full)

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_s = fechas_full[fechas_full >= pd.to_datetime(desde)]
    if len(fechas_s) < 2:
        fechas_s = fechas_full

    def _vals(s):
        return [_punto(float(v)) if pd.notna(v) else None for v in s]

    unidad_izq, unidad_der = ind.get("unidad_izq", ""), ind.get("unidad_der", "")
    ult, pct = _variacion(g_izq)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=unidad_izq,
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_izq["valor"].max()), minv=_fmt_num(g_izq["valor"].min()), nota_num=None,
        subtitulo=ind.get("subtitulo"), grande=ind.get("grande", False),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="combo_2lineas", unidad_izq=unidad_izq, unidad_der=unidad_der,
        label_izq=nombre_izq, label_der=nombre_der,
        x=[d.strftime("%m/%y") for d in fechas_s],
        full_x=[d.strftime("%m/%y") for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        izq=_vals(izq_full.reindex(fechas_s)), full_izq=_vals(izq_full),
        der=_vals(der_full.reindex(fechas_s)), full_der=_vals(der_full))
    return card, serie_js


def _serie_combo_barras_linea(idx, ind, historico):
    """
    Combo genérico de 1-2 barras + 1 línea, dos ejes (barras a la izquierda, línea a la
    derecha). Cada elemento de ind['barras'] es {serie: "...", signo: 1|-1 (opcional,
    default 1)} -- 'signo: -1' invierte el signo SOLO para el gráfico (ej. mostrar un gasto
    como resta visual sobre una barra positiva, mismo mecanismo que ya usa comercio_espejo
    con las importaciones), el dato guardado en el histórico no cambia. ind['linea'] es el
    nombre de un único indicador ya existente en 'historico'. Usado para los combos de
    foco fiscal (superávit gemelos, riesgo país vs. resultado acumulado, primario vs.
    intereses) pero no es específico de fiscal: sirve para cualquier combo de 1-2 barras +
    1 línea sobre dos indicadores/cálculos ya existentes.
    """
    # Todo se resamplea a fin de mes ("MS", mismo criterio que _serie_balance_cambiario) antes
    # de unir fechas: si la línea es de frecuencia distinta a las barras (ej. riesgo país
    # diario vs. resultado fiscal mensual), unir las fechas CRUDAS deja un eje categórico con
    # cientos de categorías diarias y sólo un puñado de barras mensuales -- cada barra queda
    # apenas un pixel de ancho, casi invisible. Resamplear ambos lados a la misma frecuencia
    # mensual antes de graficar evita ese problema de raíz.
    barras_cfg = ind["barras"]
    nombre_linea = ind["linea"]
    g_linea = historico[historico["indicador"] == nombre_linea].sort_values("fecha")
    if g_linea.empty:
        return None
    linea_m = g_linea.set_index("fecha")["valor"].resample("MS").last()

    series_barras = []
    for b in barras_cfg:
        g = historico[historico["indicador"] == b["serie"]].sort_values("fecha")
        if g.empty:
            continue
        series_barras.append((b["serie"], g.set_index("fecha")["valor"].resample("MS").last(), b.get("signo", 1)))
    if not series_barras:
        return None

    fechas_full = linea_m.index
    for _, serie_m, _ in series_barras:
        fechas_full = fechas_full.union(serie_m.index)
    fechas_full = fechas_full.sort_values()
    linea_full = linea_m.reindex(fechas_full)

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_s = fechas_full[fechas_full >= pd.to_datetime(desde)]
    if len(fechas_s) < 2:
        fechas_s = fechas_full

    def _vals(s, signo=1):
        return [_punto(float(v) * signo) if pd.notna(v) else None for v in s]

    barras_js = []
    for i, (nombre_b, serie_m, signo) in enumerate(series_barras):
        serie_full = serie_m.reindex(fechas_full)
        barras_js.append(dict(label=nombre_b,
            y=_vals(serie_full.reindex(fechas_s), signo), full_y=_vals(serie_full, signo)))

    unidad_linea = ind.get("unidad_linea", ind.get("unidad", ""))
    ult, pct = _variacion(g_linea)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=unidad_linea,
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_linea["valor"].max()), minv=_fmt_num(g_linea["valor"].min()), nota_num=None,
        subtitulo=ind.get("subtitulo"), grande=ind.get("grande", False),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="combo_bl",
        unidad_barras=ind.get("unidad", ""), unidad_linea=unidad_linea,
        x=[d.strftime("%m/%y") for d in fechas_s],
        full_x=[d.strftime("%m/%y") for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        barras=barras_js, linea_label=nombre_linea,
        linea=_vals(linea_full.reindex(fechas_s)), full_linea=_vals(linea_full))
    if ind.get("mismo_eje"):   # barras y línea en la misma unidad (ej. la línea es la suma de las barras): un solo eje
        serie_js["mismo_eje"] = True
    return card, serie_js


def _serie_combo_rezago(idx, ind, historico):
    """
    Combo de dos líneas en dos ejes CON selector de rezago (Punto 2.1 del checklist
    storytelling, PROMPT_fix_graficos_y_storytelling.md): para explorar la relación entre
    una serie de emisión/política (ind['linea_izq']) y una de resultado (ind['linea_der'])
    SIN que el equipo elija un rezago "correcto" e imponga una lectura -- se precalculan
    server-side todas las variantes de ind.get('rezagos', [0,3,6,12]) (meses que se
    desplaza linea_izq hacia adelante) y el usuario elige cuál ver con un toggle
    client-side (ver .rezago-btn); Python no recomienda ninguna por default más allá de
    "sin rezago" (0), que es la variante que se muestra al cargar la página.
    """
    nombre_izq, nombre_der = ind["linea_izq"], ind["linea_der"]
    g_izq = historico[historico["indicador"] == nombre_izq].sort_values("fecha")
    g_der = historico[historico["indicador"] == nombre_der].sort_values("fecha")
    if g_izq.empty or g_der.empty:
        return None
    izq_m = g_izq.set_index("fecha")["valor"].resample("MS").last()
    der_m = g_der.set_index("fecha")["valor"].resample("MS").last()

    desde = ind.get("desde", DESDE_GENERAL)
    rezagos = ind.get("rezagos", [0, 3, 6, 12])

    def _vals(s):
        return [_punto(float(v)) if pd.notna(v) else None for v in s]

    variantes_js = {}
    for r in rezagos:
        izq_shift = izq_m.copy()
        izq_shift.index = izq_shift.index + pd.DateOffset(months=r)
        fechas_full = izq_shift.index.union(der_m.index).sort_values()
        fechas_s = fechas_full[fechas_full >= pd.to_datetime(desde)]
        if len(fechas_s) < 2:
            fechas_s = fechas_full
        # Cada variante trae su vista por defecto (desde 'desde') Y la historia completa
        # (full_*), para que los filtros de fecha funcionen sobre el rezago elegido: el JS
        # copia la variante activa a los campos de primer nivel y reusa la misma lógica de
        # filtrado que combo_2lineas.
        variantes_js[str(r)] = dict(x=[d.strftime("%m/%y") for d in fechas_s],
                                     izq=_vals(izq_shift.reindex(fechas_s)), der=_vals(der_m.reindex(fechas_s)),
                                     full_x=[d.strftime("%m/%y") for d in fechas_full],
                                     full_dates=[d.isoformat() for d in fechas_full],
                                     full_izq=_vals(izq_shift.reindex(fechas_full)),
                                     full_der=_vals(der_m.reindex(fechas_full)))

    unidad_izq, unidad_der = ind.get("unidad_izq", ""), ind.get("unidad_der", "")
    ult, pct = _variacion(g_der)  # la card resume con la serie de "resultado" (der)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=unidad_der,
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_der["valor"].max()), minv=_fmt_num(g_der["valor"].min()), nota_num=None,
        subtitulo=ind.get("subtitulo"), grande=True, rezagos=rezagos,
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="combo_rezago", unidad_izq=unidad_izq, unidad_der=unidad_der,
        label_izq=nombre_izq, label_der=nombre_der, rezago_default=0, variantes=variantes_js,
        **variantes_js["0"])  # campos de primer nivel = variante activa al cargar (sin rezago)
    return card, serie_js


def _serie_combo_barras_evento(idx, ind, historico):
    """
    Combo de una serie CONTINUA (barra, eje izquierdo) + una de EVENTO DISCRETO (marcadores
    puntuales sin conectar, eje derecho) -- Punto 1 del checklist de
    PROMPT_fix_graficos_y_storytelling.md: una serie que ocurre pocas veces (ej. Transferencia
    de Utilidades del BCRA al Tesoro, 1-2 veces al año) no se grafica compartiendo eje/línea
    continua con una serie mensual real -- el pico aplasta al resto contra el piso. Genérico,
    no específico de Asistencia BCRA: sirve para cualquier par continua/evento ya existente.
    ind['barra']/ind['evento'] son nombres de indicadores ya existentes en 'historico'.
    """
    nombre_barra, nombre_evento = ind["barra"], ind["evento"]
    g_barra = historico[historico["indicador"] == nombre_barra].sort_values("fecha")
    g_evento = historico[historico["indicador"] == nombre_evento].sort_values("fecha")
    if g_barra.empty:
        return None
    barra_m = g_barra.set_index("fecha")["valor"].resample("MS").last()
    evento_m = (g_evento.set_index("fecha")["valor"].resample("MS").last()
                if not g_evento.empty else pd.Series(dtype=float))
    fechas_full = barra_m.index.union(evento_m.index).sort_values()
    barra_full = barra_m.reindex(fechas_full)
    evento_full = evento_m.reindex(fechas_full)

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_s = fechas_full[fechas_full >= pd.to_datetime(desde)]
    if len(fechas_s) < 2:
        fechas_s = fechas_full

    def _vals(s):
        return [_punto(float(v)) if pd.notna(v) else None for v in s]

    def _vals_evento(s):
        # 0 (o casi 0) = "sin evento ese mes" -> null, no se dibuja marcador (a diferencia de
        # _vals: acá un cero es "nada pasó", no un dato real en cero).
        return [_punto(float(v)) if pd.notna(v) and abs(v) > 1e-6 else None for v in s]

    unidad_evento = ind.get("unidad_evento", ind.get("unidad", ""))
    ult, pct = _variacion(g_barra)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=ind.get("unidad", ""),
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_barra["valor"].max()), minv=_fmt_num(g_barra["valor"].min()), nota_num=None,
        subtitulo=ind.get("subtitulo"), grande=ind.get("grande", False),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="combo_evento", unidad_barra=ind.get("unidad", ""), unidad_evento=unidad_evento,
        label_barra=nombre_barra, label_evento=nombre_evento,
        x=[d.strftime("%m/%y") for d in fechas_s],
        full_x=[d.strftime("%m/%y") for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        barra=_vals(barra_full.reindex(fechas_s)), full_barra=_vals(barra_full),
        evento=_vals_evento(evento_full.reindex(fechas_s)), full_evento=_vals_evento(evento_full))
    return card, serie_js




ETIQUETA_DE = {}   # {nombre: etiqueta del yaml}, lo llena generar(); `leyenda_corta: true` la usa en la leyenda


def _fechas_card(ind, g):
    """`fechas_mes: true` (overlays con series de convenciones distintas, ej. inflación mensual a fin de mes y las
    categorías del IPC al primero): todas las fechas al primer día del mes, para que no se dupliquen en el eje."""
    if not ind.get("fechas_mes"):
        return g
    g = g.copy()
    g["fecha"] = pd.to_datetime(g["fecha"]).dt.to_period("M").dt.to_timestamp()
    return g.drop_duplicates("fecha", keep="last")


def _serie_overlay(idx, ind, historico):
    """
    Gráfico de líneas superpuestas a partir de varios indicadores YA
    presentes en 'historico' (ind['series']: sus nombres tal cual figuran
    ahí). Comparten un solo eje — sólo tiene sentido si todos comparten
    unidad — y llevan leyenda para prender/apagar cada serie.
    La tarjeta muestra como "valor" principal la ÚLTIMA serie de la lista
    (por convención: la métrica resumen, ej. saldo comercial).
    """
    partes = []
    fechas_todas = set()
    for nombre_serie in ind["series"]:
        g = historico[historico["indicador"] == nombre_serie].sort_values("fecha")
        if g.empty:
            continue
        g = _fechas_card(ind, g)
        partes.append((nombre_serie, g))
        fechas_todas.update(g["fecha"])
    if not partes:
        return None
    fechas_full = sorted(fechas_todas)
    # Eje: rótulo del período (1T-26, mar-26, 2023) salvo en las diarias, que siguen con mm/aa.
    freq_x = titulares.frecuencia(fechas_full)
    rot = (lambda d: d.strftime("%m/%y")) if freq_x == "diaria" else (lambda d: _etiqueta_mini(d, freq_x))

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_default = [d for d in fechas_full if d >= pd.to_datetime(desde)]
    if len(fechas_default) < 2:
        fechas_default = fechas_full

    datasets = []
    for i, (nombre_serie, g) in enumerate(partes):
        valores_por_fecha = dict(zip(g["fecha"], g["valor"]))
        def _en(fechas_, vpf=valores_por_fecha):
            return [_punto(float(vpf[d])) if d in vpf else None for d in fechas_]
        datasets.append(dict(label=nombre_serie,
            y=_en(fechas_default), full_y=_en(fechas_full)))
        if ind.get("leyenda_corta") and ETIQUETA_DE.get(nombre_serie):
            datasets[-1]["leyenda"] = ETIQUETA_DE[nombre_serie]
        if (ind.get("etiquetas") or {}).get(nombre_serie):   # rótulo propio de la serie EN ESTA card (leyenda y etiqueta)
            datasets[-1]["leyenda"] = datasets[-1]["etq"] = ind["etiquetas"][nombre_serie]
    # `banda: [inferior, superior]` (10d.5 post-Twitter): intervalo de confianza de una serie del overlay, franja
    # sombreada sin línea ni etiqueta. Va al final de `datasets` (el orden de las series del overlay no cambia).
    for nombre_b in ind.get("banda") or []:
        g = historico[historico["indicador"] == nombre_b].sort_values("fecha")
        if g.empty:
            continue
        vpf = dict(zip(_fechas_card(ind, g)["fecha"], g["valor"]))
        datasets.append(dict(label=nombre_b, banda=True,
                             y=[_punto(float(vpf[d])) if d in vpf else None for d in fechas_default],
                             full_y=[_punto(float(vpf[d])) if d in vpf else None for d in fechas_full]))

    # Marca de "cambio de liderazgo": la fecha en la que la serie que termina arriba (la de
    # mayor valor en el último dato disponible) pasó a ser la más alta de forma DEFINITIVA
    # (sin volver a perder el primer puesto hasta el final). Genérico -- no depende de qué
    # serie es cuál, ni de fechas hardcodeadas -- sirve para cualquier overlay donde "quién
    # lidera" cambie con el tiempo y ese cambio sea el dato más importante del gráfico, pero
    # las líneas se crucen en un ángulo demasiado cerrado para notarlo a simple vista.
    cruce = None
    if ind.get("marcar_cruce_maximo") and len(datasets) > 1:
        lideres = []
        for i in range(len(fechas_full)):
            vals = {d["label"]: d["full_y"][i] for d in datasets if d["full_y"][i] is not None}
            lideres.append(max(vals, key=vals.get) if vals else None)
        if lideres and lideres[-1] is not None:
            lider_final = lideres[-1]
            j = len(lideres) - 1
            while j > 0 and lideres[j - 1] == lider_final:
                j -= 1
            if j > 0:
                cruce = dict(fecha=rot(fechas_full[j]),
                             texto=f"'{lider_final}' pasa a ser la serie más alta de acá en adelante")

    nombre_resumen, g_resumen = partes[-1]
    ult, pct = _variacion(g_resumen)
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=ind.get("unidad", ""),
        valor=_fmt_num(ult), pct=pct, marca_fecha=None,
        maxv=_fmt_num(g_resumen["valor"].max()), minv=_fmt_num(g_resumen["valor"].min()), nota_num=None,
        grande=ind.get("grande", False), subtitulo=ind.get("subtitulo"),
        sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False))

    serie_js = dict(i=idx, kind="overlay", unidad=ind.get("unidad", ""),
        x=[rot(d) for d in fechas_default],
        full_x=[rot(d) for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        datasets=datasets, radio_punto=ind.get("radio_punto", 0), cruce=cruce, banda_texto=ind.get("banda_texto"),
        escala_log=ind.get("escala_log", False), barras=ind.get("barras", False))
    if ind.get("contexto_visible"):
        serie_js["contexto_visible"] = True
    # `estimado: itcrm` (fuentes_itcrm.marcar): desde esa fecha las series de `estimadas` son estimación propia y van
    # punteadas. Índice de la primera fecha estimada en el eje completo (el JS saca de ahí los rótulos).
    if ind.get("estimado_desde"):
        corte = pd.Timestamp(ind["estimado_desde"])
        i0 = next((i for i, d in enumerate(fechas_full) if d > corte), None)
        if i0 is not None:
            serie_js["estimado_i"] = i0
            card["estimado"] = True
            for d in datasets:
                d["estimada"] = d["label"] in (ind.get("estimadas") or ind["series"])
    return card, serie_js




def _serie_incidencia(idx, ind, historico, indicadores_por_nombre):
    """
    Barras apiladas de incidencia mensual: para cada indicador listado en
    ind['series'] (un índice de nivel, ej. una división del IPC), calcula su
    variación % mes a mes y la multiplica por su 'peso_nacional' declarado en
    el yaml. La suma de las barras apiladas de un mes aproxima la variación
    del total (ver 'nota' del indicador para la fuente del ponderador).
    """
    partes = []
    fechas_todas = set()
    directo = bool(ind.get("apilar_valores"))   # Bloque 8: apila los valores tal cual (ej. factores de la base)
    for nombre_serie in ind["series"]:
        peso = 1.0 if directo else indicadores_por_nombre.get(nombre_serie, {}).get("peso_nacional")
        g = historico[historico["indicador"] == nombre_serie].sort_values("fecha")
        if g.empty or peso is None:
            continue
        g = g.copy()
        g["incidencia"] = g["valor"] if directo else g["valor"].pct_change() * 100 * peso
        g = g.dropna(subset=["incidencia"])
        partes.append((nombre_serie, peso, g))
        fechas_todas.update(g["fecha"])
    if not partes:
        return None
    fechas_full = sorted(fechas_todas)

    desde = ind.get("desde", DESDE_GENERAL)
    fechas_default = [d for d in fechas_full if d >= pd.to_datetime(desde)]
    if len(fechas_default) < 2:
        fechas_default = fechas_full

    # Top N por peso_nacional + "Resto" agrupado: con muchas categorías apiladas (ej. las 12
    # divisiones de consumo del IPC) cada franja queda demasiado angosta para distinguirla a
    # simple vista -- estándar de cómo se comunica inflación en informes serios. El corte es
    # genérico y data-driven (ordena por el peso_nacional ya declarado en cada componente, no
    # una lista fija de nombres hardcodeada): si el día de mañana cambia el ponderador de una
    # división, el top N se recalcula solo, sin tocar código.
    top_n = ind.get("top_n")
    if top_n and len(partes) > top_n:
        partes_ordenadas = sorted(partes, key=lambda t: t[1], reverse=True)
        principales, resto = partes_ordenadas[:top_n], partes_ordenadas[top_n:]
    else:
        principales, resto = partes, []

    datasets = []
    for i, (nombre_serie, peso, g) in enumerate(principales):
        etiqueta = ETIQUETA_DE.get(nombre_serie) or nombre_serie.replace("IPC división: ", "")
        valores_por_fecha = dict(zip(g["fecha"], g["incidencia"]))
        def _en(fechas_, vpf=valores_por_fecha):
            return [round(float(vpf[d]), 3) if d in vpf else None for d in fechas_]
        datasets.append(dict(label=etiqueta,
            y=_en(fechas_default), full_y=_en(fechas_full)))

    # Detalle de "Resto" por mes (Punto 11, Ronda 4): las divisiones agrupadas en "Resto" no
    # tienen su propia barra de color (con las 12 completas apiladas cada franja queda
    # ilegible), pero su aporte no es marginal -- en vez de obligar a abrir el CSV para verlo,
    # queda disponible en el tooltip de cada mes: qué divisiones son y cuánto aportó cada una
    # ESE mes en particular (no una lista fija, cambia con el dato real de cada período).
    resto_detalle = None
    if resto:
        valores_por_fecha_resto = {}
        resto_detalle = {}
        for nombre_serie, _, g in resto:
            etiqueta_resto = nombre_serie.replace("IPC división: ", "")
            for f, v in zip(g["fecha"], g["incidencia"]):
                valores_por_fecha_resto[f] = valores_por_fecha_resto.get(f, 0.0) + v
                resto_detalle.setdefault(f.strftime("%m/%y"), []).append(
                    dict(nombre=etiqueta_resto, valor=round(float(v), 3)))
        for label in resto_detalle:
            resto_detalle[label].sort(key=lambda d: abs(d["valor"]), reverse=True)
        def _en_resto(fechas_):
            return [round(float(valores_por_fecha_resto[d]), 3) if d in valores_por_fecha_resto else None for d in fechas_]
        datasets.append(dict(label=f"Resto ({len(resto)} divisiones)",
            y=_en_resto(fechas_default), full_y=_en_resto(fechas_full)))

    # tarjeta: suma de incidencias del último mes (aproxima la variación del nivel general)
    ultima_fecha = fechas_full[-1]
    total_ultimo = sum(d["y"][-1] or 0 for d in datasets if fechas_default and fechas_default[-1] == ultima_fecha)
    valores_totales = [sum(v or 0 for v in vals) for vals in zip(*[d["y"] for d in datasets])] if datasets else []
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad=ind.get("unidad", ""),
        valor=_fmt_num(total_ultimo), pct=None, marca_fecha=None,
        maxv=_fmt_num(max(valores_totales)) if valores_totales else "s/d",
        minv=_fmt_num(min(valores_totales)) if valores_totales else "s/d", nota_num=None,
        grande=ind.get("grande", False), subtitulo=ind.get("subtitulo"))

    # Autoescala robusta: el eje "normal" se calcula sobre el percentil 95 de la incidencia
    # total mensual (positiva y negativa por separado, con margen del 15%), no sobre el máximo
    # histórico. Así un pico aislado (ej. el shock devaluatorio de comienzos de 2024, con varias
    # divisiones subiendo 15-25% en un solo mes) no aplasta la lectura de todos los demás meses
    # -- y el mecanismo es genérico: si en el futuro aparece otro pico grande, se vuelve a marcar
    # solo, sin volver a romper la escala. Los meses que superan ese rango no se pierden: quedan
    # en 'atipicos' (con su valor real) para que el gráfico los señale aparte en vez de estirar
    # el eje para incluirlos.
    #
    # El percentil 95 se recalcula por separado para cada ventana de filtro (Default/1A/5A/Desde
    # 2008/Todo, ver 'ejes' más abajo): calcularlo una sola vez sobre el histórico completo dejaba
    # el eje sobredimensionado en la ventana default (18 meses) frente a un pico como el shock de
    # 2024, que quedó fuera de esa ventana -- la mayor parte del gráfico quedaba vacía arriba.
    totales_por_fecha = {}
    for i, fecha in enumerate(fechas_full):
        vals = [d["full_y"][i] for d in datasets]
        pos = sum(v for v in vals if v and v > 0)
        neg = sum(v for v in vals if v and v < 0)
        totales_por_fecha[fecha] = (pos, neg)
    MARGEN_EJE = 1.15

    def _eje(fechas_subset):
        subset = set(fechas_subset)
        positivos = [p for f, (p, n) in totales_por_fecha.items() if f in subset and p > 0]
        negativos = [abs(n) for f, (p, n) in totales_por_fecha.items() if f in subset and n < 0]
        y_max_ = round(float(pd.Series(positivos).quantile(0.95)) * MARGEN_EJE, 2) if positivos else None
        y_min_ = round(-float(pd.Series(negativos).quantile(0.95)) * MARGEN_EJE, 2) if negativos else None
        atipicos_ = {}
        for f in fechas_subset:
            pos, neg = totales_por_fecha[f]
            if (y_max_ is not None and pos > y_max_) or (y_min_ is not None and neg < y_min_):
                atipicos_[f.strftime("%m/%y")] = round(pos + neg, 2)
        return dict(y_max=y_max_, y_min=y_min_, atipicos=atipicos_)

    hoy = fechas_full[-1]
    cortes = {
        "default": pd.to_datetime(desde),
        "6m": hoy - pd.DateOffset(months=6),
        "1a": hoy - pd.DateOffset(years=1),
        "5a": hoy - pd.DateOffset(years=5),
        "2008": pd.to_datetime("2008-01-01"),
        "todo": pd.to_datetime("1900-01-01"),
    }
    ejes = {rango: _eje([f for f in fechas_full if f >= corte]) for rango, corte in cortes.items()}

    serie_js = dict(i=idx, kind="incidencia", unidad=ind.get("unidad", ""),
        x=[d.strftime("%m/%y") for d in fechas_default],
        full_x=[d.strftime("%m/%y") for d in fechas_full],
        full_dates=[d.isoformat() for d in fechas_full],
        datasets=datasets, y_max=ejes["default"]["y_max"], y_min=ejes["default"]["y_min"],
        atipicos=ejes["default"]["atipicos"], ejes=ejes, resto_detalle=resto_detalle)
    if ind.get("color_por_serie"):   # componentes que cambian de signo: un color fijo cada uno (el signo lo da el cero)
        serie_js["color_por_serie"] = True
    return card, serie_js


def _serie_sectores_bar(idx, ind, historico):
    """
    Barras categóricas con burbuja: eje X = sector (categórico), ordenados por el
    VALOR de este mismo gráfico -- variación % interanual de actividad, de menor a
    mayor (la caída más fuerte al extremo izquierdo, el mayor crecimiento al
    extremo derecho) -- NO por peso de empleo (referencia visual: slide de MAP
    LATAM que mandó Pedro). Eje Y: variación % interanual de actividad (EMAE por
    sector). El tamaño de la burbuja dibujada sobre cada columna sigue
    representando el % del empleo registrado total que representa el sector (dato
    que antes definía el orden, ahora es sólo una dimensión visual adicional). Cada
    sector tiene su propia posición en el eje X: no puede haber superposición entre
    sectores como en el bubble chart original de dos ejes continuos, así que no
    hace falta cerca de Tukey ni toggle de zoom. El EMAE (mensual) se remuestrea a
    trimestres calendario (misma definición que usa la fuente de empleo,
    nativamente trimestral: ene-mar/abr-jun/jul-sep/oct-dic) antes de comparar,
    para que la variación de actividad y el peso de empleo representen el mismo
    período exacto.
    """
    pares = []
    for par in ind["sectores"]:
        g_emae = historico[historico["indicador"] == par["emae"]].sort_values("fecha")
        g_emp = historico[historico["indicador"] == par["empleo"]].sort_values("fecha")
        if g_emae.empty or g_emp.empty:
            continue
        emae_q = g_emae.set_index("fecha")["valor"].resample("QS").mean()
        emp_q = g_emp.set_index("fecha")["valor"]
        pares.append((par["emae"].replace("EMAE · ", ""), emae_q, emp_q))
    if not pares:
        return None

    # último trimestre presente en TODOS los sectores (para comparar todos al mismo período)
    fecha_comun = min(min(emae_q.index.max(), emp_q.index.max()) for _, emae_q, emp_q in pares)
    fecha_prev = fecha_comun - pd.DateOffset(years=1)

    puntos = []
    for nombre_sector, emae_q, emp_q in pares:
        if fecha_comun not in emae_q.index or fecha_prev not in emae_q.index:
            continue
        if fecha_comun not in emp_q.index or fecha_prev not in emp_q.index:
            continue
        if emae_q[fecha_prev] <= 0 or emp_q[fecha_prev] <= 0:
            continue
        var_actividad = (emae_q[fecha_comun] / emae_q[fecha_prev] - 1) * 100
        puntos.append(dict(nombre=nombre_sector, var_actividad=var_actividad, empleo=float(emp_q[fecha_comun])))
    if not puntos:
        return None

    total_empleo = sum(p["empleo"] for p in puntos)
    for p in puntos:
        p["pct_empleo"] = round(p["empleo"] / total_empleo * 100, 2)
    puntos.sort(key=lambda p: p["var_actividad"])

    trimestre = f"T{(fecha_comun.month - 1) // 3 + 1} {fecha_comun.year}"
    card = dict(i=idx, nombre=ind["nombre"], bloque=ind["bloque"], grupo=ind.get("grupo", "Otros"),
        unidad="",
        valor=trimestre, pct=None, marca_fecha=None, maxv="s/d", minv="s/d", nota_num=None,
        sin_filtros=True, subtitulo=ind.get("subtitulo"), grande=True)

    serie_js = dict(i=idx, kind="bar_sectores", fecha=fecha_comun.strftime("%m/%Y"),
        x=[p["nombre"] for p in puntos], y=[round(p["var_actividad"], 2) for p in puntos],
        empleo_pct=[p["pct_empleo"] for p in puntos])
    return card, serie_js


def _con_huecos_explicitos(df):
    """
    Punto 3 del checklist (PROMPT_fix_graficos_y_storytelling.md): si una serie tiene un
    hueco de historia mucho más grande que su cadencia habitual (ej. Reservas ajustadas,
    sin datos entre dic-2022 y jul-2024, nota *10), Chart.js conecta el último punto antes
    del hueco con el primero después con una línea recta -- sugiere una transición suave
    que no existe. Se inserta un punto sintético con valor None a mitad del hueco para que
    Chart.js corte la línea ahí (spanGaps no está activado en baseOpts/overlayOpts para el
    caso base, así que un None sí corta). Genérico y data-driven: el umbral de "hueco
    grande" sale de la mediana real de intervalos de CADA serie, no de una fecha fija --
    aplica a cualquier serie con huecos, no sólo a Reservas ajustadas.
    """
    if len(df) < 3:
        return df
    deltas = df["fecha"].diff().dropna().dt.days
    if deltas.empty:
        return df
    mediana = deltas.median()
    if mediana <= 0:
        return df
    umbral = max(mediana * 4, 45)  # piso de 45 días: no reaccionar al jitter normal de series diarias
    filas = [df.iloc[0]]
    fechas = df["fecha"].reset_index(drop=True)
    valores = df["valor"].reset_index(drop=True)
    for i in range(1, len(df)):
        gap_dias = (fechas[i] - fechas[i - 1]).days
        if gap_dias > umbral:
            fecha_media = fechas[i - 1] + pd.Timedelta(days=gap_dias // 2)
            filas.append(pd.Series({"fecha": fecha_media, "valor": None}))
        filas.append(pd.Series({"fecha": fechas[i], "valor": valores[i]}))
    return pd.DataFrame(filas).reset_index(drop=True)


_CLAVES_REFERENCIA = ("series", "sectores", "barras", "linea", "linea_izq", "linea_der", "barra", "evento")


def _nombres_referenciados(ind):
    """El indicador y los indicadores que referencia (vistas compuestas: overlay, incidencia, sectores, combos)."""
    nombres = [ind["nombre"]]
    for k in _CLAVES_REFERENCIA:
        v = ind.get(k)
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, str):
                nombres.append(x)
            elif isinstance(x, dict):
                nombres.extend(y for y in x.values() if isinstance(y, str))
    return nombres


def _ids_csv(ind, fuentes_csv):
    """Ids de datos.gob.ar que en esta corrida salieron del CSV de distribución, del indicador y de los que
    referencia (fuentes_datos_gob.py). Lista vacía si la API respondió bien."""
    if not fuentes_csv:
        return []
    return sorted({sid for n in _nombres_referenciados(ind) for sid in fuentes_csv.get(n, [])})


def rebase_vista(historico, indicadores):
    """`rebase_vista: true` en un overlay (yaml): cada serie que dibuja se guarda en niveles y se rebasa a
    100 recién acá: en dic-2023 (base común de los índices, `base_indice.py`, mejoras de Norberto) o, con
    `base_propia: true`, en el primer mes del `desde` de la card (si ese mes no tiene dato, en el primero
    posterior). Así una respuesta parcial de la fuente nunca mezcla bases en el histórico guardado
    (#23 de PENDIENTES). Devuelve una copia; las series sin dato en la base quedan como estaban."""
    overlays = [i for i in indicadores if i.get("vista") == "overlay" and i.get("rebase_vista")]
    if not overlays:
        return historico
    h = historico.copy()
    fechas = pd.to_datetime(h["fecha"])
    for ind in overlays:
        if not ind.get("base_propia"):
            for nombre in ind["series"]:
                filas = (h["indicador"] == nombre)
                b = base_indice.base_de(h.loc[filas, "fecha"], h.loc[filas, "valor"]) if filas.any() else None
                if b:
                    h.loc[filas, "valor"] = h.loc[filas, "valor"] / b * 100
            continue
        base_fecha = pd.to_datetime(ind.get("desde", DESDE_GENERAL)).to_period("M").to_timestamp()
        for nombre in ind["series"]:
            filas = (h["indicador"] == nombre)
            desde_base = filas & (fechas >= base_fecha) & h["valor"].notna()
            if not desde_base.any():
                continue
            base = h.loc[fechas[desde_base].sort_values().index[0], "valor"]
            if base:
                h.loc[filas, "valor"] = h.loc[filas, "valor"] / base * 100
    return h


def cortar_comun(historico, indicadores):
    """`cortar_comun: true` en un overlay (yaml): sus series se dibujan sólo hasta el último período que
    tienen TODAS (ej. M2 del BCRA llega un mes antes que M3 de datos.gob.ar). No toca lo guardado: devuelve
    una copia del histórico de esta página sin las fechas posteriores de esas series (pensado para series
    que sólo dibuja ese overlay, `solo_componente`)."""
    overlays = [i for i in indicadores if i.get("vista") == "overlay" and i.get("cortar_comun")]
    if not overlays:
        return historico
    h = historico
    for ind in overlays:
        filas = h["indicador"].isin(ind["series"]) & h["valor"].notna()
        fines = pd.to_datetime(h.loc[filas, "fecha"]).groupby(h.loc[filas, "indicador"]).max()
        if len(fines) < len(set(ind["series"])):
            continue   # alguna serie sin datos: no hay período común
        fin = fines.min()
        h = h[~(h["indicador"].isin(ind["series"]) & (pd.to_datetime(h["fecha"]) > fin))]
    return h.copy()


def _usos_indec(ind, fuentes_indec):
    """Usos de la API del INDEC (o de su fallback) del indicador y de los indicadores que referencia
    (vistas compuestas: overlay, incidencia, sectores, combos). Lista vacía si no usa datos del INDEC."""
    if not fuentes_indec:
        return []
    nombres = _nombres_referenciados(ind)
    usos = []
    for n in nombres:
        for u in fuentes_indec.get(n, []):
            if u not in usos:
                usos.append(u)
    return usos


# Fuentes del encabezado ("fuentes: ...") de cada página, armadas a partir de los indicadores que
# esa página muestra (no una lista fija): así financiera.html no lista el INDEC, y si una serie del
# INDEC cae al fallback, el encabezado lo refleja.
FUENTES_HEADER_DEFAULT = "API del INDEC · apis.datos.gob.ar · ArgentinaDatos · BCRA"
ORDEN_FUENTES = ["API del INDEC", "apis.datos.gob.ar", "ArgentinaDatos", "BCRA",
                 "Secretaría de Finanzas", "Secretaría de Trabajo", "BYMA", "MAE", "A3 Mercados", "Tesoro de EE.UU.", "data912",
                 "ARKLEMS", "Penn World Table", "UTDT", "UCA (ODSA)", "OCDE", "FMI"]
ETIQUETA_FUENTE = {"datos_gob": "apis.datos.gob.ar", "argentinadatos": "ArgentinaDatos",
                   "dolar": "ArgentinaDatos", "bcra": "BCRA", "rem_bcra": "BCRA", "rem_12m": "BCRA",
                   "bcra_morosidad_lineas": "BCRA", "deuda_bruta": "Secretaría de Finanzas",
                   "byma": "BYMA", "mae_bono": "MAE", "mae_resumen": "MAE", "mae_caucion": "MAE",
                   "tesoro_ust": "Tesoro de EE.UU.", "byma_bono": "BYMA", "bono_usd": "data912",
                   "trabajo_ripte": "Secretaría de Trabajo", "oede_remuneracion": "Secretaría de Trabajo", "indec_comex": "API del INDEC",
                   "bcra_prestamos_lineas": "BCRA", "arklems": "ARKLEMS", "pwt": "Penn World Table",
                   "utdt_icg": "UTDT", "uca_odsa": "UCA (ODSA)", "bcra_itcrm": "BCRA", "bcra_moneda": "BCRA",
                   "bcra_cambiario": "BCRA"}
# Fuentes que una `fuente:` usa además de la de ETIQUETA_FUENTE (byma_bono: cierres de BYMA + flujo del MAE).
FUENTES_ADICIONALES = {"byma_bono": ["MAE"], "bono_usd": ["MAE", "BYMA"]}
ETIQUETA_USO_INDEC = {"indec_api": "API del INDEC", "datos_gob_ar": "apis.datos.gob.ar",
                      "argentinadatos": "ArgentinaDatos"}
# Fuentes que un `calculo:` usa por fuera de sus ids de datos.gob (ver _calcular en run.py).
FUENTES_CALCULO = {"brecha": ["ArgentinaDatos"], "itcrm": ["BCRA", "OCDE", "FMI"], "reservas_ajustadas": ["BCRA"],
                   "tasa_real_expost": ["BCRA"], "tasa_real_fisher": ["BCRA"], "spread_bono_ust": ["data912", "MAE", "BYMA", "Tesoro de EE.UU."],
                   "deuda_pbi": ["Secretaría de Finanzas", "ArgentinaDatos"]}
CAMPOS_ID_DG = ("id", "base_id", "nominal_id", "deflactor_id", "numerador_id", "denominador_id",
                "minuendo_id", "sustraendo_id", "pbi_id", "ipc_base_id", "nueva_id", "vieja_id")


def _fuentes_de_indicador(ind, fuentes_indec):
    """Etiquetas de fuente de un indicador: la declarada en el yaml y, para las series del
    INDEC, la que el resolver usó de verdad (API o fallback)."""
    if ind.get("vista") and not any(ind.get(k) for k in ("fuente", "fuente_primaria", "calculo")):
        return set()   # vistas que sólo combinan indicadores que ya cuentan por su cuenta
        # (reservas_combo sí trae su propia serie: `fuente: bcra`)
    usos = fuentes_indec.get(ind["nombre"], [])
    etiquetas = {ETIQUETA_USO_INDEC.get(u["fuente"], u["fuente"]) for u in usos}
    cubiertos = {u["clave"].split(":")[0] for u in usos} | {ind["nombre"]}
    if ind.get("fuente_primaria") == "indec_api" and not usos:
        etiquetas.add("API del INDEC")   # sin registro de esta corrida: la fuente declarada
    if ind.get("fuente") in ETIQUETA_FUENTE:
        if ind["fuente"] != "datos_gob" or ind.get("id") not in cubiertos:
            etiquetas.add(ETIQUETA_FUENTE[ind["fuente"]])
    etiquetas.update(FUENTES_ADICIONALES.get(ind.get("fuente"), []))
    calculo = ind.get("calculo")
    if calculo:
        etiquetas.update(FUENTES_CALCULO.get(calculo, []))
        for c in ("numerador", "denominador", "nominal", "base"):   # lado de un `ratio` con fuente propia (ej. el RIPTE)
            if isinstance(ind.get(c), dict) and ind[c].get("fuente") in ETIQUETA_FUENTE:
                etiquetas.add(ETIQUETA_FUENTE[ind[c]["fuente"]])
        ids = [ind[c] for c in CAMPOS_ID_DG if isinstance(ind.get(c), str)]
        ids += [c if isinstance(c, str) else c.get("id") for c in ind.get("componentes", [])]
        if any(i and i not in cubiertos for i in ids):
            etiquetas.add("apis.datos.gob.ar")
    return etiquetas


def _series_de_vista(ind) -> list[str]:
    """Nombres de los indicadores que dibuja una card con `vista:` (overlay, combos, espejo, incidencia, sectores)."""
    if not ind.get("vista"):
        return []
    out = list(ind.get("series") or [])
    barras = ind.get("barras") if isinstance(ind.get("barras"), list) else []   # `barras: true` = estilo, no series
    out += [b["serie"] if isinstance(b, dict) else b for b in barras if b]
    out += [ind[k] for k in ("linea", "linea_izq", "linea_der") if isinstance(ind.get(k), str)]
    for s in ind.get("sectores") or []:
        out += [v for v in s.values() if isinstance(v, str)]
    return out


def fuentes_de_pagina(config_pagina, fuentes_indec=None, todos_los_indicadores=None, extra=()):
    """Texto del encabezado 'fuentes: ...' de una página. `todos_los_indicadores` resuelve los
    `solo_referencia` (el dato lo trae un indicador de la otra lista, con el mismo nombre);
    `extra`: fuentes de lo que se inyecta por fuera del yaml (extra_charts/extra_html)."""
    fuentes_indec = fuentes_indec or {}
    por_nombre = {i["nombre"]: i for i in (todos_los_indicadores or []) if not i.get("solo_referencia")}
    etiquetas = set(extra)
    for ind in config_pagina:
        if ind.get("solo_referencia"):
            ind = por_nombre.get(ind["nombre"], ind)
        etiquetas |= _fuentes_de_indicador(ind, fuentes_indec)
        for ref in _series_de_vista(ind):   # una `vista:` cuenta las fuentes de las series que dibuja (Bloque 10)
            if ref in por_nombre and ref != ind["nombre"]:
                etiquetas |= _fuentes_de_indicador(por_nombre[ref], fuentes_indec)
    orden = [e for e in ORDEN_FUENTES if e in etiquetas] + sorted(etiquetas - set(ORDEN_FUENTES))
    return " · ".join(orden)


# Nota completa en español -> la misma en inglés (etapa 3 de la versión en inglés). Lo llenan _nota_con_fuente y
# los extra_charts; lo lee _li_nota al escribir las notas (data-en-html). Sin traducción: queda el español.
_NOTA_EN: dict[str, str] = {}


def _fuente_en(texto):
    """'Fuente: INDEC (API del INDEC, tabla ...)' / 'Fuente: INDEC vía ...' (fuentes_indec.describir_fuente) en inglés."""
    if not texto:
        return None
    for a, b in (("Fuente: INDEC vía", "Source: INDEC via"), ("Fuente: INDEC (", "Source: INDEC ("),
                 (">API del INDEC</a>", ">INDEC API</a>"), (", tablas ", ", tables "), (", tabla ", ", table ")):
        texto = texto.replace(a, b)
    return texto


def _csv_en(ids):
    if not ids:
        return None
    return ("Data via the datos.gob.ar distribution CSV (in this run the series API did not return them complete "
            f"or matching): {', '.join(sorted(ids))}.")


def _nota_con_fuente(nota, usos, ids_csv=None, base_comun=False):
    """Nota metodológica + 'Fuente: INDEC (API ...)' o 'Fuente: INDEC vía ...' (Bloque A4) + 'Datos vía
    CSV de distribución de datos.gob.ar' mientras se use ese fallback (fuentes_datos_gob.py) + la base común
    dic-2023 = 100 de los índices (base_indice.py)."""
    from fuentes_indec import describir_fuente
    from fuentes_datos_gob import describir_csv
    base_es = base_indice.NOTA_ES if base_comun else None
    partes = [p for p in (nota, describir_fuente(usos), describir_csv(ids_csv or []), base_es) if p]
    completa = " ".join(partes) if partes else nota
    base_en = i18n.nota_en(nota)
    if completa and (base_en or not nota):
        en = [p for p in (base_en, _fuente_en(describir_fuente(usos)), _csv_en(ids_csv or []),
                          base_indice.NOTA_EN if base_comun else None) if p]
        if en:
            _NOTA_EN[completa] = " ".join(en)
    return completa


def _li_nota(num, texto):
    return (f'<li id="nota-{num}"><strong>*{num}</strong> '
            f'<span{i18n.attr_en_html(_NOTA_EN.get(texto))}>{texto}</span></li>')


def _registrar_nota(nota, nombre, notas_dict):
    """Registra (o encuentra) el número de asterisco de una nota, dedupe por texto."""
    if not nota:
        return None
    if nota not in notas_dict:
        nota_num = len(notas_dict) + 1
        notas_dict[nota] = {"numero": nota_num, "indicadores": [nombre]}
    else:
        nota_num = notas_dict[nota]["numero"]
        notas_dict[nota]["indicadores"].append(nombre)
    return nota_num


# Serie que resume cada card compuesta (la misma que usa su _serie_* para el valor de la card):
# de ella sale la línea de frescura (Bloque B2). sectores_bar no lleva línea (es la foto de un período).
def _serie_resumen(ind):
    v = ind.get("vista")
    if v in ("overlay", "incidencia_stack"):
        return ind["series"][-1] if v == "overlay" else ind["series"][0]
    return {"balance_cambiario": lambda: ind["series"][1],
            "comercio_espejo": lambda: ind["series"][2],
            "combo_2lineas": lambda: ind["linea_izq"],
            "combo_barras_linea": lambda: ind["linea"],
            "combo_rezago": lambda: ind["linea_der"],
            "combo_barras_evento": lambda: ind["barra"]}.get(v, lambda: ind["nombre"])()


def _series_de_card(ind):
    """Todas las series que dibuja una card (para detectar cards mixtas: alguna frenada y otra no)."""
    v = ind.get("vista")
    if v in ("overlay", "incidencia_stack", "balance_cambiario", "comercio_espejo"):
        return list(ind["series"])
    if v in ("combo_2lineas", "combo_rezago"):
        return [ind["linea_izq"], ind["linea_der"]]
    if v == "combo_barras_linea":
        return [b["serie"] for b in ind["barras"]] + [ind["linea"]]
    if v == "combo_barras_evento":
        return [ind["barra"], ind["evento"]]
    return [ind["nombre"]]


def _linea_frescura(ind, historico, ctx, indicadores_por_nombre):
    """(HTML de la línea de frescura del B2, ¿la serie que resume la card está en rezago grave?)."""
    if ctx is None or ind.get("vista") == "sectores_bar":
        return "", False
    estados = []
    for nombre in _series_de_card(ind):
        # cada serie con su propia config (ej. rezago_normal_dias del TCR dentro de un overlay)
        cfg = indicadores_por_nombre.get(nombre, ind)
        fechas = historico.loc[historico["indicador"] == nombre, "fecha"]
        estados.append((nombre, frescura.calcular(cfg, nombre, fechas, ctx)))
    resumen = _serie_resumen(ind)
    ctx.registro[ind["nombre"]] = (estados, resumen)   # avisos del mail diario (Bloque B3)
    grave = any(n == resumen and getattr(f, "grave", False) for n, f in estados)
    return frescura.html_card(estados, resumen), grave


def _sello_de(ind, ctx):
    """Sello de la card compacta (E5, variante C), de la línea que _linea_frescura ya calculó."""
    if ctx is None or ind["nombre"] not in ctx.registro:
        return ""
    estados, resumen = ctx.registro[ind["nombre"]]
    return frescura.sello_card(estados, resumen)


_MESES_ABREV_C = ["", "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _desde_txt(desde, anual=False):
    d = pd.to_datetime(desde)
    if anual:
        return f"desde {d.year}"
    return f"desde {_MESES_ABREV_C[d.month]}-{str(d.year)[2:]}"


def _completar_card(card, ind, historico, indicadores_por_nombre, grave, con_titulares, anio, serie_js=None):
    """Bloque C: titular por reglas (sólo con_titulares, pestaña macro), variación de la card contra lo
    mismo que el titular (D13; pp en tasas, D4) y valor con decimales según la unidad (D4). Todo sobre la
    serie que resume la card (la misma de la línea de frescura). Ver titulares.py."""
    card["desde_txt"] = _desde_txt(ind.get("desde", DESDE_GENERAL), ind.get("frecuencia") == "anual")
    card["aviso"] = ind.get("aviso")   # `aviso:` del yaml: dato en revisión, línea visible (no se corrige el dato)
    card["titular"], card["titular_en"], card["cambio"] = None, None, None
    if ind.get("vista") == "sectores_bar":
        return
    nombre_r = _serie_resumen(ind)
    cfg_r = indicadores_por_nombre.get(nombre_r, ind)
    unidad_r = cfg_r.get("unidad", card.get("unidad", ""))
    g = historico[historico["indicador"] == nombre_r].sort_values("fecha")
    serie = pd.Series(g["valor"].values, index=pd.to_datetime(g["fecha"].values)).dropna()
    if serie.empty:
        return
    freq = titulares.frecuencia(serie.index)
    comparar = titulares.comparar_de(ind, freq) if con_titulares else "anterior"
    if ind.get("vista") != "incidencia_stack":
        # `ocultar_variacion: true` (yaml): sin variación bajo el valor mientras se revisa un dato dudoso
        # (ej. base monetaria, PENDIENTES #14)
        if ind.get("variacion_real") and not ind.get("ocultar_variacion"):
            gi = historico[historico["indicador"] == IPC_NIVEL].dropna(subset=["valor"]).sort_values("fecha")
            ipc = pd.Series(gi["valor"].values, index=pd.to_datetime(gi["fecha"].values))
            card["cambio"] = titulares.cambio_real_ia(serie, ipc)
        elif not ind.get("ocultar_variacion"):
            card["cambio"] = titulares.cambio(serie, unidad_r, comparar, freq)
        card["valor"] = titulares.fmt_valor(serie.iloc[-1], unidad_r)
    if not con_titulares:
        return
    if ind.get("titular_regla") == "aporte":
        if grave or not serie_js or not serie_js.get("datasets"):
            return
        candidatos = [(d["full_y"][-1], d["label"]) for d in serie_js["datasets"]
                      if not d["label"].startswith("Resto") and d.get("full_y") and d["full_y"][-1] is not None]
        if candidatos:
            valor, nombre = max(candidatos)
            card["titular"] = titulares.titular_aporte(ind, nombre, valor, serie_js["full_dates"][-1], anio)
            card["titular_en"] = titulares.titular_aporte_en(_cfg_en(ind), i18n.traducir(nombre), valor,
                                                             serie_js["full_dates"][-1], anio)
        return
    card["titular"] = titulares.titular(ind, serie, unidad_r, anio, grave=grave, freq=freq)
    card["titular_en"] = titulares.titular_en(_cfg_en(ind), serie, unidad_r, anio, grave=grave, freq=freq)


def _cfg_en(ind: dict) -> dict:
    """La config de la card + el sujeto y el titular fijo en inglés (i18n/en.json) para titulares.titular_en."""
    return {**ind, "_sujeto_en": i18n.traducir(ind.get("titular_sujeto")),
            "_titular_en": i18n.traducir(ind.get("titular"))}


def _rotulos_anuales(sj):
    """Serie anual (todas las fechas el 1/1, un año entre una y otra): rótulos del eje "1954" en vez de "01/54".
    Sólo cambia lo que se muestra; los filtros de rango usan `full_dates`."""
    fechas = pd.to_datetime(sj.get("full_dates") or [])
    if len(fechas) < 2 or not ((fechas.month == 1) & (fechas.day == 1)).all() or             pd.Series(fechas).diff().dropna().dt.days.median() < 300:
        return sj
    anios = [str(f.year) for f in fechas]
    sj = dict(sj, full_x=anios)
    if "x" in sj:
        sj["x"] = anios[len(anios) - len(sj["x"]):]
    return sj


def _extender_hasta_hoy(sj, hoy):
    """Serie frenada (franja ⏸): el eje sigue hasta hoy con nulls (gaps como null, nunca interpolados)
    y el tema sombrea el tramo sin datos (plugin tramoSinDatos, D9)."""
    fechas = pd.to_datetime(sj["full_dates"])
    if len(fechas) < 2:
        return
    paso = pd.Series(fechas).diff().dropna().tail(12).median().days
    ult = fechas[-1]
    if paso <= 7:
        nuevas = pd.bdate_range(ult + pd.Timedelta(days=1), hoy)
    elif paso <= 45:
        nuevas = pd.date_range(ult, hoy, freq="ME" if ult.is_month_end else "MS")[1:]
    elif paso <= 120:
        nuevas = pd.date_range(ult, hoy, freq="QS" if ult.day == 1 else "QE")[1:]
    elif paso <= 250:   # semestral
        nuevas = pd.date_range(ult, hoy, freq="6MS" if ult.day == 1 else "6ME")[1:]
    else:   # anual
        nuevas = pd.date_range(ult, hoy, freq="YS" if ult.day == 1 else "YE")[1:]
    if not len(nuevas):
        return
    freq = ("diaria" if paso <= 7 else "mensual" if paso <= 45 else "trimestral" if paso <= 120
            else "semestral" if paso <= 250 else "anual")
    etiquetas = [_etiqueta_mini(d, freq) for d in nuevas] if sj.get("eje_periodo") else         [d.strftime("%d/%m/%y" if paso <= 7 else "%m/%y") for d in nuevas]
    sj["full_x"] = list(sj["full_x"]) + etiquetas
    sj["full_y"] = list(sj["full_y"]) + [None] * len(nuevas)
    sj["full_dates"] = list(sj["full_dates"]) + [d.isoformat() for d in nuevas]
    if "x" in sj:
        sj["x"] = list(sj["x"]) + etiquetas
        sj["y"] = list(sj["y"]) + [None] * len(nuevas)
    sj["frenada"] = True


def gobiernos_en(ind: dict, tema: dict | None) -> bool:
    """Botón "Gobiernos" (Bloque 6.1): `gobiernos: true|false` del yaml manda; sin el campo, lo llevan todas las cards
    de los temas del menú Macro (pedido de Pedro del 09/12/2026) y ninguna de Mercados."""
    if "gobiernos" in ind:
        return bool(ind["gobiernos"])
    return tema is not None and sitio.MENU_DE.get(tema.get("slug"), "macro") == "macro"


def generar(historico, config_indicadores, archivo_salida="index.html", extra_html=None,
            extra_charts=None, nav_extra="", titulo_pagina=sitio.NOMBRE_SITIO,
            fuentes_indec=None, fuentes_pagina=None, frescura_ctx=None, con_titulares=False,
            tema=None, temas_nav=None, raiz="", fuentes_csv=None):
    """frescura_ctx: frescura.Contexto (Bloque B2) para mostrar la línea de frescura en cada card;
    None = sin línea (pestaña financiera, fuera de esa ronda).
    con_titulares: titulares por reglas del Bloque C (sólo las cards macro, decisión de Pedro D1): True/False
    para toda la página o el conjunto de nombres de card que lo llevan; sin ellos, la variación bajo el
    valor de cada card compara contra el dato anterior.
    tema (Bloque E2/E3): dict de temas.py ({slug, titulo, secciones: [{titulo, items}], proximas}) -> la
    página del tema es UNA sección con los subtítulos e ítems del tema, en ese orden, con cards COMPACTAS
    (mini gráfico; toda la card linkea a su serie), y además se escribe una página por card en
    docs/serie/<slug>/index.html con la card completa de siempre y su nota. temas_nav: [(título, carpeta)]
    para la navegación del sitio; raiz: ruta relativa a docs/ ("../" en docs/<tema>/index.html).
    Devuelve la lista de cards (dicts) de la página, para la home."""
    def _con_tit(nombre):
        return con_titulares if isinstance(con_titulares, bool) else nombre in con_titulares
    if frescura_ctx is not None:
        anio, hoy = frescura_ctx.ahora.year, pd.Timestamp(frescura_ctx.ahora).normalize()
    else:
        hoy = pd.Timestamp.now(tz=ZoneInfo("America/Argentina/Buenos_Aires")).tz_localize(None).normalize()
        anio = hoy.year
    OUT.mkdir(parents=True, exist_ok=True)
    historico = rebase_vista(historico, config_indicadores)   # overlays en niveles -> base 100 al dibujar
    # Mejoras de Norberto, Bloque 1.1: todo índice con dic-2023 = 100 (sólo al dibujar; unidad nueva en la copia).
    historico, config_indicadores, _sin_base = base_indice.rebasar(historico, config_indicadores)
    for n in _sin_base:
        print(f"::warning title=Base dic-2023::'{n}' no tiene dato en dic-2023: queda con la base de la fuente")
    historico = cortar_comun(historico, config_indicadores)   # overlays hasta el último período común
    charts, series_js, semaforo, fecha_sem = [], [], [], ""
    tablas = defaultdict(list)
    notas_dict = {}  # {numero_nota: {"texto": ..., "indicadores": [...]}}
    indicadores_por_nombre = {i["nombre"]: i for i in config_indicadores}
    ETIQUETA_DE.update({i["nombre"]: i["etiqueta"] for i in config_indicadores if i.get("etiqueta")})
    usos_semaforo = []  # fuente de los datos de la tabla semáforo del EMAE (pie "Fuente: INDEC")
    idx = 0
    for ind in config_indicadores:
        nombre = ind["nombre"]; bloque = ind["bloque"]; grupo = ind.get("grupo", "Otros")
        unidad = ind.get("unidad", "")
        usos = _usos_indec(ind, fuentes_indec)
        nota = _nota_con_fuente(ind.get("nota"), usos, _ids_csv(ind, fuentes_csv), ind.get("base_comun"))
        solo_serie = bool(tema is not None and ind.get("solo_componente") and ind.get("pagina_serie") == tema["slug"])
        if ind.get("solo_componente") and not solo_serie:
            continue  # sólo alimenta un 'vista' compuesta; no tiene tarjeta propia
        if ind.get("vista") in ("overlay", "incidencia_stack", "sectores_bar", "balance_cambiario", "comercio_espejo", "combo_barras_linea", "combo_2lineas", "combo_barras_evento", "combo_rezago"):
            if ind["vista"] == "overlay":
                entrada = _serie_overlay(idx, ind, historico)
            elif ind["vista"] == "incidencia_stack":
                entrada = _serie_incidencia(idx, ind, historico, indicadores_por_nombre)
            elif ind["vista"] == "balance_cambiario":
                entrada = _serie_balance_cambiario(idx, ind, historico)
            elif ind["vista"] == "comercio_espejo":
                entrada = _serie_comercio_espejo(idx, ind, historico)
            elif ind["vista"] == "combo_barras_linea":
                entrada = _serie_combo_barras_linea(idx, ind, historico)
            elif ind["vista"] == "combo_2lineas":
                entrada = _serie_combo_2lineas(idx, ind, historico)
            elif ind["vista"] == "combo_barras_evento":
                entrada = _serie_combo_barras_evento(idx, ind, historico)
            elif ind["vista"] == "combo_rezago":
                entrada = _serie_combo_rezago(idx, ind, historico)
            else:
                entrada = _serie_sectores_bar(idx, ind, historico)
            if entrada is None:
                continue
            card, serie_js_compuesta = entrada
            card["nota_num"] = _registrar_nota(nota, nombre, notas_dict)
            card["fuente_indec"] = bool(usos)
            card["frescura"], grave = _linea_frescura(ind, historico, frescura_ctx, indicadores_por_nombre)
            card["sello"] = _sello_de(ind, frescura_ctx)
            card["slug"] = sitio.slug(nombre, ind)
            card["slug_anterior"] = ind.get("slug_anterior")
            if tema is not None:
                card["mini"] = _mini_card(ind, serie_js_compuesta, historico)
            _completar_card(card, ind, historico, indicadores_por_nombre, grave, _con_tit(nombre), anio,
                            serie_js_compuesta)
            charts.append(card)
            series_js.append(serie_js_compuesta)
            idx += 1
            continue
        serie = historico[historico["indicador"] == nombre].sort_values("fecha").reset_index(drop=True)
        if serie.empty:
            continue
        if ind.get("semaforo"):
            ia, men, acum = _metricas_sector(serie)
            fecha_sem = serie["fecha"].iloc[-1].strftime("%m/%Y")
            semaforo.append(dict(nombre=nombre.replace("EMAE · ", ""), ia=ia, men=men, acum=acum))
            usos_semaforo.extend(u for u in usos if u not in usos_semaforo)
            continue
        if ind.get("tabla"):
            ia = _interanual(serie)
            tablas[ind["tabla"]].append(dict(nombre=nombre, bloque=bloque, grupo=grupo,
                rotulo=ind.get("etiqueta") or nombre, columna=ind.get("columna_tabla", "Último (USD M)"),
                valor=serie["valor"].iloc[-1],
                yoy=(ia["valor"].iloc[-1] if not ia.empty else None),
                fecha=serie["fecha"].iloc[-1].strftime("%m/%Y")))
            continue
        desde = ind.get("desde", DESDE_GENERAL)
        s = serie[serie["fecha"] >= pd.to_datetime(desde)]
        if len(s) < 2:
            s = serie
        ult, pct = _variacion(serie)
        # `pagina_serie` (E4): su nota va sólo en su página de serie, no en las notas del tema
        nota_num = _registrar_nota(nota, nombre, notas_dict) if not solo_serie else None
        # `pagina_serie` (E4): la serie no tiene card en el tema; su línea no entra en la agenda del mail
        ctx_card = dataclasses.replace(frescura_ctx, registro={}) if (solo_serie and frescura_ctx is not None) else frescura_ctx
        linea_fr, grave = _linea_frescura(ind, historico, ctx_card, indicadores_por_nombre)
        # Marca de "datos hasta MM/AAAA" para series que pueden discontinuarse (ej. tasa
        # de política monetaria). Se calcula de la última fecha REAL de la serie en cada
        # corrida: si la fuente retoma la publicación, la marca se actualiza o desaparece
        # sola (no queda un texto fijo desactualizado).
        # Con la línea de frescura (Bloque B2) el rezago grave lo muestra esa línea, para todas las
        # series: el cartel viejo queda sólo para las páginas sin línea (financiera).
        marca_fecha = None
        if ind.get("marca_fecha") and frescura_ctx is None:
            dias_atraso = (hoy - serie["fecha"].max()).days
            if dias_atraso > UMBRAL_DISCONTINUADA_DIAS:
                marca_fecha = f"Sin datos nuevos desde {serie['fecha'].max().strftime('%m/%Y')}"
        # Punto 4 del checklist (PROMPT_fix_graficos_y_storytelling.md): una serie con muy
        # pocos puntos porque recién empieza a trackearse (ej. datos de snapshot del MAE, que
        # no tienen historia previa posible) se ve como un gráfico de línea roto/vacío -- se
        # muestra sólo el valor puntual en la card, sin canvas ni filtros, hasta acumular
        # suficiente historia. Se recalcula solo en cada corrida (no una fecha fija): en
        # cuanto la serie cruza el umbral, el gráfico completo vuelve a aparecer sin tocar código.
        acumulando = (f"Acumulando historia — disponible en unas semanas "
                      f"({len(serie)}/{UMBRAL_HISTORIA_MINIMA} observaciones)"
                      if len(serie) < UMBRAL_HISTORIA_MINIMA
                      # Bloque 10b: sólo las que acumulan día a día; una anual con 22 años tiene toda su historia
                      and frescura.frecuencia_de(ind, serie["fecha"]) in (None, "diaria") else None)
        charts.append(dict(i=idx, nombre=nombre, bloque=bloque, grupo=grupo,
            unidad=unidad, valor=titulares.fmt_valor(ult, unidad), pct=pct, marca_fecha=marca_fecha,
            # máx./mín. de toda la serie: la vista inicial es Máx (mejoras de Norberto, Bloque 1.2)
            maxv=titulares.fmt_valor(serie["valor"].max(), unidad), minv=titulares.fmt_valor(serie["valor"].min(), unidad),
            nota_num=nota_num,
            sube_es_bueno=ind.get("sube_es_bueno", False), neutral=ind.get("neutral", False),
            subtitulo=ind.get("subtitulo"), acumulando=acumulando, sin_filtros=bool(acumulando),
            fuente_indec=bool(usos), frescura=linea_fr, slug=sitio.slug(nombre, ind), slug_anterior=ind.get("slug_anterior"),
            solo_serie=solo_serie,
            nota_texto=nota if solo_serie else None, sello=_sello_de(ind, ctx_card)))
        _completar_card(charts[-1], ind, historico, indicadores_por_nombre, grave, _con_tit(nombre), anio)
        if tema is not None:
            charts[-1]["mini"] = _mini_card(ind, None, historico)
        if acumulando:
            idx += 1
            continue
        if ind.get("vista") == "reservas_combo":
            series_js.append(_serie_reservas_combo(idx, unidad, serie, desde))
        else:
            # Embeber los datos históricos para permitir filtrado client-side.
            # El tramo reciente (últimos 2 años) queda a resolución diaria completa
            # (así "1A" no pierde detalle); el tramo viejo se submuestrea si es muy
            # largo, para no inflar el HTML en series diarias de décadas (dólar, tasas).
            corte_reciente = serie["fecha"].max() - pd.DateOffset(years=2)
            reciente = serie[serie["fecha"] >= corte_reciente]
            vieja = serie[serie["fecha"] < corte_reciente]
            paso = 1
            if len(vieja) > MAX_PUNTOS_VIEJOS:
                paso = -(-len(vieja) // MAX_PUNTOS_VIEJOS)  # ceil division
                vieja = vieja.iloc[::paso]
            full = pd.concat([vieja, reciente]).sort_values("fecha")
            full = _con_huecos_explicitos(full)
            # Eje con el rótulo del período (1T-26, mar-26, 2023), el mismo del mini y de la tabla; diarias, dd/mm/aa.
            freq_x = titulares.frecuencia(serie.set_index("fecha")["valor"].index)
            rot = lambda d: _etiqueta_mini(d, freq_x)   # noqa: E731
            full_x = [rot(d) for d in full["fecha"]]
            full_y = [_punto(float(v)) if pd.notna(v) else None for v in full["valor"]]
            full_dates = [d.isoformat() for d in full["fecha"]]  # ISO para comparación
            # Datos filtrados (para vista por defecto)
            s_gap = _con_huecos_explicitos(s)
            s_x = [rot(d) for d in s_gap["fecha"]]
            s_y = [_punto(float(v)) if pd.notna(v) else None for v in s_gap["valor"]]
            series_js.append(dict(i=idx, unidad=unidad, eje_periodo=freq_x != "diaria",
                kind="bar" if ind.get("barras") else "line",
                x=s_x, y=s_y,  # Datos filtrados (default)
                full_x=full_x, full_y=full_y, full_dates=full_dates,  # Todos los datos
                min_date=serie["fecha"].min().isoformat(), max_date=serie["fecha"].max().isoformat(),
                eventos=ind.get("eventos"),
                # eje categórico: con el tramo viejo submuestreado, el JS (parejo) le aplica el mismo paso al
                # reciente cuando el rango toma los dos, para que el tiempo no se comprima a la izquierda
                paso_viejo=paso if paso > 1 else None, corte_reciente=corte_reciente.isoformat() if paso > 1 else None))
            if grave:
                _extender_hasta_hoy(series_js[-1], hoy)
        idx += 1
    # extra_charts: tarjetas/gráficos armados fuera del loop yaml-driven de arriba (ej. muro de
    # vencimientos, curvas snapshot) -- fetchers.py/run.py los arma ya con card/serie_js casi
    # completos, acá sólo se les asigna el índice 'i' que les toca según el orden de inserción.
    for ec in (extra_charts or []):
        card = dict(ec["card"], i=idx)
        card.setdefault("slug", sitio.slug(card["nombre"]))
        card.setdefault("cambio", None)
        card.setdefault("titular", None)
        if ec.get("nota"):
            if i18n.nota_en(ec["nota"]):
                _NOTA_EN[ec["nota"]] = i18n.nota_en(ec["nota"])
            card["nota_num"] = _registrar_nota(ec["nota"], card["nombre"], notas_dict)
        serie_js_extra = dict(ec["serie_js"], i=idx)
        if tema is not None:
            card["mini"] = _mini_extra(serie_js_extra)
        charts.append(card)
        series_js.append(serie_js_extra)
        idx += 1
    por_i = {sj["i"]: sj for sj in series_js if "i" in sj}
    for c in charts:   # escala de 5A/Máx (ver escala_larga)
        ind_c, sj = indicadores_por_nombre.get(c["nombre"]), por_i.get(c.get("i"))
        if ind_c is not None and gobiernos_en(ind_c, tema) and sj is not None and sj.get("full_dates")                 and sj.get("kind") != "bar_sectores":
            c["gobiernos"] = True   # Bloque 6.1: botón "Gobiernos" en la página de la serie
        if ind_c is not None and sj is not None:
            esc = escala_larga(ind_c, sj)
            if esc:
                c["escala_larga"] = sj["escala_larga"] = esc
    from fuentes_indec import describir_fuente
    etiquetas = {i["nombre"]: i["etiqueta"] for i in config_indicadores if i.get("etiqueta")}
    if tema is not None:
        from temas import PANELES
        nombres = {c["nombre"] for c in charts}
        paneles = sum(1 for s in tema.get("secciones", []) for it in s.get("items", []) if it in PANELES and it not in nombres)
        tema = dict(tema, bajada=_bajada_tema(charts, frescura_ctx, tema.get("proximas") or {}, paneles))
        _escribir_series(charts, series_js, notas_dict, tema, temas_nav, etiquetas, historico, indicadores_por_nombre,
                         frescura_ctx, fuentes_indec, config_indicadores)
        series_js = []   # la página del tema sólo lleva los minis (los datos completos van en cada serie)
    _escribir_html(charts, series_js, semaforo, fecha_sem, tablas, notas_dict,
                    archivo_salida=archivo_salida, extra_html=extra_html or {},
                    nav_extra=nav_extra, titulo_pagina=titulo_pagina,
                    semaforo_fuente=describir_fuente(usos_semaforo) or "",
                    fuentes_pagina=fuentes_pagina,
                    etiquetas=etiquetas, tema=tema, temas_nav=temas_nav, raiz=raiz)
    return charts


def _color_semaforo(v):
    """Celdas de tabla (Bloque C): +1% o más en principal_contexto (tono claro de la rampa), -1% o menos en un tinte de
    `negativo`, en el medio sin color. Todo de tema.py."""
    if v is None or pd.isna(v):
        return "transparent", TEMA["texto_3"]
    if v > 1:  return TEMA["principal_contexto"], TEMA["principal_1"]
    if v < -1: return _mezclar(TEMA["negativo"], 0.35), TEMA["texto"]
    return "transparent", TEMA["texto_2"]


def _tabla_semaforo(semaforo, fecha_sem, fuente_html=""):
    if not semaforo:
        return ""
    orden = sorted(semaforo, key=lambda x: (x["ia"] is None, -(x["ia"] or -999)))
    def celda(v):
        bg, fg = _color_semaforo(v)
        return f'<td style="background:{bg};color:{fg}">{(f"{v:+.1f}%" if v is not None else "s/d")}</td>'
    filas = "".join(f'<tr><td class="sec">{s["nombre"]}</td>{celda(s["ia"])}{celda(s["men"])}{celda(s["acum"])}</tr>' for s in orden)
    return (f'<h3 class="sub">EMAE por sector <span class="ref">({fecha_sem})</span></h3>'
            '<p class="nota">Interanual · mensual (serie original, con estacionalidad) · acumulado del año. '
            f'{NOMBRE_COLOR["principal"].capitalize()}: +1% o más · sin color: entre -1% y +1% · '
            f'{NOMBRE_COLOR["negativo"]}: -1% o menos.</p>'
            '<table class="tabla"><thead><tr><th>Sector</th><th>Interanual</th><th>Mensual</th><th>Acum. año</th></tr></thead>'
            f'<tbody>{filas}</tbody></table>'
            + (f'<p class="fuente-pie fuente-tabla">{fuente_html}</p>' if fuente_html else ""))


def _tabla_valores(titulo, filas):
    if not filas:
        return ""
    fecha = filas[0].get("fecha", "")
    def celda(v):
        bg, fg = _color_semaforo(v)
        return f'<td style="background:{bg};color:{fg}">{(f"{v:+.1f}%" if v is not None else "s/d")}</td>'
    # `etiqueta:` del yaml = rótulo de la fila; `columna_tabla:` = encabezado del valor (default: comercio exterior)
    columna = filas[0].get("columna", "Último (USD M)")
    cuerpo = "".join(f'<tr><td class="sec">{f.get("rotulo", f["nombre"])}</td><td class="num">{_fmt_num(f["valor"])}</td>{celda(f["yoy"])}</tr>' for f in filas)
    return (f'<h3 class="sub">{titulo} <span class="ref">({fecha})</span></h3>'
            f'<table class="tabla"><thead><tr><th>Rubro</th><th>{columna}</th><th>Interanual</th></tr></thead>'
            f'<tbody>{cuerpo}</tbody></table>')


_MESES_ABREV = ["", "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def ordenar_ddf(contratos):
    """
    Ordena la curva DDF (MAE) por (año, mes) real del ticker "DLRMMAAAA" y
    devuelve (labels "mes/año", valores último). NO por orden alfabético del
    ticker (pondría "DLR012027" antes que "DLR092026" pese a vencer después).
    Usado por run.py para armar la tarjeta/gráfico de dólar futuro (Ronda 2:
    reemplaza a la tabla de la Ronda 1 -- ver Punto 9).
    """
    def _clave(c):
        t = c["ticker"]
        try:
            return (int(t[5:9]), int(t[3:5]))
        except (ValueError, IndexError):
            return (9999, 99)
    labels, valores = [], []
    for c in sorted(contratos, key=_clave):
        mm, aaaa = c["ticker"][3:5], c["ticker"][5:9]
        try:
            labels.append(f"{_MESES_ABREV[int(mm)]}/{aaaa}")
        except (ValueError, IndexError):
            labels.append(c["ticker"])
        valores.append(round(c["ultimo"], 2))
    return labels, valores


def tabla_acciones(titulo, filas, fecha_str):
    """
    Tabla de acciones/CEDEARs más operados por monto (data912), snapshot del
    día -- ranking recalculado en cada corrida (no una lista fija de
    símbolos), mismo criterio que evitar hardcodear qué es "lo más líquido"
    de una vez y para siempre.
    """
    if not filas:
        return ""
    def celda_var(v):
        bg, fg = _color_semaforo(v)
        return f'<td style="background:{bg};color:{fg}">{(f"{v:+.2f}%" if v is not None else "s/d")}</td>'
    cuerpo = "".join(f'<tr><td class="sec">{f["simbolo"]}</td><td class="num">{_fmt_num(f["precio"])}</td>'
                      f'{celda_var(f["pct_change"])}</tr>' for f in filas)
    return (f'<h3 class="sub">{titulo} <span class="ref">({fecha_str})</span></h3>'
            '<table class="tabla"><thead><tr><th>Símbolo</th><th>Último ($)</th><th>Variación diaria</th></tr></thead>'
            f'<tbody>{cuerpo}</tbody></table>')


# Escala de los rangos largos (D del bloque de identidad visual, decisión de Pedro del 09/11/2026): en 5A y Máx
# una serie nominal en pesos queda aplastada contra el eje por la inflación acumulada. Si la serie está en niveles
# positivos, esos dos rangos pasan a escala logarítmica (con rótulo visible); si tiene negativos o ceros (no hay log
# posible, ej. resultado fiscal), la card no ofrece Máx. Qué series: `nominal_pesos: true` (la misma marca de los
# titulares) o `escala_log_largo: true` en el yaml (overlays y series en pesos sin titular, ej. dólar, depósitos).
# La vista inicial (`desde`) no cambia.
RANGOS_LOG = ("5a", "todo")
_KINDS_LOG = ("line", "overlay")


def _valores_full(sj):
    """Todos los valores numéricos de la historia completa de una serie_js (full_*, datasets/barras[].full_y)."""
    out = []
    def add(v):
        if isinstance(v, list):
            out.extend(x for x in v if isinstance(x, (int, float)) and not isinstance(x, bool))
    for k, v in sj.items():
        if k.startswith("full_") and k not in ("full_x", "full_dates"):
            add(v)
    for clave in ("datasets", "barras"):   # ojo: en un overlay `barras` es un bool; en combo_bl, la lista de barras
        lista = sj.get(clave)
        for d in (lista if isinstance(lista, list) else []):
            if isinstance(d, dict):
                add(d.get("full_y"))
    return out


def escala_larga(ind, sj):
    """"log" (5A y Máx en escala logarítmica), "sin_max" (la card no ofrece Máx) o None (sin cambios)."""
    if not (ind.get("escala_log_largo") or ind.get("nominal_pesos")) or ind.get("escala_log"):
        return None
    vals = _valores_full(sj)
    if not vals:
        return None
    if min(vals) <= 0:
        return "sin_max"
    return "log" if sj.get("kind") in _KINDS_LOG and sj.get("barras") is not True else None


def _card_cell(c, solo_grafico=False):
    """Card del Bloque C: (kicker con el nombre +) titular o nombre, valor con su variación contra lo mismo
    que el titular (D13, triángulo gris sin juicio, D3), línea de frescura del B2 tal cual, leyenda en
    prosa (la llena el JS con los colores reales de cada serie), gráfico, selector "Vista" (D5) y pie con
    fuente · máx/mín (D11) · asterisco de la nota."""
    i = c["i"]
    tit = c.get("titular")
    if tit == c["nombre"]:
        tit = None   # override manual con el nombre de la card (ej. base monetaria): sin repetirlo arriba
    cabeza = (f'<div class="cn">{c["nombre"]}</div><div class="ct"{i18n.attr_en(c.get("titular_en"))}>{tit}</div>' if tit
              else f'<div class="ct">{c["nombre"]}</div>')
    subtitulo_html = f'<div class="csub">{c["subtitulo"]}</div>' if c.get("subtitulo") else ""
    chg = ""
    if c.get("cambio"):
        ch = c["cambio"]
        tri = {1: "▲", -1: "▼"}.get(ch["signo"], "•")
        chg = f'<span class="chg"><span class="tri">{tri}</span>{ch["texto"]} vs. {ch["ref"]}</span>'
    fila = ("" if c.get("sin_valor") else   # sin valor único (muro de vencimientos, opción A de Pedro)
            f'<div class="cm"><span class="cv">{c["valor"]}</span>'
            f'<span class="uni">{c.get("unidad", "")}</span>{chg}</div>')
    # Pie (D11): atribución del INDEC exigida para los datos de su API (Bloque A6) · máx/mín de la vista
    # inicial · asterisco numerado y clickeable que salta a su nota en el pie de página.
    pie = []
    if c.get("fuente_indec"):
        pie.append("Fuente: INDEC")
    if c.get("maxv") not in (None, "s/d") and not c.get("acumulando"):
        pie.append(f'<span class="mxmn" data-idx="{i}">máx. {c["maxv"]} · mín. {c["minv"]}</span>')
    if c.get("nota_num"):
        pie.append(f'<a href="#nota-{c["nota_num"]}">*{c["nota_num"]}</a>')
    pie_html = f'<div class="fuente-pie">{" · ".join(pie)}</div>' if pie else ""
    # Marca "sin datos nuevos desde MM/AAAA" (dinámica, ver generar(); sólo páginas sin línea de frescura)
    marca_html = f'<div class="marca-fecha">⏸ {c["marca_fecha"]}</div>' if c.get("marca_fecha") else ""
    marca_html += _aviso_html(c)
    # Selector de rango (D5): "Vista: desde mmm-aa · 6M · 1A · 5A · Máx · Elegí tu rango". Mejoras de Norberto
    # (Bloque 1.2 y 1.4): la vista inicial es Máx (5A en las cards sin Máx), para que el gráfico cuente la historia
    # larga y se achique desde ahí; "Rango…" pasa a ser "Elegí tu rango" con Desde/Hasta (el JS los completa con
    # la primera y la última fecha de la serie). Mismos atributos de siempre (class="filtro" data-rango="...").
    filtros = ""
    if not c.get("sin_filtros"):
        opciones = [("default", c.get("desde_txt") or "Inicial"), ("6m", "6M"), ("1a", "1A"), ("5a", "5A"),
                    ("todo", "Máx"), ("personalizado", "Elegí tu rango")]
        if c.get("escala_larga") == "sin_max":   # negativos en niveles: sin log posible, sin Máx
            opciones = [o for o in opciones if o[0] != "todo"]
        inicial = "todo" if any(k == "todo" for k, _ in opciones) else "5a"
        botones = "".join(f'<button class="filtro{" active" if k == inicial else ""}{" rango-btn" if k == "personalizado" else ""}"'
                          f' data-rango="{k}">{t}</button>' for k, t in opciones)
        filtros = (f'<div class="filtros" data-idx="{i}"><span class="vista">Vista:</span>{botones}</div>'
                   f'<div class="rango-custom" data-idx="{i}"><label>Desde <input type="date" class="rango-desde"></label>'
                   '<label>Hasta <input type="date" class="rango-hasta"></label><button class="rango-aplicar">Aplicar</button></div>')
    # Selector de rezago (Punto 2.1 del checklist storytelling): variantes precalculadas en Python
    # (_serie_combo_rezago), el click sólo cambia qué array se muestra.
    rezago_btns = ""
    if c.get("rezagos"):
        botones = "".join(
            f'<button class="rezago-btn{" active" if r == 0 else ""}" data-rezago="{r}">'
            f'{"Sin rezago" if r == 0 else f"+{r}m"}</button>'
            for r in c["rezagos"])
        rezago_btns = f'<div class="rezago-btns" data-idx="{i}"><span class="vista">Rezago:</span>{botones}</div>'
    grande = c.get("grande") or (c.get("sin_filtros") and not c.get("acumulando"))
    cell_cls = "cell cell-ancha" if grande else "cell"
    cbox_cls = "cbox cbox-grande" if grande else "cbox"
    frescura_html = c.get("frescura", "")
    ancla = f' id="{c["slug"]}"' if c.get("slug") else ""   # Bloque E2: la home linkea a <tema>/#<slug>
    if solo_grafico:   # E4: página de serie, la cabecera (titular, valor, frescura, aviso) la arma _cabeza_serie
        cabeza = subtitulo_html = fila = frescura_html = marca_html = ""
        ancla = ' id="grafico"'
    # "Acumulando historia" (Punto 4 del checklist): sin canvas ni pantalla completa, un mensaje corto.
    if c.get("acumulando"):
        return (f'<div class="{cell_cls}"{ancla}>{cabeza}{subtitulo_html}{fila}{frescura_html}'
                f'<div class="acumulando">⏳ {c["acumulando"]}</div>{pie_html}</div>')
    # Ícono de pantalla completa (Punto 11): el JS compartido expande el .cell entero.
    fs_btn = '<button class="fs-btn" title="Pantalla completa" aria-label="Pantalla completa">⛶</button>'
    # Ronda Twitter, Bloque 1: descargar el gráfico como PNG (título, leyenda, fuente y marca chica del sitio).
    # Sólo en la página de serie, que es donde va el gráfico completo.
    if solo_grafico:
        fs_btn += '<button class="png-btn" title="Descargar PNG" aria-label="Descargar el gráfico como PNG">PNG ↓</button>'
    rotulo_log = (f'<span class="escala-log" data-idx="{i}" hidden>escala logarítmica</span>'
                  if c.get("escala_larga") == "log" else "")
    # Bloque 2.5 de la ronda Twitter: en la página de la serie se puede forzar la escala (lineal o log); "Automática"
    # es la de siempre (log sólo en 5A y Máx).
    if solo_grafico and c.get("trans") and filtros:   # Bloque 5: transformaciones (sólo en la página de serie)
        filtros += (f'<div class="filtros trans-sel" data-idx="{i}"><span class="vista">Ver:</span>'
                    + "".join(f'<button class="filtro{" active" if k == "nivel" else ""}" data-trans="{k}">{t}</button>'
                              for k, t in c["trans"]) + f'</div><p class="trans-nota" data-idx="{i}" hidden></p>')
    if solo_grafico and c.get("escala_larga") == "log" and filtros:
        filtros += (f'<div class="filtros escala-sel" data-idx="{i}"><span class="vista">Escala:</span>'
                    '<button class="filtro active" data-escala="">Automática</button>'
                    '<button class="filtro" data-escala="linear">Lineal</button>'
                    '<button class="filtro" data-escala="logarithmic">Log</button></div>')
    if solo_grafico and c.get("gobiernos") and filtros:   # Bloque 6.1 (ronda post-Twitter): líneas de gobierno
        filtros += (f'<div class="filtros gob-sel" data-idx="{i}"><button class="filtro" data-gob aria-pressed="false">'
                    f'Gobiernos</button></div><p class="gob-nota" data-idx="{i}"{i18n.attr_en(gobiernos.NOTA_EN)} hidden>'
                    f'{gobiernos.NOTA_ES}</p>')
    return (f'<div class="{cell_cls}"{ancla}>{fs_btn}{cabeza}{subtitulo_html}{fila}{frescura_html}{marca_html}'
            f'<div class="cdesc" data-idx="{i}"></div>'
            f'<div class="{cbox_cls}">{rotulo_log}<canvas id="ch{i}"></canvas></div>{filtros}{rezago_btns}{pie_html}</div>')


# ------------------------------------------------------------------------------------------------
# Bloque E3: cards compactas, minis y páginas de serie
# ------------------------------------------------------------------------------------------------
def _serie_hist(historico, nombre):
    g = historico[historico["indicador"] == nombre].sort_values("fecha")
    return pd.Series(g["valor"].values, index=pd.to_datetime(g["fecha"].values)).dropna()


def _ventana_mini(s):
    """Últimos 12 meses de una diaria, 24 datos de una mensual, 8 de una trimestral o semestral, 30 de una anual."""
    freq = titulares.frecuencia(s.index)
    if freq == "diaria":
        return s[s.index >= s.index[-1] - pd.DateOffset(years=1)], freq
    return s.tail({"mensual": 24, "anual": 30}.get(freq, 8)), freq


def _etiqueta_mini(d, freq):
    if freq == "diaria":
        return d.strftime("%d/%m/%y")
    if freq == "trimestral":
        return f"{(d.month - 1) // 3 + 1}T-{str(d.year)[2:]}"
    if freq == "semestral":
        return f"{1 if d.month <= 6 else 2}S-{str(d.year)[2:]}"
    if freq == "anual":
        return str(d.year)
    return f"{_MESES_ABREV_C[d.month]}-{str(d.year)[2:]}"


def _mini_series(historico, nombres, unidad, barras=False, signo=True):
    """Mini de una o varias series del histórico (la ÚLTIMA es la protagonista, como en los overlays),
    alineadas sobre las fechas de la ventana de la protagonista."""
    prot = _serie_hist(historico, nombres[-1])
    if len(prot) < 2:
        return None
    ventana, freq = _ventana_mini(prot)
    if freq == "diaria":
        fechas = ventana.index
    else:   # todas las fechas de las series dentro de la ventana (mensuales: mismo calendario)
        fechas = ventana.index
    ds = []
    for k, n in enumerate(nombres):
        s = _serie_hist(historico, n).reindex(fechas)
        ds.append({"label": n, "y": [round(float(v), 3) if pd.notna(v) else None for v in s.values],
                   "rol": min(len(nombres) - 1 - k, 3), "bar": bool(barras), "signo": signo})
    return {"x": [_etiqueta_mini(d, freq) for d in fechas], "u": unidad, "ds": ds}


TEXTO_MINI_COMPLETO = "Gráfico completo en la página de la serie"


def _mini_card(ind, sj, historico):
    """Mini gráfico de una card (Bloque E3, punto 4 de la propuesta). Sale del histórico (la serie que
    resume la card, o todas las de un overlay) o del serie_js ya armado (incidencia, sectores). Los combos
    con rezago y con evento no se leen en chico: texto que manda a la página de la serie."""
    v = ind.get("vista")
    u = ind.get("unidad", "")
    if v in ("combo_rezago", "combo_barras_evento"):
        return {"texto": TEXTO_MINI_COMPLETO}
    if v == "overlay":
        m = _mini_series(historico, list(ind["series"]), u, barras=ind.get("barras", False))
        if m and ind.get("banda"):   # series de frecuencias distintas (UCA anual + INDEC semestral): unir los puntos
            m["span"] = True
        return m
    if v == "comercio_espejo":
        expo, impo, saldo = ind["series"]
        m = _mini_series(historico, [expo, impo, saldo], u, barras=False)
        if m:
            m["ds"][0].update(bar=True, rol=2, signo=False)
            m["ds"][1].update(bar=True, rol=2, signo=False, y=[-v if v is not None else None for v in m["ds"][1]["y"]])
            m["ds"][2].update(rol=0, linea=True)
        return m
    if v == "incidencia_stack" and sj:
        x = [str(e) for e in sj["full_x"][-13:]]
        ds = [{"label": d["label"], "y": d["full_y"][-13:], "bar": True, "signo": False,
               "rol": min(len(sj["datasets"]) - 1 - k if sj.get("color_por_serie") else k, 3)}
              for k, d in enumerate(sj["datasets"])]
        return {"x": x, "u": u, "ds": ds, "apilado": True}
    if v == "sectores_bar" and sj:
        return {"x": sj["x"], "u": "% i.a.", "ds": [{"label": "Actividad", "y": sj["y"], "rol": 0, "bar": True, "signo": True}],
                "categorias": True}
    nombre = _serie_resumen(ind)
    return _mini_series(historico, [nombre], u, barras=bool(ind.get("barras")) and v is None)


def _mini_extra(sj):
    """Minis de las cards que arma run.py aparte (dólar futuro: barras; muro: barras agrupadas)."""
    if sj.get("kind") == "bar":
        return {"x": sj["x"], "u": sj.get("unidad", ""), "categorias": True,
                "ds": [{"label": "Contrato", "y": sj["y"], "rol": 0, "bar": True, "signo": True}]}
    if sj.get("kind") == "muro":
        n = len(sj["datasets"])
        return {"x": sj["x"], "u": sj.get("unidad", ""), "categorias": True,
                "ds": [{"label": d["label"], "y": d["y"], "rol": min(n - 1 - k, 3), "bar": True, "signo": True}
                       for k, d in enumerate(sj["datasets"])]}
    return {"texto": TEXTO_MINI_COMPLETO}


def _aviso_html(c):
    """Línea del campo `aviso:` del yaml (ej. "Dato en revisión: …"), con el estilo gris de las franjas del B2."""
    return f'<div class="aviso-card">{c["aviso"]}</div>' if c.get("aviso") else ""


def _card_compacta(c):
    """Card de la página de tema (E3): kicker + titular (o nombre), valor + variación, mini gráfico,
    línea de frescura del B2 tal cual y pie "Fuente · *n · Ver serie →". Toda la card es un <a> a la
    página de la serie: el asterisco va como texto (no se anidan links); la nota completa está en la
    serie y al pie de esta página."""
    tit = c.get("titular")
    if tit == c["nombre"]:
        tit = None
    cabeza = (f'<div class="cn">{c["nombre"]}</div><div class="ct"{i18n.attr_en(c.get("titular_en"))}>{tit}</div>' if tit
              else f'<div class="ct">{c["nombre"]}</div>')
    chg = ""
    if c.get("cambio"):
        ch = c["cambio"]
        tri = {1: "▲", -1: "▼"}.get(ch["signo"], "•")
        chg = f'<span class="chg"><span class="tri">{tri}</span>{ch["texto"]} vs. {ch["ref"]}</span>'
    fila = ("" if c.get("sin_valor") else
            f'<div class="cm"><span class="cv">{c["valor"]}</span><span class="uni">{c.get("unidad", "")}</span>{chg}</div>')
    m = c.get("mini") or {}
    if c.get("acumulando"):
        grafico = f'<div class="mtexto">⏳ {c["acumulando"]}</div>'
    elif m.get("texto") or not m:
        grafico = f'<div class="mtexto">{m.get("texto", TEXTO_MINI_COMPLETO)}</div>'
    else:
        grafico = f'<div class="mbox"><canvas data-mini="{c["i"]}" aria-label="{c["nombre"]}"></canvas></div>'
    marca = f'<div class="marca-fecha">⏸ {c["marca_fecha"]}</div>' if c.get("marca_fecha") else ""
    marca += _aviso_html(c)
    if c.get("estimado"):   # tramo de estimación propia: se dice también en la card del tema
        marca += f'<div class="aviso-card">{c["subtitulo"]}</div>'
    pie = [x for x in ("Fuente: INDEC" if c.get("fuente_indec") else "",
                       f'*{c["nota_num"]}' if c.get("nota_num") else "") if x]
    sello = c.get("sello") or ""
    clase = "cc con-sello" if sello else "cc"
    if sello:
        cabeza = f'<div class="cc-cab"><div class="cc-tx">{cabeza}</div>{sello}</div>'
    return (f'<a class="{clase}" id="{c.get("slug", "")}" href="../serie/{c.get("slug", "")}/">{cabeza}{fila}{grafico}'
            f'{c.get("frescura", "")}{marca}<div class="cc-pie"><span>{" · ".join(pie)}</span>'
            f'<span class="cc-ver">Ver serie →</span></div></a>')


def _bajada_tema(charts, ctx, proximas, paneles=0):
    """'N series · X al día con el calendario del INDEC · Y sin datos nuevos hace más de 3 meses · próxima
    publicación del INDEC: …'. Todo de lo que ya calculó la frescura (ctx.registro) y de la caché del
    calendario (agenda.proximas). Nada se estima."""
    charts = [c for c in charts if not c.get("solo_serie")]
    n = len(charts)
    # Pre-lanzamiento: los paneles (bonos, futuros, pagos...) cuentan aparte; un tema que es sólo paneles no dice "0 series".
    partes = ([f'{n} {"serie" if n == 1 else "series"}'] if n or not paneles else []) + (
        [f'{paneles} {"panel" if paneles == 1 else "paneles"}'] if paneles else [])
    if ctx is not None:
        al_dia = graves = 0
        pids = set()
        for c in charts:
            reg = ctx.registro.get(c["nombre"])
            if not reg:
                continue
            estados, resumen = reg
            f = dict(estados).get(resumen)
            if f is not None and f.grave:
                graves += 1
            elif f is not None and f.estado == "al_dia":
                al_dia += 1
            pids |= {ctx.pub_de_indicador[s] for s, _ in estados if s in ctx.pub_de_indicador}
        if al_dia:
            partes.append(f"{al_dia} al día con el calendario del INDEC")
        if graves:
            partes.append(f"{graves} sin datos nuevos de la fuente hace más de 3 meses")
        prox = sorted((proximas[p] for p in pids if p in proximas), key=lambda d: d["fecha"])
        if prox:
            partes.append(f'próxima publicación del INDEC: {prox[0]["titulo"]}, {prox[0]["dia"]}, {prox[0]["hora"]}')
    return " · ".join(partes)


def _proximo_dato(f, resumen, ctx, proximas):
    """Caja "Próximo dato" de la página de serie (E4): la fecha del calendario oficial del INDEC si la
    publicación la tiene en la caché; si no, lo mismo que dice la línea del B2 (diarias: "próximo DD/MM
    (estimado)"; sin calendario: "sin calendario oficial"). Nada se estima acá."""
    if ctx is None:
        return ""
    pid = ctx.pub_de_indicador.get(resumen)
    ver = '<a href="../../calendario/">ver calendario</a>'
    if pid and pid in proximas:
        d = proximas[pid]
        txt = f'<b>{d["titulo"]}</b> · {d["dia"]}, {d["hora"]} · según el calendario oficial del INDEC · {ver}'
    elif pid:
        txt = f"todavía sin fecha en el calendario oficial del INDEC · {ver}"
    elif resumen in ctx.ext_de_indicador:   # pre-lanzamiento: calendario oficial de otro organismo (Hacienda)
        pe = ctx.ext_de_indicador[resumen]
        org = ctx.organismo_ext.get(pe, "")
        fut = sorted((d for d in ctx.fechas_ext.get(pe, []) if date.fromisoformat(d["fecha"]) >= ctx.hoy),
                     key=lambda d: d["fecha"])
        if fut:
            d0 = date.fromisoformat(fut[0]["fecha"])
            dia = f'{["lun", "mar", "mié", "jue", "vie", "sáb", "dom"][d0.weekday()]} {d0:%d/%m}'
            txt = f'<b>{escape(fut[0]["titulo"])}</b> · {dia} · según el calendario oficial de {escape(org)} · {ver}'
        else:
            txt = f"todavía sin fecha en el calendario oficial de {escape(org)} · {ver}"
    elif f is not None and f.estado == "diaria":
        prox = [x for x in F_texto(f).split(" · ") if x.startswith("próximo")]
        txt = prox[0] if prox else "el próximo día hábil (estimado)"
    else:
        txt = "sin calendario oficial (la fuente no anuncia fechas; el monitor no las estima)"
    return f'<div class="s-prox"><span class="s-prox-l">Próximo dato</span>{txt}</div>'


def F_texto(f):
    return frescura.texto_linea(f)


def _cabeza_serie(c, ind, f, resumen, ctx, proximas):
    tit = c.get("titular")
    if tit == c["nombre"]:
        tit = None
    desc = (ind or {}).get("descripcion") or c.get("subtitulo")
    chg = ""
    if c.get("cambio"):
        ch = c["cambio"]
        tri = {1: "▲", -1: "▼"}.get(ch["signo"], "•")
        chg = f'<div class="chg"><span class="tri">{tri}</span>{ch["texto"]} vs. {ch["ref"]}</div>'
    izq = ((f'<div class="cn">{c["nombre"]}</div><h2 class="s-tit"{i18n.attr_en(c.get("titular_en"))}>{tit}</h2>' if tit else f'<h2 class="s-tit">{c["nombre"]}</h2>')
           + (f'<p class="s-desc">{desc}</p>' if desc else ""))
    marca = f'<div class="marca-fecha">⏸ {c["marca_fecha"]}</div>' if c.get("marca_fecha") else ""
    valor_html = ("" if c.get("sin_valor") else
                  f'<div class="s-val"><span class="cv">{c["valor"]}</span> <span class="uni">{c.get("unidad", "")}</span></div>')
    der = (f'{valor_html}{chg}'
           f'{c.get("frescura", "")}{marca}{_aviso_html(c)}{_proximo_dato(f, resumen, ctx, proximas)}')
    if c.get("acumulando"):
        der += f'<div class="acumulando">⏳ {c["acumulando"]}</div>'
    return f'<div class="s-cab"><div class="s-izq">{izq}</div><div class="s-der">{der}</div></div>'


def _tabla_ultimos(ind, historico, por_nombre, n=13):
    """"Últimos 13 datos" (E4): la serie que resume la card y, si son pocas (hasta 4), las otras de la
    card, alineadas por fecha. También es la vista accesible del gráfico."""
    if ind is None or ind.get("vista") == "sectores_bar":
        return ""
    resumen = _serie_resumen(ind)
    nombres = _series_de_card(ind)
    if len(nombres) > 4:
        nombres = [resumen]
    nombres = [resumen] + [x for x in nombres if x != resumen]

    def _hist(nom):   # `fechas_mes: true`: como en el gráfico, todas al primer día del mes (si no, no se alinean)
        s = _serie_hist(historico, nom)
        if ind.get("fechas_mes") and not s.empty:
            s = s.copy()
            s.index = s.index.to_period("M").to_timestamp()
            s = s[~s.index.duplicated(keep="last")]
        return s
    base = _hist(resumen)
    if base.empty:
        return ""
    _, freq = _ventana_mini(base)
    fechas = list(base.index[-n:])[::-1]
    cols = []
    for nom in nombres:
        sr = _hist(nom)
        if nom != resumen and (sr.empty or _ventana_mini(sr)[1] != freq):
            continue   # otra frecuencia (ej. compras netas mensuales en una card diaria): saldría toda "s/d"
        u = por_nombre.get(nom, ind).get("unidad", ind.get("unidad", ""))
        if ind.get("rebase_vista"):
            u = ind.get("unidad", "")   # el historico llega rebasado (rebase_vista): la unidad es la de la card
        cols.append((por_nombre.get(nom, {}).get("etiqueta") or nom, u, sr))
    cab = "".join(f"<th>{et}</th>" for et, _, _ in cols)
    filas = ""
    for d in fechas:
        celdas = "".join(f'<td class="num">{titulares.fmt_valor(sr.get(d), u) if pd.notna(sr.get(d, float("nan"))) else "s/d"}</td>'
                         for _, u, sr in cols)
        filas += f'<tr><td class="sec">{_etiqueta_mini(d, freq)}</td>{celdas}</tr>'
    unidades = " · ".join(dict.fromkeys(u for _, u, _ in cols if u))
    return (f'<h3 class="grupo">Últimos {len(fechas)} datos</h3>'
            f'<div class="tabla-scroll"><table class="tabla s-ult"><thead><tr><th>Período</th>{cab}</tr></thead>'
            f'<tbody>{filas}</tbody></table></div>'
            f'<p class="nota">{unidades}</p>')


def resumen_diario(serie: pd.Series, modo: str) -> dict | None:
    """Resumen de una serie diaria (Bloque 2.5 de la ronda Twitter, `resumen_diario: pct|pp` en el yaml): último dato,
    variación contra el dato anterior y contra el último dato de 30 días corridos antes (pct = %, pp = diferencia),
    y máximo y mínimo del mes del último dato, con sus fechas. Sólo datos guardados, nada estimado."""
    s = serie.dropna().sort_index()
    if len(s) < 2:
        return None
    f, v = s.index[-1], float(s.iloc[-1])
    var = (lambda a, b: (a / b - 1) * 100 if b else None) if modo == "pct" else (lambda a, b: a - b)
    previo = s[s.index <= f - pd.Timedelta(days=30)]
    mes = s[s.index.to_period("M") == f.to_period("M")]
    return {"fecha": f, "valor": v, "var_dia": var(v, float(s.iloc[-2])), "fecha_ant": s.index[-2],
            "var_30": var(v, float(previo.iloc[-1])) if not previo.empty else None,
            "fecha_30": previo.index[-1] if not previo.empty else None,
            "max": (float(mes.max()), mes.idxmax()), "min": (float(mes.min()), mes.idxmin())}


def _resumen_diario_html(ind, historico):
    modo = (ind or {}).get("resumen_diario")
    if modo not in ("pct", "pp"):
        return ""
    r = resumen_diario(_serie_hist(historico, _serie_resumen(ind)), modo)
    if r is None:
        return ""
    u = ind.get("unidad", "")
    # 2 decimales siempre: con el formato de la card (0 decimales arriba de 1.000) el máximo y el mínimo del mes del
    # dólar saldrían iguales.
    fv = lambda x: f"{x:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")   # noqa: E731
    def fvar(x):
        if x is None:
            return "s/d"
        t = f"{x:+.2f}".replace("-", "−").replace(".", ",")
        return t + ("%" if modo == "pct" else " pp")
    d = lambda t: t.strftime("%d/%m")   # noqa: E731
    filas = [("Último dato", "Latest", f'{fv(r["valor"])} <span class="s-res-f">({r["fecha"]:%d/%m/%Y})</span>'),
             ("Var. contra el dato anterior", "Change vs. previous", f'{fvar(r["var_dia"])} <span class="s-res-f">({d(r["fecha_ant"])})</span>'),
             ("Var. en 30 días", "30-day change", fvar(r["var_30"]) + (f' <span class="s-res-f">({d(r["fecha_30"])})</span>' if r["fecha_30"] is not None else "")),
             ("Máximo del mes", "Month high", f'{fv(r["max"][0])} <span class="s-res-f">({d(r["max"][1])})</span>'),
             ("Mínimo del mes", "Month low", f'{fv(r["min"][0])} <span class="s-res-f">({d(r["min"][1])})</span>')]
    cuerpo = "".join(f'<tr><td class="sec"{i18n.attr_en(en)}>{es}</td><td class="num">{val}</td></tr>' for es, en, val in filas)
    return (f'<h3 class="grupo"{i18n.attr_en("Daily summary")}>Resumen diario</h3>'
            f'<table class="tabla s-res"><tbody>{cuerpo}</tbody></table>'
            f'<p class="nota"{i18n.attr_en(f"{i18n.traducir(u) or u}. Month high and low: calendar month of the latest data point; 30-day change against the last data point on or before 30 calendar days earlier.")}>'
            f'{u}. Máximo y mínimo: mes calendario del último dato; variación en 30 días contra el último dato de 30 días corridos antes o más.</p>')


def _contexto_serie(ind, historico, ctx, cal_cfg):
    """"Último dato, en contexto" (E4): las mismas filas del "Dato nuevo" del mail (agenda.armar_apertura,
    sin recalcular nada) de la publicación del INDEC cuya serie está en esta card."""
    if ind is None or not cal_cfg or ctx is None:
        return ""
    import agenda
    nombres = set(_series_de_card(ind))
    for pub in cal_cfg.get("publicaciones", []):
        ap = pub.get("apertura")
        if not ap:
            continue
        serie = ap.get("serie_periodo") or ap["filas"][0]["serie"]
        if serie not in nombres:
            continue
        fechas = historico.loc[historico["indicador"] == serie, "fecha"]
        if fechas.empty:
            return ""
        per = frescura.periodo_de(pd.to_datetime(fechas).max(), frescura.frecuencia(fechas))
        a = agenda.armar_apertura(historico, pub, per, ctx.hoy.year)
        filas = "".join(f'<tr><td class="sec">{f["etiqueta"]}</td><td class="num"><b>{f["valor"]}</b></td>'
                        f'<td class="sec">{" · ".join(x for x in (f.get("ref"), f.get("var")) if x)}</td></tr>'
                        for f in a["filas"])
        det = f'<p class="bajada"{i18n.attr_en(a.get("detalle_en"))}>{a["detalle"]}</p>' if a.get("detalle") else ""
        return (f'<h3 class="grupo">Último dato, en contexto</h3>'
                f'<p class="s-ctx-tit"{i18n.attr_en(a.get("titular_en"))}>{a["titular"]}</p>{det}'
                f'<table class="tabla s-ctx"><tbody>{filas}</tbody></table>')
    return ""


IPC_NIVEL = "IPC nivel general (índice)"   # deflactor del botón "Real" (solo_componente del yaml)


def _transformaciones_card(ind, sj, historico):
    """{clave: {"unidad", "y": [una lista por serie, alineada con full_dates]}} de las transformaciones que tienen
    sentido para la card (transformaciones.opciones), o None. Sólo cards de una serie (línea o barras) y overlays
    con todas sus series de la misma frecuencia."""
    if sj.get("kind") not in ("line", "bar", "overlay") or not sj.get("full_dates"):
        return None
    nombres = [d["label"] for d in sj["datasets"]] if sj["kind"] == "overlay" else [ind["nombre"]]
    fechas = [pd.Timestamp(d) for d in sj["full_dates"]]

    def _serie(n):
        g = _fechas_card(ind, historico[historico["indicador"] == n].dropna(subset=["valor"]).sort_values("fecha"))
        return pd.Series(g["valor"].to_numpy(dtype=float), index=pd.DatetimeIndex(g["fecha"]))
    if ind.get("variantes"):   # Bloque 6.2: la card trae sus propias variantes (ej. m/m · i.a.), sin las genéricas
        datos = {}
        for v in ind["variantes"]:
            if len(v["series"]) != len(nombres):
                raise ValueError(f"{ind['nombre']}: la variante {v['clave']} no tiene una serie por cada serie de la card")
            arrs = []
            for n in v["series"]:
                m = {f: x for f, x in _serie(n).items() if pd.notna(x)}
                arrs.append([round(float(m[f]), 3) if f in m else None for f in fechas])
            if any(x is not None for a in arrs for x in a):
                datos[v["clave"]] = {"unidad": v.get("unidad", sj.get("unidad", "")), "y": arrs}
        return datos or None
    series = [_serie(n) for n in nombres]
    if any(len(s) < 2 for s in series):
        return None
    frecs = {ind.get("frecuencia")} if ind.get("frecuencia") else {titulares.frecuencia(s.index) for s in series}
    if len(frecs) != 1:
        return None
    freq = frecs.pop()
    g = historico[historico["indicador"] == IPC_NIVEL].dropna(subset=["valor"]).sort_values("fecha")
    ipc = pd.Series(g["valor"].to_numpy(dtype=float), index=pd.DatetimeIndex(g["fecha"]))
    claves = transformaciones.opciones(ind, sj.get("unidad", ""), freq, series, not ipc.empty)
    datos = {}
    for k in claves:
        try:
            arrs, unidad = [], ""
            for s in series:
                r, unidad = transformaciones.calcular(k, s, freq, sj.get("unidad", ""), ipc)
                m = {f: v for f, v in zip(r.index, r.to_numpy()) if pd.notna(v)}
                arrs.append([round(float(m[f]), 3) if f in m else None for f in fechas])
        except Exception as e:   # noqa: BLE001 -- una transformación que falla no tira la página
            print(f"::warning title=Transformaciones::{ind['nombre']}: {k} ({type(e).__name__}: {e})")
            continue
        if any(v is not None for a in arrs for v in a):
            datos[k] = {"unidad": unidad, "y": arrs}
            if k in transformaciones.NOTAS:
                datos[k]["nota"] = transformaciones.NOTAS[k]
    return datos or None


# Ronda dic-26, Bloque 5: {slug de la serie: card, serie JS, nota, fuentes} de las páginas de serie de esta corrida.
GRAFICOS: dict = {}


def _escribir_series(charts, series_js, notas_dict, tema, temas_nav, etiquetas, historico, por_nombre, ctx,
                     fuentes_indec, config):
    """Una página por card (E3/E4): docs/serie/<slug>/index.html. Cabecera (titular, descripción, valor,
    variación, frescura, aviso y "Próximo dato"), el gráfico completo de siempre (selector, pantalla
    completa), "Último dato, en contexto", "Últimos 13 datos", la nota (como *1) y "También en <tema>".
    El encabezado "fuentes:" es el de la serie, no el del tema."""
    sj_por_i = {sj["i"]: sj for sj in series_js if "i" in sj}
    texto_de = {v["numero"]: t for t, v in notas_dict.items()}
    proximas = tema.get("proximas") or {}
    hermanas = [c for c in charts if not c.get("solo_serie")]
    con_datos = set(historico.dropna(subset=["valor"])["indicador"].unique())
    for c in charts:
        if not c.get("slug"):
            continue
        ind = por_nombre.get(c["nombre"])
        card = dict(c, i=0)
        notas = {}
        texto = c.get("nota_texto") or texto_de.get(c.get("nota_num"))
        if texto:
            notas = {texto: {"numero": 1, "indicadores": [c["nombre"]]}}
            card["nota_num"] = 1
        sj = [dict(sj_por_i[c["i"]], i=0)] if c["i"] in sj_por_i else []
        if sj and ind is not None:   # Bloque 5: botones de transformación (transformaciones.py)
            datos = _transformaciones_card(ind, sj[0], historico)
            if datos:
                sj[0]["trans"] = datos
                card["trans"] = [("nivel", ind.get("rotulo_base") or transformaciones.ROTULOS["nivel"])] + [
                    (k, transformaciones.ROTULOS[k]) for k in datos]
        f = resumen = None
        if ind is not None:
            resumen = _serie_resumen(ind)
            if ctx is not None:
                fechas = historico.loc[historico["indicador"] == resumen, "fecha"]
                f = frescura.calcular(por_nombre.get(resumen, ind), resumen, fechas, ctx)
            componentes = [por_nombre[x] for x in _series_de_card(ind) if x in por_nombre]
            fuentes = fuentes_de_pagina([ind] + componentes, fuentes_indec, config)
        else:   # cards que arma run.py aparte (dólar futuro, muro de vencimientos): MAE
            fuentes = "MAE"
        otras = "".join(f'<li><a href="../{h["slug"]}/">{h["nombre"]}</a></li>' for h in hermanas if h is not c)
        # Descargas (Bloque 1 de la ronda Twitter): las series de la card son todas del yaml, así que las que
        # tienen datos en el histórico son justo las que descargas.py publica en CSV.
        csv_links = (descargas.links_serie(_series_de_card(ind), "../../", con_datos) if ind is not None else "")
        despues = (_resumen_diario_html(ind, historico)
                   + _contexto_serie(ind, historico, ctx, tema.get("cal_cfg")) + _tabla_ultimos(ind, historico, por_nombre)
                   + csv_links
                   + (f'<h3 class="grupo">También en {tema["titulo"]}</h3><ul class="s-otras">{otras}</ul>' if otras else ""))
        tit = c.get("titular") or c["nombre"]
        dato = ("" if c.get("sin_valor") or c.get("valor") in (None, "s/d")
                else f' Último dato: {c["valor"]} {c.get("unidad", "")}'.rstrip() + ".")
        periodo = f" Período: {f.periodo}." if f is not None and getattr(f, "periodo", None) else ""
        pagina = {"slug": c["slug"], "titulo": tema["titulo"], "titulo_html": c["nombre"], "serie": True,
                  "meta_desc": f"{tit}.{dato}{periodo} Fuente: {fuentes}.",
                  "nav_activo": tema["titulo"],
                  "miga": f'<a href="../../">{sitio.NAV_HOME}</a> › <a href="../../{tema["slug"]}/">{tema["titulo"]}</a> › {c["nombre"]}',
                  "cabeza": _cabeza_serie(card, ind, f, resumen, ctx, proximas), "despues": despues,
                  "secciones": [{"titulo": "", "items": [c["nombre"]]}]}
        # Ronda dic-26, Bloque 5: los informes embeben este mismo gráfico por el slug de la serie.
        GRAFICOS[c["slug"]] = {"card": card, "sj": sj[0] if sj else None, "nota": texto, "fuentes": fuentes,
                               "etiquetas": etiquetas, "nombre": c["nombre"]}
        _escribir_html([card], sj, [], "", {}, notas, archivo_salida=f"serie/{c['slug']}/index.html",
                       fuentes_pagina=fuentes, etiquetas=etiquetas, tema=pagina, temas_nav=temas_nav,
                       raiz="../../")


_JS_MINIS = """(function(){
const T = __TEMA_MINI__, MINIS = (window.i18nDatos || (x => x))(__MINIS__);
const ROL = [T.principal_1, T.principal_2, T.principal_3, T.principal_contexto];
const esPP = u => u === 'p.p.' || u === 'pp';
const esPct = u => !!u && (u.includes('%') || esPP(u));
function decDe(u, v) { if (esPct(u)) return esPP(u) ? 2 : 1; if (u && /millones|miles|puntos|million|billion|thousand|points/.test(u)) return 0;
  const a = Math.abs(v || 0); return a >= 1000 ? 0 : a >= 10 ? 1 : 2; }
const fmt = (v, u) => v == null ? 's/d' : v.toLocaleString(window.LOC || 'es-AR', {minimumFractionDigits:decDe(u, v), maximumFractionDigits:decDe(u, v)}).replace('-', '−');
// Carga diferida (revisión mobile, 12/12/2026): cada mini se dibuja cuando está por entrar en pantalla.
const perezoso = (els, dibujar) => {
  if (!('IntersectionObserver' in window)) { els.forEach(dibujar); return; }
  const io = new IntersectionObserver(ents => ents.forEach(e => {
    if (e.isIntersecting) { io.unobserve(e.target); dibujar(e.target); } }), { rootMargin:'300px 0px' });
  els.forEach(el => io.observe(el));
};
perezoso(document.querySelectorAll('canvas[data-mini]'), cv => {
  const m = MINIS[cv.dataset.mini]; if (!m) return;
  const hayBar = m.ds.some(d => d.bar);
  const ds = m.ds.map(d => {
    const col = ROL[d.rol];
    if (d.bar) return { type:'bar', label:d.label, data:d.y, order:2, stack:m.apilado ? 's' : undefined,
      backgroundColor:d.signo ? d.y.map(v => v != null && v < 0 ? T.negativo : col) : col,
      barPercentage:.85, categoryPercentage:.9, borderRadius:0 };
    const n = d.y.length;
    return { type:'line', label:d.label, data:d.y, order:1, borderColor:col, borderWidth:d.rol === 0 ? 1.75 : 1.25,
      borderDash:d.rol === 2 && !hayBar ? [4, 2] : [], tension:0, spanGaps:!!m.span,
      pointRadius:d.rol === 0 && !m.categorias ? d.y.map((v, k) => k === n - 1 ? 2.5 : 0) : 0,
      pointBackgroundColor:col, pointHoverRadius:3 };
  });
  new Chart(cv, { type:hayBar ? 'bar' : 'line', data:{ labels:m.x, datasets:ds },
    options:{ responsive:true, maintainAspectRatio:false, animation:false,
      interaction:{ mode:'index', intersect:false }, layout:{ padding:{ top:3, right:4, bottom:1, left:1 } },
      scales:{ x:{ display:false, stacked:!!m.apilado }, y:{ display:false, stacked:!!m.apilado, grace:'4%' } },
      plugins:{ legend:{ display:false }, etiquetasDirectas:false, tramoSinDatos:false, lineaCero:false,
        tooltip:{ displayColors:ds.length > 1, backgroundColor:'#FFFFFF', borderColor:T.principal_contexto, borderWidth:1,
          titleColor:T.texto, bodyColor:T.texto_2, padding:6, cornerRadius:2, boxWidth:8, boxHeight:8,
          filter:it => it.raw != null,
          callbacks:{ label:c => (ds.length > 1 ? c.dataset.label + ': ' : '') + fmt(c.raw, m.u) + ' ' + m.u } } } } });
});
})();""".replace("__TEMA_MINI__", json.dumps(TEMA, ensure_ascii=False))


def _seccion_tema(tema, charts, grupo_tabla, semaforo, fecha_sem, semaforo_fuente, extra_html):
    """Página de tema (Bloque E2): una sección con el título del tema y, por cada subtítulo del yaml, sus
    ítems en ese orden: cards (en grilla), tablas de comercio exterior, semáforo del EMAE o HTML de
    extra_html (ej. tablas de acciones). Un ítem sin datos en esta corrida simplemente no se imprime."""
    import temas as T
    por_nombre = {c["nombre"]: c for c in charts}
    tablas = {titulo: filas for titulo, filas in grupo_tabla.values()}
    cuerpo = ""
    for sec in tema["secciones"]:
        partes, celdas = [], []

        def _cerrar():
            if celdas:
                clase = "grid una" if tema.get("serie") else "grid ccgrid"
                partes.append(f'<div class="{clase}">{"".join(celdas)}</div>')
                celdas.clear()
        for it in sec["items"]:
            if it in por_nombre:
                c = por_nombre[it]
                celdas.append(_card_cell(c, solo_grafico=True) if tema.get("serie") else _card_compacta(c))
                continue
            _cerrar()
            if it == T.SEMAFORO and semaforo:
                partes.append(_tabla_semaforo(semaforo, fecha_sem, semaforo_fuente))
            elif it in tablas:
                partes.append(_tabla_valores(it, tablas[it]))
            elif it in extra_html:
                partes.append(extra_html[it])
        _cerrar()
        if partes:
            cuerpo += (f'<h3 class="grupo">{sec["titulo"]}</h3>' if sec.get("titulo") else "") + "".join(partes)
    miga = f'<div class="miga">{tema["miga"]}</div>' if tema.get("miga") else ""
    if tema.get("cuerpo_html") is not None:   # informe (ronda dic-26, Bloque 5): texto con los gráficos ya puestos
        return f'<section class="bloque serie informe" id="informe">{miga}{tema["cuerpo_html"]}</section>'
    if tema.get("serie"):
        return (f'<section class="bloque serie" id="serie">{miga}{tema.get("cabeza", "")}{cuerpo}'
                f'{tema.get("despues", "")}</section>')
    minis = {str(c["i"]): c["mini"] for c in charts if c.get("mini")}
    bajada = f'<p class="tema-bajada">{tema["bajada"]}</p>' if tema.get("bajada") else ""
    charts = [c for c in charts if not c.get("solo_serie")]
    # Anclas de cards renombradas (`slug_anterior:`): mercados/#<slug viejo> -> la card nueva, mismo criterio que
    # las anclas viejas de la home (sitio.js_anclas).
    anclas = {c["slug_anterior"]: "#" + c["slug"] for c in charts if c.get("slug_anterior") and c.get("slug")}
    anclas = {**(tema.get("anclas_fuera") or {}), **anclas}   # cards que hoy están en otro tema (run._generar_temas)
    return (f'<section class="bloque" id="{tema["slug"]}">{miga}<h2>{tema["titulo"]}</h2>{bajada}{cuerpo}</section>'
            f'<script>{_JS_MINIS.replace("__MINIS__", json.dumps(minis, ensure_ascii=False))}</script>'
            + sitio.js_anclas(anclas))


def _desc_compartir(tema, charts):
    """Descripción para compartir (ronda Twitter, Bloque 1). Serie: titular (o nombre), valor y período, de la
    misma card. Tema: las series que muestra."""
    if tema.get("meta_desc"):
        return tema["meta_desc"]
    nombres = [c["nombre"] for c in charts if not c.get("solo_serie")]
    if not nombres:
        return tema["titulo"]
    resto = f" y {len(nombres) - 6} más" if len(nombres) > 6 else ""
    return f'{tema["titulo"]}: {", ".join(nombres[:6])}{resto}.'


def _mezclar(hex_color, a):
    """Color `hex_color` con opacidad `a` sobre blanco, como hex (para fondos de celdas de tabla)."""
    r, g, b = (int(hex_color[k:k + 2], 16) for k in (1, 3, 5))
    return "#" + "".join(f"{round(255 - (255 - v) * a):02X}" for v in (r, g, b))


def _escribir_html(charts, series_js, semaforo, fecha_sem, tablas, notas_dict,
                    archivo_salida="index.html", extra_html=None, nav_extra="",
                    titulo_pagina=sitio.NOMBRE_SITIO, semaforo_fuente="",
                    fuentes_pagina=None, etiquetas=None, tema=None, temas_nav=None, raiz=""):
    extra_html = extra_html or {}
    ahora = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%d/%m/%Y %H:%M")
    grupo_tabla = {}
    for titulo, filas in tablas.items():
        if filas:
            grupo_tabla[filas[0]["grupo"]] = (titulo, filas)

    # Construir sección de notas metodológicas
    notas_html = ""
    if notas_dict:
        notas_ordenadas = sorted(notas_dict.items(), key=lambda x: x[1]["numero"])
        notas_items = []
        for nota_texto, nota_info in notas_ordenadas:
            num = nota_info["numero"]
            notas_items.append(_li_nota(num, nota_texto))
        notas_html = '<h3 class="sub">Notas metodológicas y fuentes</h3><ul class="notas-list">' + "".join(notas_items) + '</ul>'

    nav, secciones = "", ""
    for bloque in ORDEN_BLOQUES:
        cb = [c for c in charts if c["bloque"] == bloque]
        grupos_chart = {c["grupo"] for c in cb}
        grupos_tabla = {g for g, (t, fs) in grupo_tabla.items() if fs[0]["bloque"] == bloque}
        tiene_sem = (bloque == "real" and semaforo)
        if not cb and not grupos_tabla and not tiene_sem and bloque not in extra_html:
            continue
        nav += f'<a href="#{bloque}">{TITULO_BLOQUE.get(bloque, bloque)}</a>'
        grupos = [g for g in ORDEN_GRUPOS if g in grupos_chart or g in grupos_tabla]
        multi = len(grupos) > 1 or tiene_sem
        cuerpo = ""
        for g in grupos:
            if g in grupos_tabla:
                titulo, filas = grupo_tabla[g]
                cuerpo += _tabla_valores(titulo, filas)
            else:
                if multi:
                    cuerpo += f'<h3 class="grupo">{g}</h3>'
                celdas = "".join(_card_cell(c) for c in cb if c["grupo"] == g)
                cuerpo += f'<div class="grid">{celdas}</div>'
        if tiene_sem:
            cuerpo += _tabla_semaforo(semaforo, fecha_sem, semaforo_fuente)
        if bloque in extra_html:
            cuerpo += extra_html[bloque]
        secciones += (f'<section class="bloque" id="{bloque}"><h2>{TITULO_BLOQUE.get(bloque, bloque)}</h2>'
                      f'{cuerpo}</section>')
    # El link cruzado entre páginas va al final de la barra, empujado a la derecha (CSS .nav-pagina).
    nav += nav_extra
    pie_html = None
    if tema is not None:
        secciones = _seccion_tema(tema, charts, grupo_tabla, semaforo, fecha_sem, semaforo_fuente, extra_html)
        nav = sitio.nav_sitio(raiz, tema.get("nav_activo", tema["titulo"]), temas_nav)
        pie_html = sitio.pie_sitio(raiz, "Gráficos interactivos: pasá el cursor (o tocá) para ver cada valor.")

    css_vars = "\n".join(f"    --{k.replace('_', '-')}: {v};" for k, v in TEMA.items() if k != "fuente")
    fuente_css = '"Helvetica Neue", ' + TEMA["fuente"]
    tema_js = dict(TEMA, fuente=fuente_css)

    plantilla = """<!doctype html><html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__</title>__META____ICONO____I18N__
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  /* Bloque C: colores y tipografía de tema.py (una sola fuente de verdad, la misma que el mail). */
  :root {
__VARS__
    --linea:#E3E8ED; --grilla:#EEEEEE;
  }
  * { box-sizing:border-box; }
  html { scroll-behavior:smooth; }
  body { margin:0; background:var(--fondo); color:var(--texto); font-family:__FUENTE__; line-height:1.45; -webkit-font-smoothing:antialiased; }
  a { color:var(--principal-2); text-decoration:none; } a:hover { text-decoration:underline; }
  .wrap { max-width:1180px; margin:0 auto; padding:0 32px; }
  main.wrap { padding-bottom:60px; }
  header.masthead { border-top:4px solid var(--principal-1); padding:26px 0 16px; }
  header h1 { font-size:30px; line-height:1.15; margin:0; font-weight:700; letter-spacing:-.01em; }
  nav.secciones { position:sticky; top:0; z-index:20; background:var(--fondo); border-bottom:1px solid var(--linea); }
  nav.secciones .wrap { display:flex; align-items:center; gap:22px; overflow-x:auto; scrollbar-width:none; }
  nav.secciones .wrap::-webkit-scrollbar { display:none; }
  nav.secciones a { flex:none; font-size:14px; color:var(--texto-2); padding:12px 0 10px; border-bottom:3px solid transparent; }
  nav.secciones a.activo { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  nav.secciones a:hover { color:var(--texto); text-decoration:none; }
  nav.secciones a.nav-pagina { margin-left:auto; color:var(--principal-2); font-weight:600; }
  nav.secciones a.nav-pagina + a.nav-pagina { margin-left:0; }
  header h1 a.h1-link { color:inherit; } header h1 a.h1-link:hover { text-decoration:none; }
  /* Bloque E3: página de tema (cards compactas) y de serie (card completa a todo el ancho). */
  .miga { font-size:12px; color:var(--texto-3); padding-top:10px; }
  .miga a { color:var(--texto-2); }
  section.bloque .miga + h2 { margin-top:6px; }
  section.bloque.serie { border:0; }
  .tema-bajada { font-size:14px; color:var(--texto-2); margin:8px 0 0; max-width:820px; }
  .grid.ccgrid { grid-template-columns:repeat(3, minmax(0, 1fr)); column-gap:34px; }
  .grid.una { grid-template-columns:minmax(0, 1fr); }
  .s-cab { display:grid; grid-template-columns:minmax(0, 3fr) minmax(0, 2fr); column-gap:40px; padding:10px 0 4px; }
  .s-tit { font-size:26px; line-height:1.2; margin:6px 0 0; }
  .s-desc { font-size:14px; color:var(--texto-2); margin:8px 0 0; }
  .s-val .cv { font-size:34px; }
  .s-der .chg { margin-top:2px; } .s-der .cf { margin-top:6px; font-size:12px; }
  .s-prox { margin-top:10px; padding:8px 10px; border-left:3px solid var(--principal-1); background:var(--franja-fondo); font-size:13px; color:var(--texto-2); }
  .s-prox-l { display:block; font-size:10px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); margin-bottom:2px; }
  .s-prox b { color:var(--texto); }
  .grid.una .cell { border-top:0; padding-top:0; }
  .s-ctx-tit { font-size:16px; font-weight:700; margin:8px 0 2px; }
  .tabla.s-ctx td, .tabla.s-ult td { font-weight:400; }
  .tabla.s-ult { max-width:760px; }
  .s-otras { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); column-gap:30px; margin:8px 0 0; padding-left:18px; font-size:14px; }
  .s-otras li { margin:3px 0; }
  .grid.una .cbox { height:360px; }   /* 09/12/2026: a 100% de zoom se veía enorme (pedido de Pedro) */
  a.cc { display:flex; flex-direction:column; color:inherit; border-top:1px solid var(--linea); padding:14px 0 18px; min-width:0; }
  a.cc:hover { text-decoration:none; } a.cc:hover .ct { color:var(--principal-2); }
  a.cc .ct { font-size:16px; margin-top:4px; padding-right:0; }
  a.cc .cn { padding-right:0; }
  a.cc .cv { font-size:22px; }
  .mbox { position:relative; height:84px; margin:10px 0 6px; }
  .mtexto { font-size:12px; color:var(--texto-3); background:var(--franja-fondo); padding:12px 10px; margin:10px 0 6px; }
  a.cc .cf { margin-top:2px; }
  .cc-pie { display:flex; justify-content:space-between; gap:10px; font-size:11px; color:var(--texto-3); margin-top:auto; padding-top:8px; }
  .cc-ver { color:var(--principal-2); font-weight:600; white-space:nowrap; }   /* Calendario + Financiera/Macro, juntos a la derecha */
  section.bloque { padding-top:34px; scroll-margin-top:44px; }
  section.bloque > h2 { font-size:24px; margin:0; padding-top:10px; border-top:1px solid var(--texto); font-weight:700; }
  h3.grupo { font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); font-weight:600; margin:26px 0 0; }
  .sub { font-size:14px; font-weight:700; margin:26px 0 8px; color:var(--texto); }
  .ref { color:var(--texto-3); font-weight:400; font-size:13px; }
  header .sub { font-size:14px; color:var(--texto-2); margin:6px 0 0; font-weight:400; }   /* después de .sub (notas) */
  .nota { color:var(--texto-2); font-size:12px; margin:4px 0 12px; }
  .notas-list { margin:10px 0 14px 20px; padding:0; font-size:12px; color:var(--texto-2); }
  .notas-list li { margin:6px 0; scroll-margin-top:50px; }
  .notas-list strong { color:var(--texto); }
  .grid { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); column-gap:44px; }
  .cell { position:relative; border-top:1px solid var(--linea); padding:16px 0 22px; min-width:0; background:var(--fondo); }
  .fs-btn { position:absolute; top:12px; right:0; z-index:5; width:28px; height:28px; padding:0; border:0;
    background:none; color:var(--texto-3); font-size:16px; line-height:1; cursor:pointer; opacity:.7; }
  .fs-btn:hover { opacity:1; color:var(--texto); }
  .png-btn { position:absolute; top:12px; right:32px; z-index:5; height:28px; padding:0 6px; border:0; background:none; font-family:inherit;
    color:var(--texto-3); font-size:13px; font-weight:600; letter-spacing:.03em; cursor:pointer; opacity:.8; }
  .png-btn:hover { opacity:1; color:var(--texto); }
  /* Pantalla completa = modal propio (revisión mobile, 12/12/2026): la Fullscreen API no existe en el iPhone para
     elementos que no sean <video>, y el plan B anterior (la card con position:fixed) dejaba el fondo scrolleando y sin
     botón de cerrar a la vista. El .cell se muda al modal y vuelve a su lugar al cerrar. */
  .fs-modal { position:fixed; inset:0; width:100vw; height:100vh; height:100dvh; z-index:3000; background:var(--fondo);
    display:none; flex-direction:column; padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
  .fs-modal.abierto { display:flex; }
  .fs-barra { flex:none; display:flex; align-items:center; gap:10px; padding:6px 8px 6px 16px; border-bottom:1px solid var(--linea); }
  .fs-tit { flex:1; min-width:0; font-weight:700; font-size:var(--t-m); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .fs-cerrar { flex:none; width:48px; height:48px; border:0; border-radius:50%; background:var(--principal-contexto);
    color:var(--principal-1); font-size:24px; line-height:1; cursor:pointer; }
  .fs-aviso { display:none; flex:none; margin:8px 16px 0; padding:6px 10px; background:var(--franja-fondo); color:var(--texto-2);
    font-size:var(--t-s); border-left:3px solid var(--principal-1); }
  .fs-cuerpo { flex:1 1 auto; min-height:0; overflow:auto; overscroll-behavior:contain; -webkit-overflow-scrolling:touch; padding:8px 16px 16px; }
  .fs-modal .cell { display:flex; flex-direction:column; min-height:100%; border-top:0; padding:0; }
  .fs-modal .cell > .fs-btn { display:none; }
  .fs-modal .cbox { flex:none; height:max(220px, calc(100vh - 200px)) !important; height:max(220px, calc(100dvh - 200px)) !important; }
  .fs-modal .png-btn { display:none; }
  /* Teléfono en horizontal: barra fina y el gráfico ocupa el alto visible (los botones de vista quedan debajo). */
  @media (max-height:500px) {
    .fs-barra { padding:2px 8px 2px 16px; } .fs-cerrar { width:44px; height:44px; font-size:20px; }
    .fs-modal .cbox { height:max(180px, calc(100vh - 64px)) !important; height:max(180px, calc(100dvh - 64px)) !important; }
  }
  html.fs-abierto, html.fs-abierto body { overflow:hidden !important; overscroll-behavior:none; }
  @media (orientation:portrait) and (max-width:760px) { .fs-modal .fs-aviso { display:block; } }
  .cn { font-size:11px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); font-weight:600; padding-right:30px; }
  .ct { font-size:18px; line-height:1.28; font-weight:700; margin:5px 0 0; color:var(--texto); padding-right:30px; }
  .csub { font-size:13px; color:var(--texto-2); margin-top:3px; line-height:1.35; }
  .cm { display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 10px; margin-top:8px; }
  .cv { font-size:26px; font-weight:700; color:var(--principal-1); font-variant-numeric:tabular-nums; letter-spacing:-.01em; }
  .uni { font-size:13px; color:var(--texto-2); }
  /* D3: variación en gris azulado, sin juicio (el color `negativo` queda reservado a los valores negativos). */
  .chg { font-size:13px; color:var(--texto-2); font-variant-numeric:tabular-nums; }
  .chg .tri { font-size:11px; margin-right:3px; }
  /* Línea de frescura (Bloque B2, frescura.py). Grises de la paleta del Bloque C + principal_2 para
     "al día". NUNCA el color `negativo` de tema.py (en el Bloque C es el de los valores negativos) ni rojo.
     El estado nunca va sólo en color: lleva ícono y texto. */
  .cf { font-size:11px; color:var(--texto-3); margin-top:5px; line-height:1.35; }
  .cf .per { color:var(--texto-2); font-weight:600; }
  .cf .ok { color:var(--principal-2); font-weight:600; }
  .cf .atr { color:var(--atrasado); font-weight:700; }
  .cf.grave { color:var(--atrasado); background:var(--franja-fondo); border-left:3px solid var(--franja-borde); padding:4px 8px; border-radius:0 4px 4px 0; }
  .cf.grave .per { color:var(--atrasado); }
  .aviso-card { font-size:11px; color:var(--atrasado); background:var(--franja-fondo); border-left:3px solid var(--franja-borde);
    padding:4px 8px; border-radius:0 4px 4px 0; margin-top:6px; }
  .marca-fecha { font-size:11px; color:var(--atrasado); background:var(--franja-fondo); border-left:3px solid var(--franja-borde);
    padding:4px 8px; border-radius:0 4px 4px 0; margin-top:6px; }
  .cdesc { font-size:13px; line-height:1.4; color:var(--texto-2); margin:10px 0 4px; }
  .cdesc:empty { display:none; }
  .ley { display:inline-block; max-width:100%; margin-right:12px; }
  .sw { display:inline-block; width:10px; height:10px; margin-right:5px; vertical-align:-1px; }
  .sw.sw-l { width:18px; height:0; vertical-align:middle; margin-bottom:2px; }
  .ley-x { display:inline-block; }
  .acumulando { color:var(--texto-2); font-size:12px; text-align:center; padding:20px 14px; background:var(--franja-fondo); margin-top:10px; }
  .cbox { position:relative; height:250px; margin-top:4px; }
  .escala-log { position:absolute; top:0; left:0; z-index:1; font-size:11px; line-height:1; color:var(--texto-2);
    background:var(--franja-fondo); padding:2px 6px; letter-spacing:.02em; }
  .escala-log[hidden] { display:none; }
  /* Pedro quiere TODAS las tarjetas del mismo tamaño por ahora (flags grande/sin_filtros siguen en el yaml):
     .cbox-grande { height:400px; } .cell-ancha { grid-column: span 2; } */
  .filtros, .rezago-btns { display:flex; align-items:baseline; flex-wrap:wrap; gap:2px 4px; font-size:14px; color:var(--texto-3); margin-top:8px; }
  .vista { margin-right:6px; }
  .filtro, .rezago-btn { font:inherit; background:none; border:0; padding:4px 7px; color:var(--texto-2); cursor:pointer; border-bottom:2px solid transparent; }
  .filtro:hover, .rezago-btn:hover { color:var(--texto); }
  .trans-nota { font-size:13px; color:var(--texto-3); margin:4px 0 0; max-width:720px; }
  .gob-nota { font-size:13px; color:var(--texto-3); margin:4px 0 0; max-width:720px; }
  .filtro.active, .rezago-btn.active { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .rango-custom { display:none; align-items:center; gap:6px; margin-top:6px; font-size:12px; color:var(--texto-2); }
  .rango-custom input[type=date] { font:inherit; font-size:12px; padding:2px 4px; border:1px solid var(--linea); background:var(--fondo); color:var(--texto); }
  .rango-aplicar { font:inherit; font-size:12px; background:var(--principal-1); color:#fff; border:0; padding:3px 10px; cursor:pointer; }
  .fuente-pie { font-size:11px; color:var(--texto-3); line-height:1.45; margin-top:6px; }
  .fuente-pie a { color:var(--texto-3); text-decoration:underline; text-decoration-color:#C9D3DC; }
  .fuente-tabla { margin:4px 0 14px; }
  .tabla { width:100%; border-collapse:collapse; font-size:13px; margin-bottom:8px; font-variant-numeric:tabular-nums; }
  .tabla th { text-align:right; color:var(--texto-3); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.04em; padding:6px 10px; border-bottom:1px solid var(--texto); }
  .tabla th:first-child { text-align:left; }
  .tabla td { padding:7px 10px; text-align:right; border-bottom:1px solid var(--linea); font-weight:600; }
  .tabla td.sec { text-align:left; font-weight:400; }
  .tabla td.num { color:var(--texto); font-weight:400; }
  footer { margin:40px 0 0; padding-top:12px; border-top:1px solid var(--texto); font-size:11px; color:var(--texto-3); }
  @media (max-width:980px) and (min-width:761px) { .grid.ccgrid { grid-template-columns:repeat(2, minmax(0, 1fr)); } }
  @media (max-width:760px) {
    .wrap { padding:0 16px; }
    header.masthead { padding:18px 0 12px; }
    header h1 { font-size:23px; }
    header .sub { font-size:13px; }
    .grid, .grid.ccgrid { grid-template-columns:minmax(0, 1fr); }
    .grid.una .cbox { height:300px; }
    .s-cab { grid-template-columns:minmax(0, 1fr); row-gap:10px; }
    .s-tit { font-size:21px; } .s-val .cv { font-size:28px; }
    .s-otras { grid-template-columns:minmax(0, 1fr); }
    section.bloque { padding-top:24px; }
    section.bloque > h2 { font-size:21px; }
    .ct { font-size:17px; }
    .cv { font-size:24px; }
    .cbox { height:220px; }
    nav.secciones a { font-size:13px; }
    .tabla { font-size:12px; } .tabla td, .tabla th { padding:6px 5px; }
  }
__IDENTIDAD__
</style></head>
<body>
<header class="masthead"><div class="wrap">
  <h1>__H1__</h1>
  __FIRMA__
  <div class="sub">Actualizado __AHORA__ · fuentes: __FUENTES__</div>
</div></header>
<nav class="secciones"><div class="wrap">__NAV__</div></nav>
<main class="wrap">
  __SECCIONES__
  __NOTAS__
  <footer>__PIE__</footer>
</main>
<script>
const SERIES = (window.i18nDatos || (x => x))(__DATA__);   // inglés: unidades y nombres traducidos (i18n.py)
const TEMA = __TEMA__;
const COLOR_NEG = __COLOR_NEG__;   // nombre del color de los negativos en las leyendas (tema.NOMBRE_COLOR)
// Etiquetas directas por nombre de serie. En inglés los nombres de SERIES ya vienen traducidos: se suma la misma
// tabla con nombre y etiqueta en inglés (sin perder las claves en español).
const ETIQUETAS = (function (e) {
  if (!window.i18nDatos) return e;
  const o = Object.assign({}, e);
  window.i18nDatos(Object.entries(e)).forEach(([k, v]) => { o[k] = v; });
  return o;
})(__ETIQUETAS__);
const GOBIERNOS = __GOBIERNOS__;   // Bloque 6.1: [{fecha, es, en}] de gobiernos.yaml
const charts = {};
// Lookup por s.i (el idx de la tarjeta), NO por posición en SERIES: las tarjetas "acumulando
// historia" consumen un idx sin agregar serie.
const SERIE_POR_I = {};
const ESCALA_FORZADA = {};   // página de serie: escala elegida a mano ('linear' | 'logarithmic'); sin clave = automática
SERIES.forEach(s => { SERIE_POR_I[s.i] = s; });

/* ---------- C1: tema único. Todos los gráficos heredan de acá; ninguno se estiliza por separado ---------- */
const FUENTE = TEMA.fuente;
const GRILLA = '#EEEEEE';
// Pila con un color fijo por componente (`color_por_serie`); la ÚLTIMA serie es la protagonista, como en los overlays.
const PILA = [TEMA.principal_1, TEMA.principal_3, TEMA.principal_contexto, TEMA.texto_3, TEMA.principal_2];
const colorPila = (i, n) => PILA[(n - 1 - i) % PILA.length];
const NIVEL = [TEMA.principal_1, TEMA.principal_2, TEMA.principal_3, TEMA.principal_contexto];   // jerarquía: 0 = protagonista
const ANCHO = [2.5, 1.75, 1.75, 1.25];
const TRAZO = [[], [], [5, 3], [2, 2]];
const alfa = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
const esPP = u => u === 'p.p.' || u === 'pp';
const esPct = u => !!u && (u.includes('%') || esPP(u));
// Decimales según la unidad (D4, mismo criterio que titulares.decimales en Python)
function decDe(u, v) {
  if (esPct(u)) return esPP(u) ? 2 : 1;
  if (u && /millones|miles|puntos|million|billion|thousand|points/.test(u)) return 0;
  const a = Math.abs(v || 0); return a >= 1000 ? 0 : a >= 10 ? 1 : 2;
}
const sufijo = u => esPP(u) ? ' pp' : (esPct(u) ? '%' : '');
const fmtN = (v, d) => v == null ? 's/d' : v.toLocaleString(window.LOC || 'es-AR', {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
const fmtU = (v, u) => fmtN(v, decDe(u, v));
const nivel = (i, n) => Math.min(n - 1 - i, 3);   // overlays: la ÚLTIMA serie es la protagonista (resume la card)
function ultimoIdx(arr) { let k = (arr || []).length - 1; while (k >= 0 && arr[k] == null) k--; return k; }
const colorSigno = (pos, neg) => c => (c.raw != null && c.raw < 0) ? neg : pos;
const tieneNeg = arr => (arr || []).some(v => v != null && v < 0);

Chart.defaults.font.family = FUENTE;
Chart.defaults.font.size = 11;
Chart.defaults.color = TEMA.texto_3;
Chart.defaults.responsive = true;
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.animation = false;
Chart.defaults.plugins.legend.display = false;          // leyenda en prosa, sobre el gráfico (.cdesc)
Chart.defaults.elements.point.radius = 0;
Chart.defaults.elements.point.hoverRadius = 3;
Chart.defaults.elements.point.hitRadius = 8;
Chart.defaults.elements.line.borderWidth = 2;
Chart.defaults.elements.line.tension = 0;
Chart.defaults.elements.bar.borderWidth = 0;
Chart.defaults.interaction = { mode:'index', intersect:false };
Chart.defaults.scale.grid.color = GRILLA;
Chart.defaults.scale.border.display = false;
Chart.defaults.scale.ticks.color = TEMA.texto_3;
Object.assign(Chart.defaults.plugins.tooltip, {
  backgroundColor:'#FFFFFF', borderColor:TEMA.principal_contexto, borderWidth:1, titleColor:TEMA.texto,
  bodyColor:TEMA.texto_2, footerColor:TEMA.texto_2, padding:8, cornerRadius:2, boxWidth:8, boxHeight:8,
  titleFont:{ weight:'700' }, filter: it => it.raw != null,
});
// Celular (revisión mobile, 12/12/2026): menos marcas en los ejes (las fechas no se pisan) y, en pantallas táctiles,
// el tooltip arriba del área del gráfico, a la altura del dato: no queda debajo del dedo y Chart.js lo mantiene dentro
// del ancho del canvas.
const CELULAR = window.matchMedia('(max-width:760px)').matches;
const TACTIL = window.matchMedia('(pointer:coarse)').matches;
Chart.Tooltip.positioners.arriba = function (items) {
  if (!items.length) return false;
  const p = Chart.Tooltip.positioners.average.call(this, items);
  return p && { x:p.x, y:this.chart.chartArea.top };
};
if (TACTIL || CELULAR) Object.assign(Chart.defaults.plugins.tooltip, { position:'arriba', yAlign:'top', caretSize:0 });
const ejeX = (extra) => Object.assign({ grid:{ display:false }, ticks:{ maxTicksLimit:CELULAR ? 4 : 6, autoSkip:true, autoSkipPadding:10, maxRotation:0 } }, extra || {});
const ejeY = (extra) => Object.assign({ grid:{ color:GRILLA, drawTicks:false },
  ticks:{ padding:6, maxTicksLimit:CELULAR ? 4 : 5, callback:(v) => Number(v).toLocaleString(window.LOC || 'es-AR') } }, extra || {});
const tituloEje = (t) => ({ display:!!t, text:t, font:{ size:10 }, color:TEMA.texto_3 });

// Etiquetas directas (C1): al final de cada línea (o arriba del último punto en gráficos de dos ejes) y
// sobre la barra destacada, con anti-superposición vertical simple. Reemplazan a la leyenda.
function textoEtiqueta(e, v) { return (e.texto ? e.texto + ' ' : '') + fmtU(v, e.u) + sufijo(e.u); }
const etiquetasDirectas = {
  id:'etiquetasDirectas',
  beforeUpdate(chart) {
    const x = chart.options.scales && chart.options.scales.x;
    if (x && x.ticks && chart.width && chart.width < 500) x.ticks.maxTicksLimit = 4;   // pantallas angostas
    const ctx = chart.ctx; let ancho = 0;
    ctx.save(); ctx.font = `700 12px ${FUENTE}`;
    chart.data.datasets.forEach(ds => {
      const e = ds.etiqueta; if (!e || e.arriba !== undefined) return;
      const k = (e.idx !== undefined && e.idx !== null) ? e.idx : ultimoIdx(ds.data); if (k < 0) return;
      const w = ctx.measureText(textoEtiqueta(e, ds.data[k])).width;
      // barra: la etiqueta va centrada sobre la barra, sólo necesita media etiqueta de margen
      ancho = Math.max(ancho, e.barra ? w / 2 : w);
    });
    ctx.restore();
    chart.options.layout.padding = { top:18, right: ancho ? ancho + 12 : 8, left:0, bottom:0 };
  },
  afterDatasetsDraw(chart) {
    const { ctx } = chart, items = [];
    chart.data.datasets.forEach((ds, i) => {
      const e = ds.etiqueta; if (!e || !chart.isDatasetVisible(i)) return;
      const k = (e.idx !== undefined && e.idx !== null) ? e.idx : ultimoIdx(ds.data);
      if (k < 0 || ds.data[k] == null) return;
      const el = chart.getDatasetMeta(i).data[k]; if (!el) return;
      const txt = textoEtiqueta(e, ds.data[k]);
      if (e.barra) items.push({ x:el.x, y: ds.data[k] < 0 ? el.y + 11 : el.y - 8, txt, color:TEMA.texto, align:'center', bold:true });
      else if (e.arriba !== undefined) items.push({ x:el.x - 2, y:el.y + e.arriba, txt, color:e.color || ds.borderColor, align:'right', bold:e.bold });
      else items.push({ x:el.x + 6, y:el.y, txt, color:e.color || ds.borderColor, align:'left', bold:e.bold });
    });
    items.filter(o => o.align === 'left').sort((a, b) => a.y - b.y).forEach((o, j, arr) => {
      if (j && o.y - arr[j - 1].y < 13) o.y = arr[j - 1].y + 13;
    });
    ctx.save(); ctx.textBaseline = 'middle';
    items.forEach(o => {
      ctx.font = `${o.bold ? '700' : '400'} 12px ${FUENTE}`;
      ctx.textAlign = o.align;
      const w = ctx.measureText(o.txt).width;
      const x0 = o.align === 'left' ? o.x - 2 : o.align === 'right' ? o.x - w - 2 : o.x - w / 2 - 2;
      ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.fillRect(x0, o.y - 7, w + 4, 14);
      ctx.fillStyle = o.color; ctx.fillText(o.txt, o.x, o.y);
    });
    ctx.restore();
  },
};
// Serie frenada (franja ⏸ del B2, D9): el eje sigue hasta hoy y se sombrea el tramo sin datos.
const tramoSinDatos = {
  id:'tramoSinDatos',
  beforeDatasetsDraw(chart, _a, opts) {
    if (!opts || !opts.activo) return;
    const d = chart.data.datasets[0].data, k = ultimoIdx(d);
    if (k < 0 || k >= d.length - 1) return;
    const a = chart.chartArea, x0 = chart.scales.x.getPixelForValue(k), { ctx } = chart;
    ctx.save();
    ctx.fillStyle = TEMA.franja_fondo; ctx.fillRect(x0, a.top, a.right - x0, a.bottom - a.top);
    ctx.fillStyle = TEMA.texto_3; ctx.font = `11px ${FUENTE}`; ctx.textAlign = 'center';
    ctx.fillText('sin datos', (x0 + a.right) / 2, a.top + 10);
    ctx.restore();
  },
};
// Línea del cero, fina y oscura, en todo gráfico con negativos.
const lineaCero = {
  id:'lineaCero',
  beforeDatasetsDraw(chart) {
    const y = chart.scales.y; if (!y || y.type === 'logarithmic' || !(y.min < 0 && y.max > 0)) return;
    const p = y.getPixelForValue(0), a = chart.chartArea, { ctx } = chart;
    ctx.save(); ctx.strokeStyle = TEMA.texto_2; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(a.left, p); ctx.lineTo(a.right, p); ctx.stroke(); ctx.restore();
  },
};
// Bloque 6.1 (ronda post-Twitter): líneas de gobierno, grises punteadas e iguales para todos. Sólo si el botón
// "Gobiernos" está prendido (chart.$gob) y la asunción cae dentro del rango visible: la línea va entre el último dato
// anterior a la asunción y el primero desde ella. Mejoras de Norberto (Bloque 1.3): rótulos HORIZONTALES arriba, a la
// derecha de su línea, en hasta 3 renglones para que no se pisen (el rótulo que no entra en ninguno no se escribe; la
// línea sí), más el gobierno en curso al principio del rango, en el borde izquierdo. En el gráfico va la forma
// corta (g.corto, "Gob. de facto"); el detalle, en la nota.
const lineasGobierno = {
  id:'lineasGobierno',
  afterDatasetsDraw(chart) {
    const s = chart.$serie;
    if (!chart.$gob || !s || !s.full_dates || !s.full_x) return;
    const x = chart.scales.x, a = chart.chartArea, { ctx } = chart, en = window.LANG === 'en';
    const alto = CELULAR ? 14 : 13, renglones = CELULAR ? 2 : 3, fin = new Array(renglones).fill(-Infinity);
    ctx.save();
    ctx.font = `11px ${FUENTE}`; ctx.textBaseline = 'top';
    const rotulo = (txt, x0, r) => {
      const w = ctx.measureText(txt).width, y0 = a.top + 2 + r * alto;
      ctx.fillStyle = 'rgba(255,255,255,.88)'; ctx.fillRect(x0 - 2, y0 - 1, w + 4, alto - 1);   // legible sobre la serie
      ctx.fillStyle = TEMA.texto_2; ctx.fillText(txt, x0, y0);
      fin[r] = x0 + w;
    };
    // el gobierno en curso al principio del rango visible, en el borde izquierdo (sin línea)
    const k0 = s.full_x.indexOf(chart.data.labels[0]);
    const d0 = k0 >= 0 ? s.full_dates[k0].slice(0, 10) : null;
    const previo = d0 ? GOBIERNOS.filter(g => g.fecha <= d0).pop() : null;
    if (previo) rotulo(en ? (previo.corto_en || previo.en) : (previo.corto || previo.es), a.left + 3, 0);
    // primer punto VISIBLE desde la asunción (con el eje submuestreado, el día exacto puede no estar dibujado)
    const kDe = new Map(s.full_x.map((l, k) => [l, k]));
    const fechaDe = (l) => { const k = kDe.get(l); return k === undefined ? null : s.full_dates[k].slice(0, 10); };
    GOBIERNOS.forEach(g => {
      if (s.full_dates[0].slice(0, 10) >= g.fecha) return;
      const j = chart.data.labels.findIndex(l => { const f = fechaDe(l); return f !== null && f >= g.fecha; });
      if (j <= 0) return;
      const px = Math.round((x.getPixelForValue(j - 1) + x.getPixelForValue(j)) / 2) + .5;
      ctx.strokeStyle = TEMA.texto_3; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
      ctx.setLineDash([]);
      const txt = en ? (g.corto_en || g.en) : (g.corto || g.es), w = ctx.measureText(txt).width;
      // a la derecha de la línea; si no entra antes del borde, a la izquierda
      const x0 = px + 3 + w <= a.right ? px + 3 : px - 3 - w;
      if (x0 < a.left) return;
      const r = fin.findIndex(f => x0 >= f + 6);
      if (r >= 0) rotulo(txt, x0, r);
    });
    ctx.restore();
  },
};
Chart.register(etiquetasDirectas, tramoSinDatos, lineaCero, lineasGobierno);

// Leyenda en prosa (C1): muestras con el color real de cada serie, sobre el gráfico.
function escribirLeyenda(i, items, extra) {
  const el = document.querySelector(`.cdesc[data-idx='${i}']`); if (!el) return;
  const partes = items.filter(it => it.label).map(it => {
    const sw = it.linea
      ? `<span class="sw sw-l" style="border-top:${it.ancho || 2}px ${it.dash ? 'dashed' : 'solid'} ${it.color}"></span>`
      : `<span class="sw" style="background:${it.color}"></span>`;
    return `<span class="ley">${sw}${it.label}</span>`;
  });
  if (extra) partes.push(`<span class="ley-x">${extra}</span>`);
  el.innerHTML = partes.join('');
}

// 'eventos' (opcional): [{fecha:"dd/mm/yy", texto:"..."}, ...] -- anotaciones de eventos puntuales
// dibujadas por eventosPlugin; el texto sale en el tooltip normal (afterBody).
function eventoTooltip(eventos) {
  return (items) => {
    if (!eventos || !eventos.length || !items.length) return [];
    const ev = eventos.find(e => e.fecha === items[0].label);
    return ev ? [`▾ ${ev.texto}`] : [];
  };
}

function eventosPlugin(eventos) {
  return {
    id:'eventosPolitica',
    afterDatasetsDraw(chart) {
      if (!eventos || !eventos.length) return;
      const { ctx, chartArea, scales } = chart;
      eventos.forEach(ev => {
        const i = chart.data.labels.indexOf(ev.fecha);
        if (i === -1) return;
        const x = scales.x.getPixelForValue(i);
        ctx.save(); ctx.strokeStyle = TEMA.texto_2; ctx.setLineDash([4, 3]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(x, chartArea.top); ctx.lineTo(x, chartArea.bottom); ctx.stroke();
        ctx.setLineDash([]); ctx.fillStyle = TEMA.texto_2; ctx.font = `10px ${FUENTE}`; ctx.textAlign = 'center';
        ctx.fillText('▾', x, chartArea.top - 1); ctx.restore();
      });
    }
  };
}

function calcFechaCorte(rango) {
  const hoy = new Date();
  const hace = (meses) => new Date(hoy.getFullYear(), hoy.getMonth() - meses, hoy.getDate()).toISOString().split('T')[0];
  switch(rango) {
    case '6m': return hace(6);
    case '1a': return hace(12);
    case '5a': return hace(60);
    case 'todo': return '1900-01-01';
    default: return null;
  }
}

// Densidad pareja en el eje categórico: si el rango toma el tramo viejo submuestreado (paso_viejo, Python), el
// reciente va con el mismo paso, contado desde el último dato (que queda siempre). Sin esto, en Máx 20 años de
// una diaria ocupaban la mitad del ancho y los 2 últimos la otra mitad.
function parejo(s, indices) {
  if (!s.paso_viejo || !indices.length || s.full_dates[indices[0]] >= s.corte_reciente) return indices;
  const viejos = indices.filter(i => s.full_dates[i] < s.corte_reciente);
  const nuevos = indices.filter(i => s.full_dates[i] >= s.corte_reciente);
  return viejos.concat(nuevos.filter((_, k) => (nuevos.length - 1 - k) % s.paso_viejo === 0));
}

function filtrarDatos(s, rango) {
  if (s.kind === 'overlay' || s.kind === 'incidencia') {
    if (rango === 'default') {
      return { x: s.x, datasets: s.datasets.map(d => ({ label: d.label, y: d.y })) };
    }
    const fechaCorte = calcFechaCorte(rango);
    const indices = s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0);
    if (indices.length === 0) {
      return { x: s.x, datasets: s.datasets.map(d => ({ label: d.label, y: d.y })) };
    }
    return {
      x: indices.map(i => s.full_x[i]),
      datasets: s.datasets.map(d => ({ label: d.label, y: indices.map(i => d.full_y[i]) }))
    };
  }
  if (s.kind === 'espejo') {
    if (rango === 'default') {
      return { x: s.x, expo: s.expo, impo: s.impo, saldo: s.saldo };
    }
    const fechaCorte = calcFechaCorte(rango);
    const indices = s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0);
    if (indices.length === 0) {
      return { x: s.x, expo: s.expo, impo: s.impo, saldo: s.saldo };
    }
    return {
      x: indices.map(i => s.full_x[i]),
      expo: indices.map(i => s.full_expo[i]),
      impo: indices.map(i => s.full_impo[i]),
      saldo: indices.map(i => s.full_saldo[i]),
    };
  }
  if (s.kind === 'combo_bl') {
    if (rango === 'default') {
      return { x: s.x, barras: s.barras.map(b => ({ label: b.label, y: b.y })), linea: s.linea };
    }
    const fechaCorte = calcFechaCorte(rango);
    const indices = s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0);
    if (indices.length === 0) {
      return { x: s.x, barras: s.barras.map(b => ({ label: b.label, y: b.y })), linea: s.linea };
    }
    return {
      x: indices.map(i => s.full_x[i]),
      barras: s.barras.map(b => ({ label: b.label, y: indices.map(i => b.full_y[i]) })),
      linea: indices.map(i => s.full_linea[i]),
    };
  }
  if (s.kind === 'combo_2lineas' || s.kind === 'combo_rezago') {
    if (rango === 'default') {
      return { x: s.x, izq: s.izq, der: s.der };
    }
    const fechaCorte = calcFechaCorte(rango);
    const indices = s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0);
    if (indices.length === 0) {
      return { x: s.x, izq: s.izq, der: s.der };
    }
    return {
      x: indices.map(i => s.full_x[i]),
      izq: indices.map(i => s.full_izq[i]),
      der: indices.map(i => s.full_der[i]),
    };
  }
  if (s.kind === 'combo_evento') {
    if (rango === 'default') {
      return { x: s.x, barra: s.barra, evento: s.evento };
    }
    const fechaCorte = calcFechaCorte(rango);
    const indices = s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0);
    if (indices.length === 0) {
      return { x: s.x, barra: s.barra, evento: s.evento };
    }
    return {
      x: indices.map(i => s.full_x[i]),
      barra: indices.map(i => s.full_barra[i]),
      evento: indices.map(i => s.full_evento[i]),
    };
  }
  if (rango === 'default') {
    return { x: s.x, y: s.y, flujo: s.flujo };
  }
  const fechaCorte = calcFechaCorte(rango);
  const indices = parejo(s, s.full_dates.map((d, i) => d >= fechaCorte ? i : -1).filter(i => i >= 0));
  if (indices.length === 0) {
    return { x: s.x, y: s.y, flujo: s.flujo };
  }
  return {
    x: indices.map(i => s.full_x[i]),
    y: indices.map(i => s.full_y[i]),
    flujo: s.full_flujo ? indices.map(i => s.full_flujo[i]) : undefined
  };
}

// Percentil con interpolación lineal (mismo método que pandas .quantile() por defecto),
// para que el eje calculado en el navegador para un rango "Personalizado" arbitrario sea
// consistente con el que ya viene precalculado en Python para Default/1A/5A/2008/Todo.
function percentil(arr, p) {
  if (!arr.length) return null;
  const orden = [...arr].sort((a, b) => a - b);
  const idx = p * (orden.length - 1);
  const lo = Math.floor(idx), hi = Math.ceil(idx);
  if (lo === hi) return orden[lo];
  return orden[lo] + (orden[hi] - orden[lo]) * (idx - lo);
}

// Recalcula el eje (percentil 95 + atípicos) de incidencia_stack para un rango de fechas
// arbitrario (ver Punto 6): mismo mecanismo que _serie_incidencia en Python, pero aplicado a
// los índices que caen dentro del rango "Personalizado" que eligió el usuario, ya que ese rango
// no es uno de los 5 precalculados server-side.
function calcularEjeIncidencia(s, indices) {
  const MARGEN = 1.15;
  const totales = indices.map(i => {
    let pos = 0, neg = 0;
    s.datasets.forEach(d => { const v = d.full_y[i]; if (v > 0) pos += v; else if (v < 0) neg += v; });
    return [pos, neg];
  });
  const positivos = totales.filter(([p]) => p > 0).map(([p]) => p);
  const negativos = totales.filter(([, n]) => n < 0).map(([, n]) => Math.abs(n));
  const yMax = positivos.length ? Math.round(percentil(positivos, 0.95) * MARGEN * 100) / 100 : undefined;
  const yMin = negativos.length ? Math.round(-percentil(negativos, 0.95) * MARGEN * 100) / 100 : undefined;
  const atipicos = {};
  indices.forEach((i, k) => {
    const [pos, neg] = totales[k];
    if ((yMax !== undefined && pos > yMax) || (yMin !== undefined && neg < yMin)) {
      atipicos[s.full_x[i]] = Math.round((pos + neg) * 100) / 100;
    }
  });
  return { y_max: yMax, y_min: yMin, atipicos };
}

// Filtro de rango personalizado (Punto 6): reutiliza los mismos arrays full_* que ya alimentan
// filtrarDatos(), sólo cambia el criterio de selección de índices (desde/hasta elegidos por el
// usuario en vez de uno de los 5 rangos fijos).
function filtrarDatosPersonalizado(s, desde, hasta) {
  const hastaCmp = hasta + 'T23:59:59';
  const indices = parejo(s, s.full_dates.map((d, i) => (d >= desde && d <= hastaCmp) ? i : -1).filter(i => i >= 0));
  if (s.kind === 'overlay' || s.kind === 'incidencia') {
    const resultado = { x: indices.map(i => s.full_x[i]), datasets: s.datasets.map(d => ({ label: d.label, y: indices.map(i => d.full_y[i]) })) };
    if (s.kind === 'incidencia') resultado.eje = calcularEjeIncidencia(s, indices);
    return resultado;
  }
  if (s.kind === 'espejo') {
    return {
      x: indices.map(i => s.full_x[i]),
      expo: indices.map(i => s.full_expo[i]),
      impo: indices.map(i => s.full_impo[i]),
      saldo: indices.map(i => s.full_saldo[i]),
    };
  }
  if (s.kind === 'combo_bl') {
    return {
      x: indices.map(i => s.full_x[i]),
      barras: s.barras.map(b => ({ label: b.label, y: indices.map(i => b.full_y[i]) })),
      linea: indices.map(i => s.full_linea[i]),
    };
  }
  if (s.kind === 'combo_2lineas' || s.kind === 'combo_rezago') {
    return {
      x: indices.map(i => s.full_x[i]),
      izq: indices.map(i => s.full_izq[i]),
      der: indices.map(i => s.full_der[i]),
    };
  }
  if (s.kind === 'combo_evento') {
    return {
      x: indices.map(i => s.full_x[i]),
      barra: indices.map(i => s.full_barra[i]),
      evento: indices.map(i => s.full_evento[i]),
    };
  }
  return {
    x: indices.map(i => s.full_x[i]),
    y: indices.map(i => s.full_y[i]),
    flujo: s.full_flujo ? indices.map(i => s.full_flujo[i]) : undefined
  };
}

const tooltipU = (unidad) => (c) => ` ${c.dataset.label ? c.dataset.label + ': ' : ''}${c.parsed.y == null ? 's/d' : fmtU(c.parsed.y, unidad)} ${unidad || ''}`;

const baseOpts = (s) => ({
  plugins:{ tramoSinDatos:{ activo: !!s.frenada },
    tooltip:{ callbacks:{ label: tooltipU(s.unidad), afterBody: eventoTooltip(s.eventos) } } },
  scales:{ x: ejeX(s.x && s.x.length < 30 && !s.full_dates ? { ticks:{ maxRotation:0, autoSkip:true } } : undefined),
           y: s.kind === 'bar' ? { display:false, grace:'8%' } : ejeY() },
});

const espejoOpts = (unidad) => ({
  plugins:{ tooltip:{ callbacks:{ label:(c) => {
      const v = c.dataset.type === 'line' ? c.parsed.y : Math.abs(c.parsed.y);
      return ` ${c.dataset.label}: ${v == null ? 's/d' : fmtU(v, unidad)} ${unidad}`;
    } } } },
  scales:{ x: ejeX({ stacked:true }), y: ejeY({ stacked:true, ticks:{ padding:6, maxTicksLimit:5, callback:(v) => Math.abs(v).toLocaleString(window.LOC || 'es-AR') } }) },
});

const overlayOpts = (s) => ({
  // spanGaps: series superpuestas de frecuencias distintas (ej. trimestral + diaria) dejan huecos (null)
  // en el eje compartido; sin esto la de menor frecuencia no se dibuja como línea.
  spanGaps: true,
  plugins:{ tooltip:{ callbacks:{ label:(c) => tooltipU(s.unidad)(c) + (c.dataset.estimado && c.dataset.estimado.has(c.label) ? ' ' + tx('(estimación propia)') : ''),
      afterBody:(items) => (s.cruce && items.length && items[0].label === s.cruce.fecha) ? [`◆ ${s.cruce.texto}`] : [] } } },
  scales:{ x: ejeX(), y: ejeY({ type: s.escala_log ? 'logarithmic' : 'linear' }) },
  elements:{ point:{ radius: s.radio_punto || 0 } },
});

// Barras AGRUPADAS (no apiladas): cada bono amortiza en % de SU PROPIO valor nominal.
const muroOpts = (unidad) => ({
  plugins:{ tooltip:{ callbacks:{ label: tooltipU(unidad) } } },
  scales:{ x:{ grid:{ display:false } }, y: ejeY() },
});

// Marca vertical de "cambio de liderazgo" en un overlay (ver 'cruce' en _serie_overlay).
function cruceOverlayPlugin(cruce) {
  return {
    id:'cruceOverlay',
    afterDatasetsDraw(chart) {
      if (!cruce) return;
      const i = chart.data.labels.indexOf(cruce.fecha);
      if (i === -1) return;
      const { ctx, chartArea, scales } = chart;
      const x = scales.x.getPixelForValue(i);
      ctx.save(); ctx.strokeStyle = TEMA.texto_2; ctx.setLineDash([4, 3]); ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(x, chartArea.top); ctx.lineTo(x, chartArea.bottom); ctx.stroke();
      ctx.setLineDash([]); ctx.fillStyle = TEMA.texto_2; ctx.font = `bold 11px ${FUENTE}`; ctx.textAlign = 'center';
      ctx.fillText('◆', x, chartArea.top - 2); ctx.restore();
    }
  };
}

const comboOpts = (unidad, unidadLinea, tituloBarras) => ({
  plugins:{ tooltip:{ callbacks:{ label:(c) => { const u = c.dataset.yAxisID === 'y1' ? (unidadLinea || unidad) : unidad;
      return ` ${c.dataset.label}: ${c.parsed.y == null ? 's/d' : fmtU(c.parsed.y, u)} ${u}`; } } } },
  scales:{ x: ejeX(), y: ejeY({ position:'left', title: tituloEje(tituloBarras || 'Var. mensual') }),
           y1: ejeY({ position:'right', grid:{ display:false }, title: tituloEje('Stock') }) },
});

// Combo genérico de 1-2 barras + 1 línea (ver _serie_combo_barras_linea en Python).
const comboBLOpts = (unidadBarras, unidadLinea, mismoEje) => ({
  plugins:{ tooltip:{ callbacks:{ label:(c) => { const u = c.dataset.yAxisID === 'y1' ? unidadLinea : unidadBarras;
      return ` ${c.dataset.label}: ${c.parsed.y == null ? 's/d' : fmtU(c.parsed.y, u)} ${u}`; } } } },
  scales:{ x: ejeX(), y: ejeY({ position:'left', title: tituloEje(unidadBarras) }),
           ...(mismoEje ? {} : { y1: ejeY({ position:'right', grid:{ display:false }, title: tituloEje(unidadLinea) }) }) },
});

// Alinea el cero de los ejes 'y' e 'y1' del gráfico de eventos (decisión de Pedro): ver _planCero.
const N_INTERVALOS_CERO = 6;
function _pasoRedondo(x) {
  const p = Math.pow(10, Math.floor(Math.log10(x)));
  const m = x / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}
function _planCero(chart) {
  const rangos = { y: { min: 0, max: 0 }, y1: { min: 0, max: 0 } };  // el 0 siempre entra
  chart.data.datasets.forEach(d => {
    const r = rangos[d.yAxisID || 'y'];
    if (!r || chart.getDatasetMeta(chart.data.datasets.indexOf(d)).hidden) return;
    (d.data || []).forEach(v => { if (v != null && isFinite(v)) { r.min = Math.min(r.min, v); r.max = Math.max(r.max, v); } });
  });
  const N = N_INTERVALOS_CERO;
  let mejor = null;
  for (let k = 0; k <= N; k++) {  // k = cantidad de intervalos debajo del cero
    let costo = 0, pasos = {}, posible = true;
    for (const [id, r] of Object.entries(rangos)) {
      if (r.max === r.min) { pasos[id] = null; continue; }  // eje sin rango: se resuelve abajo
      const abajo = r.min < 0 ? (k ? -r.min / k : Infinity) : 0;
      const arriba = r.max > 0 ? (k < N ? r.max / (N - k) : Infinity) : 0;
      const necesario = Math.max(abajo, arriba);
      if (!isFinite(necesario)) { posible = false; break; }
      pasos[id] = _pasoRedondo(necesario);
      costo += N * pasos[id] / (r.max - r.min);  // 1 = sin desperdicio
    }
    if (posible && (!mejor || costo < mejor.costo)) mejor = { k, pasos, costo };
  }
  if (!mejor) return null;
  // Eje sin rango (todo en 0): toma el paso del otro eje en vez de una escala 0..N inventada
  // (en este gráfico los dos ejes están en la misma unidad); 1 si ninguno tiene rango.
  const otroPaso = Object.values(mejor.pasos).find(p => p !== null) || 1;
  for (const id of Object.keys(mejor.pasos)) if (mejor.pasos[id] === null) mejor.pasos[id] = otroPaso;
  return { k: mejor.k, N, pasos: mejor.pasos };
}
function alinearCeroLimites(scale) {
  const plan = _planCero(scale.chart);
  if (!plan) return;
  const paso = plan.pasos[scale.id];
  scale.min = -plan.k * paso || 0;  // "|| 0": evita un -0 en el eje
  scale.max = (plan.N - plan.k) * paso;
}
function alinearCeroTicks(scale) {
  const plan = _planCero(scale.chart);
  if (!plan) return;
  const paso = plan.pasos[scale.id];
  scale.ticks = Array.from({ length: plan.N + 1 }, (_, i) => ({ value: (i - plan.k) * paso || 0 }));
}

const comboEventoOpts = (unidadBarra, unidadEvento) => ({
  plugins:{ tooltip:{ callbacks:{ label:(c) => {
      if (c.parsed.y == null) return null;
      const u = c.dataset.yAxisID === 'y1' ? unidadEvento : unidadBarra;
      return ` ${c.dataset.label}: ${fmtU(c.parsed.y, u)} ${u}`;
    } } } },
  scales:{ x: ejeX(),
           y:{ position:'left', afterDataLimits: alinearCeroLimites, afterBuildTicks: alinearCeroTicks, grid:{ color:GRILLA, drawTicks:false }, title: tituloEje(unidadBarra) },
           y1:{ position:'right', afterDataLimits: alinearCeroLimites, afterBuildTicks: alinearCeroTicks, grid:{ display:false }, title: tituloEje(unidadEvento) } },
});

// Combo de DOS líneas en dos ejes (ver _serie_combo_2lineas en Python).
const combo2LOpts = (unidadIzq, unidadDer) => ({
  plugins:{ tooltip:{ callbacks:{ label:(c) => { const u = c.dataset.yAxisID === 'y1' ? unidadDer : unidadIzq;
      return ` ${c.dataset.label}: ${c.parsed.y == null ? 's/d' : fmtU(c.parsed.y, u)} ${u}`; } } } },
  scales:{ x: ejeX(), y: ejeY({ position:'left', title: tituloEje(unidadIzq) }),
           y1: ejeY({ position:'right', grid:{ display:false }, title: tituloEje(unidadDer) }) },
});

const incidenciaOpts = (unidad, yMax, yMin) => ({
  plugins:{ tooltip:{ callbacks:{
      label:(c) => ` ${c.dataset.label}: ${c.parsed.y == null ? 's/d' : fmtN(c.parsed.y, 2)} pp`,
      afterBody:(items) => {
        if (!items.length) return [];
        const lineas = [];
        const atipicos = items[0].chart.$atipicos;
        const total = atipicos ? atipicos[items[0].label] : undefined;
        if (total !== undefined) {
          lineas.push(`⚠ Valor atípico, fuera de escala del gráfico — total real: ${total > 0 ? '+' : ''}${fmtN(total, 2)} pp`);
        }
        // Detalle de "Resto": qué divisiones lo componen y cuánto aportó cada una ESE mes.
        const restoDetalle = items[0].chart.$restoDetalle;
        const detalle = restoDetalle ? restoDetalle[items[0].label] : null;
        if (detalle && detalle.length) {
          lineas.push('Detalle de "Resto":');
          detalle.forEach(d => lineas.push(`  ${d.nombre}: ${d.valor > 0 ? '+' : ''}${fmtN(d.valor, 2)} pp`));
        }
        return lineas;
      } } } },
  scales:{ x: ejeX({ stacked:true }), y: ejeY({ stacked:true, max: yMax ?? undefined, min: yMin ?? undefined }) },
});

// Marca los meses "atípicos" (fuera del rango normal del eje) con un ⚠ arriba o abajo de la barra recortada.
const atipicosIncidenciaPlugin = {
  id:'atipicosIncidencia',
  afterDatasetsDraw(chart) {
    const atipicos = chart.$atipicos;
    if (!atipicos || !Object.keys(atipicos).length) return;
    const { ctx, chartArea, scales } = chart;
    ctx.save(); ctx.font = `bold 12px ${FUENTE}`; ctx.fillStyle = TEMA.texto_2; ctx.textAlign = 'center';
    chart.data.labels.forEach((label, i) => {
      if (atipicos[label] === undefined) return;
      const x = scales.x.getPixelForValue(i);
      ctx.fillText('⚠', x, atipicos[label] >= 0 ? chartArea.top - 2 : chartArea.bottom + 16);
    });
    ctx.restore();
  }
};

// "Actividad por sector": una columna por sector, ordenadas por la variación de actividad, con burbuja
// de % del empleo en la punta (radio ~ raíz del %, para que el ÁREA sea proporcional al peso).
const sectorBarOpts = (empleoPct) => ({
  layout:{ padding:{ top:18 } },
  plugins:{ tooltip:{ callbacks:{
      label:(c) => [`Actividad (EMAE, i.a.): ${c.parsed.y > 0 ? '+' : ''}${fmtN(c.parsed.y, 1)}%`,
                    `% del empleo total: ${fmtN(empleoPct[c.dataIndex], 1)}%`] } } },
  scales:{ x:{ grid:{ display:false }, ticks:{ font:{ size:9 }, maxRotation:60, minRotation:60 } },
           y: ejeY({ title: tituloEje('Variación % interanual de actividad (EMAE)') }) },
});
function burbujaSectorPlugin(empleoPct) {
  return {
    id:'burbujaSector',
    afterDatasetsDraw(chart) {
      const meta = chart.getDatasetMeta(0), { ctx } = chart;
      ctx.save();
      meta.data.forEach((bar, i) => {
        const r = Math.max(3, Math.sqrt(empleoPct[i] || 0) * 6);
        ctx.beginPath(); ctx.arc(bar.x, bar.y, r, 0, Math.PI * 2);
        ctx.fillStyle = alfa(TEMA.principal_1, .55); ctx.strokeStyle = TEMA.principal_1; ctx.lineWidth = 1;
        ctx.fill(); ctx.stroke();
      });
      ctx.restore();
    }
  };
}

const NEG_TXT = `Valores negativos en ${COLOR_NEG}.`;
SERIES.forEach(s => {
  const el = document.getElementById('ch' + s.i);
  if (!el) return;
  const ctx = el.getContext('2d');
  let ley = [], extra = '';
  if (s.kind === 'combo') {
    charts[s.i] = new Chart(ctx, { data:{ labels:s.x, datasets:[
        { type:'bar', label: s.label_barras || 'Variación mensual', data:s.flujo, backgroundColor: colorSigno(TEMA.principal_3, TEMA.negativo), yAxisID:'y', order:1 },
        { type:'line', label:'Stock', data:s.y, borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, yAxisID:'y1', order:0,
          etiqueta:{ u:s.unidad_linea || s.unidad, arriba:-12, bold:true } }
      ]}, options: comboOpts(s.unidad, s.unidad_linea, s.titulo_barras) });
    ley = [{ label:'Stock (eje derecho)', color:TEMA.principal_1, linea:true },
           { label: (s.label_barras ? s.label_barras.toLowerCase() + ', ' + s.unidad : 'variación mensual') + ' (eje izquierdo)', color:TEMA.principal_3 }];
    if (tieneNeg(s.full_flujo || s.flujo)) extra = s.label_barras ? `Ventas netas (negativos) en ${COLOR_NEG}.` : `Caídas en ${COLOR_NEG}.`;
  } else if (s.kind === 'overlay') {
    const n = s.datasets.filter(d => !d.banda).length;
    let nb = 0;
    // Con un tramo de estimación propia, el punteado significa sólo eso; `contexto_visible`: muchas líneas comparables
    const claro = s.estimado_i != null || s.contexto_visible;
    const colOv = (r) => claro && r === 3 ? alfa(TEMA.texto_3, .6) : NIVEL[r], trazoOv = (r) => claro ? [] : TRAZO[r];
    const dss = s.datasets.map((d, i) => {
      if (d.banda) return { label:d.label, data:d.y, borderWidth:0, borderColor:'rgba(0,0,0,0)', pointRadius:0,
        pointHoverRadius:0, backgroundColor:alfa(TEMA.principal_3, .22), fill: nb++ === 0 ? false : '-1', order:9 };
      const r = nivel(i, n), col = NIVEL[r];
      if (s.barras) {
        const neg = r === 0 ? TEMA.negativo : alfa(TEMA.negativo, .5);
        return { label:d.label, data:d.y, backgroundColor: colorSigno(col, neg), order:r };
      }
      return { label:d.leyenda || d.label, data:d.y, borderColor:colOv(r), backgroundColor:colOv(r), borderWidth:ANCHO[r], borderDash:trazoOv(r), order:r,
               etiqueta:{ texto: d.etq || ETIQUETAS[d.label] || (d.label.length <= 16 ? d.label : ''), u:s.unidad, bold: r === 0,
                          color: r === 3 ? TEMA.texto_3 : r === 2 ? TEMA.principal_2 : col } };   // principal_3 no llega a 4,5:1 como texto
    });
    if (s.estimado_i != null) {   // tramo de estimación propia: punteado, y dicho en el tooltip
      const est = new Set(s.full_x.slice(s.estimado_i));
      dss.forEach((d, i) => { if (!s.datasets[i].estimada) return;
        d.estimado = est;
        d.segment = { borderDash: (c) => est.has(c.chart.data.labels[c.p1DataIndex]) ? [4, 3] : undefined }; });
      extra = 'Línea punteada: estimación propia.';
    }
    charts[s.i] = new Chart(ctx, { type: s.barras ? 'bar' : 'line', data:{ labels:s.x, datasets:dss },
      options: overlayOpts(s), plugins: s.cruce ? [cruceOverlayPlugin(s.cruce)] : [] });
    ley = s.datasets.filter(d => !d.banda).map((d, i) => { const r = nivel(i, n);
      return { label:d.leyenda || d.label, color:colOv(r), linea:!s.barras, ancho:ANCHO[r], dash:trazoOv(r).length > 0 }; }).reverse();
    if (s.banda_texto && s.datasets.some(d => d.banda)) extra = (extra ? extra + ' ' : '') + s.banda_texto;
    if (s.barras && s.datasets.some(d => tieneNeg(d.full_y || d.y))) extra = NEG_TXT;
    if (s.cruce) extra = (extra ? extra + ' ' : '') + '◆ marca el cambio de liderazgo.';
  } else if (s.kind === 'incidencia') {
    const dss = s.datasets.map((d, i) => {
      const r = d.label.startsWith('Resto') ? 3 : Math.min(i, 2);
      return { label:d.label, data:d.y, backgroundColor: s.color_por_serie ? colorPila(i, s.datasets.length) : colorSigno(NIVEL[r], TEMA.negativo), stack:'incidencia' };
    });
    charts[s.i] = new Chart(ctx, { type:'bar', data:{ labels:s.x, datasets:dss },
      options: incidenciaOpts(s.unidad, s.y_max, s.y_min), plugins:[atipicosIncidenciaPlugin] });
    charts[s.i].$atipicos = s.atipicos;
    charts[s.i].$restoDetalle = s.resto_detalle;
    ley = s.datasets.map((d, i) => ({ label:d.label, color: s.color_por_serie ? colorPila(i, s.datasets.length) : NIVEL[d.label.startsWith('Resto') ? 3 : Math.min(i, 2)] }));
    extra = s.color_por_serie ? '' : `Aportes negativos en ${COLOR_NEG}.`;
  } else if (s.kind === 'espejo') {
    charts[s.i] = new Chart(ctx, { data:{ labels:s.x, datasets:[
        { type:'bar', label:'Exportaciones', data:s.expo, backgroundColor:TEMA.principal_3, stack:'comercio', order:2 },
        { type:'bar', label:'Importaciones', data:s.impo, backgroundColor:TEMA.principal_contexto, stack:'comercio', order:2 },
        { type:'line', label:'Saldo comercial', data:s.saldo, borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, borderWidth:2.25, order:1,
          segment:{ borderColor: g => (g.p0.parsed.y < 0 || g.p1.parsed.y < 0) ? TEMA.negativo : undefined },
          etiqueta:{ texto:'Saldo', u:s.unidad, bold:true } },
      ]}, options: espejoOpts(s.unidad) });
    ley = [{ label:'Exportaciones (arriba)', color:TEMA.principal_3 }, { label:'importaciones (abajo)', color:TEMA.principal_contexto },
           { label:'saldo', color:TEMA.principal_1, linea:true }];
    if (tieneNeg(s.full_saldo || s.saldo)) extra = `Saldo negativo en ${COLOR_NEG}.`;
  } else if (s.kind === 'bar') {
    const dest = s.destacar;
    const bg = (c) => {
      const k = (dest !== undefined && dest !== null) ? dest : ultimoIdx(c.chart.data.datasets[0].data);
      const ult = c.dataIndex === k;
      if (c.raw != null && c.raw < 0) return ult ? TEMA.negativo : alfa(TEMA.negativo, .45);
      return ult ? TEMA.principal_1 : TEMA.principal_contexto;
    };
    charts[s.i] = new Chart(ctx, { type:'bar',
      data:{ labels:s.x, datasets:[{ label:'', data:s.y, backgroundColor:bg, categoryPercentage:.85, barPercentage:.9,
                                     etiqueta:{ barra:true, idx:dest, u:s.unidad } }] },
      options: baseOpts(s) });
    extra = (dest !== undefined && dest !== null) ? 'En el color más oscuro, el contrato más cercano.' : 'En el color más oscuro, el último dato.';
    if (tieneNeg(s.full_y || s.y)) extra += ' ' + NEG_TXT;
  } else if (s.kind === 'bar_sectores') {
    charts[s.i] = new Chart(ctx, { type:'bar',
      data:{ labels:s.x, datasets:[{ label:'', data:s.y, backgroundColor: colorSigno(TEMA.principal_3, TEMA.negativo) }] },
      options: sectorBarOpts(s.empleo_pct), plugins:[burbujaSectorPlugin(s.empleo_pct)] });
    extra = `Barras: variación interanual de la actividad (caídas en ${COLOR_NEG}). Burbujas: peso de cada sector en el empleo.`;
  } else if (s.kind === 'combo_bl') {
    const nb = s.barras.length;
    const datasets = s.barras.map((b, i) => ({ type:'bar', label:b.label, data:b.y, yAxisID:'y', order:1,
        backgroundColor: nb === 1 ? colorSigno(TEMA.principal_3, TEMA.negativo) : (i === 0 ? TEMA.principal_3 : TEMA.principal_contexto) }));
    datasets.push({ type:'line', label:s.linea_label, data:s.linea, borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1,
        yAxisID: s.mismo_eje ? 'y' : 'y1', order:0, etiqueta:{ u:s.unidad_linea, arriba:-12, bold:true } });
    charts[s.i] = new Chart(ctx, { data:{ labels:s.x, datasets }, options: comboBLOpts(s.unidad_barras, s.unidad_linea, s.mismo_eje) });
    ley = s.barras.map((b, i) => ({ label: b.label + (i === nb - 1 && !s.mismo_eje ? ' (eje izquierdo)' : ''), color: nb === 1 || i === 0 ? TEMA.principal_3 : TEMA.principal_contexto }))
          .concat([{ label: s.linea_label + (s.mismo_eje ? '' : ' (eje derecho)'), color:TEMA.principal_1, linea:true }]);
    if (nb === 1 && tieneNeg(s.barras[0].full_y || s.barras[0].y)) extra = NEG_TXT;
  } else if (s.kind === 'combo_2lineas' || s.kind === 'combo_rezago') {
    const v0 = s.kind === 'combo_rezago' ? s.variantes[String(s.rezago_default)] : s;
    charts[s.i] = new Chart(ctx, { data:{ labels:v0.x, datasets:[
        { type:'line', label:s.label_izq, data:v0.izq, borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, borderWidth:2.5, yAxisID:'y',
          etiqueta:{ u:s.unidad_izq, arriba:-12, bold:true } },
        { type:'line', label:s.label_der, data:v0.der, borderColor:TEMA.principal_3, backgroundColor:TEMA.principal_3, borderWidth:1.75, borderDash:[5, 3], yAxisID:'y1',
          etiqueta:{ u:s.unidad_der, arriba:13, color:TEMA.principal_2 } },   // texto: principal_3 no llega a 4,5:1
      ]}, options: combo2LOpts(s.unidad_izq, s.unidad_der) });
    ley = [{ label: s.label_izq + ' (eje izquierdo)', color:TEMA.principal_1, linea:true, ancho:2.5 },
           { label: s.label_der + ' (eje derecho)', color:TEMA.principal_3, linea:true, dash:true }];
  } else if (s.kind === 'combo_evento') {
    charts[s.i] = new Chart(ctx, { data:{ labels:s.x, datasets:[
        { type:'bar', label:s.label_barra, data:s.barra, backgroundColor: colorSigno(TEMA.principal_3, TEMA.negativo), yAxisID:'y', order:1 },
        { type:'line', label:s.label_evento, data:s.evento, showLine:false, pointRadius:6, pointHoverRadius:8,
          pointBackgroundColor:TEMA.principal_1, pointBorderColor:'#fff', pointBorderWidth:1.5, yAxisID:'y1', order:0 },
      ]}, options: comboEventoOpts(s.unidad_barra, s.unidad_evento) });
    ley = [{ label: s.label_barra + ' (barras, eje izquierdo)', color:TEMA.principal_3 }, { label: s.label_evento + ' (puntos, eje derecho)', color:TEMA.principal_1 }];
    if (tieneNeg(s.full_barra || s.barra)) extra = NEG_TXT;
  } else if (s.kind === 'muro') {
    charts[s.i] = new Chart(ctx, { type:'bar', data:{ labels:s.x, datasets: s.datasets.map((d, i) => (
        { label:d.label, data:d.y, backgroundColor: NIVEL[Math.min(i, 3)] }
      )) }, options: muroOpts(s.unidad) });
    ley = s.datasets.map((d, i) => ({ label:d.label, color: NIVEL[Math.min(i, 3)] }));
  } else {
    charts[s.i] = new Chart(ctx, { type:'line',
      data:{ labels:s.x, datasets:[{ label:'', data:s.y, borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, fill:false,
                                     etiqueta:{ u:s.unidad, bold:true } }] },
      options: baseOpts(s), plugins: s.eventos ? [eventosPlugin(s.eventos)] : [] });
    if (s.eventos && s.eventos.length) extra = '▾ marca eventos (detalle en el tooltip).';
  }
  if (s.frenada) extra = (extra ? extra + ' ' : '') + 'El tramo sombreado no tiene datos de la fuente.';
  escribirLeyenda(s.i, ley, extra);
});
// En el celular la leyenda en prosa va debajo del gráfico (revisión mobile, 12/12/2026): arriba empujaba el gráfico
// fuera de la primera pantalla.
if (CELULAR) document.querySelectorAll('.cell > .cdesc').forEach(d => {
  const b = d.nextElementSibling; if (b && b.classList.contains('cbox')) b.after(d);
});

// Redibuja un chart ya creado con los datos ya filtrados (por un botón de rango fijo o por
// el rango "Personalizado"). Los colores son funciones del valor (tema), no hace falta recolorear.
function aplicarFiltro(idx, serie, rango, datFiltrados) {
  charts[idx].data.labels = datFiltrados.x;
  if (serie.kind === 'combo') {
    charts[idx].data.datasets[0].data = datFiltrados.flujo;
    charts[idx].data.datasets[1].data = datFiltrados.y;
  } else if (serie.kind === 'overlay' || serie.kind === 'incidencia') {
    datFiltrados.datasets.forEach((d, i) => { charts[idx].data.datasets[i].data = d.y; });
    if (serie.kind === 'incidencia') {
      // Rangos fijos usan el eje precalculado en Python (serie.ejes); "Personalizado" trae el
      // suyo ya calculado en JS (ver calcularEjeIncidencia) dentro de datFiltrados.eje.
      const eje = (serie.ejes && serie.ejes[rango]) || datFiltrados.eje;
      if (eje) {
        charts[idx].options.scales.y.max = eje.y_max ?? undefined;
        charts[idx].options.scales.y.min = eje.y_min ?? undefined;
        charts[idx].$atipicos = eje.atipicos;
      }
    }
  } else if (serie.kind === 'espejo') {
    charts[idx].data.datasets[0].data = datFiltrados.expo;
    charts[idx].data.datasets[1].data = datFiltrados.impo;
    charts[idx].data.datasets[2].data = datFiltrados.saldo;
  } else if (serie.kind === 'combo_bl') {
    datFiltrados.barras.forEach((b, i) => { charts[idx].data.datasets[i].data = b.y; });
    charts[idx].data.datasets[datFiltrados.barras.length].data = datFiltrados.linea;
  } else if (serie.kind === 'combo_2lineas' || serie.kind === 'combo_rezago') {
    charts[idx].data.datasets[0].data = datFiltrados.izq;
    charts[idx].data.datasets[1].data = datFiltrados.der;
  } else if (serie.kind === 'combo_evento') {
    charts[idx].data.datasets[0].data = datFiltrados.barra;
    charts[idx].data.datasets[1].data = datFiltrados.evento;
  } else {
    charts[idx].data.datasets[0].data = datFiltrados.y;
  }
  // 5A y Máx en escala logarítmica para las nominales en pesos (escala_larga en Python), con rótulo visible.
  if (serie.escala_larga === 'log') {
    const forz = ESCALA_FORZADA[idx];
    const log = forz ? forz === 'logarithmic' : (rango === '5a' || rango === 'todo');
    charts[idx].options.scales.y.type = log ? 'logarithmic' : 'linear';
    const rot = document.querySelector(`.escala-log[data-idx='${idx}']`); if (rot) rot.hidden = !log;
  }
  charts[idx].update('none');
}

// Selector de escala de la página de serie (Bloque 2.5): fija la escala y vuelve a aplicar el rango activo.
document.querySelectorAll('.escala-sel .filtro[data-escala]').forEach(btn => {
  btn.addEventListener('click', function() {
    const cont = this.closest('.escala-sel'), idx = parseInt(cont.dataset.idx);
    if (!charts[idx]) return;
    cont.querySelectorAll('.filtro').forEach(b => b.classList.remove('active'));
    this.classList.add('active');
    if (this.dataset.escala) ESCALA_FORZADA[idx] = this.dataset.escala; else delete ESCALA_FORZADA[idx];
    const act = document.querySelector(`.filtros[data-idx='${idx}'] .filtro[data-rango].active`);
    const rango = act ? act.dataset.rango : 'default';
    const log = ESCALA_FORZADA[idx] ? ESCALA_FORZADA[idx] === 'logarithmic' : (rango === '5a' || rango === 'todo');
    charts[idx].options.scales.y.type = log ? 'logarithmic' : 'linear';
    const rot = document.querySelector(`.escala-log[data-idx='${idx}']`); if (rot) rot.hidden = !log;
    charts[idx].update('none');
  });
});

// Event listeners para botones de filtro (rango de fecha). Selector acotado a
// '.filtro[data-rango]' (no todo '.filtro') por si en el futuro se reusa la misma
// clase visual con otro atributo data-* para un mecanismo distinto.
document.querySelectorAll('.filtro[data-rango]').forEach(btn => {
  btn.addEventListener('click', function() {
    const filtrosContainer = this.closest('.filtros');
    const idx = parseInt(filtrosContainer.dataset.idx);
    const rango = this.dataset.rango;
    const serie = SERIE_POR_I[idx];
    if (!serie || !charts[idx]) return;

    // Actualizar estado del botón
    filtrosContainer.querySelectorAll('.filtro').forEach(b => b.classList.remove('active'));
    this.classList.add('active');

    const customDiv = document.querySelector(`.rango-custom[data-idx='${idx}']`);
    if (rango === 'personalizado') {
      // Sólo despliega el selector de fechas; el filtrado real ocurre al tocar "Aplicar".
      if (customDiv) customDiv.style.display = 'flex';
      return;
    }
    if (customDiv) customDiv.style.display = 'none';

    aplicarFiltro(idx, serie, rango, filtrarDatos(serie, rango));
  });
});

// Selector de rezago (Punto 2.1 storytelling): swap de qué variante precalculada (0/3/6/12
// meses de desplazamiento) se muestra -- todo el cálculo ya vino hecho de Python, acá sólo
// se reemplazan labels/datasets del chart ya creado, mismo patrón liviano que aplicarFiltro.
document.querySelectorAll('.rezago-btn').forEach(btn => {
  btn.addEventListener('click', function() {
    const container = this.closest('.rezago-btns');
    const idx = parseInt(container.dataset.idx);
    const serie = SERIE_POR_I[idx];
    if (!serie || !charts[idx]) return;
    const variante = serie.variantes[this.dataset.rezago];
    if (!variante) return;
    container.querySelectorAll('.rezago-btn').forEach(b => b.classList.remove('active'));
    this.classList.add('active');
    // La variante elegida pasa a ser la "serie" que filtran los botones de fecha (mismos
    // campos x/izq/der/full_* que combo_2lineas), y se reaplica el rango de fecha activo
    // para que cambiar de rezago no resetee el período que el usuario estaba mirando.
    Object.assign(serie, variante);
    reaplicarRango(idx, serie);
  });
});

// Reaplica el rango de fecha activo (botón de Vista o rango personalizado) después de cambiar los datos de la serie.
function reaplicarRango(idx, serie) {
    const rangoBtn = document.querySelector(`.filtros[data-idx='${idx}'] .filtro[data-rango].active`);
    const rango = rangoBtn ? rangoBtn.dataset.rango : 'default';
    if (rango === 'personalizado') {
      const custom = document.querySelector(`.rango-custom[data-idx='${idx}']`);
      const desde = custom && custom.querySelector('.rango-desde').value;
      const hasta = custom && custom.querySelector('.rango-hasta').value;
      if (desde && hasta && desde <= hasta) {
        aplicarFiltro(idx, serie, 'personalizado', filtrarDatosPersonalizado(serie, desde, hasta));
        return;
      }
    }
    aplicarFiltro(idx, serie, rango === 'personalizado' ? 'default' : rango,
                  filtrarDatos(serie, rango === 'personalizado' ? 'default' : rango));
}

// Bloque 5: "Ver: Nivel · m/m · i.a. · …" (página de serie). Los datos de cada transformación vienen de Python
// (serie.trans, alineados con full_dates); acá se cambian los datos, la unidad (tooltip y etiqueta directa) y se
// reaplica el rango activo. Con una transformación, sin escala log ni máx/mín de la vista inicial (son del nivel).
document.querySelectorAll('.trans-sel .filtro[data-trans]').forEach(btn => {
  btn.addEventListener('click', function() {
    const cont = this.closest('.trans-sel'), idx = parseInt(cont.dataset.idx);
    const s = SERIE_POR_I[idx];
    if (!s || !charts[idx] || !s.trans) return;
    cont.querySelectorAll('.filtro').forEach(b => b.classList.remove('active'));
    this.classList.add('active');
    if (!s._orig) s._orig = { unidad:s.unidad, full_y:s.full_y, escala:s.escala_larga,
                              ds:(s.datasets || []).map(d => d.full_y) };
    const T = this.dataset.trans === 'nivel' ? null : s.trans[this.dataset.trans];
    const cola = (arr) => arr.slice(Math.max(0, arr.length - s.x.length));
    if (s.kind === 'overlay') {
      s.datasets.forEach((d, j) => { d.full_y = T ? T.y[j] : s._orig.ds[j]; d.y = cola(d.full_y); });
    } else {
      s.full_y = T ? T.y[0] : s._orig.full_y; s.y = cola(s.full_y);
    }
    s.unidad = T ? T.unidad : s._orig.unidad;
    s.escala_larga = T ? null : s._orig.escala;
    const ch = charts[idx];
    ch.options.plugins.tooltip.callbacks.label = tooltipU(s.unidad);
    ch.data.datasets.forEach(ds => { if (ds.etiqueta) ds.etiqueta.u = s.unidad; });
    if (T) ch.options.scales.y.type = 'linear';
    const rot = document.querySelector(`.escala-log[data-idx='${idx}']`); if (rot && T) rot.hidden = true;
    const esc = document.querySelector(`.escala-sel[data-idx='${idx}']`); if (esc) esc.hidden = !!T;
    const mx = document.querySelector(`.mxmn[data-idx='${idx}']`); if (mx) mx.hidden = !!T;
    const nt = document.querySelector(`.trans-nota[data-idx='${idx}']`);
    if (nt) { nt.textContent = T && T.nota ? T.nota : ''; nt.hidden = !(T && T.nota); }
    reaplicarRango(idx, s);
  });
});

// Mejoras de Norberto (Bloque 1.2 y 1.4): cada gráfico abre en el rango activo que marcó Python (Máx, o 5A en las
// cards sin Máx) y "Elegí tu rango" arranca con la primera y la última fecha de la serie.
document.querySelectorAll('.filtros[data-idx] .filtro[data-rango].active').forEach(btn => {
  const idx = parseInt(btn.closest('.filtros').dataset.idx), s = SERIE_POR_I[idx];
  if (!s || !charts[idx]) return;
  const custom = document.querySelector(`.rango-custom[data-idx='${idx}']`);
  if (custom && s.full_dates && s.full_dates.length) {
    const d0 = s.full_dates[0].slice(0, 10), d1 = s.full_dates[s.full_dates.length - 1].slice(0, 10);
    custom.querySelectorAll('input[type=date]').forEach(inp => { inp.min = d0; inp.max = d1; });
    custom.querySelector('.rango-desde').value = d0; custom.querySelector('.rango-hasta').value = d1;
  }
  if (btn.dataset.rango !== 'default' && s.full_dates) reaplicarRango(idx, s);
});

// Botón "Gobiernos" (Bloque 6.1; mejoras de Norberto, Bloque 1.3): PRENDIDO de entrada; el navegador recuerda si
// alguien lo apagó, para todas las series.
document.querySelectorAll('.gob-sel .filtro[data-gob]').forEach(btn => {
  const idx = parseInt(btn.closest('.gob-sel').dataset.idx);
  const poner = (on) => {
    const ch = charts[idx]; if (!ch) return;
    ch.$gob = on; ch.$serie = SERIE_POR_I[idx];
    btn.classList.toggle('active', on); btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    const nt = document.querySelector(`.gob-nota[data-idx='${idx}']`); if (nt) nt.hidden = !on;
    ch.update('none');
  };
  let on = true;
  try { on = localStorage.getItem('coy_gobiernos') !== '0'; } catch (e) { /* sin almacenamiento */ }
  poner(on);
  btn.addEventListener('click', () => {
    const nuevo = !btn.classList.contains('active');
    try { localStorage.setItem('coy_gobiernos', nuevo ? '1' : '0'); } catch (e) { /* sin almacenamiento */ }
    poner(nuevo);
  });
});

// "Aplicar" del rango personalizado (Punto 6)
document.querySelectorAll('.rango-aplicar').forEach(btn => {
  btn.addEventListener('click', function() {
    const container = this.closest('.rango-custom');
    const idx = parseInt(container.dataset.idx);
    const serie = SERIE_POR_I[idx];
    if (!serie || !charts[idx]) return;
    const desde = container.querySelector('.rango-desde').value;
    const hasta = container.querySelector('.rango-hasta').value;
    if (!desde || !hasta || desde > hasta) return;
    aplicarFiltro(idx, serie, 'personalizado', filtrarDatosPersonalizado(serie, desde, hasta));
  });
});

// Redimensiona el/los Chart de un .cell (al abrir o cerrar la pantalla completa y al girar el teléfono).
function redimensionarChartDe(cell) {
  cell.querySelectorAll('canvas').forEach(cv => { const ch = window.Chart && Chart.getChart(cv); if (ch) ch.resize(); });
}


// Ronda Twitter, Bloque 1: el gráfico como PNG para compartir. Arma una imagen nueva (fondo blanco) con el
// nombre y el titular de la serie, la leyenda en prosa, el gráfico tal como se ve (con la vista elegida) y
// un pie con las fuentes de la página + la marca chica del sitio (la dirección de esta misma página).
function lineasDe(ctx, texto, ancho) {
  const out = []; let linea = '';
  texto.split(/\s+/).filter(Boolean).forEach(p => {
    const prueba = linea ? linea + ' ' + p : p;
    if (ctx.measureText(prueba).width > ancho && linea) { out.push(linea); linea = p; } else linea = prueba;
  });
  if (linea) out.push(linea);
  return out;
}
function descargarPNG(cell) {
  const cv = cell.querySelector('canvas');
  if (!cv || !cv.width) return;
  // En pantallas angostas (celular) el gráfico se redibuja un instante a 1000 px de ancho: la imagen para
  // compartir sale siempre apaisada. Después vuelve a su tamaño.
  const ch = window.Chart && Chart.getChart(cv);
  if (ch && cv.clientWidth < 900) {
    const anim = ch.options.animation;
    ch.options.animation = false;
    ch.resize(1000, 520);
    try { armarPNG(cell, cv); } finally { ch.resize(); ch.options.animation = anim; }
    return;
  }
  armarPNG(cell, cv);
}
function armarPNG(cell, cv) {
  const txt = el => el ? el.textContent.replace(/\s+/g, ' ').trim() : '';
  const s = cv.width / (cv.clientWidth || cv.width);
  const kicker = txt(cell.querySelector('.cn') || document.querySelector('.s-izq .cn'));
  const titulo = txt(cell.querySelector('.ct') || document.querySelector('.s-tit')) || document.title;
  const desc = txt(cell.querySelector('.cdesc'));
  const sub = txt(document.querySelector('header .sub'));
  const fuentes = sub.includes('fuentes:') ? 'Fuente: ' + sub.split('fuentes:')[1].trim() : '';
  const marca = 'radAR · por Pedro Thill · ' + (/(^|\.)radareconomico\.com\.ar$/.test(location.hostname) ? 'radAReconomico.com.ar' : location.host) + location.pathname;
  const pad = 24 * s, ancho = cv.width, W = ancho + 2 * pad;
  const sans = TEMA.fuente, serif = TEMA.fuente_titulares || sans;
  const m = document.createElement('canvas').getContext('2d');
  const bloques = [];
  if (kicker) bloques.push({ t: [kicker.toUpperCase()], f: `600 ${11 * s}px ${sans}`, c: TEMA.texto_3, h: 15 * s });
  m.font = `700 ${21 * s}px ${serif}`;
  bloques.push({ t: lineasDe(m, titulo, ancho), f: m.font, c: TEMA.texto, h: 27 * s });
  if (desc) { m.font = `${13 * s}px ${sans}`; bloques.push({ t: lineasDe(m, desc, ancho), f: m.font, c: TEMA.texto_2, h: 18 * s }); }
  m.font = `${11 * s}px ${sans}`;
  const pie = [fuentes ? lineasDe(m, fuentes, ancho) : [], lineasDe(m, marca, ancho)];
  const altoCab = bloques.reduce((a, b) => a + b.t.length * b.h, 0) + 10 * s;
  const altoPie = (pie[0].length + pie[1].length) * 15 * s + 12 * s;
  const out = document.createElement('canvas');
  out.width = W; out.height = pad + altoCab + cv.height + altoPie + pad;
  const c = out.getContext('2d');
  c.fillStyle = '#FFFFFF'; c.fillRect(0, 0, out.width, out.height);
  c.fillStyle = TEMA.principal_1; c.fillRect(0, 0, out.width, 4 * s);
  let y = pad; c.textBaseline = 'top';
  bloques.forEach(b => { c.font = b.f; c.fillStyle = b.c; b.t.forEach(l => { c.fillText(l, pad, y); y += b.h; }); });
  y += 10 * s;
  c.drawImage(cv, pad, y); y += cv.height + 12 * s;
  c.font = `${11 * s}px ${sans}`;
  c.fillStyle = TEMA.texto_2; pie[0].forEach(l => { c.fillText(l, pad, y); y += 15 * s; });
  c.fillStyle = TEMA.texto_3; pie[1].forEach(l => { c.fillText(l, pad, y); y += 15 * s; });
  const nombreArchivo = (location.pathname.split('/').filter(Boolean).pop() || 'grafico') + '.png';
  out.toBlob(blob => {
    if (!blob) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = nombreArchivo;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }, 'image/png');
}
document.querySelectorAll('.png-btn').forEach(btn => btn.addEventListener('click', function() {
  const cell = this.closest('.cell'); if (cell) descargarPNG(cell);
}));

// Pantalla completa (revisión mobile, 12/12/2026): un modal propio para todos los navegadores, en vez de la
// Fullscreen API (en el iPhone no existe salvo para <video> y la página quedaba trabada). El .cell entero se muda
// al modal (título, valor, filtros y gráfico, con su Chart vivo) y vuelve a su lugar al cerrar con ✕, Esc o "atrás".
const fsModal = (() => {
  let modal = null, cuerpo, titulo, celda = null, marca = null, scrollY = 0;
  const redim = () => { if (celda) requestAnimationFrame(() => redimensionarChartDe(celda)); };
  function armar() {
    modal = document.createElement('div');
    modal.className = 'fs-modal'; modal.setAttribute('role', 'dialog'); modal.setAttribute('aria-modal', 'true');
    modal.innerHTML = '<div class="fs-barra"><span class="fs-tit"></span>'
      + '<button class="fs-cerrar" type="button" aria-label="Cerrar" title="Cerrar">✕</button></div>'
      + '<div class="fs-aviso" data-en="Turn your phone sideways to see the chart wider.">Girá el teléfono para ver el gráfico más ancho.</div>'
      + '<div class="fs-cuerpo"></div>';
    document.body.appendChild(modal);
    cuerpo = modal.querySelector('.fs-cuerpo'); titulo = modal.querySelector('.fs-tit');
    modal.querySelector('.fs-cerrar').addEventListener('click', () => cerrar(false));
    if (window.LANG === 'en') modal.querySelector('.fs-aviso').textContent = modal.querySelector('.fs-aviso').dataset.en;
  }
  function abrir(cell) {
    if (celda) return;
    if (!modal) armar();
    celda = cell; marca = document.createComment('fs'); cell.parentNode.insertBefore(marca, cell);
    const t = cell.querySelector('.ct') || document.querySelector('.s-tit');
    titulo.textContent = t ? t.textContent.replace(/\s+/g, ' ').trim() : document.title;
    cuerpo.appendChild(cell);
    // Bloquear el scroll del fondo (en iOS overflow:hidden no alcanza: se fija el body donde estaba).
    scrollY = window.scrollY;
    document.documentElement.classList.add('fs-abierto');
    Object.assign(document.body.style, { position:'fixed', top:`-${scrollY}px`, left:'0', right:'0' });
    modal.classList.add('abierto');
    history.pushState({ fsModal:1 }, '');
    modal.querySelector('.fs-cerrar').focus({ preventScroll:true });
    redim();
  }
  function cerrar(desdeAtras) {
    if (!celda) return;
    modal.classList.remove('abierto');
    marca.parentNode.replaceChild(celda, marca);
    const c = celda; celda = null; marca = null;
    document.documentElement.classList.remove('fs-abierto');
    Object.assign(document.body.style, { position:'', top:'', left:'', right:'' });
    window.scrollTo(0, scrollY);
    if (!desdeAtras && history.state && history.state.fsModal) history.back();
    requestAnimationFrame(() => redimensionarChartDe(c));
    const b = c.querySelector('.fs-btn'); if (b) b.focus({ preventScroll:true });
  }
  window.addEventListener('popstate', () => { if (celda) cerrar(true); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && celda) cerrar(false); });
  window.addEventListener('resize', redim);
  window.addEventListener('orientationchange', () => setTimeout(redim, 250));
  return { abrir, cerrar, abierto: () => !!celda };
})();
window.fsModal = fsModal;
document.querySelectorAll('.fs-btn').forEach(btn => btn.addEventListener('click', function() {
  const cell = this.closest('.cell'); if (cell) fsModal.abrir(cell);
}));

// Barra de secciones: resalta la sección que se está leyendo.
const navLinks = [...document.querySelectorAll('nav.secciones a[href^="#"]')];
function marcarNav() {
  let activo = navLinks[0];
  navLinks.forEach(a => { const sec = document.querySelector(a.getAttribute('href')); if (sec && sec.getBoundingClientRect().top < 90) activo = a; });
  navLinks.forEach(a => a.classList.toggle('activo', a === activo));
}
window.addEventListener('scroll', marcarNav, { passive:true });
marcarNav();
</script>
__I18N_PIE__
</body></html>"""

    html = (plantilla.replace("__VARS__", css_vars).replace("__FUENTE__", fuente_css)
            .replace("__ICONO__", sitio.head_icono(raiz or "")).replace("__I18N__", sitio.head_i18n(raiz or "")).replace("__I18N_PIE__", i18n.PIE_JS)
            .replace("__AHORA__", ahora).replace("__FIRMA__", sitio.firma(raiz or "./")).replace("__NAV__", nav).replace("__IDENTIDAD__", sitio.CSS_IDENTIDAD)
            .replace("__FUENTES__", fuentes_pagina or FUENTES_HEADER_DEFAULT)
            .replace("__H1__", f'<a href="{raiz or "./"}" class="h1-link">{sitio.marca_html(titulo_pagina)}</a>' if tema is not None
                     else sitio.marca_html(titulo_pagina))
            .replace("__TITULO__", titulo_pagina if tema is None else f'{tema.get("titulo_html", tema["titulo"])} · {titulo_pagina}')
            .replace("__META__", "" if tema is None else sitio.meta_compartir(
                f'{tema.get("titulo_html", tema["titulo"])} · {titulo_pagina}', _desc_compartir(tema, charts),
                archivo_salida.replace("index.html", ""), imagen=tema.get("og_imagen"),
                tipo=tema.get("og_tipo", "website")) + tema.get("head_extra", ""))
            .replace("__PIE__", pie_html if pie_html is not None else
                     "Pasá el cursor sobre cualquier gráfico para ver el valor. Editá indicadores en indicadores.yaml.")
            .replace("__SECCIONES__", secciones)
            .replace("__NOTAS__", notas_html)
            .replace("__TEMA__", json.dumps(tema_js, ensure_ascii=False))
            .replace("__COLOR_NEG__", json.dumps(NOMBRE_COLOR["negativo"], ensure_ascii=False))
            .replace("__ETIQUETAS__", json.dumps(etiquetas or {}, ensure_ascii=False))
            .replace("__GOBIERNOS__", json.dumps(gobiernos.para_js(), ensure_ascii=False))
            .replace("__DATA__", json.dumps([_rotulos_anuales(sj) for sj in series_js], ensure_ascii=False)))
    (OUT / archivo_salida).parent.mkdir(parents=True, exist_ok=True)
    (OUT / archivo_salida).write_text(html, encoding="utf-8")



def escribir_informe(archivo_salida: str, cuerpo_html: str, graficos: list[dict], *, titulo: str, meta_desc: str,
                     miga: str, nav_activo: str, temas_nav=None, raiz: str = "../../../", og_imagen: str | None = None,
                     head_extra: str = "") -> list[str]:
    """Ronda dic-26, Bloque 5: página de un informe con el mismo armazón y JS de las páginas de serie. `cuerpo_html`
    trae una marca <!--GRAF{k}--> por gráfico; `graficos` = [{"slug", "desde", "hasta"}]. Cada gráfico es el de la
    página de su serie (GRAFICOS), sin titular ni valor del día (el informe tiene fecha), con su nota numerada y un
    link a la serie. Devuelve los slugs que no existen (van como "gráfico no disponible")."""
    cards, sjs, notas, faltan, fuentes = [], [], {}, [], []
    for k, g in enumerate(graficos):
        reg = GRAFICOS.get(g["slug"])
        if reg is None or reg["sj"] is None:
            faltan.append(g["slug"])
            celda = (f'<div class="inf-falta" data-en="Chart not available: {escape(g["slug"])}">Gráfico no disponible: '
                     f'{escape(g["slug"])}</div>')
        else:
            c = {kk: v for kk, v in reg["card"].items() if kk not in ("trans", "titular", "titular_en", "frescura",
                                                                      "marca_fecha")}
            c.update(i=k, sin_valor=True, slug=None)
            if reg["nota"]:
                n = notas.setdefault(reg["nota"], {"numero": len(notas) + 1, "indicadores": []})
                n["indicadores"].append(c["nombre"])
                c["nota_num"] = n["numero"]
            else:
                c.pop("nota_num", None)
            sj = {kk: v for kk, v in reg["sj"].items() if kk != "trans"}
            sj["i"] = k
            cards.append(c)
            sjs.append(sj)
            for f in (reg["fuentes"] or "").split(", "):
                if f and f not in fuentes:
                    fuentes.append(f)
            celda = _card_cell(c).replace(
                '<button class="fs-btn"', '<button class="png-btn" title="Descargar PNG" aria-label="Descargar el '
                'gráfico como PNG">PNG ↓</button><button class="fs-btn"', 1)
            ini = "".join(f' data-ini-{x}="{escape(g[x])}"' for x in ("desde", "hasta") if g.get(x))
            celda = (f'<div class="grid una inf-graf" data-idx="{k}"{ini}>{celda}</div>'
                     f'<p class="inf-serie"><a href="{raiz}serie/{g["slug"]}/" data-en="See the series →">'
                     'Ver la serie →</a></p>')
        cuerpo_html = cuerpo_html.replace(f"<!--GRAF{k}-->", celda)
    cuerpo_html += _JS_RANGO_INFORME
    etiquetas = {}
    for g in graficos:
        etiquetas.update((GRAFICOS.get(g["slug"]) or {}).get("etiquetas") or {})
    pagina = {"titulo": titulo, "titulo_html": titulo, "serie": True, "meta_desc": meta_desc, "nav_activo": nav_activo,
              "miga": miga, "cuerpo_html": cuerpo_html, "og_imagen": og_imagen, "og_tipo": "article",
              "head_extra": head_extra, "secciones": []}
    _escribir_html(cards, sjs, [], "", {}, notas, archivo_salida=archivo_salida,
                   fuentes_pagina=", ".join(fuentes) or "elaboración propia", etiquetas=etiquetas, tema=pagina,
                   temas_nav=temas_nav, raiz=raiz)
    return faltan


# Rango con el que abre cada gráfico de un informe (`desde`/`hasta` de la marca): el mismo "Elegí tu rango" de la
# página de la serie, aplicado al cargar (corre después del script principal, que arma los gráficos).
_JS_RANGO_INFORME = """<script>document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('.inf-graf[data-ini-desde], .inf-graf[data-ini-hasta]').forEach(function (w) {
    var idx = w.dataset.idx, cu = document.querySelector(".rango-custom[data-idx='" + idx + "']");
    var bt = document.querySelector(".filtros[data-idx='" + idx + "'] .rango-btn");
    if (!cu || !bt) return;
    var d = cu.querySelector('.rango-desde'), h = cu.querySelector('.rango-hasta');
    var lim = function (v, inp) { if (inp.min && v < inp.min) return inp.min; if (inp.max && v > inp.max) return inp.max; return v; };
    bt.click();
    if (w.dataset.iniDesde) d.value = lim(w.dataset.iniDesde, d);
    if (w.dataset.iniHasta) h.value = lim(w.dataset.iniHasta, h);
    cu.querySelector('.rango-aplicar').click();
    cu.style.display = 'none';
  });
});</script>"""
