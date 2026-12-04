"""Futuros de dólar de A3 Mercados (ronda Twitter, Bloque 2.4, 04/12/2026).

Fuente: la API pública que usa el sitio de A3 (ex Matba Rofex), sin clave ni documentación oficial:
- `closing-prices?product=DLR&segment=Monedas&type=FUT&from=&to=`: un registro por contrato y día con ajuste
  (`settlement`), cierre (`close`), variación (`change`, `changePercent`, contra el cierre anterior), volumen
  (contratos), interés abierto y la tasa implícita que calcula A3 (`impliedRate`, TNA).
- `spot-prices?product=DLR&from=&to=`: los spots del día, entre ellos "BCRA" (Comunicación "A" 3500) y "UST$T/CI"
  (mayorista contado inmediato, el spot contra el que A3 calcula su `impliedRate`).

Contratos DLRMMAAAA: vencen el último día hábil del mes y se liquidan al A3500 de ese día (verificado: DLR122025
ajustó 1.459,4167 el 30/12/2025, el A3500 de ese día). El 31/12 no hay A3500 ni rueda (verificado 31/12/2025), aunque
el calendario del monitor lo trate como hábil: acá se excluye (`DIAS_SIN_CAMBIOS`).

Métricas del monitor (contra el A3500 de la fecha de los cierres, el índice al que liquidan los contratos):
  tasa directa = ajuste / A3500 − 1; TNA = directa × 365 / días; TEM = (1 + directa)^(30 / días) − 1,
  con los días corridos de la fecha de los cierres al vencimiento.
Verificación en cada corrida: con el spot de A3 ("UST$T/CI") en vez del A3500, la misma fórmula reproduce la
`impliedRate` de A3 (diferencia máxima en la nota; warning si pasa de `TOLERANCIA_A3` pp).

Devaluación implícita por tramo (30 días equivalentes): (F_k / F_{k−1})^(30 / días entre vencimientos) − 1, con
F_0 = A3500. REM: variación del tipo de cambio PROMEDIO mensual (lo que encuesta el REM: promedio simple de días
hábiles del A3500) entre el mes del contrato y el anterior; los meses cerrados usan el promedio observado. No es la
misma medida (los futuros miden fin de mes contra fin de mes, el REM promedio contra promedio, medio mes corrido): se
dice en la nota.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from html import escape

import pandas as pd

import calendario_indec as C
import i18n

URL_CIERRES = "https://apicem.matbarofex.com.ar/api/v2/closing-prices"
URL_SPOTS = "https://apicem.matbarofex.com.ar/api/v2/spot-prices"
DIAS_SIN_CAMBIOS = {(12, 31)}      # sin A3500 ni rueda en A3 (31/12/2025)
TOLERANCIA_A3 = 0.05               # pp de TNA
VARIABLE_REM_TC = "Tipo de cambio nominal"


# ------------------------------------------------------------------------------------------------
# Datos
# ------------------------------------------------------------------------------------------------
def bajar(get, hoy: date, dias_atras: int = 10) -> dict | None:
    """Cierres del último día con datos de los últimos `dias_atras` días y los spots de ese día.
    `get(url, params)` devuelve el JSON. None si A3 no devolvió cierres."""
    desde = (hoy - timedelta(days=dias_atras)).isoformat()
    cierres = (get(URL_CIERRES, {"product": "DLR", "segment": "Monedas", "type": "FUT", "from": desde,
                                 "to": hoy.isoformat(), "pageSize": 500}) or {}).get("data") or []
    if not cierres:
        return None
    ultima = max(c["dateTime"][:10] for c in cierres)
    contratos = [c for c in cierres if c["dateTime"][:10] == ultima]
    spots = (get(URL_SPOTS, {"product": "DLR", "from": ultima, "to": ultima}) or {}).get("data") or []
    return {"fecha": ultima, "contratos": contratos,
            "spots": {s["spot"]: float(s["price"]) for s in spots if s.get("dateTime", "")[:10] == ultima}}


def mes_de(simbolo: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"DLR(\d{2})(\d{4})", simbolo or "")
    return (int(m.group(2)), int(m.group(1))) if m else None


def vencimiento(anio: int, mes: int, no_habiles: set) -> date:
    """Último día hábil del mes, sin los días en que no opera el mercado de cambios."""
    d = (pd.Timestamp(anio, mes, 1) + pd.offsets.MonthEnd(0)).date()
    while not C.es_habil(d, no_habiles) or (d.month, d.day) in DIAS_SIN_CAMBIOS:
        d -= timedelta(days=1)
    return d


def promedios_a3500(a3500: pd.Series) -> dict:
    """{Period: promedio simple de los días con dato} de los meses CERRADOS (sin el mes del último dato)."""
    s = a3500.dropna().sort_index()
    if s.empty:
        return {}
    ultimo = s.index[-1].to_period("M")
    g = s.groupby(s.index.to_period("M")).mean()
    return {p: float(v) for p, v in g.items() if p < ultimo}


def tc_rem(rem: pd.DataFrame | None) -> dict:
    """{Period: tipo de cambio promedio mensual esperado} de la última encuesta del REM."""
    if rem is None or rem.empty:
        return {}
    v = rem[(rem["variable"] == VARIABLE_REM_TC) & (rem["referencia"] == "$/USD")]
    return {pd.Period(str(p)[:7], "M"): float(x) for p, x in zip(v["periodo"], v["valor"])
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(p))}


# ------------------------------------------------------------------------------------------------
# Panel
# ------------------------------------------------------------------------------------------------
def armar(datos: dict, no_habiles: set, a3500: pd.Series | None = None, rem: pd.DataFrame | None = None) -> dict:
    fecha = date.fromisoformat(datos["fecha"])
    spot = datos["spots"].get("BCRA")
    if spot is None and a3500 is not None and pd.Timestamp(fecha) in a3500.index:
        spot = float(a3500[pd.Timestamp(fecha)])
    spot_a3 = datos["spots"].get("UST$T/CI")
    filas, difs = [], []
    for c in datos["contratos"]:
        am = mes_de(c.get("symbol"))
        if am is None or not c.get("settlement"):
            continue
        vto = vencimiento(*am, no_habiles)
        dias = (vto - fecha).days
        if dias <= 0:
            continue
        aj = float(c["settlement"])   # precio (close) 0 = sin operaciones: va como null
        f = {"contrato": c["symbol"], "mes": f"{am[0]}-{am[1]:02d}", "vencimiento": vto.isoformat(), "dias": dias,
             "precio": c.get("close") or None, "ajuste": aj, "var": c.get("changePercent"), "volumen": c.get("volume"),
             "interes_abierto": c.get("openInterest"), "tna_a3": c.get("impliedRate")}
        if spot:
            d = aj / spot - 1
            f.update(directa=d * 100, tna=d * 365 / dias * 100, tem=((1 + d) ** (30 / dias) - 1) * 100)
        if spot_a3 and c.get("impliedRate") is not None and dias >= 5:
            difs.append(abs((aj / spot_a3 - 1) * 365 / dias * 100 - float(c["impliedRate"])))
        filas.append(f)
    filas.sort(key=lambda x: x["vencimiento"])
    tramos = _tramos(filas, fecha, spot, a3500, rem)
    return {"fecha": datos["fecha"], "spot": spot, "spot_a3": spot_a3, "filas": filas, "tramos": tramos,
            "verif_max": max(difs) if difs else None,
            "rem_encuesta": None if rem is None or rem.empty else pd.Timestamp(rem["encuesta"].iloc[0]).strftime("%Y-%m-%d")}


def _tramos(filas, fecha, spot, a3500, rem):
    if not spot or not filas:
        return []
    prom = promedios_a3500(a3500) if a3500 is not None else {}
    esper = tc_rem(rem)
    out, f_ant, d_ant = [], spot, fecha
    for f in filas:
        vto = date.fromisoformat(f["vencimiento"])
        n = (vto - d_ant).days
        dev = ((f["ajuste"] / f_ant) ** (30 / n) - 1) * 100 if n > 0 else None
        p = pd.Period(f["mes"], "M")
        act, ant = prom.get(p, esper.get(p)), prom.get(p - 1, esper.get(p - 1))
        rem_dev = (act / ant - 1) * 100 if act and ant else None
        out.append({"mes": f["mes"], "contrato": f["contrato"], "futuros": dev, "rem": rem_dev,
                    "dif": None if dev is None or rem_dev is None else dev - rem_dev})
        f_ant, d_ant = f["ajuste"], vto
    return out


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .fu-box { position:relative; height:320px; margin-bottom:6px; }
  .fu-t td, .fu-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .fu-t td.num, .fu-t th.num { text-align:right; }
  .fu-t td.sec { font-weight:700; } .fu-t td.neg { color:var(--negativo); }
  .fu-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 10px; font-size:13px; color:var(--texto-2); }
  .fu-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:6px 6px; cursor:pointer; color:var(--texto-2); }
  .fu-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  @media (max-width:760px) { .fu-box { height:260px; } }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en';
  const L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
  const pct = (v, d) => v == null ? '–' : n(v, d) + '%';
  const MESES = ['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'], MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const mes = s => (en() ? MONTHS : MESES)[+s.slice(5, 7) - 1] + '-' + s.slice(2, 4);
  const fecha = s => s.split('-').reverse().join('/');
  const neg = v => v != null && v < 0 ? ' neg' : '';
  const root = document.getElementById('futuros-a3');
  let vista = 'ajuste', ch = null;
  function curva() {
    if (ch) ch.destroy();
    const f = P.filas, tasa = vista === 'tna';
    ch = new Chart(root.querySelector('#fu-curva'), { type:'line', data:{ labels:f.map(x => mes(x.mes)), datasets:[{
        data:f.map(x => tasa ? x.tna : x.ajuste), borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, borderWidth:1.5, pointRadius:4, tension:0 }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(), plugins:{ legend:{ display:false },
        tooltip:{ callbacks:{ label:c => { const x = f[c.dataIndex]; return `${x.contrato}: ${L('ajuste', 'settlement')} $ ${n(x.ajuste, 2)} · ${L('TNA', 'APR')} ${pct(x.tna, 2)} · ${x.dias} ${L('días', 'days')}`; } } } },
        scales:{ y:{ title:{ display:true, text:tasa ? L('TNA implícita (%)', 'Implied APR (%)') : L('Ajuste ($ por USD)', 'Settlement (ARS per USD)') } } } } });
    root.querySelectorAll('.fu-sel button').forEach(b => b.classList.toggle('on', b.dataset.v === vista));
  }
  function tabla() {
    root.querySelector('.fu-t').innerHTML = `<thead><tr><th>${L('Contrato', 'Contract')}</th><th>${L('Vencimiento', 'Expiry')}</th><th class="num">${L('Días', 'Days')}</th>
      <th class="num">${L('Precio', 'Price')}</th><th class="num">${L('Ajuste', 'Settlement')}</th><th class="num">${L('Var.', 'Chg.')}</th>
      <th class="num" title="${L('Ajuste / A3500 − 1', 'Settlement / A3500 − 1')}">${L('Tasa directa', 'Direct rate')}</th><th class="num">${L('TNA', 'APR')}</th><th class="num">${L('TEM', 'Monthly rate')}</th>
      <th class="num">${L('Volumen', 'Volume')}</th><th class="num">${L('Interés abierto', 'Open interest')}</th></tr></thead><tbody>` +
      P.filas.map(x => `<tr><td class="sec">${x.contrato}</td><td>${fecha(x.vencimiento)}</td><td class="num">${x.dias}</td>
        <td class="num">${n(x.precio, 2)}</td><td class="num">${n(x.ajuste, 2)}</td><td class="num${neg(x.var)}">${pct(x.var, 2)}</td>
        <td class="num${neg(x.directa)}">${pct(x.directa, 2)}</td><td class="num${neg(x.tna)}">${pct(x.tna, 2)}</td><td class="num${neg(x.tem)}">${pct(x.tem, 2)}</td>
        <td class="num">${n(x.volumen, 0)}</td><td class="num">${n(x.interes_abierto, 0)}</td></tr>`).join('') + '</tbody>';
  }
  function tramos() {
    const t = P.tramos.filter(x => x.futuros != null);
    if (!t.length) return;
    new Chart(root.querySelector('#fu-tramos'), { type:'bar', data:{ labels:t.map(x => mes(x.mes)), datasets:[
        { label:L('Futuros (fin de mes)', 'Futures (month-end)'), data:t.map(x => x.futuros), backgroundColor:TEMA.principal_1 },
        { label:L('REM (promedio mensual)', 'REM (monthly average)'), data:t.map(x => x.rem), backgroundColor:TEMA.principal_3 }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(), plugins:{ legend:{ display:true, position:'top' },
        tooltip:{ callbacks:{ label:c => `${c.dataset.label}: ${pct(c.raw, 2)}` } } },
        scales:{ y:{ title:{ display:true, text:L('Devaluación mensual (%)', 'Monthly depreciation (%)') } } } } });
    root.querySelector('.fu-tr').innerHTML = `<thead><tr><th>${L('Mes', 'Month')}</th><th class="num">${L('Futuros', 'Futures')}</th><th class="num">REM</th><th class="num">${L('Diferencia (pp)', 'Difference (pp)')}</th></tr></thead><tbody>` +
      t.map(x => `<tr><td class="sec">${mes(x.mes)}</td><td class="num${neg(x.futuros)}">${pct(x.futuros, 2)}</td><td class="num${neg(x.rem)}">${pct(x.rem, 2)}</td><td class="num${neg(x.dif)}">${n(x.dif, 2)}</td></tr>`).join('') + '</tbody>';
  }
  root.querySelectorAll('.fu-sel button').forEach(b => b.addEventListener('click', () => { vista = b.dataset.v; curva(); }));
  curva(); tabla(); tramos();
});
</script>"""

NOTA_ES = ("Cierres del {fecha} de A3 Mercados (API pública de cierres que usa su sitio, sin documentación oficial). "
           "Contratos de dólar futuro (DLR, USD 1.000 por contrato): vencen el último día hábil del mes y se liquidan al "
           "A3500 de ese día; el 31/12 no hay rueda ni A3500. Tasa directa = ajuste / A3500 − 1 (A3500 del {fecha}: "
           "{spot}); TNA = directa × 365 / días; TEM = (1 + directa)^(30 / días) − 1, con los días corridos al "
           "vencimiento. A3 publica su propia tasa implícita contra el mayorista contado ({spot_a3}); con ese spot la "
           "misma fórmula la reproduce{verif}. Volumen e interés abierto en contratos. Devaluación implícita por tramo: "
           "(ajuste del contrato / ajuste del anterior)^(30 / días entre vencimientos) − 1, el primero contra el A3500. "
           "REM ({rem}): variación del tipo de cambio PROMEDIO mensual que encuesta el REM (promedio de días hábiles del "
           "A3500) entre el mes del contrato y el anterior, con el promedio observado en los meses cerrados. No es la "
           "misma medida: los futuros comparan fin de mes contra fin de mes y el REM promedios, corridos medio mes.")
NOTA_EN = ("A3 Mercados closing prices of {fecha} (the public closing-prices API used by its website, not officially "
           "documented). Dollar futures (DLR, USD 1,000 per contract): they expire on the last business day of the "
           "month and settle at that day's A3500; there is no trading nor A3500 on December 31. Direct rate = "
           "settlement / A3500 − 1 (A3500 of {fecha}: {spot}); APR = direct × 365 / days; monthly rate = (1 + direct)^(30 "
           "/ days) − 1, using calendar days to expiry. A3 publishes its own implied rate against the wholesale spot "
           "({spot_a3}); with that spot the same formula reproduces it{verif}. Volume and open interest in contracts. "
           "Implied depreciation by segment: (contract settlement / previous settlement)^(30 / days between expiries) − "
           "1, the first one against the A3500. REM ({rem}): change in the monthly AVERAGE exchange rate surveyed by the "
           "REM (average of business days of the A3500) between the contract month and the previous one, with the "
           "observed average for past months. Not the same measure: futures compare month-end to month-end and the REM "
           "averages, half a month apart.")


def _num(v, dec, en):
    t = f"{v:,.{dec}f}"
    return t if en else t.replace(",", "@").replace(".", ",").replace("@", ".")


def html(panel: dict | None) -> str:
    if not panel or not panel.get("filas"):
        return '<p class="nota">Futuros de A3 no disponibles en esta corrida.</p>'
    f = pd.Timestamp(panel["fecha"]).strftime("%d/%m/%Y")
    sp = lambda en: (("ARS " if en else "$ ") + _num(panel["spot"], 4, en)) if panel.get("spot") else ("n/a" if en else "s/d")   # noqa: E731
    sa = lambda en: (("ARS " if en else "$ ") + _num(panel["spot_a3"], 2, en)) if panel.get("spot_a3") else ("n/a" if en else "s/d")   # noqa: E731
    v = panel.get("verif_max")
    ver_es = f" (diferencia máxima {_num(v, 3, False)} pp)" if v is not None else ""
    ver_en = f" (maximum difference {_num(v, 3, True)} pp)" if v is not None else ""
    r = panel.get("rem_encuesta")
    rem_es = f"encuesta del {pd.Timestamp(r):%d/%m/%Y}" if r else "no disponible en esta corrida"
    rem_en = f"survey of {pd.Timestamp(r):%d/%m/%Y}" if r else "not available in this run"
    nota = NOTA_ES.format(fecha=f, spot=sp(False), spot_a3=sa(False), verif=ver_es, rem=rem_es)
    nota_en = NOTA_EN.format(fecha=f, spot=sp(True), spot_a3=sa(True), verif=ver_en, rem=rem_en)
    datos = json.dumps(panel, ensure_ascii=False, default=float)
    return (CSS + '<div id="futuros-a3">'
            f'<h3 class="sub"{i18n.attr_en("Close of " + f)}>Cierre del {f}</h3>'
            f'<div class="fu-sel"><span{i18n.attr_en("View:")}>Ver:</span>'
            f'<button type="button" data-v="ajuste" class="on"{i18n.attr_en("Settlement")}>Ajuste</button>'
            f'<button type="button" data-v="tna"{i18n.attr_en("Implied APR")}>TNA implícita</button></div>'
            '<div class="fu-box"><canvas id="fu-curva"></canvas></div>'
            '<div class="tabla-scroll"><table class="tabla fu-t"></table></div>'
            f'<h3 class="sub"{i18n.attr_en("Implied monthly depreciation by segment vs. REM")}>'
            'Devaluación mensual implícita por tramo vs. REM</h3>'
            '<div class="fu-box"><canvas id="fu-tramos"></canvas></div>'
            '<div class="tabla-scroll"><table class="tabla fu-t fu-tr"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p></div>'
            + JS.replace("__PANEL__", datos))
