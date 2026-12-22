"""Mejoras de Norberto, Bloque 2: exportaciones por sector, al estilo del ICA del INDEC, con el salario de cada sector.

Funciones puras: `armar` lee el histórico (subrubros del ICA del dataset 75 de datos.gob.ar y remuneraciones por rama
del OEDE, ya guardadas por la corrida) según el bloque `comex_sectores:` de indicadores.yaml, y `html` lo dibuja.
Cada sector es la SUMA de sus subrubros (no los "complejos exportadores" del INDEC, que son anuales). Variación
interanual, intermensual y acumulado del año contra el mismo período del año anterior; las calcula Python para la
tabla y el navegador (mismas fórmulas) para el gráfico del sector y la variación que se elijan.
Salario: remuneración promedio por todo concepto de la rama asociada (incluye aguinaldo), su variación real
interanual (deflactada por el IPC nivel general), en dólares (A3500 promedio del mes) y contra el promedio privado."""
from __future__ import annotations

import json
from html import escape

import pandas as pd

import i18n
from tema import TEMA

DESDE = "2019-01"          # el gráfico muestra desde acá (el cálculo del acumulado usa también el año anterior)
IPC = "IPC nivel general (índice)"
A3500 = "Dólar mayorista (A3500)"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _mensual(historico: pd.DataFrame, nombre: str, media: bool = False) -> pd.Series:
    g = historico[historico["indicador"] == nombre].dropna(subset=["valor"])
    if g.empty:
        return pd.Series(dtype=float)
    s = pd.Series(g["valor"].astype(float).values, index=pd.to_datetime(g["fecha"]).dt.to_period("M"))
    if media:   # diaria -> promedio del mes
        return s.groupby(level=0).mean().sort_index()
    return s[~s.index.duplicated(keep="last")].sort_index()


def _var(a, b):
    return (a / b - 1) * 100 if a is not None and b not in (None, 0) else None


def _val(s: pd.Series, p: pd.Period):
    return float(s[p]) if p in s.index and pd.notna(s[p]) else None


def _acum(s: pd.Series, p: pd.Period):
    meses = pd.period_range(pd.Period(f"{p.year}-01", "M"), p, freq="M")
    return float(s[meses].sum()) if all(m in s.index for m in meses) else None


def variaciones(s: pd.Series, p: pd.Period) -> dict:
    """Monto del mes `p`, var. i.a., var. m/m y acumulado del año contra el mismo período del año anterior."""
    return {"monto": _val(s, p), "ia": _var(_val(s, p), _val(s, p - 12)), "mm": _var(_val(s, p), _val(s, p - 1)),
            "acum_ia": _var(_acum(s, p), _acum(s, p - 12))}


def sumar(historico: pd.DataFrame, nombres: list[str]) -> pd.Series:
    """Suma mes a mes de los subrubros; un mes al que le falta alguno no entra (no se suma a medias)."""
    partes = [_mensual(historico, n) for n in nombres]
    if any(p.empty for p in partes):
        return pd.Series(dtype=float)
    df = pd.concat(partes, axis=1)
    return df.dropna().sum(axis=1)


def _salario(historico, nombre, total, ipc, tc):
    w = _mensual(historico, nombre)
    if w.empty:
        return None
    p = w.index.max()
    v, ant = _val(w, p), _val(w, p - 12)
    real = None
    if ant and _val(ipc, p) and _val(ipc, p - 12):
        real = ((v / ant) / (_val(ipc, p) / _val(ipc, p - 12)) - 1) * 100
    t = _val(total, p)
    usd = v / _val(tc, p) if _val(tc, p) else None
    return {"mes": str(p), "valor": v, "real_ia": real, "usd": usd, "veces": v / t if t else None}


def armar(historico: pd.DataFrame, cfg: dict | None) -> dict | None:
    """None si falta el bloque del yaml, el total o algún sector entero."""
    if not cfg or not cfg.get("sectores"):
        return None
    total = _mensual(historico, cfg["total"])
    sect = [(s, sumar(historico, s["series"])) for s in cfg["sectores"]]
    if total.empty or any(v.empty for _, v in sect):
        return None
    comun = set(total.index).intersection(*(set(v.index) for _, v in sect))
    if not comun:
        return None
    per = max(comun)
    meses = pd.period_range(pd.Period(DESDE, "M"), per, freq="M")
    previos = pd.period_range(pd.Period(DESDE, "M") - 12, per, freq="M")   # para el acumulado del primer año

    def arr(s):
        return [round(float(s[m]), 3) if m in s.index else None for m in previos]

    w_total = _mensual(historico, cfg.get("salario_total", ""))
    ipc, tc = _mensual(historico, IPC), _mensual(historico, A3500, media=True)
    sal_total = _salario(historico, cfg.get("salario_total", ""), w_total, ipc, tc) if not w_total.empty else None
    filas = []
    for s, v in sect:
        f = variaciones(v, per)
        f["pct"] = f["monto"] / float(total[per]) * 100 if f["monto"] is not None else None
        filas.append({"clave": s["clave"], "es": s["es"], "en": s["en"], "rama_es": s.get("rama_es", ""),
                      "rama_en": s.get("rama_en", ""), "v": arr(v), **f,
                      "salario": _salario(historico, s["salario"], w_total, ipc, tc) if s.get("salario") else None})
    tot = variaciones(total, per)
    tot["pct"] = 100.0
    otros = tot["monto"] - sum(f["monto"] for f in filas)
    return {"periodo": str(per), "desde": DESDE, "meses": [str(m) for m in previos], "total": {**tot, "v": arr(total)},
            "sectores": sorted(filas, key=lambda f: -f["monto"]), "otros": otros, "salario_total": sal_total}


# ---------------------------------------------------------------------------------------------------------------
def _n(v: float, dec: int = 0) -> str:
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _rot_mes(p: str, en: bool) -> str:
    q = pd.Period(p, "M")
    return f"{(MESES_EN if en else MESES)[q.month - 1]}-{q.year % 100:02d}"


def _pct(v) -> str:
    if v is None:
        return '<td class="cs-num">s/d</td>'
    cls = " neg" if v < 0 else ""
    return f'<td class="cs-num{cls}">{"+" if v > 0 else ""}{_n(v, 1)}%</td>'


def _tabla(panel: dict) -> str:
    def fila(nombre_es, nombre_en, f, clave, negrita=False):
        tag = "th" if negrita else "td"
        return (f'<tr data-cs="{clave}"><{tag} class="cs-nom"{i18n.attr_en(nombre_en)}>{escape(nombre_es)}</{tag}>'
                f'<td class="cs-num">{_n(f["monto"])}</td><td class="cs-num">{_n(f["pct"], 1)}%</td>'
                + _pct(f["ia"]) + _pct(f["mm"]) + _pct(f["acum_ia"]) + "</tr>")
    filas = "".join(fila(s["es"], s["en"], s, s["clave"]) for s in panel["sectores"])
    mes_es, mes_en = _rot_mes(panel["periodo"], False), _rot_mes(panel["periodo"], True)
    enc = (f'<tr><th{i18n.attr_en("Sector")}>Sector</th><th class="cs-num"{i18n.attr_en(f"{mes_en} (USD M)")}>{mes_es} (USD M)</th>'
           f'<th class="cs-num"{i18n.attr_en("Share")}>Part.</th><th class="cs-num"{i18n.attr_en("y/y")}>i.a.</th>'
           f'<th class="cs-num"{i18n.attr_en("m/m")}>m/m</th><th class="cs-num"{i18n.attr_en("YTD y/y")}>Acum. i.a.</th></tr>')
    otros = (f'<tr><td class="cs-nom"{i18n.attr_en("Other products")}>Otros productos</td>'
             f'<td class="cs-num">{_n(panel["otros"])}</td>'
             f'<td class="cs-num">{_n(panel["otros"] / panel["total"]["monto"] * 100, 1)}%</td><td></td><td></td><td></td></tr>')
    return (f'<table class="tabla cs-tabla"><thead>{enc}</thead><tbody>{filas}{otros}'
            + fila("Exportaciones totales", "Total exports", panel["total"], "total", True) + "</tbody></table>")


CSS = """<style>
#comex-sectores .cs-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 4px; font-size:var(--t-m, 15px); color:var(--texto-2); }
#comex-sectores .cs-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:4px 7px;
  cursor:pointer; color:var(--texto-2); min-height:44px; }
#comex-sectores .cs-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
#comex-sectores .cs-res { font-size:var(--t-m, 15px); margin:10px 0 4px; }
#comex-sectores .cs-res b { color:var(--principal-1); }
#comex-sectores .cs-box { position:relative; height:320px; margin:6px 0 10px; }
#comex-sectores .cs-sal { border-left:3px solid var(--principal-1); padding:6px 12px; margin:10px 0 16px; font-size:var(--t-m, 15px); }
#comex-sectores .cs-sal .cs-sal-t { font-size:var(--t-xs, 11px); font-weight:600; letter-spacing:.06em; text-transform:uppercase; color:var(--texto-2); }
#comex-sectores .cs-sal b { color:var(--principal-1); }
#comex-sectores .cs-tabla .cs-num { text-align:right; font-variant-numeric:tabular-nums; }
#comex-sectores .cs-tabla .neg { color:var(--negativo); }
#comex-sectores .cs-tabla tr.on td, #comex-sectores .cs-tabla tr.on th { background:var(--principal-contexto); }
@media (max-width:760px) { #comex-sectores .cs-box { height:260px; } }
</style>"""

JS = r"""<script>
window.addEventListener('load', function () {
  const P = __PANEL__, T = __TEMA__, root = document.getElementById('comex-sectores'); if (!root) return;
  const en = () => document.documentElement.lang === 'en', L = (a, b) => en() ? b : a;
  const loc = () => window.LOC || 'es-AR', n = (v, d) => v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d});
  const MES = L(['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'], ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']);
  const mes = s => MES[+s.slice(5, 7) - 1] + '-' + s.slice(2, 4);
  const sg = v => (v > 0 ? '+' : '') + n(v, 1) + '%';
  const k0 = P.meses.indexOf(P.desde);
  const vari = (v, i, m) => {   // mismas fórmulas que comex_sectores.variaciones
    const q = (a, b) => (a == null || b == null || b === 0) ? null : (a / b - 1) * 100;
    if (m === 'monto') return v[i];
    if (m === 'ia') return i >= 12 ? q(v[i], v[i - 12]) : null;
    if (m === 'mm') return i >= 1 ? q(v[i], v[i - 1]) : null;
    const mesI = +P.meses[i].slice(5, 7), acum = j => { let s = 0; for (let t = j - mesI + 1; t <= j; t++) { if (t < 0 || v[t] == null) return null; s += v[t]; } return s; };
    return i >= 12 ? q(acum(i), acum(i - 12)) : null;
  };
  const items = [{ clave:'total', es:'Exportaciones totales', en:'Total exports', v:P.total.v }].concat(P.sectores);
  const ROT = { monto:L('millones de USD', 'millions of USD'), ia:L('var. % interanual', 'y/y % change'),
    mm:L('var. % mensual', 'm/m % change'), acum_ia:L('acumulado del año, var. % i.a.', 'year to date, y/y % change') };
  let sel = 'total', met = 'ia', ch = null;
  function dibujar() {
    const it = items.find(x => x.clave === sel), idx = P.meses.map((_, i) => i).slice(k0);
    const ys = idx.map(i => { const y = vari(it.v, i, met); return y == null ? null : Math.round(y * 10) / 10; });
    const ult = ys[ys.length - 1], f = it.clave === 'total' ? P.total : it;
    root.querySelector('.cs-res').innerHTML = L(
      `<b>${it.es}</b>: USD ${n(f.monto, 0)} M en ${mes(P.periodo)}` + (it.clave === 'total' ? '' : ` (${n(f.pct, 1)}% del total)`)
        + (f.ia == null ? '' : `, ${sg(f.ia)} interanual`) + (f.acum_ia == null ? '' : `; en el año, ${sg(f.acum_ia)}`) + '.',
      `<b>${it.en}</b>: USD ${n(f.monto, 0)} M in ${mes(P.periodo)}` + (it.clave === 'total' ? '' : ` (${n(f.pct, 1)}% of the total)`)
        + (f.ia == null ? '' : `, ${sg(f.ia)} y/y`) + (f.acum_ia == null ? '' : `; year to date, ${sg(f.acum_ia)}`) + '.');
    const s = it.clave === 'total' ? P.salario_total : it.salario, sal = root.querySelector('.cs-sal');
    if (s) {
      const rama = it.clave === 'total' ? L('todo el sector privado registrado', 'the whole registered private sector') : L(it.rama_es, it.rama_en);
      sal.hidden = false;
      sal.innerHTML = `<div class="cs-sal-t">${L('Salario promedio del sector', 'Average wage in the sector')}</div>` + L(
        `En ${rama}: <b>$ ${n(s.valor, 0)}</b> por mes en ${mes(s.mes)}` + (s.usd ? ` (USD ${n(s.usd, 0)})` : '')
          + (s.veces && it.clave !== 'total' ? `, ${n(s.veces, 1)} veces el promedio del sector privado` : '')
          + (s.real_ia == null ? '' : `; en términos reales, ${sg(s.real_ia)} interanual`) + '.',
        `In ${rama}: <b>ARS ${n(s.valor, 0)}</b> a month in ${mes(s.mes)}` + (s.usd ? ` (USD ${n(s.usd, 0)})` : '')
          + (s.veces && it.clave !== 'total' ? `, ${n(s.veces, 1)} times the private-sector average` : '')
          + (s.real_ia == null ? '' : `; in real terms, ${sg(s.real_ia)} y/y`) + '.');
    } else sal.hidden = true;
    if (ch) ch.destroy();
    ch = new Chart(root.querySelector('#cs-graf'), { type:'bar',
      data:{ labels:idx.map(i => mes(P.meses[i])), datasets:[{ label:L(it.es, it.en), data:ys, borderWidth:0,
        backgroundColor:ys.map(y => y != null && y < 0 ? T.negativo : T.principal_1) }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false,
        plugins:{ legend:{ display:false }, tooltip:{ callbacks:{ label:c => c.raw == null ? 's/d' : (met === 'monto' ? `USD ${n(c.raw, 0)} M` : sg(c.raw)) } } },
        scales:{ x:{ grid:{ display:false }, ticks:{ maxRotation:0, autoSkip:true, maxTicksLimit:8 } },
          y:{ title:{ display:true, text:ROT[met] }, ticks:{ maxTicksLimit:5 } } } } });
    root.querySelectorAll('.cs-sec button').forEach(b => b.classList.toggle('on', b.dataset.cs === sel));
    root.querySelectorAll('.cs-met button').forEach(b => b.classList.toggle('on', b.dataset.m === met));
    root.querySelectorAll('.cs-tabla tr[data-cs]').forEach(r => r.classList.toggle('on', r.dataset.cs === sel));
  }
  root.querySelectorAll('.cs-sec button').forEach(b => b.addEventListener('click', () => { sel = b.dataset.cs; dibujar(); }));
  root.querySelectorAll('.cs-met button').forEach(b => b.addEventListener('click', () => { met = b.dataset.m; dibujar(); }));
  root.querySelectorAll('.cs-tabla tr[data-cs]').forEach(r => r.addEventListener('click', () => { sel = r.dataset.cs; dibujar(); }));
  dibujar();
});
</script>"""

NOTA_ES = ("Fuente: INDEC, Intercambio Comercial Argentino, exportaciones FOB por subrubro (serie mensual de datos.gob.ar, "
           "dataset 75), en millones de USD corrientes. Cada sector suma subrubros del ICA: Oleaginosas = semillas y frutos "
           "oleaginosos + grasas y aceites + residuos de la industria alimenticia (harinas y pellets), e incluye girasol; "
           "Cereales = cereales + molinería; Petróleo y gas = petróleo crudo + carburantes y lubricantes + gas; Minería = "
           "minerales metalíferos + piedras y metales preciosos (oro y plata); Químicos = productos químicos + materias "
           "plásticas; Pesca = pescados y mariscos sin elaborar y elaborados. No son los \"complejos exportadores\" del "
           "INDEC (publicación anual con otra agrupación por cadena). Variación interanual contra el mismo mes del año "
           "anterior, mensual contra el mes anterior (sin desestacionalizar) y acumulado del año contra el mismo período "
           "del año anterior. Salario: remuneración promedio por todo concepto de los asalariados registrados del sector "
           "privado en la rama indicada (Secretaría de Trabajo, OEDE, Boletín de remuneraciones), con aguinaldo; real = "
           "deflactada por el IPC nivel general; en dólares, al A3500 promedio del mes. La rama no coincide exactamente "
           "con el sector exportador (ej. aceites para oleaginosas, cultivo de cereales y oleaginosas para cereales).")
NOTA_EN = ("Source: INDEC, Argentine Foreign Trade (ICA), FOB exports by sub-category (monthly series from datos.gob.ar, "
           "dataset 75), in millions of current USD. Each sector adds up ICA sub-categories: Oilseeds = oilseeds + fats and "
           "oils + food industry residues (meals and pellets), sunflower included; Cereals = cereals + milling; Oil and gas = "
           "crude oil + fuels and lubricants + gas; Mining = metal ores + precious stones and metals (gold and silver); "
           "Chemicals = chemical products + plastics; Fishing = unprocessed and processed fish and seafood. These are not "
           "INDEC's \"export complexes\" (an annual release grouped by value chain). Year-on-year change against the same "
           "month of the previous year, monthly change against the previous month (not seasonally adjusted) and year to "
           "date against the same period of the previous year. Wage: average total monthly pay of registered private-sector "
           "employees in the stated branch (Labor Secretariat, OEDE, wage bulletin), including the mid-year and year-end "
           "bonus; real = deflated by the CPI; in dollars, at the monthly average A3500 rate. The branch does not match the "
           "export sector exactly (e.g. vegetable oils for oilseeds, cereal and oilseed farming for cereals).")


def html(panel: dict | None) -> str:
    if not panel:
        return '<p class="nota">Exportaciones por sector no disponibles en esta corrida.</p>'
    chips = [("total", "Total", "Total")] + [(s["clave"], s["es"].split(" (")[0], s["en"].split(" (")[0])
                                             for s in panel["sectores"]]
    sec = "".join(f'<button type="button" data-cs="{k}"{i18n.attr_en(e)}>{escape(es)}</button>' for k, es, e in chips)
    mets = [("ia", "Var. i.a.", "y/y"), ("mm", "Var. m/m", "m/m"), ("acum_ia", "Acumulado del año", "Year to date"),
            ("monto", "Monto", "Amount")]
    met = "".join(f'<button type="button" data-m="{k}"{i18n.attr_en(e)}>{es}</button>' for k, es, e in mets)
    tema_js = json.dumps({k: TEMA[k] for k in ("principal_1", "negativo", "texto_2")}, ensure_ascii=False)
    return (CSS + '<div id="comex-sectores">'
            + f'<div class="cs-sel cs-sec"><span{i18n.attr_en("Sector:")}>Sector:</span>{sec}</div>'
            + f'<div class="cs-sel cs-met"><span{i18n.attr_en("View:")}>Ver:</span>{met}</div>'
            + '<p class="cs-res"></p><div class="cs-box"><canvas id="cs-graf"></canvas></div><div class="cs-sal" hidden></div>'
            + _tabla(panel)
            + f'<p class="nota"{i18n.attr_en(NOTA_EN)}>{escape(NOTA_ES)}</p></div>'
            + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False)).replace("__TEMA__", tema_js))
