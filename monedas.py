"""Monedas del mundo y el peso contra cada una (ronda dic-26, Bloque 4, tanda 2; decisiones de Pedro del 23/12/2026).

Todo sale de la API de estadísticas cambiarias del BCRA (`fuentes_itcrm.cotizaciones`: pesos por unidad de cada moneda,
días hábiles), incluido el dólar: se usa su "USD", no el A3500, para que todas las monedas sean comparables.
- Panel "Monedas del mundo" (Mercado): cada moneda contra el dólar, con variación diaria, semanal y en el año.
- Mapa de calor "El peso contra cada moneda": variación del peso a 1, 3 y 12 meses, nominal y real (los bilaterales
  de fuentes_itcrm: oficiales hasta el ancla, estimación propia después).
- Serie larga (`fuente: bcra_moneda`): unidades por dólar, promedio mensual desde 2000, con caché.
Funciones puras `armar` y `html`; run.py las llama y nunca corta el pipeline.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

import pandas as pd

import fetchers
import fuentes_itcrm
import i18n
from tema import NOMBRE_COLOR

CACHE = Path(__file__).parent / "data" / "_cache_monedas.csv"
DESDE = "2000-01-01"
# código en la API -> (nombre, nombre en inglés, código ISO visible, socio del ITCRM, ¿se cotiza como USD por unidad?)
# El BCRA llama MXP al peso mexicano (ISO: MXN).
MONEDAS = {"BRL": ("Real brasileño", "Brazilian real", "BRL", "Brasil", False),
           "EUR": ("Euro", "Euro", "EUR", "Zona Euro", True),
           "CNY": ("Yuan chino", "Chinese yuan", "CNY", "China", False),
           "JPY": ("Yen japonés", "Japanese yen", "JPY", "Japón", False),
           "GBP": ("Libra esterlina", "Pound sterling", "GBP", "Reino Unido", True),
           "CLP": ("Peso chileno", "Chilean peso", "CLP", "Chile", False),
           "MXP": ("Peso mexicano", "Mexican peso", "MXN", "México", False)}
DOLAR = ("Dólar", "US dollar", "USD", "Estados Unidos")
MESES = (1, 3, 12)
TOPE = {"nominal": 40.0, "real": 25.0}   # variación (%) a la que el color llega a su máximo


# ------------------------------------------------------------------ serie larga
def _mensual(moneda: str, desde: str, hasta: str) -> pd.Series:
    """Unidades de `moneda` por dólar, promedio mensual de los días hábiles."""
    por_usd = (fuentes_itcrm.cotizaciones("USD", desde, hasta) / fuentes_itcrm.cotizaciones(moneda, desde, hasta)).dropna()
    m = por_usd.groupby(por_usd.index.to_period("M")).mean()
    m.index = m.index.to_timestamp()
    return m


def serie(moneda: str, start: str | None) -> pd.DataFrame:
    """Meses cerrados. La caché evita volver a bajar 25 años: sólo se piden los últimos 3 meses."""
    if moneda not in MONEDAS:
        raise ValueError(f"moneda desconocida: {moneda}")
    hoy = pd.Timestamp(fetchers.hoy_ar())
    try:
        cache = pd.read_csv(CACHE, parse_dates=["fecha"])
    except (OSError, ValueError):
        cache = pd.DataFrame(columns=["fecha", "moneda", "valor"])
    vieja = cache[cache["moneda"] == moneda].set_index("fecha")["valor"]
    desde = (vieja.index.max() - pd.DateOffset(months=2)).strftime("%Y-%m-%d") if len(vieja) else DESDE
    nueva = _mensual(moneda, desde, f"{hoy:%Y-%m-%d}")
    nueva = nueva[nueva.index < hoy.replace(day=1)]
    s = pd.concat([vieja[~vieja.index.isin(nueva.index)], nueva]).astype(float).sort_index()
    guardar = pd.concat([cache[cache["moneda"] != moneda],
                         pd.DataFrame({"fecha": s.index, "moneda": moneda, "valor": s.round(6).values})])
    guardar.sort_values(["moneda", "fecha"]).to_csv(CACHE, index=False, date_format="%Y-%m-%d")
    if start:
        s = s[s.index >= pd.Timestamp(start)]
    return pd.DataFrame({"fecha": s.index, "valor": s.values})


# ------------------------------------------------------------------ panel del día
def bajar(hoy: pd.Timestamp) -> dict[str, pd.Series]:
    """Pesos por unidad de cada moneda, últimos 13 meses (cubre 12 meses atrás y el cierre del año anterior)."""
    ini = f"{hoy - pd.DateOffset(months=13):%Y-%m-%d}"
    cods = ["USD", *MONEDAS]
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(cods, ex.map(lambda c: fuentes_itcrm.cotizaciones(c, ini, f"{hoy:%Y-%m-%d}"), cods)))


def _var(s: pd.Series, base) -> float | None:
    return (float(s.iloc[-1]) / float(base) - 1) * 100 if base is not None and pd.notna(base) and base else None


def _peso(s: pd.Series, meses: int) -> float | None:
    """Variación del PESO contra la moneda: lo que cambió el valor de un peso medido en esa moneda."""
    b = s.asof(s.index[-1] - pd.DateOffset(months=meses))
    return (float(b) / float(s.iloc[-1]) - 1) * 100 if pd.notna(b) else None


def armar(fx: dict[str, pd.Series], real: dict | None) -> dict:
    """`fx`: pesos por unidad de cada moneda; `real`: {socio: {"1": % del tipo de cambio real bilateral, ...}}."""
    usd = fx["USD"]
    fecha = min(s.index[-1] for s in fx.values())
    usd = usd.loc[:fecha]
    filas, mapa = [], []
    for cod, (nombre, en, iso, socio, inverso) in MONEDAS.items():
        s = fx[cod].loc[:fecha]
        x = (s / usd).dropna()   # dólares por unidad: si sube, la moneda se aprecia contra el dólar
        previos = x[x.index < pd.Timestamp(fecha.year, 1, 1)]
        filas.append({"nombre": nombre, "en": en, "iso": iso, "inverso": inverso,
                      "cotiz": float(x.iloc[-1]) if inverso else 1 / float(x.iloc[-1]), "pesos": float(s.iloc[-1]),
                      "dia": _var(x, x.iloc[-2]) if len(x) > 1 else None,
                      "semana": _var(x, x.asof(fecha - pd.Timedelta(days=7))),
                      "anio": _var(x, previos.iloc[-1]) if len(previos) else None})
    for cod, (nombre, en, iso, socio) in [("USD", DOLAR)] + [(c, v[:4]) for c, v in MONEDAS.items()]:
        r = (real or {}).get(socio) or {}
        # el tipo de cambio real sube cuando el peso se deprecia: el peso varía a la inversa
        mapa.append({"nombre": nombre, "en": en, "iso": iso,
                     "nominal": {m: _peso(fx[cod].loc[:fecha], m) for m in MESES},
                     "real": {m: (1 / (1 + r[str(m)] / 100) - 1) * 100 if r.get(str(m)) is not None else None
                              for m in MESES}})
    return {"fecha": fecha, "filas": filas, "mapa": mapa}


def _n(v: float, dec: int) -> str:
    return f"{v:,.{dec}f}".replace(",", "@").replace(".", ",").replace("@", ".").replace("-", "−")


def _pct(v: float | None) -> str:
    if v is None:
        return '<td class="num">s/d</td>'
    v = round(v, 1) + 0.0   # sin "-0,0"
    return f'<td class="num{" neg" if v < 0 else ""}">{"+" if v > 0 else ""}{_n(v, 1)}%</td>'


def _celda(v: float | None, tope: float) -> str:
    if v is None:
        return '<td class="num">s/d</td>'
    v = round(v, 1) + 0.0
    a = min(abs(v) / tope, 1)
    color = "var(--negativo)" if v < 0 else "var(--principal-1)"
    claro = a > .75   # contraste del texto sobre el fondo
    return (f'<td class="num mm-c{" cl" if claro else ""}" style="background:color-mix(in srgb, {color} {a * 85:.0f}%, white)">'
            f'{"+" if v > 0 else ""}{_n(v, 1)}%</td>')


CSS = """<style>
.mon .neg { color:var(--negativo); }
.mon .mon-iso { color:var(--texto-3); font-size:var(--t-xs, 11px); margin-left:6px; }
.mon .mm-c { color:var(--texto); border:2px solid #fff; }
.mon .mm-c.cl { color:#fff; }
.mon h4 { font-size:var(--t-l, 18px); margin:22px 0 6px; }
.mon th.gr { text-align:center; }
</style>"""

NOTA_ES = ("Fuente: BCRA, API de estadísticas cambiarias (cotizaciones de cierre, días hábiles). Euro y libra en dólares por "
           "unidad; el resto, en unidades por dólar. La variación es la de cada moneda contra el dólar: positiva si se "
           "aprecia; en el año, contra el último dato del año anterior. El BCRA publica los cruces con 6 decimales, así que "
           "la variación diaria del peso chileno tiene una precisión de ±0,1 punto. El valor en pesos usa el dólar de esa misma API, que puede "
           "diferir en centavos o pocos pesos del A3500.")
NOTA_EN = ("Source: BCRA, exchange statistics API (closing quotes, business days). Euro and pound in dollars per unit; the "
           "rest, in units per dollar. The change is that of each currency against the dollar: positive if it appreciates; "
           "year to date, against the last data point of the previous year. The BCRA publishes cross rates with 6 "
           "decimals, so the daily change of the Chilean peso has a precision of ±0.1 point. The value in pesos uses the dollar from that same "
           "API, which may differ by cents or a few pesos from the A3500.")


def html(p: dict, estado: dict | None = None, link_real: str = "") -> str:
    f = p["fecha"]
    th = lambda es, en, extra="": f'<th{extra}{i18n.attr_en(en)}>{es}</th>'   # noqa: E731
    cab = (th("Moneda", "Currency") + th("Contra el dólar", "Against the dollar") + th("En pesos", "In pesos")
           + th("Día", "Day") + th("Semana", "Week") + th("En el año", "Year to date"))
    nom = lambda x: (f'<td class="sec"><span{i18n.attr_en(x["en"])}>{escape(x["nombre"])}</span>'   # noqa: E731
                     f'<span class="mon-iso">{x["iso"]}</span></td>')
    filas = ""
    for x in p["filas"]:
        c = x["cotiz"]
        filas += (f'<tr>{nom(x)}<td class="num">{_n(c, 4 if c < 20 else 1)}</td>'
                  f'<td class="num">{_n(x["pesos"], 2)}</td>{_pct(x["dia"])}{_pct(x["semana"])}{_pct(x["anio"])}</tr>')
    cm = "".join(th(f"{m} mes" if m == 1 else f"{m} meses", f"{m} month" if m == 1 else f"{m} months") for m in MESES)
    mapa = "".join(f'<tr>{nom(x)}' + "".join(_celda(x["nominal"][m], TOPE["nominal"]) for m in MESES)
                   + "".join(_celda(x["real"][m], TOPE["real"]) for m in MESES) + "</tr>" for x in p["mapa"])
    az, bo = NOMBRE_COLOR["principal"], NOMBRE_COLOR["negativo"]
    e = estado or {}
    a = pd.Timestamp(e["ancla"]) if e.get("ancla") else None
    real_es = real_en = ""
    if a is not None:
        h = pd.Timestamp(e["hasta"])
        real_es = (f" Real: descuenta la inflación de los dos países, con los tipos de cambio reales bilaterales del BCRA hasta "
                   f"el {a:%d/%m/%Y} y una estimación propia desde entonces (datos al {h:%d/%m/%Y}).")
        real_en = (f" Real: net of inflation in both countries, using the BCRA's bilateral real exchange rates up to "
                   f"{a:%d/%m/%Y} and our own estimate since then (data as of {h:%d/%m/%Y}).")
    nota_es = (f"Cuánto cambió el valor del peso medido en cada moneda: {az}, el peso se apreció; {bo}, se depreció. Nominal: "
               f"cotizaciones del BCRA al {f:%d/%m/%Y}.{real_es}")
    nota_en = (f"How much the value of the peso changed measured in each currency: {i18n.traducir(az) or az}, the peso "
               f"appreciated; {i18n.traducir(bo) or bo}, it depreciated. Nominal: BCRA quotes as of {f:%d/%m/%Y}.{real_en}")
    ver = (f' <a href="{link_real}"{i18n.attr_en("Bilateral real exchange rates →")}>Tipo de cambio real bilateral →</a>'
           if link_real else "")
    return (CSS + f'<div class="mon" id="monedas-del-mundo"><p class="nota"{i18n.attr_en(f"BCRA quotes as of {f:%d/%m/%Y}")}>'
            f'Cotizaciones del BCRA al {f:%d/%m/%Y}</p>'
            f'<div class="tabla-scroll"><table class="tabla"><thead><tr>{cab}</tr></thead><tbody>{filas}</tbody></table></div>'
            f'<p class="nota"{i18n.attr_en(NOTA_EN)}>{NOTA_ES}</p>'
            f'<h4 id="peso-contra-monedas"{i18n.attr_en("The peso against each currency")}>El peso contra cada moneda</h4>'
            f'<div class="tabla-scroll"><table class="tabla"><thead><tr><th></th>'
            + th("Nominal", "Nominal", ' colspan="3" class="gr"') + th("Real", "Real", ' colspan="3" class="gr"')
            + f'</tr><tr>{th("Moneda", "Currency")}{cm}{cm}</tr></thead><tbody>{mapa}</tbody></table></div>'
            f'<p class="nota"><span{i18n.attr_en(nota_en)}>{nota_es}</span>{ver}</p></div>')
