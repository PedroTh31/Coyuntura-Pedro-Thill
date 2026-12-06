"""Calendario de pagos de los títulos públicos (ronda Twitter, Bloque 2.6, 04/12/2026).

Un evento por título y fecha de pago, en los próximos `MESES` meses, de los mismos universos que los paneles:
- Bonos en dólares (`bonos_usd:` del yaml): renta y amortización por 100 de VN original del flujo de fondos del MAE
  (`emisiones/flujofondos/{ticker}`) o, para los que el MAE no publica, de las condiciones oficiales transcriptas
  (`fuentes/flujos_bonos_oficiales.yaml`: cupón 30/360 y amortización íntegra al vencimiento).
- Bonos en pesos (los títulos del panel de curva_pesos.py): el pago final de cada uno (tasa fija: el monto por 100 VN
  que surge de su TEM de emisión; CER, TAMAR, duales y dollar linked: el concepto, sin un monto que dependa de índices
  futuros) y los cupones de los CER con cupón (`fuentes/cupones_pesos.yaml`, por 100 VN original sin ajustar por CER).
Días sin rueda ni liquidación: los feriados del calendario del monitor (`calendario.yaml`: nacionales y especiales que
alcanzan al BCRA y BYMA; los de un año no publicado todavía van marcados como provisorios). Un pago que cae en un día
no hábil se marca; la fecha que se muestra es la de las condiciones (o la del MAE), sin moverla.
"""
from __future__ import annotations

import json
from datetime import date
from html import escape

import pandas as pd

import bonos_usd
import calendario_indec as C
import curva_pesos
import i18n

MESES = 12
FAMILIAS_PESOS = {"tasa_fija": "Tasa fija", "cer": "CER", "cer_cupon": "CER con cupón", "tamar": "TAMAR",
                  "dual": "Duales", "dl": "Dollar linked"}
FAMILIAS_EN = {"Bonares": "Bonares", "Globales": "Globals", "Bopreales": "Bopreales", "Tasa fija": "Fixed rate",
               "CER": "CER", "CER con cupón": "CER with coupon", "TAMAR": "TAMAR", "Duales": "Dual", "Dollar linked": "Dollar linked"}


def _concepto(renta: float, amort: float, final: bool) -> str:
    if final:
        return "vencimiento"
    if renta and amort:
        return "renta_amortizacion"
    return "amortizacion" if amort else "renta"


def eventos_usd(universo: list[dict], flujo_mae, oficiales: dict, desde: date, hasta: date) -> tuple[list, list]:
    """(eventos, faltan) de los bonos en dólares."""
    ev, faltan = [], []
    for b in universo:
        t = b["ticker"]
        try:
            if t in oficiales:
                fl = bonos_usd.flujos_oficiales(oficiales[t])
                venc = pd.Timestamp(oficiales[t]["vencimiento"])
                pagos = [(f.date(), m - (100.0 if f == venc else 0.0), 100.0 if f == venc else 0.0) for f, m in fl]
                origen = "oficial"
            else:
                ff = flujo_mae(t)
                pagos = [(pd.Timestamp(x["fechaPago"][:10]).date(), float(x.get("renta") or 0), float(x.get("amortizacion") or 0))
                         for x in (ff or {}).get("detalle") or []]
                origen = "MAE"
        except Exception as e:
            faltan.append({"ticker": t, "motivo": f"sin flujo de fondos ({type(e).__name__})"})
            continue
        if not pagos:
            faltan.append({"ticker": t, "motivo": "sin flujo de fondos"})
            continue
        ultimo = max(d for d, _, _ in pagos)
        for d, renta, amort in pagos:
            if desde <= d <= hasta:
                ev.append({"fecha": d.isoformat(), "ticker": t, "familia": b["familia"], "moneda": "usd",
                           "concepto": _concepto(renta, amort, d == ultimo), "renta": round(renta, 4),
                           "amortizacion": round(amort, 4), "monto": round(renta + amort, 4), "origen": origen})
    return ev, faltan


def eventos_pesos(filas: list[dict], cond_cupon: dict, desde: date, hasta: date) -> list:
    """Eventos de los títulos del panel de bonos en pesos (curva_pesos.armar()["filas"])."""
    ev = []
    for f in filas:
        clase, t = f["clase"], f["ticker"]
        fam = FAMILIAS_PESOS.get(clase, clase)
        if clase == "cer_cupon":
            cond = cond_cupon.get(t)
            if not cond:
                continue
            fl = curva_pesos.flujos_cupon(cond)
            ultimo = max(x["fecha"] for x in fl)
            for x in fl:
                if desde <= x["fecha"] <= hasta:
                    ev.append({"fecha": x["fecha"].isoformat(), "ticker": t, "familia": fam, "moneda": "ars", "ajuste": "cer",
                               "concepto": _concepto(x["interes"], x["amortizacion"], x["fecha"] == ultimo),
                               "renta": round(x["interes"], 4), "amortizacion": round(x["amortizacion"], 4),
                               "monto": round(x["interes"] + x["amortizacion"], 4), "origen": "condiciones"})
            continue
        d = date.fromisoformat(f["vencimiento"])
        if not desde <= d <= hasta:
            continue
        e = {"fecha": d.isoformat(), "ticker": t, "familia": fam, "moneda": "ars", "concepto": "vencimiento", "origen": "panel"}
        if clase == "tasa_fija" and f.get("pago_final"):
            e["monto"] = f["pago_final"]
        else:
            e["ajuste"] = ("fija_tamar" if f.get("subclase") == "fija_tamar"
                           else {"cer": "cer", "tamar": "tamar", "dual": "dual", "dl": "dl"}.get(clase))
        ev.append(e)
    return ev


def armar(eventos: list, feriados: dict, provisorios: set, desde: date, hasta: date) -> dict:
    """Panel: eventos ordenados + días sin rueda (feriados de lunes a viernes en la ventana) + marca de no hábil."""
    no_hab = set(feriados)
    for e in eventos:
        d = date.fromisoformat(e["fecha"])
        e["no_habil"] = not C.es_habil(d, no_hab)
    sin_rueda = [{"fecha": d.isoformat(), "nombre": n, "nombre_en": i18n.traducir(n) or n, "provisorio": d.year in provisorios}
                 for d, n in sorted(feriados.items()) if desde <= d <= hasta and d.weekday() < 5]
    eventos = sorted(eventos, key=lambda e: (e["fecha"], e["moneda"] != "usd", e["ticker"]))
    return {"desde": desde.isoformat(), "hasta": hasta.isoformat(), "eventos": eventos, "sin_rueda": sin_rueda}


def eventos_agenda(panel: dict | None, url: str) -> list[dict]:
    """Bloque 3 (Agenda): un evento por día con pagos de deuda, en el formato de calendario_externo.eventos
    (organismo "Deuda", estado 'fijo', link a la página de pagos). Lo que vence se nombra aparte de la renta y las
    amortizaciones."""
    por_dia: dict[str, dict] = {}
    for e in (panel or {}).get("eventos", []):
        d = por_dia.setdefault(e["fecha"], {"usd": [], "ars": [], "vence": []})
        lista = d["vence"] if e["concepto"] == "vencimiento" else d[e["moneda"]]
        if e["ticker"] not in lista:
            lista.append(e["ticker"])
    salida = []
    for f, d in sorted(por_dia.items()):
        es, en = [], []
        if d["usd"]:
            es.append("en dólares: " + ", ".join(d["usd"])); en.append("in dollars: " + ", ".join(d["usd"]))
        if d["ars"]:
            es.append("en pesos: " + ", ".join(d["ars"])); en.append("in pesos: " + ", ".join(d["ars"]))
        if d["vence"]:
            es.append("vencen " + ", ".join(d["vence"])); en.append("maturing: " + ", ".join(d["vence"]))
        salida.append({"org": "pagos", "organismo": "Deuda", "tipo": "pago", "fecha": f, "fecha_ar": f, "hora": None,
                       "hora_ar": None, "hora_txt": "", "estado": "fijo", "link": url, "url": url, "en_mail": True,
                       "titulo": "Pagos de deuda: " + " · ".join(es), "titulo_en": "Debt payments: " + " · ".join(en)})
    return salida


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .pg-sel { display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; margin:6px 0 12px; font-size:13px; color:var(--texto-2); }
  .pg-sel select { font:inherit; padding:4px 6px; border:1px solid var(--borde, #d9dee4); background:#fff; color:var(--texto); }
  .pg-t td, .pg-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .pg-t td.num, .pg-t th.num { text-align:right; }
  .pg-t td.sec { font-weight:700; }
  .pg-t tr.mes td { font-weight:700; padding-top:14px; border-bottom:1px solid var(--texto-3); color:var(--texto); }
  .pg-t tr.fer td { color:var(--texto-3); font-style:italic; }
  .pg-nh { color:var(--negativo); font-size:12px; }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en', L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d});
  const FAM_EN = __FAM_EN__;
  const MESES = ['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'];
  const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
  const DIAS = ['dom','lun','mar','mié','jue','vie','sáb'], DAYS = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
  const dia = s => { const d = new Date(s + 'T12:00:00'); return `${(en() ? DAYS : DIAS)[d.getDay()]} ${s.slice(8, 10)}/${s.slice(5, 7)}`; };
  const CONC = {vencimiento:['Vencimiento', 'Maturity'], renta:['Renta', 'Interest'], amortizacion:['Amortización', 'Amortization'],
                renta_amortizacion:['Renta y amortización', 'Interest and amortization']};
  const AJ = {cer:['× CER', '× CER'], tamar:['según la TAMAR', 'per TAMAR'], dual:['el mayor entre CER y TAMAR + margen', 'the higher of CER and TAMAR + margin'],
              dl:['100 USD al A3500', 'USD 100 at the A3500'],
              fija_tamar:['el mayor entre la tasa fija y la TAMAR', 'the higher of the fixed rate and TAMAR']};
  const root = document.getElementById('calendario-pagos');
  const sm = root.querySelector('[data-f="moneda"]'), sf = root.querySelector('[data-f="familia"]'), st = root.querySelector('[data-f="ticker"]');
  function opciones() {
    const m = sm.value, ev = P.eventos.filter(e => !m || e.moneda === m);
    const fams = [...new Set(ev.map(e => e.familia))], fa = fams.includes(sf.value) ? sf.value : '';
    sf.innerHTML = `<option value="">${L('Todas', 'All')}</option>` + fams.map(f => `<option value="${f}"${f === fa ? ' selected' : ''}>${en() ? (FAM_EN[f] || f) : f}</option>`).join('');
    const ts = [...new Set(ev.filter(e => !fa || e.familia === fa).map(e => e.ticker))].sort(), tk = ts.includes(st.value) ? st.value : '';
    st.innerHTML = `<option value="">${L('Todos', 'All')}</option>` + ts.map(t => `<option${t === tk ? ' selected' : ''}>${t}</option>`).join('');
  }
  function dibujar() {
    const m = sm.value, fa = sf.value, tk = st.value;
    const ev = P.eventos.filter(e => (!m || e.moneda === m) && (!fa || e.familia === fa) && (!tk || e.ticker === tk));
    const filas = ev.map(e => ({f:e.fecha, e})).concat(tk || fa ? [] : P.sin_rueda.map(s => ({f:s.fecha, s})));
    filas.sort((a, b) => a.f < b.f ? -1 : a.f > b.f ? 1 : (a.s ? -1 : 1));
    let mes = '', html = `<thead><tr><th>${L('Fecha', 'Date')}</th><th>${L('Título', 'Bond')}</th><th>${L('Familia', 'Family')}</th>
      <th>${L('Moneda', 'Currency')}</th><th>${L('Concepto', 'Item')}</th><th class="num">${L('Renta', 'Interest')}</th>
      <th class="num">${L('Amortización', 'Amortization')}</th><th class="num">${L('Total por 100 VN', 'Total per 100 FV')}</th></tr></thead><tbody>`;
    filas.forEach(x => {
      const k = x.f.slice(0, 7);
      if (k !== mes) { mes = k; html += `<tr class="mes"><td colspan="8">${(en() ? MONTHS : MESES)[+k.slice(5) - 1]} ${k.slice(0, 4)}</td></tr>`; }
      if (x.s) { html += `<tr class="fer"><td>${dia(x.f)}</td><td colspan="7">${L('Sin rueda ni liquidación', 'No trading or settlement')}: ${en() ? x.s.nombre_en : x.s.nombre}${x.s.provisorio ? L(' (provisorio)', ' (provisional)') : ''}</td></tr>`; return; }
      const e = x.e, mon = e.moneda === 'usd' ? 'USD' : (e.ajuste === 'dl' ? L('pesos (dollar linked)', 'pesos (dollar linked)') : L('pesos', 'pesos'));
      const aj = e.ajuste ? L(AJ[e.ajuste][0], AJ[e.ajuste][1]) : '';
      const tot = e.monto != null ? n(e.monto, 4) + (e.ajuste === 'cer' ? ' × CER' : '') : aj;
      html += `<tr><td>${dia(e.fecha)}${e.no_habil ? ` <span class="pg-nh" title="${L('cae en un día no hábil', 'falls on a non-business day')}">${L('no hábil', 'non-business day')}</span>` : ''}</td>
        <td class="sec">${e.ticker}</td><td>${en() ? (FAM_EN[e.familia] || e.familia) : e.familia}</td><td>${mon}</td>
        <td>${L(CONC[e.concepto][0], CONC[e.concepto][1])}</td><td class="num">${e.renta != null ? n(e.renta, 4) : '–'}</td>
        <td class="num">${e.amortizacion != null ? n(e.amortizacion, 4) : '–'}</td><td class="num">${tot}</td></tr>`;
    });
    if (!filas.length) html += `<tr><td colspan="8">${L('Sin pagos en la ventana con este filtro.', 'No payments in the window with this filter.')}</td></tr>`;
    root.querySelector('.pg-t').innerHTML = html + '</tbody>';
  }
  sm.addEventListener('change', () => { opciones(); dibujar(); });
  sf.addEventListener('change', () => { opciones(); dibujar(); });
  st.addEventListener('change', dibujar);
  opciones(); dibujar();
});
</script>"""

NOTA_ES = ("Pagos del {desde} al {hasta} por 100 de valor nominal original. Bonos en dólares (Bonares, Globales y "
           "Bopreales): renta y amortización del flujo de fondos del MAE o, para los AO que el MAE no publica, de las "
           "condiciones de su llamado a licitación (Secretaría de Finanzas). Bonos en pesos: los títulos del panel de "
           "bonos en pesos; tasa fija = 100 × (1 + TEM de emisión)^(días 30/360 / 30); CER, TAMAR, duales y dollar "
           "linked pagan según índices que todavía no se conocen, así que va el concepto y no un monto; los CER con "
           "cupón, renta y amortización por 100 VN original a multiplicar por el coeficiente CER. Fechas tal como figuran "
           "en las condiciones de emisión o en el MAE; las que caen en un día no hábil van marcadas (las condiciones "
           "transcriptas de los AO dicen que el pago se hace el día hábil siguiente). Días sin rueda ni liquidación: "
           "feriados nacionales y especiales que alcanzan al BCRA y BYMA (calendario del monitor; los del año "
           "siguiente, provisorios hasta que el Gobierno los publica).{faltan}")
NOTA_EN = ("Payments from {desde} to {hasta} per 100 of original face value. Dollar bonds (Bonares, Globals and "
           "Bopreales): interest and amortization from the MAE cash-flow schedule or, for the AO bonds the MAE does not "
           "publish, from the terms of their auction call (Finance Secretariat). Peso bonds: the securities in the peso "
           "bond panel; fixed rate = 100 × (1 + issue monthly rate)^(30/360 days / 30); CER, TAMAR, dual and dollar-linked "
           "bonds pay according to indices not yet known, so the item is shown without an amount; CER bonds with coupon: "
           "interest and amortization per 100 original face value, to be multiplied by the CER coefficient. Dates as in "
           "the issue terms or the MAE; those falling on a non-business day are flagged (the transcribed AO terms say "
           "payment is made on the next business day). Days without trading or settlement: national holidays and special "
           "ones covering the BCRA and BYMA (the monitor's calendar; next year's, provisional until the Government "
           "publishes them).{faltan}")


def html(panel: dict | None, faltan: list | None = None) -> str:
    if not panel or not panel.get("eventos"):
        return '<p class="nota">Calendario de pagos no disponible en esta corrida.</p>'
    fd = lambda s: pd.Timestamp(s).strftime("%d/%m/%Y")   # noqa: E731
    fl_es = f" Sin flujo en esta corrida: {', '.join(f['ticker'] for f in faltan)}." if faltan else ""
    fl_en = f" No cash flow in this run: {', '.join(f['ticker'] for f in faltan)}." if faltan else ""
    nota = NOTA_ES.format(desde=fd(panel["desde"]), hasta=fd(panel["hasta"]), faltan=fl_es)
    nota_en = NOTA_EN.format(desde=fd(panel["desde"]), hasta=fd(panel["hasta"]), faltan=fl_en)
    sel = ('<div class="pg-sel">'
           f'<label><span{i18n.attr_en("Currency")}>Moneda</span> <select data-f="moneda"><option value=""{i18n.attr_en("All")}>Todas</option>'
           f'<option value="usd"{i18n.attr_en("Dollars")}>Dólares</option><option value="ars"{i18n.attr_en("Pesos")}>Pesos</option></select></label>'
           f'<label><span{i18n.attr_en("Family")}>Familia</span> <select data-f="familia"></select></label>'
           f'<label><span{i18n.attr_en("Bond")}>Título</span> <select data-f="ticker"></select></label></div>')
    return (CSS + '<div id="calendario-pagos">'
            f'<h3 class="sub"{i18n.attr_en("Next 12 months")}>Próximos 12 meses</h3>' + sel
            + '<div class="tabla-scroll"><table class="tabla pg-t"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p></div>'
            + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False))
                .replace("__FAM_EN__", json.dumps(FAMILIAS_EN, ensure_ascii=False)))
