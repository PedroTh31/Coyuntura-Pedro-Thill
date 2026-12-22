"""Ronda post-Twitter, Bloque 10d.6: resumen del comercio exterior del mes, al estilo del resumen ejecutivo del ICA
del INDEC pero con diseño propio. Funciones puras: `armar` lee el histórico (las mismas series del ICA que ya guarda
el monitor, dataset 74 de datos.gob.ar) y `html` lo dibuja. Exportaciones, importaciones y saldo del último mes con
todos los datos; exportaciones por gran rubro e importaciones por uso económico con monto, participación y variación
interanual; y lo mismo acumulado en el año (enero al último mes, contra el mismo período del año anterior)."""
from __future__ import annotations

from html import escape

import pandas as pd

import i18n

TOTALES = ("Exportaciones totales", "Importaciones totales", "Saldo comercial")
RUBROS = ["Productos primarios", "Manufacturas de origen agropecuario (MOA)", "Manufacturas de origen industrial (MOI)",
          "Combustibles y energía"]
USOS = ["Bienes de capital", "Bienes intermedios", "Combustibles y lubricantes",
        "Piezas y accesorios para bienes de capital", "Bienes de consumo", "Vehículos automotores de pasajeros",
        "Resto (importaciones por uso)"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _mensual(historico: pd.DataFrame, nombre: str) -> pd.Series:
    g = historico[historico["indicador"] == nombre].dropna(subset=["valor"])
    if g.empty:
        return pd.Series(dtype=float)
    s = pd.Series(g["valor"].astype(float).values, index=pd.to_datetime(g["fecha"]).dt.to_period("M"))
    return s[~s.index.duplicated(keep="last")].sort_index()


def _var(a: float | None, b: float | None) -> float | None:
    return (a / b - 1) * 100 if a is not None and b not in (None, 0) else None


def armar(historico: pd.DataFrame) -> dict | None:
    """Último mes con TODAS las series (totales, rubros y usos). None si falta alguna o no hay un mes común."""
    series = {n: _mensual(historico, n) for n in (*TOTALES, *RUBROS, *USOS)}
    if any(s.empty for s in series.values()):
        return None
    comun = set.intersection(*(set(s.index) for s in series.values()))
    if not comun:
        return None
    per = max(comun)
    ant = per - 12

    def val(n, p):
        s = series[n]
        return float(s[p]) if p in s.index else None

    def acum(n, p):   # enero a `p` del año de `p`; None si falta algún mes
        s = series[n]
        meses = pd.period_range(pd.Period(f"{p.year}-01", "M"), p, freq="M")
        return float(s[meses].sum()) if all(m in s.index for m in meses) else None

    def modo(f, con_mm=False):
        expo, impo = f("Exportaciones totales", per), f("Importaciones totales", per)
        saldo = f("Saldo comercial", per)
        expo_a, impo_a, saldo_a = (f("Exportaciones totales", ant), f("Importaciones totales", ant),
                                   f("Saldo comercial", ant))

        def filas(nombres, total):
            out = [{"nombre": n, "monto": f(n, per), "pct": f(n, per) / total * 100 if total else None,
                    "ia": _var(f(n, per), f(n, ant))} for n in nombres]
            return sorted(out, key=lambda x: -x["monto"])
        tot = [{"nombre": "Exportaciones totales", "monto": expo, "ia": _var(expo, expo_a)},
               {"nombre": "Importaciones totales", "monto": impo, "ia": _var(impo, impo_a)}]
        if con_mm:   # mejoras de Norberto, Bloque 2.1: también contra el mes anterior (sin desestacionalizar)
            for t in tot:
                t["mm"] = _var(t["monto"], f(t["nombre"], per - 1))
        return {"totales": tot + [
                            {"nombre": "Saldo comercial", "monto": saldo,
                             "dif": saldo - saldo_a if saldo_a is not None else None}],
                "rubros": filas(RUBROS, expo), "usos": filas(USOS, impo)}

    return {"periodo": str(per), "mes": modo(val, con_mm=True), "acum": modo(acum)}


def _n(v: float, dec: int = 0) -> str:
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _rot_mes(p: pd.Period, en: bool) -> str:
    return f"{(MESES_EN if en else MESES)[p.month - 1]}-{p.year % 100:02d}"


def _ia(v: float | None) -> str:
    if v is None:
        return '<span class="ce-ia">s/d</span>'
    flecha = "▲" if v > 0 else ("▼" if v < 0 else "=")
    cls = " neg" if v < 0 else ""
    en = f"{flecha} {v:,.1f}% y/y"
    return f'<span class="ce-ia{cls}"{i18n.attr_en(en)}>{flecha} {_n(v, 1)}% i.a.</span>'


def _mm(v: float | None) -> str:
    if v is None:
        return '<span class="ce-ia">s/d m/m</span>'
    flecha = "▲" if v > 0 else ("▼" if v < 0 else "=")
    cls = " neg" if v < 0 else ""
    return f'<span class="ce-ia{cls}"{i18n.attr_en(f"{flecha} {v:,.1f}% m/m")}>{flecha} {_n(v, 1)}% m/m</span>'


def _bloque(rubros: list[dict], titulo_es: str, titulo_en: str) -> str:
    tope = max(r["monto"] for r in rubros) or 1
    filas = "".join(
        f'<li><span class="ce-n"{i18n.attr_en(i18n.traducir(r["nombre"]))}>{escape(r["nombre"])}</span>'
        f'<span class="ce-bar"><i style="width:{r["monto"] / tope * 100:.1f}%"></i></span>'
        f'<span class="ce-v"><b>{_n(r["monto"])}</b> <span class="ce-pct">{_n(r["pct"], 0)}%</span> {_ia(r["ia"])}</span></li>'
        for r in rubros)
    return f'<div class="ce-col"><h4{i18n.attr_en(titulo_en)}>{titulo_es}</h4><ul class="ce-l">{filas}</ul></div>'


def _vista(m: dict, k: str, visible: bool, links: dict) -> str:
    tiles = []
    for t in m["totales"]:
        en = i18n.traducir(t["nombre"])
        nombre = f'<span{i18n.attr_en(en)}>{escape(t["nombre"])}</span>'
        if links.get(t["nombre"]):
            nombre = f'<a href="{links[t["nombre"]]}">{nombre}</a>'
        if "dif" in t:
            d = t["dif"]
            sg = "+" if d and d > 0 else ("−" if d and d < 0 else "")
            sub = ('<span class="ce-ia">s/d</span>' if d is None else
                   f'<span class="ce-ia{" neg" if d < 0 else ""}"{i18n.attr_en(f"{sg}{abs(d):,.0f} vs. a year earlier")}>'
                   f'{sg}{_n(abs(d))} vs. año anterior</span>')
        else:
            sub = _ia(t["ia"])
            if "mm" in t:
                sub += " · " + _mm(t["mm"])
        cls = " neg" if t["monto"] < 0 else ""
        tiles.append(f'<div class="ce-t"><div class="ce-tn">{nombre}</div>'
                     f'<div class="ce-tv{cls}">{_n(t["monto"])}</div><div class="ce-ts">{sub}</div></div>')
    return (f'<div class="ce-vista" data-ce="{k}"{"" if visible else " hidden"}>'
            f'<div class="ce-tiles">{"".join(tiles)}</div><div class="ce-cols">'
            + _bloque(m["rubros"], "Exportaciones por gran rubro", "Exports by main category")
            + _bloque(m["usos"], "Importaciones por uso económico", "Imports by economic use")
            + "</div></div>")


CSS = """<style>
#comex-resumen .ce-sel { display:flex; align-items:center; gap:6px; margin:4px 0 12px; font-size:var(--t-m, 15px); color:var(--texto-2); }
#comex-resumen .ce-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:3px 6px;
  color:var(--texto-2); cursor:pointer; }
#comex-resumen .ce-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
#comex-resumen .ce-tiles { display:grid; grid-template-columns:repeat(3, 1fr); gap:12px; margin-bottom:18px; }
#comex-resumen .ce-t { border-top:3px solid var(--principal-1); padding:8px 0 0; }
#comex-resumen .ce-tn { font-size:var(--t-xs, 11px); font-weight:600; letter-spacing:.06em; text-transform:uppercase; color:var(--texto-2); }
#comex-resumen .ce-tn a { color:inherit; }
#comex-resumen .ce-tv { font-size:var(--t-xxl, 28px); font-weight:700; color:var(--principal-1); font-variant-numeric:tabular-nums; }
#comex-resumen .ce-tv.neg { color:var(--negativo); }
#comex-resumen .ce-ts, #comex-resumen .ce-ia { font-size:var(--t-s, 13px); color:var(--texto-2); }
#comex-resumen .ce-ia.neg { color:var(--negativo); }
#comex-resumen .ce-cols { display:grid; grid-template-columns:1fr 1fr; gap:28px; }
#comex-resumen h4 { font-size:var(--t-l, 18px); margin:0 0 8px; }
#comex-resumen .ce-l { list-style:none; margin:0; padding:0; }
#comex-resumen .ce-l li { display:grid; grid-template-columns:1fr; padding:7px 0; border-bottom:1px solid var(--linea); }
#comex-resumen .ce-n { font-size:var(--t-s, 13px); color:var(--texto); }
#comex-resumen .ce-bar { display:block; height:10px; background:var(--principal-contexto); margin:4px 0; }
#comex-resumen .ce-bar i { display:block; height:100%; background:var(--principal-1); }
#comex-resumen .ce-v { font-size:var(--t-s, 13px); font-variant-numeric:tabular-nums; }
#comex-resumen .ce-v b { color:var(--texto); }
#comex-resumen .ce-pct { color:var(--texto-2); margin:0 6px; }
@media (max-width:760px) { #comex-resumen .ce-tiles, #comex-resumen .ce-cols { grid-template-columns:1fr; } }
</style>"""

JS = """<script>(function(){
  const r = document.getElementById('comex-resumen'); if (!r) return;
  r.querySelectorAll('.ce-sel button').forEach(b => b.addEventListener('click', () => {
    r.querySelectorAll('.ce-sel button').forEach(x => x.classList.toggle('on', x === b));
    r.querySelectorAll('.ce-vista').forEach(v => { v.hidden = v.dataset.ce !== b.dataset.ce; });
  }));
})();</script>"""

NOTA_ES = ("Fuente: INDEC, Intercambio Comercial Argentino (ICA), en millones de USD corrientes. Variación interanual "
           "contra el mismo mes (o el mismo período acumulado) del año anterior y, en el mes, también contra el mes "
           "anterior (m/m, sin desestacionalizar); el saldo, como diferencia en millones de USD. Los cuatro grandes rubros suman las exportaciones totales y los usos económicos, las importaciones totales.")
NOTA_EN = ("Source: INDEC, Argentine Foreign Trade (ICA), in millions of current USD. Year-on-year change against the same "
           "month (or the same year-to-date period) of the previous year and, for the month, also against the previous "
           "month (m/m, not seasonally adjusted); the balance, as a difference in millions of USD. The four main categories add up to total exports and the economic uses to total imports.")


def html(panel: dict | None, links: dict | None = None) -> str:
    if not panel:
        return '<p class="nota">Resumen del comercio exterior no disponible en esta corrida.</p>'
    p = pd.Period(panel["periodo"], "M")
    mes_es, mes_en = _rot_mes(p, False), _rot_mes(p, True)
    acum_es = f"Acumulado ene-{mes_es}" if p.month > 1 else "Acumulado ene"
    acum_en = f"Year to date (Jan-{mes_en})" if p.month > 1 else "Year to date (Jan)"
    links = links or {}
    return (CSS + '<div id="comex-resumen">'
            + f'<div class="ce-sel"><span{i18n.attr_en("View:")}>Ver:</span>'
            + f'<button class="on" data-ce="mes"{i18n.attr_en(mes_en)}>{mes_es}</button>'
            + f'<button data-ce="acum"{i18n.attr_en(acum_en)}>{acum_es}</button>'
            + f'<span class="ce-u"{i18n.attr_en("· millions of USD")}>· millones de USD</span></div>'
            + _vista(panel["mes"], "mes", True, links) + _vista(panel["acum"], "acum", False, links)
            + f'<p class="nota"{i18n.attr_en(NOTA_EN)}>{NOTA_ES}</p></div>' + JS)
