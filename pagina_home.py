"""Home del sitio (Bloque E2, diseño aprobado por Pedro el 07/11/2026): docs/index.html, más la página
"Acerca" (docs/acerca/index.html).

Nada se recalcula: los datos clave toman valor y variación de la MISMA card que muestra su tema (las
cards que devuelve dashboard.generar); la línea de frescura y el mini gráfico son los de la serie que
resume esa card (dashboard._serie_resumen), sin las otras series de una card combinada. El EMAE general (decisión D3) no tiene card: se le aplica la misma
función de la card (dashboard._completar_card / _linea_frescura) sin registrarlo en la agenda del mail.
La agenda (Hoy / Esta semana / Próxima semana, Bloque 0.4 post-Twitter) y los datos demorados salen de la agenda (agenda.armar), igual que el mail
y el calendario.

Las anclas del dashboard viejo (index.html#precios, ..., las de los mails ya enviados) se redirigen a la
página de tema que corresponde (sitio.REDIRECCION_ANCLAS); #nota-N queda en la home.
"""
from __future__ import annotations

import dataclasses
import json
from html import escape
from pathlib import Path

import pandas as pd

import dashboard
import frescura as F
import i18n
import sitio
import titulares
from tema import NOMBRE_COLOR, TEMA

DOCS = Path(__file__).resolve().parent / "docs"
CHART_JS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
TITULO_SITIO = "Monitor de coyuntura · Argentina"

CSS = """
  /* Agenda de la home (ronda post-Twitter, Bloque 0.4, alternativa B elegida por Pedro): cada día con la fecha
     grande en serif y sus eventos (organismo · evento · hora); ↗ donde hay link. Esta semana y Próxima semana en dos
     columnas en escritorio, una en el celular. Sólo días con eventos. */
  .ag-cols { display:grid; grid-template-columns:1fr 1fr; gap:0 40px; }
  .ag-st { font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3);
    margin:14px 0 2px; }
  .ag-dia { display:grid; grid-template-columns:54px 1fr; gap:0 12px; padding:9px 0; border-bottom:1px solid var(--linea); }
  .ag-d { text-align:center; line-height:1.05; padding-top:2px; }
  .ag-d .dn { font-size:10.5px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); font-weight:700; }
  .ag-d .dd { font-family:var(--fuente-titulares); font-size:24px; font-weight:700; color:var(--principal-1); }
  .ag-ev { display:grid; grid-template-columns:76px 1fr auto; gap:0 10px; padding:3px 0; font-size:14px; align-items:baseline; }
  .ag-ev .org { font-size:10.5px; font-weight:700; letter-spacing:.05em; text-transform:uppercase; color:var(--texto-3); }
  .ag-ev .hr { font-size:12px; color:var(--texto-2); white-space:nowrap; font-variant-numeric:tabular-nums; }
  .ag-ev a { color:var(--texto); } .ag-ev a:hover { text-decoration:underline; }
  .ag-ev .ico { font-size:11px; color:var(--principal-2); margin-left:4px; vertical-align:1px; }
  .ag-fer { font-size:13px; color:var(--texto-2); background:var(--principal-contexto); padding:7px 10px;
    border-left:3px solid var(--principal-3); margin-top:6px; }
  .h-sec { margin-top:30px; }
  .h-tit { display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 12px; border-top:1px solid var(--texto); padding-top:8px; }
  .h-tit h2 { font-size:22px; margin:0; }
  .h-sub { font-size:12px; color:var(--texto-3); }
  .dkgrid { display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); column-gap:40px; }
  a.dk { display:block; color:inherit; border-top:1px solid var(--linea); padding:14px 0 16px; min-width:0; }
  a.dk:hover { text-decoration:none; } a.dk:hover .dk-n { color:var(--principal-2); }
  .dk-n { font-size:13px; font-weight:700; }
  .dk-v { display:flex; align-items:baseline; gap:6px; margin-top:4px; flex-wrap:wrap; }
  .dk-v .cv { font-size:26px; font-weight:700; color:var(--principal-1); font-variant-numeric:tabular-nums; letter-spacing:-.01em; }
  .dk-v .uni { font-size:12px; color:var(--texto-2); }
  .chg { font-size:12px; color:var(--texto-2); font-variant-numeric:tabular-nums; } .chg .tri { font-size:10px; margin-right:3px; }
  .mbox { position:relative; height:64px; margin:8px 0 6px; }
  .tmgrid { display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); column-gap:30px; }
  a.tm { display:block; color:inherit; border-top:1px solid var(--linea); padding:12px 0 18px; min-width:0; }
  a.tm:hover { text-decoration:none; } a.tm:hover b { color:var(--principal-2); }
  .tm-h { display:flex; justify-content:space-between; align-items:baseline; gap:8px; }
  .tm-h b { font-size:18px; } .tm-h span { font-size:11px; color:var(--texto-3); white-space:nowrap; }
  a.tm p { font-size:13px; color:var(--texto-2); margin:6px 0 0; line-height:1.4; }
  .ver { display:inline-block; font-size:13px; color:var(--principal-2); font-weight:600; margin-top:8px; }
  .avisos { list-style:none; padding:0; margin:8px 0; font-size:13px; color:var(--atrasado); }
  .avisos li { border-top:1px solid var(--linea); padding:6px 0; }
  .h-nada { font-size:13px; color:var(--texto-2); margin:8px 0; }
  /* El día en 5 datos (ronda post-Twitter, Bloque 3, alternativa C elegida por Pedro): filas numeradas con rótulo y
     chip, titular en serif, tendencia, valor y variación (▲ azul, ▼ bordó); el 1.º más grande. */
  .d5 { margin-top:22px; }
  .d5-l { margin-top:10px; }
  a.d5-f { display:grid; grid-template-columns:26px minmax(0,1fr) 100px 92px 96px; gap:0 14px; align-items:center;
    padding:10px 0; border-bottom:1px solid var(--linea); color:inherit; }
  a.d5-f:hover { text-decoration:none; } a.d5-f:hover .d5-t { color:var(--principal-2); }
  .d5-n { font-family:var(--fuente-titulares, Georgia, serif); font-size:22px; color:var(--principal-3); font-weight:700; }
  .d5-lbl { font-size:11px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--texto-3); }
  .d5-chip { display:inline-block; font-size:10.5px; font-weight:700; letter-spacing:.04em; text-transform:uppercase;
    border-radius:10px; padding:1px 8px; margin-left:6px; white-space:nowrap; vertical-align:1px; }
  .d5-chip.nuevo { background:var(--principal-1); color:#fff; }
  .d5-chip.mov { border:1px solid var(--principal-3); color:var(--principal-2); }
  .d5-t { font-family:var(--fuente-titulares, Georgia, serif); font-size:17px; line-height:1.3; display:block; }
  .d5-v { font-size:22px; font-weight:700; color:var(--principal-1); text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .d5-var { text-align:right; font-weight:700; font-size:14px; white-space:nowrap; font-variant-numeric:tabular-nums; }
  .d5-var.sube { color:var(--principal-1); } .d5-var.baja { color:var(--negativo); }
  .d5-var .fl { font-size:.8em; }
  a.d5-f.lead { padding:14px 0; border-bottom:1px solid var(--texto); }
  a.d5-f.lead .d5-t { font-size:22px; } a.d5-f.lead .d5-v { font-size:30px; } a.d5-f.lead .d5-n { color:var(--principal-1); }
  a.d5-f.lead .d5-var { font-size:20px; }
  .d5-pie { font-size:11px; color:var(--texto-3); margin-top:6px; }
  .d5-acc { display:flex; flex-wrap:wrap; align-items:center; gap:8px 10px; margin-top:10px; }
  .d5-btn { font:inherit; font-size:13px; font-weight:600; color:var(--principal-1); background:#FFFFFF; border:1px solid var(--principal-1);
    border-radius:3px; padding:6px 12px; cursor:pointer; }
  .d5-btn:hover { background:var(--principal-1); color:#FFFFFF; }
  .d5-ok { font-size:12px; color:var(--texto-2); }
  .d5-como { font-size:12px; color:var(--texto-3); margin:8px 0 0; max-width:760px; }
  @media (max-width:760px) {
    a.d5-f { grid-template-columns:22px minmax(0,1fr) auto; } .d5-sp { display:none; }
    .d5-tx { grid-column:2 / 4; } .d5-v { grid-column:2; text-align:left; font-size:18px; } .d5-var { grid-column:3; }
    a.d5-f.lead .d5-t { font-size:19px; } a.d5-f.lead .d5-v { font-size:24px; } a.d5-f.lead .d5-var { font-size:16px; }
  }
  @media (max-width:980px) { .tmgrid { grid-template-columns:repeat(2, minmax(0, 1fr)); } }
  @media (max-width:760px) {
    .dkgrid { grid-template-columns:repeat(2, minmax(0, 1fr)); column-gap:18px; }
    .dk-v .cv { font-size:22px; }
    .ag-cols { grid-template-columns:1fr; } .ag-ev { grid-template-columns:64px 1fr; } .ag-ev .hr { grid-column:2; }
    .h-tit h2 { font-size:19px; }
  }
  @media (max-width:420px) { .tmgrid { grid-template-columns:minmax(0, 1fr); } }
"""

JS_MINIS = """
const T = __TEMA__, MINIS = (window.i18nDatos || (x => x))(__MINIS__);
const esPP = u => u === 'p.p.' || u === 'pp';
const esPct = u => !!u && (u.includes('%') || esPP(u));
function decDe(u, v) {
  if (esPct(u)) return esPP(u) ? 2 : 1;
  if (u && /millones|miles|puntos|million|billion|thousand|points/.test(u)) return 0;
  const a = Math.abs(v || 0); return a >= 1000 ? 0 : a >= 10 ? 1 : 2;
}
const fmt = (v, u) => v == null ? 's/d' : v.toLocaleString(window.LOC || 'es-AR', {minimumFractionDigits:decDe(u, v), maximumFractionDigits:decDe(u, v)}).replace('-', '−');
document.querySelectorAll('canvas[data-mini]').forEach(cv => {
  const m = MINIS[cv.dataset.mini]; if (!m) return;
  const n = m.y.length;
  const ds = m.bar
    ? { data:m.y, backgroundColor:m.y.map(v => v != null && v < 0 ? T.negativo : T.principal_1), borderRadius:1, barPercentage:.8, categoryPercentage:.9 }
    : { data:m.y, borderColor:T.principal_1, borderWidth:1.75, tension:0, spanGaps:false,
        pointRadius:m.y.map((v, k) => k === n - 1 ? 2.5 : 0), pointBackgroundColor:T.principal_1, pointHoverRadius:3 };
  new Chart(cv, { type:m.bar ? 'bar' : 'line', data:{ labels:m.x, datasets:[ds] },
    options:{ responsive:true, maintainAspectRatio:false, animation:false,
      interaction:{ mode:'index', intersect:false },
      layout:{ padding:{ top:3, right:4, bottom:1, left:1 } },
      scales:{ x:{ display:false }, y:{ display:false, grace:'4%' } },
      plugins:{ legend:{ display:false }, tooltip:{ displayColors:false, backgroundColor:'#FFFFFF', borderColor:T.principal_contexto,
        borderWidth:1, titleColor:T.texto, bodyColor:T.texto_2, padding:6, cornerRadius:2,
        callbacks:{ label:c => fmt(c.raw, m.u) + ' ' + m.u } } } } });
});
"""


JS_DIA5 = """
(function () {
  const D = __DIA5__, sec = document.getElementById('el-dia'); if (!sec || !D) return;
  const en = () => document.documentElement.lang === 'en';
  const aviso = (k) => { const o = sec.querySelector('.d5-ok'); o.textContent = o.dataset[en() ? k + 'En' : k]; };
  sec.querySelector('[data-d5=copiar]').addEventListener('click', () => {
    const t = en() ? D.tuit_en : D.tuit;
    const viejo = () => { const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a);
      a.select(); try { document.execCommand('copy'); aviso('ok'); } catch (e) { aviso('error'); } a.remove(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(() => aviso('ok'), viejo);
    else viejo();
  });
  // Imagen 1200 x 675 (proporción de X), mismo diseño que la home (Bloque 3, alternativa C): filas numeradas con
  // rótulo y chip, titular en serif, tendencia, valor y variación; el 1.º más grande; banda con la marca abajo.
  sec.querySelector('[data-d5=png]').addEventListener('click', () => {
    const W = 1200, H = 675, P = 56, sans = T.fuente, serif = T.fuente_titulares || sans, E = en();
    const out = document.createElement('canvas'); out.width = W; out.height = H;
    const c = out.getContext('2d');
    const partir = (txt, ancho) => { const r = []; let l = '';
      txt.split(' ').forEach(p => { const x = l ? l + ' ' + p : p; if (c.measureText(x).width > ancho && l) { r.push(l); l = p; } else l = x; });
      if (l) r.push(l); return r; };
    c.fillStyle = '#FFFFFF'; c.fillRect(0, 0, W, H);
    c.fillStyle = T.principal_1; c.fillRect(P, 26, W - 2 * P, 2); c.fillRect(P, 31, W - 2 * P, 1);
    c.textBaseline = 'alphabetic';
    c.font = `700 40px ${serif}`; c.fillStyle = T.texto;
    const tit = E ? D.titulo_en : D.titulo; c.fillText(tit, P, 78);
    const wt = c.measureText(tit).width;
    c.font = `18px ${sans}`; c.fillStyle = T.texto_2; c.fillText(E ? D.sub_en : D.sub, P + wt + 14, 78);
    const items = D.items, n = items.length, arriba = 100, abajo = H - 44 - 10, rh = (abajo - arriba) / n;
    const xT = P + 44, xS = 742, wS = 128, xV = 1010, xVar = W - P, anchoT = xS - 24 - xT;
    items.forEach((it, k) => {
      const lead = k === 0, y0 = arriba + k * rh, mid = y0 + rh / 2;
      // titular: hasta 2 renglones, achicando la letra si no entra
      let tam = lead ? 28 : 22, ls;
      for (; tam >= 15; tam--) { c.font = `${tam}px ${serif}`; ls = partir(E ? it.texto_en : it.texto, anchoT); if (ls.length <= 2) break; }
      const altoT = ls.length * tam * 1.2, bloque = 16 + altoT, yb = mid - bloque / 2;
      c.font = `700 ${lead ? 32 : 26}px ${serif}`; c.fillStyle = lead ? T.principal_1 : T.principal_3; c.fillText(String(k + 1), P, mid + 10);
      c.font = `700 12px ${sans}`; c.fillStyle = T.texto_3;
      const lbl = ((E ? it.etiqueta_en : it.etiqueta) || '').toUpperCase(); c.fillText(lbl, xT, yb + 11);
      const chip = it.tipo === 'nuevo' ? (E ? '● NEW · INDEC' : '● NUEVO · INDEC') : it.tipo === 'movimiento' ? (E ? '↕ MOVED' : '↕ SE MOVIÓ') : '';
      if (chip) {
        const x0 = xT + c.measureText(lbl).width + 8; c.font = `700 11px ${sans}`; const cw = c.measureText(chip).width + 16;
        c.beginPath(); if (c.roundRect) c.roundRect(x0, yb - 1, cw, 16, 8); else c.rect(x0, yb - 1, cw, 16);
        if (it.tipo === 'nuevo') { c.fillStyle = T.principal_1; c.fill(); c.fillStyle = '#FFFFFF'; }
        else { c.strokeStyle = T.principal_3; c.lineWidth = 1; c.stroke(); c.fillStyle = T.principal_2; }
        c.fillText(chip, x0 + 8, yb + 11);
      }
      c.font = `${tam}px ${serif}`; c.fillStyle = T.texto;
      ls.forEach((l, j) => c.fillText(l, xT, yb + 16 + (j + 1) * tam * 1.2 - tam * 0.2));
      const v = (it.spark || []).filter(x => x !== null);
      if (v.length > 1) {
        const lo = Math.min(...v), hi = Math.max(...v), rg = (hi - lo) || 1, hS = 34, top = mid - hS / 2;
        const px = i => xS + i * (wS - 4) / (v.length - 1) + 2, py = x => top + hS - 3 - (x - lo) / rg * (hS - 6);
        c.beginPath(); v.forEach((x, i) => i ? c.lineTo(px(i), py(x)) : c.moveTo(px(i), py(x)));
        c.strokeStyle = T.principal_2; c.lineWidth = 2; c.stroke();
        c.beginPath(); c.arc(px(v.length - 1), py(v[v.length - 1]), 3.5, 0, 2 * Math.PI); c.fillStyle = T.principal_1; c.fill();
      }
      c.textAlign = 'right';
      c.font = `700 ${lead ? 38 : 28}px ${sans}`; c.fillStyle = T.principal_1;
      c.fillText((E ? it.valor_txt_en : it.valor_txt) || '', xV, mid + (lead ? 13 : 10));
      if (it.var_txt) {
        const sube = it.dir > 0; c.font = `700 ${lead ? 24 : 19}px ${sans}`; c.fillStyle = sube ? T.principal_1 : T.negativo;
        c.fillText((sube ? '▲ ' : '▼ ') + (E ? it.var_txt_en : it.var_txt), xVar, mid + 7);
      }
      c.textAlign = 'left';
      c.fillStyle = lead ? T.texto : '#E3E8ED'; c.fillRect(P, y0 + rh - 1, W - 2 * P, 1);
    });
    c.fillStyle = T.principal_1; c.fillRect(0, H - 44, W, 44);
    c.fillStyle = '#FFFFFF'; c.font = `700 18px ${serif}`;
    c.fillText(E ? 'Argentina Economic Monitor' : 'Monitor de coyuntura · Argentina', P, H - 16);
    const marca = c.measureText(E ? 'Argentina Economic Monitor' : 'Monitor de coyuntura · Argentina').width;
    c.font = `15px ${sans}`; c.textAlign = 'right';
    const dir = location.host + location.pathname.replace(/index[.]html$/, '');
    let firma = (E ? 'by Pedro Thill · ' : 'por Pedro Thill · ') + dir;   // si no entra junto a la marca, sólo la dirección
    if (c.measureText(firma).width > W - 2 * P - marca - 30) firma = dir;
    if (c.measureText(firma).width > W - 2 * P - marca - 30) firma = E ? 'by Pedro Thill' : 'por Pedro Thill';
    c.fillText(firma, W - P, H - 17);
    c.textAlign = 'left';
    out.toBlob(b => { if (!b) return; const a = document.createElement('a');
      a.href = URL.createObjectURL(b); a.download = (D.semana ? (en() ? 'the-week-in-5-figures-' : 'la-semana-en-5-datos-')
        : (en() ? 'the-day-in-5-figures-' : 'el-dia-en-5-datos-')) + (D.cierre || D.fecha) + '.png';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }, 'image/png');
  });
})();
"""

def _sub_dia5(dia: dict) -> tuple[str, str]:
    """"cierre del lun 30/11" / "Mon 30/11 close": lo que sigue al título en la cabecera de dia5."""
    if "sub" in dia:
        return dia["sub"], dia.get("sub_en", dia["sub"])
    cab, cab_en = dia.get("cabecera", ""), dia.get("cabecera_en", "")
    return (cab.split(" · ", 1)[1] if " · " in cab else ""), (cab_en.split(" · ", 1)[1] if " · " in cab_en else "")


def svg_spark(valores: list, w: int = 96, h: int = 26) -> str:
    """Minigráfico de la tendencia (línea principal_2, último punto principal_1). "" con menos de 2 valores."""
    v = [x for x in (valores or []) if x is not None]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    rng = (hi - lo) or 1
    pts = [(i * (w - 4) / (len(v) - 1) + 2, h - 3 - (x - lo) / rng * (h - 6)) for i, x in enumerate(v)]
    linea = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    cx, cy = pts[-1]
    return (f'<svg class="d5-sp" width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true">'
            f'<polyline points="{linea}" fill="none" stroke="{TEMA["principal_2"]}" stroke-width="1.5"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="{TEMA["principal_1"]}"/></svg>')


CHIP_D5 = {"nuevo": ("nuevo", "● Nuevo · INDEC", "● New · INDEC", "Dato del INDEC publicado en el período"),
           "movimiento": ("mov", "↕ Se movió", "↕ Moved", "Entre lo que más se movió")}


def _var_d5(it: dict) -> str:
    if not it.get("var_txt"):
        return '<span class="d5-var"></span>'
    sube = it.get("dir", 0) > 0
    fl = "▲" if sube else "▼"
    return (f'<span class="d5-var {"sube" if sube else "baja"}"{i18n.attr_en(fl + " " + it.get("var_txt_en", it["var_txt"]))}>'
            f'<span class="fl">{fl}</span> {escape(it["var_txt"])}</span>')


def html_dia5(dia: dict | None) -> str:
    """Sección "El día en 5 datos" (dia5.armar), arriba de todo en la home (alternativa C del Bloque 3). "" si no hay."""
    if not dia or not dia.get("items"):
        return ""
    filas = ""
    for k, it in enumerate(dia["items"]):
        chip = ""
        if it["tipo"] in CHIP_D5:
            cl, es, en, tt = CHIP_D5[it["tipo"]]
            chip = f'<span class="d5-chip {cl}" title="{escape(tt)}"{i18n.attr_en(en)}>{escape(es)}</span>'
        et = it.get("etiqueta") or ""
        lbl = f'<span class="d5-lbl"{i18n.attr_en(it.get("etiqueta_en"))}>{escape(et)}</span>{chip}' if et or chip else ""
        href = f' href="{escape(it["href"])}"' if it.get("href") else ""
        filas += (f'<a class="d5-f{" lead" if k == 0 else ""}"{href}><span class="d5-n">{k + 1}</span>'
                  f'<span class="d5-tx">{lbl}<span class="d5-t"{i18n.attr_en(it.get("texto_en"))}>{escape(it["texto"])}</span></span>'
                  f'<span class="d5-spw">{svg_spark(it.get("spark"))}</span>'
                  f'<span class="d5-v"{i18n.attr_en(it.get("valor_txt_en"))}>{escape(it.get("valor_txt") or "")}</span>{_var_d5(it)}</a>')
    sub, sub_en = _sub_dia5(dia)
    titulo = dia.get("titulo", "El día en 5 datos")
    pie = "Tendencia: últimas 22 ruedas; los datos del INDEC, últimos 12 períodos."
    return (f'<section class="h-sec d5" id="el-dia"><div class="h-tit"><h2{i18n.attr_en(dia.get("titulo_en"))}>{escape(titulo)}</h2>'
            f'<span class="h-sub"{i18n.attr_en(sub_en)}>{escape(sub)}</span></div>'
            f'<div class="d5-l">{filas}</div><p class="d5-pie">{pie}</p>'
            '<div class="d5-acc"><button type="button" class="d5-btn" data-d5="copiar">Copiar para X</button>'
            '<button type="button" class="d5-btn" data-d5="png">Descargar imagen</button>'
            '<span class="d5-ok" aria-live="polite" data-ok="Copiado: pegalo en X." data-ok-en="Copied: paste it on X."'
            ' data-error="No se pudo copiar." data-error-en="Could not copy."></span></div>'
            f'<p class="d5-como"{i18n.attr_en(dia.get("nota_en"))}>{escape(dia.get("nota", ""))}</p></section>')


# Párrafos de Acerca en inglés (versión en inglés del sitio, data-en-html: llevan links)
ACERCA_FUENTES_EN = (
    "From official and public sources, queried directly: the INDEC API (with datos.gob.ar or ArgentinaDatos as backup), "
    "apis.datos.gob.ar, the BCRA API and its spreadsheets, the Ministry of Economy (public debt), BYMA, the Mercado Abierto "
    "Electrónico and, for US Treasury yields, the US Treasury itself (with the Federal Reserve's H.15 series as backup). "
    "When a figure is calculated or approximated (for example, the sovereign spread or adjusted reserves), the chart says "
    "so in its label and in its asterisk note.")
ACERCA_CITAR_EN = (
    'All series can be <a href="../descargas/">downloaded in CSV</a>, with a catalog that lists the unit, frequency, source '
    "and methodology note of each one. Each chart can be downloaded as an image (“PNG” button on the series page). To cite: "
    "<i>Argentina Economic Monitor, by {autor}, with data from</i> the series' source agency, and the period of the figure. "
    "The original data belong to each agency; the monitor's own calculations carry their method in the note.")

def js_redireccion() -> str:
    """Anclas del dashboard viejo -> página de tema (mails ya enviados); #nota-N queda en la home."""
    return sitio.js_anclas(sitio.REDIRECCION_ANCLAS)


# ------------------------------------------------------------------------------------------------
# Datos
# ------------------------------------------------------------------------------------------------
def _mini(historico: pd.DataFrame, nombre: str, unidad: str, barras: bool) -> dict | None:
    """Últimos 12 meses de una serie diaria, 24 datos de una mensual, 12 de una trimestral."""
    g = historico[historico["indicador"] == nombre].sort_values("fecha")
    s = pd.Series(g["valor"].values, index=pd.to_datetime(g["fecha"].values)).dropna()
    if len(s) < 2:
        return None
    freq = titulares.frecuencia(s.index)
    if freq == "diaria":
        s = s[s.index >= s.index[-1] - pd.DateOffset(years=1)]
        x = [d.strftime("%d/%m/%y") for d in s.index]
    else:
        s = s.tail(24 if freq == "mensual" else 12)
        x = ([f"{F.MESES_CORTOS[d.month - 1]}-{str(d.year)[2:]}" for d in s.index] if freq == "mensual"
             else [f"{(d.month - 1) // 3 + 1}T-{str(d.year)[2:]}" for d in s.index])
    return {"x": x, "y": [round(float(v), 2) for v in s.values], "u": unidad, "bar": bool(barras)}


def _frescura_resumen(historico: pd.DataFrame, nombre: str, cfg: dict, ctx: F.Contexto | None) -> str:
    """Línea de frescura SÓLO de la serie que resume la card (decisión de Pedro: en la home no van las
    líneas de las otras series de una card combinada; quedan en la página del tema). No se registra en la
    agenda del mail."""
    if ctx is None:
        return ""
    fechas = historico.loc[historico["indicador"] == nombre, "fecha"]
    return F.html_card([(nombre, F.calcular(cfg, nombre, fechas, ctx))], nombre)


def armar_datos_clave(datos_clave: list[dict], cards: dict[str, dict], tema_de: dict[str, str],
                      historico: pd.DataFrame, indicadores: list[dict], ctx: F.Contexto | None) -> list[dict]:
    """Un dict por dato clave: etiqueta, valor, unidad, cambio, frescura (HTML), href, mini.
    `cards`: {nombre: card} de todas las páginas de tema; `tema_de`: {ítem: slug del tema}."""
    por_nombre = {i["nombre"]: i for i in indicadores}
    out = []
    for d in datos_clave:
        if d.get("card"):
            c = cards.get(d["card"])
            ind = por_nombre.get(d["card"])
            if c is None or ind is None:
                print(f"::warning title=Home::el dato clave '{d['card']}' no tiene card en esta corrida")
                continue
            resumen = dashboard._serie_resumen(ind)
            unidad = por_nombre.get(resumen, ind).get("unidad", c.get("unidad", ""))
            href = f'serie/{c.get("slug", "")}/'
            item = dict(etiqueta=d.get("etiqueta", d["card"]), valor=c.get("valor"), unidad=unidad,
                        cambio=c.get("cambio"), frescura=_frescura_resumen(historico, resumen, por_nombre.get(resumen, ind), ctx),
                        href=href)
            barras = ind.get("barras") or por_nombre.get(resumen, {}).get("barras")
        else:
            ind = por_nombre.get(d["serie"])
            if ind is None or historico[historico["indicador"] == d["serie"]].empty:
                print(f"::warning title=Home::el dato clave '{d['serie']}' no tiene datos en esta corrida")
                continue
            # Misma función que una card, sin registrarlo en la agenda del mail (registro descartable).
            ctx_local = dataclasses.replace(ctx, registro={}) if ctx is not None else None
            fr, grave = dashboard._linea_frescura(ind, historico, ctx_local, por_nombre)
            card = {"unidad": ind.get("unidad", "")}
            anio = ctx.ahora.year if ctx is not None else pd.Timestamp.now(tz="America/Argentina/Buenos_Aires").year
            dashboard._completar_card(card, ind, historico, por_nombre, grave, True, anio)
            resumen, unidad = d["serie"], ind.get("unidad", "")
            item = dict(etiqueta=d.get("etiqueta", d["serie"]), valor=card.get("valor"), unidad=unidad,
                        cambio=card.get("cambio"), frescura=fr, href=f'{d.get("tema", "")}/')
            barras = ind.get("barras")
        item["mini"] = _mini(historico, resumen, unidad, barras)
        out.append(item)
    return out


def resumen_temas(temas: list[dict], cards: dict[str, dict]) -> list[dict]:
    """Por tema: slug, titulo, cantidad de cards y hasta 2 titulares por reglas (o nombres, si no hay)."""
    out = []
    for t in temas:
        cs = [cards[it] for s in t["secciones"] for it in s["items"] if it in cards]
        con = [c for c in cs if c.get("titular") and c["titular"] != c["nombre"]][:2]
        tits = [c["titular"] for c in con] or [c["nombre"] for c in cs][:2]
        tits_en = [c.get("titular_en") for c in con] or [None] * len(tits)
        out.append(dict(slug=t["slug"], titulo=t["titulo"], n=len(cs), titulares=tits, titulares_en=tits_en))
    return out


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
def _chg(c: dict | None) -> str:
    if not c:
        return ""
    tri = {1: "▲", -1: "▼"}.get(c["signo"], "•")
    return f'<span class="chg"><span class="tri">{tri}</span>{escape(c["texto"])} vs. {escape(c["ref"])}</span>'


def _tile_dia(dia: str) -> str:
    """"jue 12/11" (agenda, sin tocar su formato) -> estampilla de fecha (E5, variante C)."""
    try:
        sem, ddmm = dia.split()
        d, m = (int(x) for x in ddmm.split("/"))
        return sitio.tile(sem, d, dashboard._MESES_ABREV_C[m])
    except (ValueError, IndexError):
        return f"<span>{escape(dia)}</span>"


def _link(titulo: str, url: str | None) -> str:
    return f'<a href="{escape(url)}">{escape(titulo)}</a>' if url else escape(titulo)


ICONO_LINK = '<span class="ico" aria-hidden="true">↗</span>'


def _ag_ev(org: str, titulo: str, url: str | None, hora: str) -> str:
    tit = f'<a href="{escape(url)}">{escape(titulo)}</a>{ICONO_LINK}' if url else escape(titulo)
    return (f'<div class="ag-ev"><span class="org">{escape(org)}</span><span>{tit}</span>'
            f'<span class="hr">{escape(hora or "")}</span></div>')


def _ag_dias(items: list[dict]) -> str:
    """Bloques de día de la agenda (agenda.armar_calendario: "semana"/"proxima_semana", uno por día y hora), sólo
    los días con eventos, en el orden de la agenda."""
    por_dia: dict[str, list[str]] = {}
    for it in items:
        urls = it.get("urls") or [None] * len(it["titulos"])
        por_dia.setdefault(it["dia"], []).extend(_ag_ev(it.get("fuente", "INDEC"), t, u, it["hora"])
                                                 for t, u in zip(it["titulos"], urls))
    out = ""
    for dia, evs in por_dia.items():
        sem, _, ddmm = dia.partition(" ")
        out += (f'<div class="ag-dia"><div class="ag-d"><div class="dn">{escape(sem)}</div>'
                f'<div class="dd">{escape(ddmm.split("/")[0])}</div></div><div>{"".join(evs)}</div></div>')
    return out


def html_agenda(agenda: dict | None) -> str:
    """Sección Agenda de la home (Bloque 0.4 post-Twitter, alternativa B): Hoy, Esta semana y Próxima semana."""
    cal = (agenda or {}).get("calendario") or {}
    sub_en = 'releases from INDEC, the BCRA, the Treasury, Finance, the Fed and the ECB · <a href="calendario/">full calendar →</a>'
    tit = (f'<div class="h-tit"><h2>Agenda</h2><span class="h-sub"{i18n.attr_en_html(sub_en)}>publicaciones del INDEC, el BCRA, '
           'Hacienda, Finanzas, la FED y el BCE · <a href="calendario/">calendario completo →</a></span></div>')
    if not agenda or cal.get("estado") == "no_disponible":
        return f'<section class="h-sec ag" id="agenda">{tit}<p class="h-nada">Calendario del INDEC no disponible hoy.</p></section>'
    hoy = ""
    if cal.get("hoy"):
        evs = "".join(_ag_ev(i.get("fuente", "INDEC"), i["titulo"], i.get("url"), i["hora"]) for i in cal["hoy"])
        hoy = f'<div class="ag-st">Hoy</div><div class="ag-dia"><div class="ag-d"><div class="dd">·</div></div><div>{evs}</div></div>'
    elif cal.get("feriado_hoy"):
        fer_en = f'Holiday ({cal["feriado_hoy"]}): INDEC does not publish and the BCRA and BYMA are closed.'
        hoy = (f'<div class="ag-st">Hoy</div><div class="ag-fer"{i18n.attr_en(fer_en)}>Feriado · {escape(cal["feriado_hoy"])}: '
               'no publica el INDEC ni operan el BCRA y BYMA.</div>')
    sem, prox = _ag_dias(cal.get("esta_semana") or []), _ag_dias(cal.get("proxima_semana") or [])
    cols = ((f'<div><div class="ag-st">Esta semana</div>{sem}</div>' if sem else "")
            + (f'<div><div class="ag-st">Próxima semana</div>{prox}</div>' if prox else ""))
    cuerpo = hoy + (f'<div class="ag-cols">{cols}</div>' if cols else "")
    return f'<section class="h-sec ag" id="agenda">{tit}{cuerpo or "<p class=h-nada>Sin eventos en lo que queda de la semana.</p>"}</section>'


def html(datos: list[dict], temas_res: list[dict], agenda: dict | None, ahora_txt: str, temas_nav=None,
         dia: dict | None = None) -> str:
    minis, tiles = {}, ""
    for k, d in enumerate(datos):
        if d.get("mini"):
            minis[str(k)] = d["mini"]
        canvas = f'<div class="mbox"><canvas data-mini="{k}" aria-label="{escape(d["etiqueta"])}"></canvas></div>' if d.get("mini") else ""
        tiles += (f'<a class="dk" href="{escape(d["href"])}"><div class="dk-n">{escape(d["etiqueta"])}</div>'
                  f'<div class="dk-v"><span class="cv">{escape(str(d["valor"]))}</span><span class="uni">{escape(d["unidad"])}</span></div>'
                  f'<div>{_chg(d.get("cambio"))}</div>{canvas}{d.get("frescura", "")}</a>')
    tms = "".join(f'<a class="tm" href="{t["slug"]}/"><div class="tm-h"><b>{escape(t["titulo"])}</b>'
                  f'<span>{t["n"]} {"serie" if t["n"] == 1 else "series"}</span></div>'
                  + "".join(f"<p{i18n.attr_en(e)}>{escape(x)}</p>"
                          for x, e in zip(t["titulares"], t.get("titulares_en") or [None] * len(t["titulares"]))) + '<span class="ver">Ver tema →</span></a>'
                  for t in temas_res)
    atr = (agenda or {}).get("atrasados", [])
    graves = (agenda or {}).get("graves", [])
    items_atr = "".join(f"<li>{escape(a['texto'])}</li>" for a in atr)
    demorados = f'<ul class="avisos">{items_atr}</ul>' if atr else ""
    if graves:
        n = len(graves)
        demorados += (f'<p class="h-nada">{"Una serie" if n == 1 else f"{n} series"} sin datos nuevos de la fuente hace más de '
                      f'3 meses. <a href="estado/#demorados">Ver {"cuál" if n == 1 else "cuáles"} →</a></p>')
    if not demorados:
        demorados = '<p class="h-nada">No hay datos demorados.</p>'
    cuerpo = html_dia5(dia) + html_agenda(agenda) + f"""
<section class="h-sec"><div class="h-tit"><h2>Datos clave</h2><span class="h-sub">el último dato de cada uno, con su período y cuándo llega el próximo</span></div>
<div class="dkgrid">{tiles}</div></section>
<section class="h-sec"><div class="h-tit"><h2>Temas</h2></div><div class="tmgrid">{tms}</div></section>
<section class="h-sec"><div class="h-tit"><h2>Datos demorados</h2><span class="h-sub">los mismos avisos que la agenda</span></div>
{demorados}</section>"""
    js = (JS_MINIS.replace("__TEMA__", json.dumps(TEMA, ensure_ascii=False))
          .replace("__MINIS__", json.dumps(minis, ensure_ascii=False)))
    if dia and dia.get("items"):
        sub, sub_en = _sub_dia5(dia)
        js += JS_DIA5.replace("__DIA5__", json.dumps({**dia, "sub": sub, "sub_en": sub_en}, ensure_ascii=False))
    pagina = sitio.pagina(TITULO_SITIO, TITULO_SITIO,
                          f"Actualizado {escape(ahora_txt)} · datos públicos · macro: cada día hábil a las 17:30 · mercado: en rueda, cada 30 s",
                          sitio.nav_sitio("", sitio.NAV_HOME, temas_nav), cuerpo, css=CSS, js=js,
                          pie=sitio.pie_sitio("", "Gráficos interactivos: pasá el cursor (o tocá) para ver cada valor."),
                          inicio="./", ruta="",
                          descripcion="Los datos de la economía argentina, al día: precios, actividad, empleo, dólar, tasas, fiscal y mercados, con fuentes oficiales y el calendario de publicaciones.",
                          head=js_redireccion() + f'\n<script src="{CHART_JS}"></script>')
    return pagina


def generar(datos, temas_res, agenda, ahora_txt, temas_nav=None, ruta: Path = DOCS / "index.html",
            dia: dict | None = None) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(html(datos, temas_res, agenda, ahora_txt, temas_nav, dia=dia), encoding="utf-8")
    return ruta


# ------------------------------------------------------------------------------------------------
# Acerca
# ------------------------------------------------------------------------------------------------
CSS_ACERCA = """
  article.acerca { max-width:760px; }
  article.acerca h2 { font-size:19px; margin:26px 0 6px; padding-top:8px; border-top:1px solid var(--texto); }
  article.acerca p { font-size:15px; margin:6px 0; }
  ul.lee { list-style:none; padding:0; margin:8px 0; }
  ul.lee li { display:grid; grid-template-columns:minmax(0, 3fr) minmax(0, 2fr); gap:18px; border-top:1px solid var(--linea); padding:8px 0; font-size:14px; }
  ul.lee li > span:last-child { color:var(--texto-2); font-size:13px; }
  .sw-p, .sw-n { display:inline-block; width:10px; height:10px; margin-right:4px; vertical-align:-1px; }
  .sw-p { background:var(--principal-1); } .sw-n { background:var(--negativo); }
  @media (max-width:760px) { ul.lee li { grid-template-columns:minmax(0, 1fr); gap:4px; } }
"""


def html_acerca(ahora_txt: str, temas_nav=None) -> str:
    cuerpo = f"""<article class="acerca">
<div class="autor"><div class="autor-k">Monitor de coyuntura · hecho por</div><div class="autor-n">{escape(sitio.AUTOR)}</div>
<div class="autor-d">Proyecto personal, gratuito y automatizado</div></div>
<h2 style="border:0;font-size:26px">Acerca del monitor</h2>
<p>Un monitor de la coyuntura económica argentina hecho con datos públicos. Se actualiza solo: los datos macro, cada día hábil a las 17:30 (después de las publicaciones del INDEC de las 16 h); los de mercado, en rueda cada 30 segundos de 11 a 17 h, con el cierre a las 17:30.
Proyecto iniciado el <a href="{sitio.URL_REPO}/commit/{sitio.PRIMER_COMMIT}">9 de julio de 2026</a>.</p>
<h2>Qué es</h2>
<p>Reúne en un solo lugar los indicadores que se publican por separado: precios, actividad, empleo y salarios, dólar y
reservas, dinero y crédito, sector externo, fiscal y deuda, y mercados. Cada gráfico lleva su nota metodológica y el link a la fuente.</p>
<h2>De dónde salen los datos</h2>
<p{i18n.attr_en_html(ACERCA_FUENTES_EN)}>De fuentes oficiales y públicas, consultadas directamente: la API del INDEC (con datos.gob.ar o ArgentinaDatos como
respaldo), apis.datos.gob.ar, la API del BCRA y sus planillas, el Ministerio de Economía (deuda pública), BYMA, el Mercado
Abierto Electrónico y, para el rendimiento de los bonos del Tesoro de EE.UU., el propio Tesoro de EE.UU. (con la serie H.15
de la Reserva Federal como respaldo). Cuando un dato se calcula o se aproxima (por ejemplo, el spread soberano o las
reservas ajustadas), el gráfico lo dice en el rótulo y en su nota con asterisco.</p>
<h2 id="leer">Cómo leer cada dato</h2>
<ul class="lee">
 <li><span><b>El titular</b> lo arma una regla fija a partir del dato. No lo escribe una persona ni una IA.</span><span>“La inflación mensual sube a 1,9% en septiembre”</span></li>
 <li><span><b>La variación</b> compara contra el mismo período del año anterior, salvo las series diarias, la inflación mensual y las series que ya son interanuales, que comparan contra el dato anterior.</span><span>▲ +0,2 pp vs. ago-26</span></li>
 <li><span><b>Al día</b>: el monitor ya tiene el último dato que publicó la fuente.</span><span><span class="cf"><span class="per">sep-26</span> · <span class="ok">✓ al día</span> · próximo 12/11, 16 h</span></span></li>
 <li><span><b>Publicado, todavía no incorporado</b>: la fuente lo publicó y entra en la próxima actualización.</span><span><span class="cf"><span class="per">sep-26</span> · oct-26 publicado el 12/11, entra en la próxima actualización</span></span></li>
 <li><span><b>Atrasado</b>: pasó más de un día hábil desde la publicación y el monitor todavía no lo muestra.</span><span><span class="cf"><span class="per">ago-26</span> · <span class="atr">⚠ atrasado</span> · sep-26 se publicó el 19/10</span></span></li>
 <li><span><b>Sin datos nuevos</b>: la fuente no publica hace más de tres meses.</span><span><span class="cf grave">⏸ may-26 · sin datos nuevos hace 5 meses</span></span></li>
 <li><span><b>Sin calendario oficial</b>: la fuente no anuncia fechas, y el monitor no las inventa. En las series diarias, “estimado” es el próximo día hábil.</span><span><span class="cf"><span class="per">ago-26</span> · próximo: sin calendario oficial</span></span></li>
 <li><span><b>Colores</b>: no juzgan si un dato es bueno o malo. El color fuerte es la serie principal. El {NOMBRE_COLOR['negativo']} marca sólo los valores negativos.</span><span><span class="sw-p"></span>serie principal &nbsp; <span class="sw-n"></span>valor negativo</span></li>
</ul>
<h2>Notas metodológicas</h2>
<p>Cada gráfico lleva un asterisco numerado que remite a su nota, al pie de su página: cómo se calcula, qué fuente usa,
desde cuándo y qué cambios de metodología tiene la serie.</p>
<h2>Calendario</h2>
<p>Las fechas de las publicaciones del INDEC salen de su <a href="../calendario/">calendario oficial</a> y se actualizan todos
los días. Son días no hábiles aquellos en que no operan el INDEC, el BCRA y BYMA.</p>
<h2 id="citar">Descargas y cómo citar</h2>
<p{i18n.attr_en_html(ACERCA_CITAR_EN.format(autor=escape(sitio.AUTOR)))}>Todas las series se pueden <a href="../descargas/">descargar en CSV</a>, con un catálogo que trae la unidad, la
frecuencia, la fuente y la nota metodológica de cada una. Cada gráfico se puede bajar como imagen (botón “PNG” en la
página de la serie). Para citar: <i>Monitor de coyuntura · Argentina, de {escape(sitio.AUTOR)}, con datos de</i> el
organismo de la serie, y el período del dato. Los datos originales son de cada organismo; los cálculos propios llevan
su método en la nota.</p>
<h2>Quién lo hace</h2>
<p>Lo hace Pedro Thill. Es un proyecto personal, gratuito y automatizado. No es asesoramiento financiero ni una publicación
oficial. El <a href="{sitio.URL_REPO}">código es público en GitHub</a>.</p>
<p><b>Contacto:</b> <a href="#" class="mail">por mail</a> · <a href="{sitio.LINKEDIN}" rel="noopener">LinkedIn</a></p>
</article>"""
    return sitio.pagina(f"Acerca · {TITULO_SITIO}", TITULO_SITIO, f"Actualizado {escape(ahora_txt)}",
                        sitio.nav_sitio("../", "", temas_nav), cuerpo, css=CSS_ACERCA, pie=sitio.pie_sitio("../"),
                        ruta="acerca/", descripcion="Qué es el monitor, de dónde salen los datos y quién lo hace.")


def html_redireccion(destino: str, anclas: dict[str, str] | None = None) -> str:
    """Página mínima que manda a `destino` (relativo a docs/): meta refresh + location.replace, con link
    visible por si el navegador no redirige. `anclas`: {ancla vieja: destino propio} (una página de tema
    partida en varias, ej. dinero-y-credito/#tasa-tamar -> ../tasas/#tasa-tamar); el script corre antes que
    el meta refresh."""
    script = (f'var m={json.dumps(anclas or {})},h=location.hash.slice(1);location.replace(m[h]||"{destino}");'
              if anclas else f'location.replace("{destino}");')
    return (f'<!doctype html><html lang="es"><head><meta charset="utf-8">'
            f'<meta http-equiv="refresh" content="0; url={destino}"><title>{TITULO_SITIO}</title>'
            f'<script>{script}</script></head>'
            f'<body><p>Esta página se mudó: <a href="{destino}">{destino}</a></p></body></html>')


def generar_redireccion(archivo: str, destino: str, anclas: dict[str, str] | None = None) -> Path:
    ruta = DOCS / archivo
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(html_redireccion(destino, anclas), encoding="utf-8")
    return ruta


def redirecciones_de_temas(temas_cfg: list[dict], tema_de_item: dict[str, str],
                           slug_de_item: dict[str, str]) -> dict[str, tuple[str, dict[str, str]]]:
    """{slug viejo: (destino por defecto, {ancla de card: destino})} de los temas con `slug_anterior:` (un
    tema renombrado o partido en varios). Destino por defecto: el primer tema del yaml que lo declara. Las
    rutas son relativas a docs/<slug viejo>/."""
    out = {}
    for t in temas_cfg:
        viejo = t.get("slug_anterior")
        if not viejo:
            continue
        defecto, anclas = out.get(viejo, (f"../{t['slug']}/", {}))
        for it, slug_tema in tema_de_item.items():
            if slug_tema == t["slug"] and slug_de_item.get(it):
                anclas[slug_de_item[it]] = f"../{t['slug']}/#{slug_de_item[it]}"
        out[viejo] = (defecto, anclas)
    return out


def generar_acerca(ahora_txt: str, temas_nav=None, ruta: Path = DOCS / "acerca" / "index.html") -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(html_acerca(ahora_txt, temas_nav), encoding="utf-8")
    return ruta
