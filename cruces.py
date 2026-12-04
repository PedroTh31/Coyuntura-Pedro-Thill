"""Cruces macro-finanzas del día (ronda Twitter, Bloque 2.7, decisiones de Pedro del 04/12/2026).

Sólo con los precios del día (data912 no tiene historia de LECAP/CER/DL): se usan las curvas que la misma corrida ya
armó (panel de bonos en pesos de curva_pesos.py y futuros de A3 de futuros.py), interpoladas linealmente en días a
plazos fijos, SIN extrapolar (un plazo fuera del rango de una curva queda sin dato).

- Inflación breakeven (mensual) = (1 + TEM tasa fija) / (1 + TEM real de los CER cero cupón) − 1, contra la inflación
  mensual promedio (geométrica) que espera el REM para los meses del plazo (desde el mes en curso) y el último IPC.
- Devaluación implícita (mensual): bonos = (1 + TEM tasa fija) / (1 + TEM en dólares de los dollar linked) − 1;
  futuros = TEM de la tasa directa de cada contrato contra el A3500; REM = variación mensual promedio del tipo de cambio
  promedio que espera el REM entre el mes en curso y el mes del plazo.
- Carry trade cubierto (por contrato de futuros): (1 + TEM de la LECAP interpolada al vencimiento del contrato) /
  (1 + TEM implícita del futuro) − 1; positivo = una colocación en tasa fija rinde más que la devaluación que fija el
  futuro (ganancia en dólares con el tipo de cambio cubierto, antes de costos e impuestos).
"""
from __future__ import annotations

import json
from html import escape

import pandas as pd

import i18n

PLAZOS = (30, 90, 180, 365)


def curva(filas: list[dict], clase: str) -> list[tuple[int, float]]:
    """[(días, TEM %)] de una clase del panel de bonos en pesos, ordenada (un punto por plazo)."""
    pts = {}
    for f in filas:
        if f.get("clase") == clase and f.get("dias") and f.get("tem") is not None:
            pts[int(f["dias"])] = float(f["tem"])
    return sorted(pts.items())


def interpolar(pts: list[tuple[int, float]], dias: int) -> float | None:
    """Interpolación lineal en días, sin extrapolar."""
    if not pts or dias < pts[0][0] or dias > pts[-1][0]:
        return None
    for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
        if d0 <= dias <= d1:
            return v0 if d1 == d0 else v0 + (v1 - v0) * (dias - d0) / (d1 - d0)
    return pts[-1][1] if dias == pts[-1][0] else None


def _ratio(a, b):
    return None if a is None or b is None else ((1 + a / 100) / (1 + b / 100) - 1) * 100


def _media_geo(tasas):
    if not tasas or any(t is None for t in tasas):
        return None
    f = 1.0
    for t in tasas:
        f *= 1 + t / 100
    return (f ** (1 / len(tasas)) - 1) * 100


def armar(pesos: dict | None, fut: dict | None, inflacion_rem: dict, tc_rem: dict, prom_a3500: dict,
          ipc_ultimo: tuple | None, hoy: pd.Timestamp) -> dict | None:
    if not pesos and not fut:
        return None
    filas = (pesos or {}).get("filas") or []
    fija, real, dl = curva(filas, "tasa_fija"), curva(filas, "cer"), curva(filas, "dl")
    fut_pts = sorted((f["dias"], ((1 + f["directa"] / 100) ** (30 / f["dias"]) - 1) * 100)
                     for f in (fut or {}).get("filas") or [] if f.get("directa") is not None and f["dias"] > 0)
    m0 = hoy.to_period("M")
    plazos = []
    for d in PLAZOS:
        k = max(1, round(d / 30))
        meses = [m0 + i for i in range(k)]
        rem_inf = _media_geo([inflacion_rem.get(m, inflacion_rem.get("_resto")) for m in meses]) if inflacion_rem else None
        base, dest = tc_rem.get(m0, prom_a3500.get(m0)), tc_rem.get(m0 + k)
        rem_dev = ((dest / base) ** (1 / k) - 1) * 100 if base and dest else None
        tf, tr, td, tfu = interpolar(fija, d), interpolar(real, d), interpolar(dl, d), interpolar(fut_pts, d)
        plazos.append({"dias": d, "tem_fija": tf, "tem_real": tr, "tem_dl": td, "tem_futuro": tfu,
                       "breakeven": _ratio(tf, tr), "rem_inflacion": rem_inf,
                       "dev_bonos": _ratio(tf, td), "dev_futuros": tfu, "rem_dev": rem_dev})
    carry = []
    for f in (fut or {}).get("filas") or []:
        if f.get("directa") is None or f["dias"] <= 0:
            continue
        tfut = ((1 + f["directa"] / 100) ** (30 / f["dias"]) - 1) * 100
        tl = interpolar(fija, f["dias"])
        carry.append({"contrato": f["contrato"], "dias": f["dias"], "tem_lecap": tl, "tem_futuro": tfut,
                      "carry_mensual": _ratio(tl, tfut),
                      "carry_total": None if tl is None else ((1 + tl / 100) ** (f["dias"] / 30) / (1 + f["directa"] / 100) - 1) * 100})
    return {"fecha_pesos": (pesos or {}).get("fecha"), "fecha_futuros": (fut or {}).get("fecha"),
            "rem_encuesta": (pesos or {}).get("rem_encuesta") or (fut or {}).get("rem_encuesta"),
            "ipc": None if not ipc_ultimo else {"periodo": ipc_ultimo[0], "valor": ipc_ultimo[1]},
            "n": {"fija": len(fija), "cer": len(real), "dl": len(dl), "futuros": len(fut_pts)},
            "plazos": plazos, "carry": carry,
            "poca_liquidez": [] if (pesos or {}).get("hora") else
            [f["ticker"] for f in filas if f.get("clase") in ("tasa_fija", "cer", "dl") and f.get("ops") is not None
             and f["ops"] < (pesos or {}).get("min_ops", 50)]}


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .cx-box { position:relative; height:280px; margin-bottom:6px; }
  .cx-t td, .cx-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .cx-t td.num, .cx-t th.num { text-align:right; }
  .cx-t td.sec { font-weight:700; } .cx-t td.neg { color:var(--negativo); }
  @media (max-width:760px) { .cx-box { height:240px; } }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en', L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
  const pct = v => v == null ? '–' : n(v, 2) + '%';
  const neg = v => v != null && v < 0 ? ' neg' : '';
  const plazo = d => ({30:L('1 mes', '1 month'), 90:L('3 meses', '3 months'), 180:L('6 meses', '6 months'), 365:L('12 meses', '12 months')})[d] || d + L(' días', ' days');
  const root = document.getElementById('cruces-dia');
  const COL = [TEMA.principal_1, TEMA.principal_3, TEMA.principal_contexto];
  function barras(cv, labels, series) {
    new Chart(root.querySelector(cv), { type:'bar', data:{ labels, datasets:series.map((s, i) => ({ label:s[0], data:s[1],
        backgroundColor:s[1].map(v => v != null && v < 0 ? TEMA.negativo : COL[i]) })) },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(),
        plugins:{ legend:{ display:true, position:'top' }, tooltip:{ callbacks:{ label:c => `${c.dataset.label}: ${pct(c.raw)}` } } },
        scales:{ y:{ title:{ display:true, text:L('% mensual', '% monthly') } } } } });
  }
  const p = P.plazos;
  barras('#cx-be', p.map(x => plazo(x.dias)), [[L('Breakeven (bonos)', 'Breakeven (bonds)'), p.map(x => x.breakeven)],
    [L('REM', 'REM'), p.map(x => x.rem_inflacion)], [L('Último IPC', 'Latest CPI'), p.map(() => P.ipc ? P.ipc.valor : null)]]);
  root.querySelector('.cx-be').innerHTML = `<thead><tr><th>${L('Plazo', 'Term')}</th><th class="num">${L('TEM tasa fija', 'Fixed-rate monthly')}</th>
    <th class="num">${L('TEM real (CER)', 'Real monthly (CER)')}</th><th class="num">Breakeven</th><th class="num">REM</th></tr></thead><tbody>` +
    p.map(x => `<tr><td class="sec">${plazo(x.dias)}</td><td class="num">${pct(x.tem_fija)}</td><td class="num${neg(x.tem_real)}">${pct(x.tem_real)}</td>
      <td class="num${neg(x.breakeven)}">${pct(x.breakeven)}</td><td class="num">${pct(x.rem_inflacion)}</td></tr>`).join('') + '</tbody>';
  barras('#cx-dev', p.map(x => plazo(x.dias)), [[L('Bonos (fija vs. DL)', 'Bonds (fixed vs. DL)'), p.map(x => x.dev_bonos)],
    [L('Futuros A3', 'A3 futures'), p.map(x => x.dev_futuros)], ['REM', p.map(x => x.rem_dev)]]);
  root.querySelector('.cx-dev').innerHTML = `<thead><tr><th>${L('Plazo', 'Term')}</th><th class="num">${L('TEM en dólares (DL)', 'USD monthly (DL)')}</th>
    <th class="num">${L('Bonos', 'Bonds')}</th><th class="num">${L('Futuros', 'Futures')}</th><th class="num">REM</th></tr></thead><tbody>` +
    p.map(x => `<tr><td class="sec">${plazo(x.dias)}</td><td class="num${neg(x.tem_dl)}">${pct(x.tem_dl)}</td><td class="num${neg(x.dev_bonos)}">${pct(x.dev_bonos)}</td>
      <td class="num">${pct(x.dev_futuros)}</td><td class="num">${pct(x.rem_dev)}</td></tr>`).join('') + '</tbody>';
  const c = P.carry.filter(x => x.carry_mensual != null);
  if (c.length) barras('#cx-carry', c.map(x => x.contrato), [[L('Carry cubierto (TEM)', 'Covered carry (monthly)'), c.map(x => x.carry_mensual)]]);
  root.querySelector('.cx-carry').innerHTML = `<thead><tr><th>${L('Contrato', 'Contract')}</th><th class="num">${L('Días', 'Days')}</th>
    <th class="num">${L('TEM LECAP', 'LECAP monthly')}</th><th class="num">${L('TEM futuro', 'Futures monthly')}</th><th class="num">${L('Carry mensual', 'Monthly carry')}</th>
    <th class="num">${L('Carry al vencimiento', 'Carry to expiry')}</th></tr></thead><tbody>` +
    P.carry.map(x => `<tr><td class="sec">${x.contrato}</td><td class="num">${x.dias}</td><td class="num">${pct(x.tem_lecap)}</td><td class="num">${pct(x.tem_futuro)}</td>
      <td class="num${neg(x.carry_mensual)}">${pct(x.carry_mensual)}</td><td class="num${neg(x.carry_total)}">${pct(x.carry_total)}</td></tr>`).join('') + '</tbody>';
});
</script>"""

NOTA_ES = ("Precios del {fp} (bonos en pesos: {nf} de tasa fija, {nc} CER cero cupón y {nd} dollar linked del panel de "
           "Bonos en pesos) y cierres de A3 del {ff} ({nu} contratos). Sólo la foto del día: data912 no publica historia de "
           "estos títulos. Cada curva se interpola linealmente en días a 1, 3, 6 y 12 meses, sin extrapolar (fuera del rango "
           "de una curva, sin dato). Breakeven = (1 + TEM tasa fija) / (1 + TEM real CER) − 1; no corrige el rezago del CER "
           "(10 días hábiles) ni el del IPC. REM ({rem}): inflación mensual promedio (geométrica) esperada para los meses del "
           "plazo desde el mes en curso, con los IPC ya publicados en lugar del pronóstico; devaluación: variación mensual "
           "promedio del tipo de cambio promedio esperado entre el mes en curso y el del plazo. Último IPC: {ipc}. "
           "Devaluación implícita de los bonos = (1 + TEM tasa fija) / (1 + TEM en dólares de los dollar linked) − 1; de los "
           "futuros = (1 + tasa directa contra el A3500)^(30 / días) − 1. Carry cubierto = (1 + TEM de la LECAP interpolada "
           "al vencimiento del contrato) / (1 + TEM del futuro) − 1, antes de costos, impuestos y márgenes de garantía. Los "
           "títulos con poca liquidez (◦ en Bonos en pesos) entran igual en las curvas{liq}.")
NOTA_EN = ("Prices of {fp} (peso bonds: {nf} fixed-rate, {nc} zero-coupon CER and {nd} dollar-linked from the Peso bonds "
           "panel) and A3 closes of {ff} ({nu} contracts). Today's snapshot only: data912 does not publish history for these "
           "securities. Each curve is linearly interpolated in days at 1, 3, 6 and 12 months, without extrapolation (outside "
           "a curve's range, no data). Breakeven = (1 + fixed-rate monthly rate) / (1 + CER real monthly rate) − 1; it does "
           "not correct for the CER lag (10 business days) or the CPI lag. REM ({rem}): average (geometric) monthly "
           "inflation expected for the months of the term from the current month, with already published CPI instead of "
           "the forecast; depreciation: average monthly change of the expected average exchange rate between the current "
           "month and the term's month. Latest CPI: {ipc}. Implied depreciation from bonds = (1 + fixed-rate monthly) / (1 + "
           "dollar-linked USD monthly) − 1; from futures = (1 + direct rate against the A3500)^(30 / days) − 1. Covered "
           "carry = (1 + LECAP monthly rate interpolated at the contract's expiry) / (1 + futures monthly rate) − 1, before "
           "costs, taxes and margin requirements. Low-liquidity securities (◦ in Peso bonds) are still used in the curves{liq_en}.")


def html(panel: dict | None, link_fiscal: str | None = None) -> str:
    if not panel:
        return '<p class="nota">Cruces del día no disponibles en esta corrida.</p>'
    fd = lambda s: pd.Timestamp(s).strftime("%d/%m/%Y") if s else "s/d"   # noqa: E731
    r = panel.get("rem_encuesta")
    ipc = panel.get("ipc")
    ipc_es = f"{ipc['valor']:.1f}% en {ipc['periodo']}".replace(".", ",") if ipc else "s/d"
    ipc_en = f"{ipc['valor']:.1f}% in {ipc['periodo']}" if ipc else "n/a"
    n = panel["n"]
    kw = dict(fp=fd(panel.get("fecha_pesos")), ff=fd(panel.get("fecha_futuros")), nf=n["fija"], nc=n["cer"], nd=n["dl"],
              nu=n["futuros"])
    liq = panel.get("poca_liquidez") or []
    kw["liq"] = f"; hoy: {', '.join(liq)}" if liq else ""
    kw["liq_en"] = f"; today: {', '.join(liq)}" if liq else ""
    nota = NOTA_ES.format(rem=f"encuesta del {fd(r)}" if r else "no disponible", ipc=ipc_es, **kw)
    nota_en = NOTA_EN.format(rem=f"survey of {fd(r)}" if r else "not available", ipc=ipc_en, **kw)
    h3 = lambda es, en: f'<h3 class="sub"{i18n.attr_en(en)}>{es}</h3>'   # noqa: E731
    fiscal = (f'<p class="bajada"{i18n.attr_en_html(escape("Country risk against the fiscal result: see <a href=" + chr(34) + link_fiscal + chr(34) + ">Does the market reward the fiscal improvement?</a> in Fiscal and debt."))}>'
              f'Riesgo país contra resultado fiscal: ver <a href="{link_fiscal}">¿El mercado premia la mejora fiscal?</a> en Fiscal y deuda.</p>'
              if link_fiscal else "")
    return (CSS + '<div id="cruces-dia">'
            + h3("Inflación breakeven vs. REM e IPC", "Breakeven inflation vs. REM and CPI")
            + '<div class="cx-box"><canvas id="cx-be"></canvas></div><div class="tabla-scroll"><table class="tabla cx-t cx-be"></table></div>'
            + h3("Devaluación implícita: bonos, futuros y REM", "Implied depreciation: bonds, futures and REM")
            + '<div class="cx-box"><canvas id="cx-dev"></canvas></div><div class="tabla-scroll"><table class="tabla cx-t cx-dev"></table></div>'
            + h3("Carry trade cubierto con futuros", "Carry trade covered with futures")
            + '<div class="cx-box"><canvas id="cx-carry"></canvas></div><div class="tabla-scroll"><table class="tabla cx-t cx-carry"></table></div>'
            + fiscal
            + f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p></div>'
            + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False, default=float)))
