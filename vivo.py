"""Datos de mercado en rueda (ronda post-Twitter, Bloque 5, plan aprobado por Pedro el 08/12/2026).

Los paneles de mercado (bonos en dólares, bonos en pesos, panel líder de acciones y los tiles de dólar de "Hoy en el
mercado") se dibujan con el dato de la corrida diaria y, en el navegador, se actualizan en rueda:
- Fuentes con CORS verificado el 08/12/2026: data912 (`/live/arg_bonds`, `/live/arg_notes`, `/live/arg_stocks`; habilita
  al sitio, cachea 30 s, se define como API educativa sin tiempo real: "precios con la demora de la fuente") y DolarApi
  (`/v1/dolares`, abierta a todos, 100.000 consultas por día). A3 (futuros), el MAE (caución) y BYMA NO habilitan CORS:
  esos datos quedan con el cierre, igual que el riesgo país y el S&P Merval.
- Una consulta por fuente cada 30 s (lo que cachean data912 y DolarApi; Bloque 7), sólo con la pestaña visible, en días hábiles (feriados del calendario) de 11:00 a
  17:10 hora AR. Fuera de ese horario no se consulta nada.
- Sello "En rueda · consultado hace X s" / "Cierre del vie 04/12" (decisión de Pedro: no prometer tiempo real). Si la
  fuente falla, queda el dato de la corrida. Lo de la rueda no se guarda: históricos y CSV no cambian.
- TIR, MD y curvas se recalculan en el navegador con los flujos YA resueltos que publica la corrida y las mismas
  convenciones de Python (fuentes_mercados.tir_efectiva / duracion_modificada, bonos_usd.convexidad / nelson_siegel,
  curva_pesos.metricas): `tests/test_vivo.py` compara las dos implementaciones con Playwright.
"""
from __future__ import annotations

from datetime import date, timedelta
from html import escape

import i18n

DATA912 = "https://data912.com/live/"
DOLARAPI = "https://dolarapi.com/v1/dolares"
DIAS_FERIADOS = 60          # feriados publicados en cada panel: desde la fecha del cierre hasta acá
DIAS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
DIAS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

NOTA_ES = ("En rueda (días hábiles de 11 a 17:10), los precios se actualizan cada 30 segundos desde data912, con la "
           "demora de la fuente, y los dólares desde DolarApi; las tasas y las curvas se recalculan en el navegador con "
           "los mismos flujos y convenciones del cierre. Lo de la rueda no se guarda: los históricos y las descargas son "
           "de la corrida diaria.")
NOTA_EN = ("During trading hours (business days, 11:00 to 17:10), prices refresh every 30 seconds from data912, with the "
           "source's delay, and dollar rates from DolarApi; yields and curves are recalculated in the browser with the "
           "same cash flows and conventions as the close. Intraday data are not stored: histories and downloads come "
           "from the daily run.")


def feriados(no_habiles, desde: date, dias: int = DIAS_FERIADOS) -> list[str]:
    """Días no hábiles de lunes a viernes entre `desde` y `desde + dias`, en ISO (los fines de semana los calcula el JS)."""
    hasta = desde + timedelta(days=dias)
    return sorted(d.isoformat() for d in no_habiles if desde <= d <= hasta and d.weekday() < 5)


def texto_cierre(fecha_iso: str) -> tuple[str, str]:
    d = date.fromisoformat(fecha_iso[:10])
    return f"Cierre del {DIAS_ES[d.weekday()]} {d:%d/%m}", f"Close of {DIAS_EN[d.weekday()]} {d:%d/%m}"


def html_sello(fecha_iso: str, es: str | None = None, en: str | None = None) -> str:
    """Sello del panel ("Cierre del vie 04/12", o el texto que se pase): el JS lo reescribe en rueda y lo restituye si
    la fuente en vivo no responde."""
    c_es, c_en = texto_cierre(fecha_iso)
    es, en = es or c_es, en or c_en
    return f'<span class="vivo-sello" aria-live="polite"{i18n.attr_en(en)}>{escape(es)}</span>'


def html_nota() -> str:
    return f'<p class="nota"{i18n.attr_en(NOTA_EN)}>{escape(NOTA_ES)}</p>'


CSS = """
<style>
  .vivo-sello { display:inline-block; font-size:12px; color:var(--texto-2); border:1px solid var(--linea); border-radius:10px;
    padding:1px 9px; margin:2px 0 8px; white-space:nowrap; }
  .vivo-sello.vivo-on { color:var(--principal-1); border-color:var(--principal-3); font-weight:600; }
  .vivo-sello.vivo-on::before { content:'● '; color:var(--principal-2); }
</style>"""

JS = r"""
<script>
(function () {
  if (window.Vivo) return;
  const TZ = 'America/Argentina/Buenos_Aires', INTERVALO = 30000, DESDE = 11 * 60, HASTA = 17 * 60 + 10;
  const DIAS = {es:['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'], en:['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']};
  function ahora(t) {
    const p = new Intl.DateTimeFormat('en-CA', {timeZone:TZ, year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit',
      minute:'2-digit', hourCycle:'h23'}).formatToParts(t || new Date());
    const g = k => p.find(x => x.type === k).value;
    return {fecha:`${g('year')}-${g('month')}-${g('day')}`, min:(+g('hour')) * 60 + (+g('minute')), hhmm:`${g('hour')}:${g('minute')}`};
  }
  const dow = iso => new Date(iso + 'T12:00:00Z').getUTCDay();
  const habil = (iso, fer) => { const d = dow(iso); return d > 0 && d < 6 && !(fer || []).includes(iso); };
  function sumarHabiles(iso, n, fer) {
    const d = new Date(iso + 'T12:00:00Z');
    while (n > 0) { d.setUTCDate(d.getUTCDate() + 1); if (habil(d.toISOString().slice(0, 10), fer)) n--; }
    return d.toISOString().slice(0, 10);
  }
  const enRueda = (fer, a) => { a = a || ahora(); return habil(a.fecha, fer) && a.min >= DESDE && a.min <= HASTA; };
  const dias = (a, b) => Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 864e5);
  function futuros(fl, liq) { const t = [], c = []; fl.forEach(([f, cf]) => { if (f > liq) { t.push(dias(liq, f) / 365); c.push(cf); } }); return [t, c]; }
  // TIR efectiva anual (%), ACT/365, bisección: la misma que fuentes_mercados.tir_efectiva.
  function tir(precio, liq, fl) {
    const [t, c] = futuros(fl, liq);
    if (!t.length || !(precio > 0)) return null;
    const ex = y => c.reduce((s, ci, i) => s + ci / Math.pow(1 + y, t[i]), 0) - precio;
    let a = -0.99, b = 10.0;
    if (ex(a) < 0 || ex(b) > 0) return null;
    for (let k = 0; k < 200; k++) { const m = (a + b) / 2; if (ex(m) > 0) a = m; else b = m; if (b - a < 1e-12) break; }
    return (a + b) / 2 * 100;
  }
  // MD = Macaulay / (1 + TIR/2): convención del MAE (fuentes_mercados.duracion_modificada).
  function md(tirPct, liq, fl) {
    const y = tirPct / 100, [t, c] = futuros(fl, liq), vp = c.map((ci, i) => ci / Math.pow(1 + y, t[i]));
    return vp.reduce((s, v, i) => s + t[i] * v, 0) / vp.reduce((s, v) => s + v, 0) / (1 + y / 2);
  }
  function cvx(tirPct, liq, fl) {
    const y = tirPct / 100, [t, c] = futuros(fl, liq);
    const p = c.reduce((s, ci, i) => s + ci / Math.pow(1 + y, t[i]), 0);
    return c.reduce((s, ci, i) => s + ci * t[i] * (t[i] + 1) / Math.pow(1 + y, t[i] + 2), 0) / p;
  }
  function metricas(precio, liq, fl) { const r = tir(precio, liq, fl); return r == null ? null : {tir:r, md:md(r, liq, fl), cvx:cvx(r, liq, fl)}; }
  // Un solo pago (curva_pesos.metricas): TIR ACT/365, TEM y TNA.
  function simple(vf, precio, liq, pago) {
    const d = dias(liq, pago); if (d <= 0 || !(precio > 0) || !vf) return null;
    const x = vf / precio;
    return {dias:d, tir:(Math.pow(x, 365 / d) - 1) * 100, tem:(Math.pow(x, 30 / d) - 1) * 100, tna:(x - 1) * 365 / d * 100};
  }
  // Varios pagos (curva_pesos.tir_flujos): bisección en [-0,5; 5].
  function tirFlujos(precio, liq, fl) {
    const p = fl.filter(([f]) => f > liq).map(([f, m]) => [Math.max(dias(liq, f), 0) / 365, m]);
    if (!p.length || !(precio > 0)) return null;
    const vp = r => p.reduce((s, [t, m]) => s + m / Math.pow(1 + r, t), 0) - precio;
    let a = -0.5, b = 5.0; if (vp(a) < 0 || vp(b) > 0) return null;
    for (let k = 0; k < 100; k++) { const m = (a + b) / 2; if (vp(m) > 0) a = m; else b = m; }
    return (a + b) / 2 * 100;
  }
  // Nelson-Siegel de TIR contra duración: tau por grilla de 0,25 a 15, betas por mínimos cuadrados (bonos_usd.nelson_siegel).
  function ns(mds, tirs, puntos) {
    puntos = puntos || 40; if (mds.length < 4) return null;
    const base = (m, tau) => { const x = m / tau, f1 = (1 - Math.exp(-x)) / x; return [1, f1, f1 - Math.exp(-x)]; };
    function resolver(A, b) {   // 3 x 3, eliminación con pivoteo
      const M = A.map((r, i) => r.concat([b[i]]));
      for (let i = 0; i < 3; i++) {
        let p = i; for (let k = i + 1; k < 3; k++) if (Math.abs(M[k][i]) > Math.abs(M[p][i])) p = k;
        [M[i], M[p]] = [M[p], M[i]]; if (Math.abs(M[i][i]) < 1e-14) return null;
        for (let k = 0; k < 3; k++) if (k !== i) { const f = M[k][i] / M[i][i]; for (let j = i; j < 4; j++) M[k][j] -= f * M[i][j]; }
      }
      return M.map((r, i) => r[3] / r[i]);
    }
    let mejor = null;
    for (let k = 1; k <= 60; k++) {
      const tau = k * 0.25, X = mds.map(m => base(m, tau));
      const A = [0, 1, 2].map(i => [0, 1, 2].map(j => X.reduce((s, r) => s + r[i] * r[j], 0)));
      const bb = resolver(A, [0, 1, 2].map(i => X.reduce((s, r, q) => s + r[i] * tirs[q], 0)));
      if (!bb) continue;
      const err = X.reduce((s, r, q) => s + Math.pow(r[0] * bb[0] + r[1] * bb[1] + r[2] * bb[2] - tirs[q], 2), 0);
      if (!mejor || err < mejor[0]) mejor = [err, tau, bb];
    }
    if (!mejor) return null;
    const [err, tau, bb] = mejor, lo = Math.min(...mds), hi = Math.max(...mds), xs = [], ys = [];
    for (let i = 0; i < puntos; i++) { const x = lo + (hi - lo) * i / (puntos - 1), r = base(x, tau); xs.push(x); ys.push(r[0] * bb[0] + r[1] * bb[1] + r[2] * bb[2]); }
    return {tau, betas:bb, rmse:Math.sqrt(err / mds.length), x:xs, y:ys};
  }
  const mediana = vs => { vs = vs.filter(v => v != null).sort((a, b) => a - b); if (!vs.length) return null;
    const k = vs.length >> 1; return vs.length % 2 ? vs[k] : (vs[k - 1] + vs[k]) / 2; };
  // Fecha AR de un ISO con hora (DolarApi: fechaActualizacion en UTC).
  const fechaAR = iso => ahora(new Date(iso)).fecha;
  // Consultas: una promesa por URL cada 30 s como mucho (dos paneles de la misma página comparten la respuesta).
  const memo = {};
  function json(url) {
    const c = memo[url]; if (c && Date.now() - c.t < 25000) return c.p;
    const p = fetch(url, {credentials:'omit'}).then(r => r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)));
    memo[url] = {t:Date.now(), p}; p.catch(() => { delete memo[url]; }); return p;
  }
  const en = () => document.documentElement.lang === 'en';
  function txtCierre(iso) { const d = dow(iso), dm = iso.slice(8, 10) + '/' + iso.slice(5, 7);
    return en() ? `Close of ${DIAS.en[d]} ${dm}` : `Cierre del ${DIAS.es[d]} ${dm}`; }
  // o = {raiz, urls, feriados, cierre (ISO), aplicar(respuestas) -> false si no cambió nada}
  function iniciar(o) {
    const sello = o.raiz && o.raiz.querySelector('.vivo-sello');
    let ult = null, horaUlt = '', error = false, orig = null;
    function pintar() {
      if (!sello) return;
      if (orig == null) orig = sello.textContent || txtCierre(o.cierre);   // ya traducido por i18n al cargar
      if (!ult) { sello.className = 'vivo-sello'; sello.textContent = orig + (error ? (en() ? ' · the live source did not respond' : ' · la fuente en vivo no respondió') : ''); return; }
      if (!enRueda(o.feriados)) { sello.className = 'vivo-sello'; sello.textContent = en() ? `Checked at ${horaUlt} (market closed)` : `Consultado a las ${horaUlt} (fuera de rueda)`; return; }
      const s = Math.max(0, Math.round((Date.now() - ult) / 1000)), t = s < 60 ? s + ' s' : Math.floor(s / 60) + ' min';
      sello.className = 'vivo-sello vivo-on';
      sello.textContent = (en() ? `Trading session · checked ${t} ago` : `En rueda · consultado hace ${t}`) + (error ? (en() ? ' · last check failed' : ' · falló la última consulta') : '');
    }
    function tick() {
      if (document.hidden || !enRueda(o.feriados)) { pintar(); return; }
      Promise.all(o.urls.map(json)).then(ds => {
        let ok = false; try { ok = o.aplicar(ds) !== false; } catch (e) { console.warn('Vivo:', e); }
        if (ok) { ult = Date.now(); horaUlt = ahora().hhmm; error = false; } else error = true;
      }).catch(() => { error = true; }).finally(pintar);
    }
    pintar(); tick();
    setInterval(tick, INTERVALO); setInterval(() => { if (ult) pintar(); }, 1000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && (!ult || Date.now() - ult > INTERVALO)) tick(); });
  }
  const liquidacion = fer => sumarHabiles(ahora().fecha, 1, fer);
  const hoy = () => ahora().fecha;
  window.Vivo = {ahora, hoy, habil, sumarHabiles, enRueda, liquidacion, dias, tir, md, cvx, metricas, simple, tirFlujos, ns,
                 mediana, fechaAR, json, iniciar, DATA912:'""" + DATA912 + r"""', DOLARAPI:'""" + DOLARAPI + r"""'};
})();
</script>"""


def incluir() -> str:
    """CSS + librería. Cada panel la incluye; el JS se carga una sola vez por página (`if (window.Vivo) return`)."""
    return CSS + JS
