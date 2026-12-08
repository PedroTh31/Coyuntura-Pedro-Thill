"""Panel líder de acciones (ronda Twitter, Bloque 2.5, 04/12/2026).

Universo: el panel líder que publica BYMA (`leading-equity` de su API libre, la misma que usa open.bymadata.com.ar),
no una lista fija. Si BYMA no responde (o responde vacío, como fuera de horario), se usa el último universo válido de
`data/panel_lider.json`, con su fecha.

Precios: cierres diarios de data912 (`/historical/stocks/<símbolo>`). Verificados el 04/12/2026 contra el cierre de 24 hs
de BYMA (diferencias de 0 a 0,3%); en cada corrida se vuelve a cruzar y una diferencia mayor a `TOLERANCIA_BYMA` va
como warning. Precio en dólares = precio en pesos / dólar MEP o CCL del mismo día (ArgentinaDatos, el histórico del
monitor; si ese día no hay dato, el último anterior).

Variaciones (en la moneda elegida): 1 rueda (contra el cierre anterior), 5 ruedas, 1 mes (contra el último cierre a un
mes calendario o antes) y en el año (contra el último cierre del año anterior).
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

import pandas as pd

import i18n
import vivo as V

URL_BYMA = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/leading-equity"
URL_HIST = "https://data912.com/historical/stocks/{}"
CACHE = Path(__file__).resolve().parent / "data" / "panel_lider.json"
TOLERANCIA_BYMA = 1.0     # %
PERIODOS = ("d", "s", "m", "a")


# ------------------------------------------------------------------------------------------------
# Universo
# ------------------------------------------------------------------------------------------------
def universo(datos_byma: list | None, hoy: str, cache: Path = CACHE) -> dict | None:
    """{"simbolos": [...], "fecha": "AAAA-MM-DD", "fuente": "byma"|"cache", "byma": {símbolo: [cierres de BYMA]}}."""
    sim = sorted({x["symbol"] for x in datos_byma or [] if x.get("symbol")})
    if sim:
        byma = {}
        for x in datos_byma:
            if x.get("settlementType") == "2":   # 24 hs: el plazo de los cierres de data912
                byma[x["symbol"]] = [float(v) for v in (x.get("closingPrice"), x.get("previousClosingPrice")) if v]
        cache.write_text(json.dumps({"fecha": hoy, "simbolos": sim}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return {"simbolos": sim, "fecha": hoy, "fuente": "byma", "byma": byma}
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        return {"simbolos": c["simbolos"], "fecha": c["fecha"], "fuente": "cache", "byma": {}}
    return None


def cruzar_byma(cierre_data912: float, cierres_byma: list) -> float | None:
    """Menor diferencia % entre el último cierre de data912 y los cierres de 24 hs de BYMA (hoy y anterior)."""
    if not cierres_byma or not cierre_data912:
        return None
    return min(abs(cierre_data912 / b - 1) * 100 for b in cierres_byma)


# ------------------------------------------------------------------------------------------------
# Cálculo
# ------------------------------------------------------------------------------------------------
def serie_de(hist: list) -> pd.Series:
    if not isinstance(hist, list):   # data912 responde un objeto de error si no tiene el símbolo
        return pd.Series(dtype=float)
    s = pd.Series({pd.Timestamp(x["date"]): float(x["c"]) for x in hist if isinstance(x, dict) and x.get("c")}, dtype=float)
    return s[s > 0].sort_index()


def _base(s: pd.Series, periodo: str):
    """Fecha y precio de referencia de cada período (None si la historia no alcanza)."""
    f = s.index[-1]
    if periodo == "d":
        sub = s.iloc[:-1]
    elif periodo == "s":
        sub = s.iloc[:-5]
    elif periodo == "m":
        sub = s[s.index <= f - pd.DateOffset(months=1)]
    else:
        sub = s[s.index <= pd.Timestamp(f.year - 1, 12, 31)]
    return (sub.index[-1], float(sub.iloc[-1])) if not sub.empty else None


# Saltos que los cierres de data912 no ajustan (verificado: YPFD de 83.000 a 8.105 el 03/08/2026, también en su campo `dr`).
# Se ajustan con el factor que aplica BYMA, que sí ajusta hacia atrás su serie histórica (verificado el 07/12/2026: YPFD
# 8.290 en BYMA y 83.000 en data912 el 31/07/2026, cociente 10,01 parejo en las ruedas previas; 8.105 en las dos el
# 03/08). Factor = mediana del cociente data912 / BYMA en las `RUEDAS_FACTOR` ruedas previas al salto, aceptado sólo si:
# el cociente es parejo (dispersión < `DISPERSION_MAX` %), después del salto las dos fuentes coinciden (< `COINCIDE_MAX` %)
# y con el ajuste el salto deja de serlo. Si no se puede verificar, la variación que cruza el salto queda sin dato.
SALTO_BAJA, SALTO_SUBA = -50.0, 100.0
URL_BYMA_HIST = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/chart/historical-series/history"
RUEDAS_FACTOR = 10
DISPERSION_MAX = 1.0   # %
COINCIDE_MAX = 2.0     # %


def saltos(s: pd.Series) -> list:
    """[(fecha, var % del día)] de las variaciones diarias de más de −50% o +100%."""
    r = s.pct_change().dropna() * 100
    return [(f, float(v)) for f, v in r.items() if v < SALTO_BAJA or v > SALTO_SUBA]


def serie_byma(datos: dict | None) -> pd.Series:
    """Cierres del histórico de BYMA ({"s": "ok", "t": [unix], "c": [cierres]}) indexados por fecha."""
    if not isinstance(datos, dict) or datos.get("s") != "ok":
        return pd.Series(dtype=float)
    s = pd.Series({pd.Timestamp(pd.to_datetime(t, unit="s").date()): float(c)
                   for t, c in zip(datos.get("t") or [], datos.get("c") or []) if c}, dtype=float)
    return s[s > 0].sort_index()


def factor_salto(s: pd.Series, byma: pd.Series, fecha) -> float | None:
    """Factor verificado contra BYMA para el salto de `fecha` (precio previo / factor = precio ajustado), o None."""
    if byma is None or byma.empty:
        return None
    comun = s.index.intersection(byma.index)
    antes = [d for d in comun if d < fecha][-RUEDAS_FACTOR:]
    despues = [d for d in comun if d >= fecha][:3]
    if len(antes) < 3 or not despues:
        return None
    r = s[antes] / byma[antes]
    f = float(r.median())
    if (r.max() - r.min()) / f * 100 > DISPERSION_MAX:
        return None
    if any(abs(s[d] / byma[d] - 1) * 100 > COINCIDE_MAX for d in despues):
        return None
    previo = s[s.index < fecha]
    if previo.empty:
        return None
    v = (float(s[fecha]) / (float(previo.iloc[-1]) / f) - 1) * 100
    return f if SALTO_BAJA <= v <= SALTO_SUBA else None


def ajustar(s: pd.Series, byma: pd.Series | None) -> tuple[pd.Series, list]:
    """Serie ajustada por los saltos que BYMA permite verificar y [(fecha, factor)] aplicados."""
    aplicados = []
    for fecha, _ in saltos(s):
        f = factor_salto(s, byma, fecha)
        if f is not None:
            s = s.copy()
            s[s.index < fecha] = s[s.index < fecha] / f
            aplicados.append((fecha.strftime("%Y-%m-%d"), round(f, 4)))
    return s, aplicados


def _fx(fx: pd.Series | None, fecha):
    if fx is None or fx.empty:
        return None
    sub = fx[fx.index <= fecha]
    return float(sub.iloc[-1]) if not sub.empty else None


def bases_vivo(s: pd.Series, fx: dict, fecha_vivo) -> dict:
    """Precio en pesos y dólar MEP/CCL de referencia de cada período para la rueda de `fecha_vivo` (vivo.py): los
    mismos `_base` de `fila`, con la rueda en curso como último dato. None si el período cruza un salto sin ajustar."""
    if fecha_vivo is None or s.empty or pd.Timestamp(fecha_vivo) <= s.index[-1]:
        return {}
    s2 = pd.concat([s, pd.Series([float(s.iloc[-1])], index=[pd.Timestamp(fecha_vivo)])])
    sal = saltos(s)
    out = {}
    for p in PERIODOS:
        b = _base(s2, p)
        if not b or any(d > b[0] for d, _ in sal):
            out[p] = None
            continue
        out[p] = {"ars": b[1], "mep": _fx(fx.get("mep"), b[0]), "ccl": _fx(fx.get("ccl"), b[0])}
    return out


def fila(simbolo: str, s: pd.Series, fx: dict, fecha_vivo=None) -> dict | None:
    if len(s) < 2:
        return None
    f = s.index[-1]
    sal = saltos(s)
    out = {"simbolo": simbolo, "fecha": f.strftime("%Y-%m-%d"), "precio": {}, "var": {}, "saltos": [],
           "bases": bases_vivo(s, fx, fecha_vivo)}
    for mon in ("ars", "mep", "ccl"):
        tc = (lambda d: 1.0) if mon == "ars" else (lambda d, m=mon: _fx(fx.get(m), d))   # noqa: E731
        t = tc(f)
        out["precio"][mon] = float(s.iloc[-1]) / t if t else None
        out["var"][mon] = {}
        for p in PERIODOS:
            b = _base(s, p)
            if b and any(d > b[0] for d, _ in sal):   # el período cruza un salto sin ajustar: sin dato
                for d, v in sal:
                    if d > b[0] and (d.strftime("%Y-%m-%d"), round(v, 1)) not in out["saltos"]:
                        out["saltos"].append((d.strftime("%Y-%m-%d"), round(v, 1)))
                b = None
            tb = tc(b[0]) if b else None
            out["var"][mon][p] = ((float(s.iloc[-1]) / t) / (b[1] / tb) - 1) * 100 if b and t and tb else None
    return out


def con_saltos(historias: dict, desde) -> list:
    """Símbolos con un salto sin ajustar desde `desde` (los que hace falta cruzar con el histórico de BYMA)."""
    out = []
    for sim, h in historias.items():
        s = serie_de(h)
        if any(d >= desde for d, _ in saltos(s)):
            out.append(sim)
    return out


def armar(univ: dict, historias: dict, fx: dict, byma_hist: dict | None = None, no_habiles: set | None = None) -> dict | None:
    """`no_habiles`: para la rueda siguiente al último cierre (vivo.py); sin él, el panel no se actualiza en rueda."""
    import calendario_indec as C
    ultimos = [serie_de(historias.get(s)).index.max() for s in univ["simbolos"]]
    ultimos = [u for u in ultimos if pd.notna(u)]
    fecha_vivo = (C.sumar_dias_habiles(max(ultimos).date(), 1, no_habiles)
                  if ultimos and no_habiles is not None else None)
    filas, cruces, faltan = [], {}, []
    for sim in univ["simbolos"]:
        s = serie_de(historias.get(sim))
        s, aplicados = ajustar(s, (byma_hist or {}).get(sim))
        r = fila(sim, s, fx, fecha_vivo)
        if r is None:
            faltan.append(sim)
            continue
        r["ajustes"] = aplicados
        filas.append(r)
        d = cruzar_byma(float(s.iloc[-1]), univ.get("byma", {}).get(sim))
        if d is not None:
            cruces[sim] = d
    if not filas:
        return None
    fecha = max(r["fecha"] for r in filas)
    return {"fecha": fecha, "filas": filas, "universo_fecha": univ["fecha"], "universo_fuente": univ["fuente"],
            "cruce_max": max(cruces.values()) if cruces else None, "faltan": faltan,
            "fuera_tolerancia": sorted(k for k, v in cruces.items() if v > TOLERANCIA_BYMA),
            "vivo_fecha": fecha_vivo.isoformat() if fecha_vivo else None,
            "feriados": V.feriados(no_habiles, max(ultimos).date()) if fecha_vivo else []}


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .al-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 10px; font-size:13px; color:var(--texto-2); }
  .al-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:6px 6px; cursor:pointer; color:var(--texto-2); }
  .al-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .al-sel .sep { width:14px; }
  .al-heat { display:grid; grid-template-columns:repeat(auto-fill, minmax(104px, 1fr)); gap:4px; margin:4px 0 14px; }
  .al-heat div { padding:10px 8px; border:1px solid var(--borde, #d9dee4); font-size:13px; line-height:1.3; }
  .al-heat b { display:block; font-size:14px; }
  .al-t td, .al-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .al-t td.num, .al-t th.num { text-align:right; }
  .al-t td.sec { font-weight:700; } .al-t td.neg { color:var(--negativo); }
  .al-t th.ord { cursor:pointer; text-decoration:underline dotted; }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en', L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
  const pct = v => v == null ? '–' : (v > 0 ? '+' : '') + n(v, 2) + '%';
  const fecha = s => s.split('-').reverse().join('/');
  const root = document.getElementById('panel-lider');
  let mon = 'ars', per = 'd', orden = null;
  // Color del heatmap: la protagonista (sube) o el bordó de los negativos, con intensidad según |var| / máx |var|.
  function rgba(hex, a) { const h = hex.replace('#', ''); return `rgba(${parseInt(h.slice(0,2),16)},${parseInt(h.slice(2,4),16)},${parseInt(h.slice(4,6),16)},${a})`; }
  function dibujar() {
    const vals = P.filas.map(f => f.var[mon][per]).filter(v => v != null), mx = Math.max(1, ...vals.map(Math.abs));
    const filas = P.filas.slice().sort((a, b) => (b.var[mon][per] ?? -1e9) - (a.var[mon][per] ?? -1e9));
    root.querySelector('.al-heat').innerHTML = filas.map(f => {
      const v = f.var[mon][per], a = v == null ? 0 : 0.12 + 0.78 * Math.abs(v) / mx;
      const bg = v == null ? 'transparent' : rgba(v < 0 ? TEMA.negativo : TEMA.principal_1, a);
      const col = a > 0.5 ? '#FFFFFF' : TEMA.texto;
      const tit = f.fecha !== P.fecha ? ` title="${L('dato del', 'data of')} ${fecha(f.fecha)}"` : '';
      return `<div style="background:${bg};color:${col}"${tit}><b>${f.simbolo}</b>${pct(v)}</div>`; }).join('');
    const dec = mon === 'ars' ? 2 : 3, cur = {ars:'$', mep:'USD', ccl:'USD'}[mon];
    const lista = orden ? P.filas.slice().sort((a, b) => (b.var[mon][orden] ?? -1e9) - (a.var[mon][orden] ?? -1e9)) : P.filas;
    const th = (k, es, eng) => `<th class="num ord" data-o="${k}">${L(es, eng)}${orden === k ? ' ▼' : ''}</th>`;
    root.querySelector('.al-t').innerHTML = `<thead><tr><th>${L('Acción', 'Stock')}</th><th class="num">${L('Precio', 'Price')} (${cur})</th>
      ${th('d', '1 rueda', '1 session')}${th('s', '5 ruedas', '5 sessions')}${th('m', '1 mes', '1 month')}${th('a', 'En el año', 'YTD')}</tr></thead><tbody>` +
      lista.map(f => `<tr><td class="sec">${f.simbolo}${f.fecha !== P.fecha ? ` <span class="nota">(${fecha(f.fecha)})</span>` : ''}</td><td class="num">${n(f.precio[mon], dec)}</td>` +
        PER.map(p => { const v = f.var[mon][p]; return `<td class="num${v != null && v < 0 ? ' neg' : ''}">${pct(v)}</td>`; }).join('') + '</tr>').join('') + '</tbody>';
    root.querySelectorAll('.al-t th.ord').forEach(t => t.addEventListener('click', () => { orden = t.dataset.o; dibujar(); }));
    root.querySelectorAll('.al-sel button').forEach(b => b.classList.toggle('on', b.dataset.m ? b.dataset.m === mon : b.dataset.p === per));
  }
  const PER = ['d', 's', 'm', 'a'];
  root.querySelectorAll('.al-sel button').forEach(b => b.addEventListener('click', () => {
    if (b.dataset.m) mon = b.dataset.m; else per = b.dataset.p; dibujar(); }));
  dibujar();
  // En rueda (vivo.py): último precio de data912 y MEP/CCL de DolarApi, contra las bases que dejó la corrida para la
  // rueda de P.vivo_fecha (si hoy es otro día, el panel queda con el cierre).
  if (P.vivo_fecha) Vivo.iniciar({raiz:root, urls:[Vivo.DATA912 + 'arg_stocks', Vivo.DOLARAPI], feriados:P.feriados || [], cierre:P.fecha, aplicar:ds => {
    if (Vivo.hoy() !== P.vivo_fecha) return false;
    const vv = {}; (ds[0] || []).forEach(x => { if (x && x.c) vv[x.symbol] = x; });
    const casa = c => { const x = (ds[1] || []).find(y => y.casa === c); return x && x.venta ? x.venta : null; };
    const tc = {ars:1, mep:casa('bolsa'), ccl:casa('contadoconliqui')}; let k = 0;
    P.filas.forEach(f => { const x = vv[f.simbolo]; if (!x || !f.bases) return;
      ['ars', 'mep', 'ccl'].forEach(m => { const t = tc[m];
        f.precio[m] = t ? x.c / t : null;
        PER.forEach(p => { const b = f.bases[p], tb = b ? (m === 'ars' ? 1 : b[m]) : null;
          f.var[m][p] = b && t && tb ? ((x.c / t) / (b.ars / tb) - 1) * 100 : null; }); });
      f.fecha = P.vivo_fecha; k++; });
    if (!k) return false;
    P.fecha = P.vivo_fecha; dibujar(); }});
});
</script>"""

NOTA_ES = ("Panel líder de BYMA ({n} acciones; universo de la API libre de BYMA, {univ}). Cierres diarios de data912; "
           "el último cierre de cada acción se cruza con el cierre de 24 hs de BYMA{cruce}. En dólares: precio en pesos / "
           "dólar MEP o CCL del mismo día (ArgentinaDatos; si ese día no hay dato, el último anterior), y las variaciones "
           "en dólares usan el dólar de cada fecha. Variaciones: 1 rueda contra el cierre anterior, 5 ruedas, 1 mes contra el "
           "último cierre a un mes calendario o antes, y en el año contra el último cierre del año anterior. Colores del "
           "mapa: {azul} si sube y {bordo} si baja, más intensos cuanto mayor la variación (relativa a la mayor del panel).")
NOTA_EN = ("BYMA leading panel ({n} stocks; universe from BYMA's free API, {univ}). Daily closes from data912; each "
           "stock's latest close is checked against BYMA's 24-hour close{cruce}. In dollars: price in pesos / MEP or CCL "
           "dollar of the same day (ArgentinaDatos; if there is no data that day, the previous one), and changes in "
           "dollars use each date's dollar. Changes: 1 session against the previous close, 5 sessions, 1 month against "
           "the last close one calendar month earlier or before, and YTD against the last close of the previous year. "
           "Map colors: {azul} when it rises and {bordo} when it falls, stronger the larger the change (relative to the "
           "largest in the panel).")


def html(panel: dict | None) -> str:
    if not panel:
        return '<p class="nota">Panel líder no disponible en esta corrida.</p>'
    import tema
    f = pd.Timestamp(panel["fecha"]).strftime("%d/%m/%Y")
    uf = pd.Timestamp(panel["universo_fecha"]).strftime("%d/%m/%Y")
    univ_es = f"consultado el {uf}" if panel["universo_fuente"] == "byma" else f"último válido, del {uf}: BYMA no respondió en esta corrida"
    univ_en = f"retrieved on {uf}" if panel["universo_fuente"] == "byma" else f"latest valid one, from {uf}: BYMA did not respond in this run"
    c = panel.get("cruce_max")
    cr_es = f" (diferencia máxima {c:.2f}%)".replace(".", ",") if c is not None else " (sin cierres de BYMA en esta corrida)"
    cr_en = f" (maximum difference {c:.2f}%)" if c is not None else " (no BYMA closes in this run)"
    nc = getattr(tema, "NOMBRE_COLOR", {})
    nota = NOTA_ES.format(n=len(panel["filas"]), univ=univ_es, cruce=cr_es, azul=nc.get("principal", "azul"),
                          bordo=nc.get("negativo", "bordó"))
    sal = [(r["simbolo"], d, v) for r in panel["filas"] for d, v in r.get("saltos", [])]
    if sal:
        txt = "; ".join(f"{s} {v:+.1f}% el {pd.Timestamp(d):%d/%m/%Y}".replace(".", ",") for s, d, v in sal)
        txt_en = "; ".join(f"{s} {v:+.1f}% on {pd.Timestamp(d):%d/%m/%Y}" for s, d, v in sal)
        nota += (f" Saltos de un día en los cierres de data912, sin ajustar por la fuente ({txt}; posible desdoblamiento, "
                 "no verificado): las variaciones cuyo período los incluye van sin dato.")
    aj = [(r["simbolo"], d, f) for r in panel["filas"] for d, f in r.get("ajustes", [])]
    if aj:
        txt_a = "; ".join(f"{s}: cierres anteriores al {pd.Timestamp(d):%d/%m/%Y} divididos por {f:.2f}".replace(".", ",", 1)
                          for s, d, f in aj)
        txt_a_en = "; ".join(f"{s}: closes before {pd.Timestamp(d):%d/%m/%Y} divided by {f:.2f}" for s, d, f in aj)
        nota += (f" Ajuste por desdoblamiento u otro evento corporativo ({txt_a}): data912 no ajusta sus cierres; el factor "
                 "es el cociente entre data912 y el histórico de BYMA, que sí ajusta hacia atrás, en las 10 ruedas previas "
                 "(verificado: parejo en esas ruedas y con las dos fuentes iguales después del evento).")
    if panel.get("faltan"):
        nota += f" Afuera por no tener cierres en data912: {', '.join(panel['faltan'])}."
    nota_en_extra = (f" Adjusted for a stock split or other corporate event ({txt_a_en}): data912 does not adjust its "
                     "closes; the factor is the ratio between data912 and BYMA's historical series, which is adjusted "
                     "backwards, over the previous 10 sessions (verified: steady over those sessions and both sources "
                     "equal after the event)." if aj else "")
    nota_en_extra += (f" One-day jumps in data912 closes, not adjusted by the source ({txt_en}; possible stock split, not "
                      "verified): changes whose period includes them are shown without data." if sal else "")
    nota_en_extra += f" Left out for lack of closes in data912: {', '.join(panel['faltan'])}." if panel.get("faltan") else ""
    nota_en = NOTA_EN.format(n=len(panel["filas"]), univ=univ_en, cruce=cr_en, azul="navy", bordo="burgundy") + nota_en_extra
    def btn(attr, v, es, en, on=False):
        clase = ' class="on"' if on else ""
        return f'<button type="button" data-{attr}="{v}"{clase}{i18n.attr_en(en)}>{es}</button>'
    sel = ('<div class="al-sel">' + f'<span{i18n.attr_en("Currency:")}>Moneda:</span>'
           + btn("m", "ars", "Pesos", "Pesos", True) + btn("m", "mep", "MEP", "MEP") + btn("m", "ccl", "CCL", "CCL")
           + '<span class="sep"></span>' + f'<span{i18n.attr_en("Change:")}>Variación:</span>'
           + btn("p", "d", "1 rueda", "1 session", True) + btn("p", "s", "5 ruedas", "5 sessions")
           + btn("p", "m", "1 mes", "1 month") + btn("p", "a", "En el año", "YTD") + '</div>')
    return (CSS + '<div id="panel-lider">'
            f'<h3 class="sub"{i18n.attr_en("BYMA leading panel")}>Panel líder de BYMA</h3>'
            f'{V.html_sello(panel["fecha"])}'
            + sel + '<div class="al-heat"></div><div class="tabla-scroll"><table class="tabla al-t"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p>{V.html_nota()}</div>'
            + V.incluir() + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False, default=float)))
