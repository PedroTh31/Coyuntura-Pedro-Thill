"""Página del calendario de publicaciones: docs/calendario/index.html (Bloque E1, diseño aprobado por
Pedro el 07/11/2026).

Sólo con datos que ya existen, sin estimar nada:
  - "Hoy" y "Esta semana": la misma ventana y los mismos textos que el mail (agenda.armar_calendario,
    agenda.fin_ventana), con los feriados de calendario.yaml;
  - estado de cada publicación en el monitor: período, estado y línea del B2 (agenda.estado_publicaciones)
    y la próxima fecha de la caché (agenda.proximas);
  - el mes: todas las publicaciones de la caché del calendario del INDEC (agenda.armar_meses); las que no
    alimentan el monitor van ocultas detrás de un botón (decisión de Pedro D6);
  - datos demorados (agenda.resumen_frescura) y series sin calendario oficial (agenda.sin_calendario).

`html()` es pura; `generar()` la escribe. run.py la llama después de agenda.armar.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import json

import pandas as pd

import agenda as A
import frescura as F
import i18n
import sitio

SALIDA = Path(__file__).resolve().parent / "docs" / "calendario" / "index.html"
SALIDA_ESTADO = Path(__file__).resolve().parent / "docs" / "estado" / "index.html"
# Ronda post-Twitter, Bloque 0.5/0.6: lo "técnico" de la Agenda (estado de cada publicación, datos demorados, series y
# organismos sin calendario) va en /estado/ (menú Datos); las anclas viejas de la Agenda redirigen ahí.
ANCLAS_ESTADO = {"demorados": "../estado/#demorados", "sin-calendario": "../estado/#sin-calendario"}
URL_CALENDARIO_INDEC = "https://www.indec.gob.ar/indec/web/Calendario-Fecha-0"
URL_RSS_FED = "https://www.federalreserve.gov/feeds/press_monetary.xml"
MESES_CORTOS = F.MESES_CORTOS
MARCA = {"incorporado": ("✓", "ya está en el monitor"), "atrasado": ("⚠", "atrasado: salió y el monitor no lo muestra"),
         "publicado": ("•", "publicado, entra en la próxima actualización"), "proximo": ("", "")}

CSS = """
  .cal-h2 { font-size:28px; line-height:1.15; margin:22px 0 0; }
  .aviso { font-size:13px; color:var(--atrasado); background:var(--franja-fondo); border-left:3px solid var(--franja-borde);
    padding:6px 10px; margin-top:12px; }
  .c-top { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,2fr); column-gap:40px; }
  .c-vacio { font-size:14px; color:var(--texto-2); margin:8px 0; }
  .c-hoy-pub { font-size:15px; margin:8px 0; } .c-hoy-pub b { color:var(--principal-1); }
  .c-hoy-pub span { display:block; font-size:12px; color:var(--texto-3); }
  .c-dia { display:flex; gap:12px; border-top:1px solid var(--linea); padding:8px 0; }
  .c-dia:first-of-type { border-top:0; }
  .c-dia-fer .tile { border-style:dashed; border-color:var(--texto-3); color:var(--texto-3); }
  .c-cont { flex:1; min-width:0; font-size:14px; }
  .c-fer { display:inline-block; font-size:12px; color:var(--texto-2); background:var(--franja-fondo); padding:3px 8px; }
  .c-nada { font-size:13px; color:var(--texto-3); padding-top:10px; }
  .c-pub b { color:var(--principal-1); } .c-pub .cf { margin-top:2px; }
  .c-pub + .c-pub { margin-top:6px; }
  .t-est td:first-child { font-weight:700; } .t-est .per { font-weight:600; color:var(--texto-2); white-space:nowrap; }
  .t-est .ok { color:var(--principal-2); font-weight:600; } .t-est .atr { color:var(--atrasado); font-weight:700; }
  .t-est .det { display:block; font-size:11px; color:var(--texto-3); }
  .mes-h { display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:6px 16px;
    border-top:1px solid var(--texto); margin-top:30px; padding-top:8px; }
  .mes-h h3.grupo { border:0; margin:0; padding:0; }
  .tabs { display:flex; gap:2px; flex-wrap:wrap; font-size:13px; }
  .tab { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:2px 6px; color:var(--texto-2); cursor:pointer; }
  .tab.activo { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .ver-otras { font-size:12px; color:var(--texto-2); display:flex; align-items:center; gap:5px; cursor:pointer; }
  .mes { display:none; } .mes.activo { display:block; }
  .m-grid { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); border-left:1px solid var(--linea); margin-top:8px; }
  .m-h { font-size:10px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); padding:4px 6px; border-bottom:1px solid var(--texto); }
  .m-c { min-height:88px; border-right:1px solid var(--linea); border-bottom:1px solid var(--linea); padding:4px 6px; font-size:11px; line-height:1.3; min-width:0; }
  .m-n { font-weight:700; color:var(--texto-2); font-size:12px; }
  .m-fin { background:#FAFBFC; } .m-fer { background:var(--franja-fondo); }
  .m-fer-l { font-size:10px; color:var(--texto-3); }
  .m-hoy { outline:2px solid var(--principal-1); outline-offset:-2px; }
  .m-hoy-l { font-size:9px; font-weight:700; text-transform:uppercase; background:var(--principal-1); color:#fff; padding:0 4px; margin-left:5px; }
  .m-pub { color:var(--principal-1); margin-top:3px; padding-left:5px; border-left:3px solid var(--principal-1); overflow-wrap:anywhere; }
  .m-pub .mk { font-weight:700; margin-right:3px; }
  .m-pub.e-atrasado { border-left-color:var(--atrasado); color:var(--atrasado); }
  .m-pasado .m-n, .m-pasado .m-pub.e-incorporado { opacity:.6; }
  .m-otra { display:none; color:var(--texto-3); margin-top:3px; font-size:10px; overflow-wrap:anywhere; }
  body.otras .m-otra { display:block; }
  .m-lista { display:none; }
  .l-fila { display:flex; gap:10px; border-top:1px solid var(--linea); padding:6px 0; font-size:13px; }
  .l-d { width:66px; flex:none; color:var(--texto-2); } .l-t { min-width:0; }
  .l-t .m-pub, .l-t .m-otra { margin-top:0; font-size:13px; } .l-t .m-otra { font-size:12px; }
  .l-solo-otras { display:none; } body.otras .l-solo-otras { display:flex; }
  .leyenda { font-size:11px; color:var(--texto-3); margin-top:6px; }
  .org { display:inline-block; font-size:9px; font-weight:700; letter-spacing:.04em; text-transform:uppercase;
    color:var(--texto-2); border:1px solid var(--linea); padding:0 3px; margin-right:4px; vertical-align:1px; }
  .m-ext { color:var(--texto); margin-top:3px; padding-left:5px; border-left:3px solid var(--texto-3); overflow-wrap:anywhere; }
  .m-ext a { color:var(--principal-2); } .m-ext .hx { color:var(--texto-3); } .m-ext .an { color:var(--texto-3); font-style:italic; }
  .m-pasado .m-ext { opacity:.75; }
  .c-ext + .c-ext, .c-pub + .c-ext, .c-ext + .c-pub { margin-top:6px; }
  .l-t .m-ext { margin-top:0; font-size:13px; }
  .avisos { list-style:none; padding:0; margin:8px 0; font-size:13px; color:var(--atrasado); }
  .avisos li { border-top:1px solid var(--linea); padding:5px 0; }
  .graves { list-style:none; padding:0; margin:6px 0 0; } .graves li { margin:4px 0; }
  .graves .cf { font-size:12px; }
  .m-pub a, .m-otra a { color:inherit; text-decoration:underline; text-decoration-color:var(--linea); }
  .filtros { display:flex; flex-direction:column; gap:6px; margin:12px 0 4px; font-size:12px; color:var(--texto-2); }
  .filtros .fl { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; }
  .filtros .fl > span { min-width:74px; }
  .chip { font:inherit; font-size:12px; background:#fff; color:var(--texto-3); border:1px solid var(--linea); border-radius:12px;
    padding:2px 9px; cursor:pointer; text-decoration:line-through; }
  .chip.on { color:var(--texto); border-color:var(--principal-1); text-decoration:none; }
  .acciones { display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; margin:6px 0; font-size:13px; }
  .acciones button, .acciones a { font:inherit; font-size:13px; background:none; border:0; padding:0; color:var(--principal-2); cursor:pointer; text-decoration:underline; }
  .acciones .ok-copia { color:var(--texto-3); font-size:12px; }
  .vistas { display:flex; gap:2px; font-size:13px; }
  .vista { display:none; } .vista.activo { display:block; }
  .sem { display:none; } .sem.activo { display:block; }
  .sem .m-c { min-height:140px; font-size:12px; }
  .sem-nav { display:flex; gap:10px; align-items:center; font-size:13px; margin-top:8px; }
  .sem-nav button { font:inherit; background:none; border:1px solid var(--linea); padding:2px 8px; cursor:pointer; color:var(--texto-2); }
  .sem-nav button:disabled { opacity:.35; cursor:default; }
  .f-off { display:none !important; }
  .ver-estado { font-size:13px; margin:6px 0 4px; } .ver-estado a { color:var(--principal-2); }
  .chip-t { font:inherit; font-size:12px; background:none; border:0; color:var(--principal-2); text-decoration:underline;
            cursor:pointer; padding:2px 4px; }
  @media (max-width:760px) {
    .cal-h2 { font-size:23px; }
    .c-top { grid-template-columns:minmax(0,1fr); }
    .m-grid { display:none; } .m-lista { display:block; }
    .t-est thead { display:none; }
    .t-est tr { display:grid; grid-template-columns:minmax(0,1fr) auto; border-bottom:1px solid var(--linea); padding:6px 0; }
    .t-est td { border:0; padding:2px 0; }
    .t-est td:nth-child(2) { text-align:right; }
    .t-est td:nth-child(3), .t-est td:nth-child(4) { grid-column:1 / -1; }
  }
"""

JS = r"""
(function () {
  const en = () => document.documentElement.lang === 'en', L = (es, eng) => en() ? eng : es;
  const q = new URLSearchParams(location.search);
  // Un solo estado (ronda post-Twitter, Bloque 0.7): qué ORGANISMOS están ocultos. Los chips de tipo son atajos que
  // prenden o apagan todos los organismos de ese tipo (y se ven prendidos si alguno está visible): apagar y volver a
  // prender cualquier chip deja todo como estaba, y la URL guarda exactamente eso. Sin ?ocultar= (primera visita):
  // "INDEC: otras publicaciones" y las comunicaciones "C" del BCRA (~10 por día) ocultas; con ?ocultar= vacío: todo
  // visible.
  const ocultos = new Set((q.has('ocultar') ? q.get('ocultar') : 'indec_otras,bcra_com_c').split(',').filter(Boolean));
  const orgs = [...document.querySelectorAll('.chip[data-f]')];
  [...ocultos].filter(x => x.startsWith('t:')).forEach(t => {   // enlaces viejos: t:<tipo> = sus organismos
    ocultos.delete(t); orgs.filter(c => c.dataset.k === t.slice(2)).forEach(c => ocultos.add(c.dataset.f)); });
  const deTipo = (t) => orgs.filter(c => c.dataset.k === t);
  let vista = q.get('vista') === 'semana' ? 'semana' : 'mes';
  function guardar() {   // el estado va en la URL: "Copiar enlace" copia la vista y los filtros
    const p = new URLSearchParams(location.search);
    p.set('vista', vista); p.set('ocultar', [...ocultos].join(','));
    const m = document.querySelector('.tab[data-mes].activo'); if (m) p.set('mes', m.dataset.mes);
    history.replaceState(null, '', location.pathname + '?' + p.toString() + location.hash);
  }
  function filtrar() {
    document.body.classList.toggle('otras', !ocultos.has('indec_otras'));
    document.querySelectorAll('[data-g]').forEach(x => x.classList.toggle('f-off', ocultos.has(x.dataset.g)));
    orgs.forEach(c => c.classList.toggle('on', !ocultos.has(c.dataset.f)));
    document.querySelectorAll('.chip[data-t]').forEach(c => c.classList.toggle('on', deTipo(c.dataset.t).some(o => !ocultos.has(o.dataset.f))));
    document.querySelectorAll('.l-fila').forEach(r => {   // lista (celular): fuera las filas sin nada visible
      const items = r.querySelectorAll('[data-g]'), fer = r.querySelector('.m-fer-l');
      r.classList.toggle('f-off', !fer && items.length > 0 && [...items].every(x => x.classList.contains('f-off')));
    });
  }
  function mostrarVista() {
    document.querySelectorAll('.vista').forEach(v => v.classList.toggle('activo', v.id === 'vista-' + vista));
    document.querySelectorAll('.btn-vista').forEach(b => b.classList.toggle('activo', b.dataset.v === vista));
  }
  document.querySelectorAll('.tab[data-mes]').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.tab[data-mes], .mes').forEach(x => x.classList.remove('activo'));
    b.classList.add('activo'); document.getElementById('mes-' + b.dataset.mes).classList.add('activo'); guardar();
  }));
  const mq = q.get('mes'), tm = mq && document.querySelector(`.tab[data-mes="${mq}"]`); if (tm) tm.click();
  document.querySelectorAll('.btn-vista').forEach(b => b.addEventListener('click', () => { vista = b.dataset.v; mostrarVista(); guardar(); }));
  orgs.forEach(c => c.addEventListener('click', () => {
    ocultos.has(c.dataset.f) ? ocultos.delete(c.dataset.f) : ocultos.add(c.dataset.f); filtrar(); guardar();
  }));
  document.querySelectorAll('.chip[data-t]').forEach(c => c.addEventListener('click', () => {
    const os = deTipo(c.dataset.t), alguno = os.some(o => !ocultos.has(o.dataset.f));
    os.forEach(o => alguno ? ocultos.add(o.dataset.f) : ocultos.delete(o.dataset.f)); filtrar(); guardar();
  }));
  document.querySelectorAll('[data-todos]').forEach(b => b.addEventListener('click', () => {
    if (b.dataset.todos === '1') ocultos.clear(); else orgs.forEach(o => ocultos.add(o.dataset.f));
    filtrar(); guardar();
  }));
  // semanas
  const sems = [...document.querySelectorAll('.sem')];
  let si = Math.max(0, sems.findIndex(s => s.dataset.actual === '1'));
  function semana() {
    sems.forEach((s, i) => s.classList.toggle('activo', i === si));
    const a = document.querySelector('.sem-ant'), b = document.querySelector('.sem-sig');
    if (a) a.disabled = si === 0; if (b) b.disabled = si === sems.length - 1;
  }
  const ant = document.querySelector('.sem-ant'), sig = document.querySelector('.sem-sig');
  if (ant) ant.addEventListener('click', () => { if (si > 0) { si--; semana(); } });
  if (sig) sig.addEventListener('click', () => { if (si < sems.length - 1) { si++; semana(); } });
  // copiar enlace
  const cp = document.getElementById('copiar-enlace');
  if (cp) cp.addEventListener('click', () => {
    guardar(); const ok = document.getElementById('ok-copia');
    const listo = () => { ok.textContent = L('enlace copiado', 'link copied'); setTimeout(() => ok.textContent = '', 2500); };
    if (navigator.clipboard) navigator.clipboard.writeText(location.href).then(listo, () => prompt('', location.href)); else prompt('', location.href);
  });
  // .ics con los filtros activos (horas: Argentina, UTC-3 sin horario de verano)
  const ics = document.getElementById('bajar-ics');
  if (ics) ics.addEventListener('click', () => {
    const E = JSON.parse(document.getElementById('eventos-json').textContent);
    const esc = s => String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\n/g, '\\n');
    const ymd = s => s.replace(/-/g, '');
    const utc = (f, h) => { const d = new Date(`${f}T${h}:00-03:00`); return d.toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z'; };
    const sello = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z';
    const lin = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//radAR//Agenda//ES', 'CALSCALE:GREGORIAN'];
    E.filter(e => !ocultos.has(e.g)).forEach((e, i) => {
      const fin = new Date(e.f + 'T12:00:00Z'); fin.setUTCDate(fin.getUTCDate() + 1);
      lin.push('BEGIN:VEVENT', `UID:${ymd(e.f)}-${e.g}-${i}@monitor-coyuntura`, `DTSTAMP:${sello}`,
        ...(e.h ? [`DTSTART:${utc(e.f, e.h)}`, `DURATION:PT30M`] : [`DTSTART;VALUE=DATE:${ymd(e.f)}`, `DTEND;VALUE=DATE:${fin.toISOString().slice(0, 10).replace(/-/g, '')}`]),
        `SUMMARY:${esc((e.o ? e.o + ': ' : '') + (en() && e.te ? e.te : e.t))}`, ...(e.u ? [`URL:${e.u}`, `DESCRIPTION:${esc(e.u)}`] : []), 'END:VEVENT');
    });
    lin.push('END:VCALENDAR');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([lin.join('\r\n')], {type: 'text/calendar'}));
    a.download = 'agenda.ics'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  mostrarVista(); filtrar(); semana();
})();
"""



INTRO_AGENDA = "Qué se publica y cuándo: INDEC, BCRA, Hacienda, Finanzas y bancos centrales del mundo."
INTRO_AGENDA_EN = "What is released and when: INDEC, BCRA, Treasury, Finance and central banks around the world."


def _bajado_txt(meses: list[dict], hoy: date) -> str | None:
    """Cuándo se bajó el calendario del INDEC del mes en curso ("14/12 a las 06:31"), o None."""
    actual = f"{hoy.year}-{hoy.month:02d}"
    bajado = next((m["bajado"] for m in meses if m["clave"] == actual and m["bajado"]), None)
    return datetime.fromisoformat(bajado).strftime("%d/%m a las %H:%M") if bajado else None


def _fuentes_agenda(bajado_txt: str | None) -> str:
    """De dónde salen las fechas de la Agenda (en /estado/ desde el 14/12/2026, pedido de Pedro: la Agenda abre con
    una sola línea y el detalle técnico va acá)."""
    es = ("La Agenda muestra las publicaciones del INDEC que alimentan el monitor, con las fechas de su calendario oficial"
          + (f" (bajado el {bajado_txt})" if bajado_txt else "") + """,
y las decisiones de tasa de la FED, el BCE, el BoJ y el BoE, con las fechas que anuncia cada uno.
Las series diarias del BCRA, de MinEco y de mercados no tienen calendario oficial: no se les estima fecha. Las publicaciones del BCRA con fecha anunciada (REM, IPOM, Informe Monetario Mensual, mercado de cambios, Informe sobre Bancos, IEF) figuran en el calendario, igual que el resultado fiscal y la recaudación (Secretaría de Hacienda), el reporte mensual de la deuda pública y las licitaciones del Tesoro (llamado, licitación y liquidación), de los cronogramas de la Secretaría de Finanzas. De EE.UU.: PBI y PCE (BEA) y ventas minoristas (Census). De la región: decisiones de tasa y minutas del Copom (Brasil) y de Banxico (México).""")
    return (f'<section id="fuentes-agenda"><h3 class="grupo"{i18n.attr_en("Sources of the Agenda")}>Fuentes de la Agenda</h3>'
            f'<p class="bajada"{i18n.attr_en_html(_bajada_en(bajado_txt))}>{escape(es)}</p></section>')


def _bajada_en(bajado_txt: str | None) -> str:
    """Fuentes de la Agenda en inglés (versión en inglés del sitio)."""
    return ("The Agenda shows the INDEC releases that feed the monitor, with the dates from its official calendar"
            + (f" (downloaded on {bajado_txt.replace(' a las ', ' at ')})" if bajado_txt else "")
            + ", and the rate decisions of the Fed, the ECB, the BoJ and the BoE, with the dates each one announces. "
            "The daily series of the BCRA, the Ministry of Economy and markets have no official calendar: no date is "
            "estimated for them. BCRA releases with an announced date (REM, IPOM, Monthly Monetary Report, foreign exchange "
            "market report, Report on Banks, Financial Stability Report) appear in the calendar, as do the fiscal result and "
            "tax collection (Treasury Secretariat), the monthly public debt report and Treasury auctions (call, auction and "
            "settlement), from the Finance Secretariat's schedules. United States: GDP and PCE (BEA) and retail sales "
            "(Census). Region: rate decisions and minutes of Brazil's Copom and Banxico.")

def _tile(d: date) -> str:
    return sitio.tile(A.DIAS_SEMANA[d.weekday()], d.day, MESES_CORTOS[d.month - 1])


def _linea_html(linea: str, antes: str = "") -> str:
    """La línea del B2 (texto plano de agenda) con las mismas clases que el dashboard."""
    partes = [escape(p) for p in linea.split(" · ")]
    partes[0] = f'<span class="per">{partes[0]}</span>'
    partes = [{"✓ al día": '<span class="ok">✓ al día</span>',
               "⚠ atrasado": '<span class="atr">⚠ atrasado</span>'}.get(p, p) for p in partes]
    return f'<div class="cf">{escape(antes)}' + " · ".join(partes) + "</div>"


def _link(titulo: str, url: str | None) -> str:
    """Título (escapado), con link si el evento lo tiene."""
    return f'<a href="{escape(url)}">{escape(titulo)}</a>' if url else escape(titulo)


def _hoy_item(i: dict) -> str:
    if i.get("externo"):   # Bloque F1: otro organismo, no actualiza el monitor
        hora = f' · {escape(i["hora"])}' if i["hora"] else ""
        return f'<p class="c-hoy-pub"><span class="org">{escape(i["fuente"])}</span><b>{_link(i["titulo"], i.get("url"))}</b>{hora}</p>'
    return (f'<p class="c-hoy-pub"><b>{escape(i["titulo"])}</b> · {escape(i["fuente"])} · {escape(i["hora"])}'
            '<span>el dato entra en la próxima actualización del monitor</span></p>')


def _hoy(cal: dict, ctx: F.Contexto) -> str:
    if cal.get("estado") == "no_disponible":
        return '<p class="c-vacio">Calendario del INDEC no disponible hoy.</p>'
    if cal.get("hoy"):
        return "".join(_hoy_item(i) for i in cal["hoy"])
    if cal.get("feriado_hoy"):
        fer = cal["feriado_hoy"]
        en = i18n.attr_en(f"Today is a holiday ({i18n.traducir(fer) or fer}): INDEC does not publish and the BCRA and "
                          "BYMA are closed.")
        return (f'<p class="c-vacio"{en}>Hoy es feriado ({escape(fer)}): no publica el INDEC ni operan '
                'el BCRA y BYMA.</p>')
    if not ctx.hoy.weekday() < 5:
        return '<p class="c-vacio">No hay publicaciones: hoy no es día hábil.</p>'
    return '<p class="c-vacio">Hoy no se publica nada de lo que usa el monitor.</p>'


def _semana(cal: dict, ctx: F.Contexto, dias: dict, publicaciones: dict, proxima: bool = False) -> str:
    """Esta semana (mañana al viernes) o, con `proxima`, la próxima (lunes a viernes): agenda.semanas, Bloque 1."""
    if cal.get("estado") == "no_disponible":
        return '<p class="c-vacio">Calendario del INDEC no disponible hoy.</p>'
    viernes, lunes, viernes_prox = A.semanas(ctx.hoy)
    d, fin = (lunes, viernes_prox) if proxima else (ctx.hoy + timedelta(days=1), viernes)
    salida = ""
    while d <= fin:
        if d.weekday() >= 5:
            d += timedelta(days=1)
            continue
        dia = dias.get(d.isoformat(), {})
        seguidas = [p for p in dia.get("publicaciones", []) if p["pid"]]
        externos = [p for p in dia.get("publicaciones", []) if p.get("externo")]
        feriado = dia.get("feriado")
        if not seguidas and not externos and not feriado:   # sólo los días con eventos (ronda post-Twitter, 0.10)
            d += timedelta(days=1)
            continue
        cont = f'<span class="c-fer">Feriado · {escape(feriado)}</span>' if feriado else ""
        for p in seguidas:
            linea = (publicaciones.get(p["pid"]) or {}).get("linea")
            if linea:   # sin "· próximo DD/MM, HH h": repetiría la fecha del día (pedido de Pedro)
                linea = " · ".join(x for x in linea.split(" · ") if not x.startswith("próximo"))
            cont += (f'<div class="c-pub"><b>{escape(p["titulo"])}</b> · INDEC · {escape(p["hora"])}'
                     + (_linea_html(linea, "hoy el monitor muestra ") if linea else "") + "</div>")
        for p in externos:
            hora = f' · {escape(p["hora"])}' if p["hora"] else ""
            tit, en = _titulo_ext(p)
            cont += f'<div class="c-ext"><span class="org">{escape(p["organismo"])}</span><b{en}>{tit}</b>{hora}</div>'
        salida += f'<div class="c-dia{" c-dia-fer" if feriado else ""}">{_tile(d)}<div class="c-cont">{cont}</div></div>'
        d += timedelta(days=1)
    if proxima:
        return salida or '<p class="c-vacio">Sin eventos la semana próxima.</p>'
    return salida or '<p class="c-vacio">Sin eventos en lo que queda de la semana.</p>'


def _estado(cfg: dict, publicaciones: dict, prox: dict) -> str:
    filas = ""
    for pub in cfg["publicaciones"]:
        p = publicaciones.get(pub["id"])
        if not p:
            continue
        resto = p["linea"].split(" · ")[1:] if p.get("linea") else []
        estado, detalle = "", ""
        if p.get("estado") == "al_dia":
            estado = '<span class="ok">✓ al día</span>'
        elif p.get("estado") == "atrasado":
            estado = '<span class="atr">⚠ atrasado</span>'
            detalle = " · ".join(resto[1:])
        elif resto:
            estado = escape(" · ".join(resto))
        pr = prox.get(pub["id"])
        proxima = f'{escape(pr["titulo"])}<span class="det">{escape(pr["dia"])}, {escape(pr["hora"])}</span>' if pr else \
            '<span class="det">todavía no figura en el calendario del INDEC</span>'
        filas += (f'<tr><td>{escape(pub["nombre_corto"])}</td>'
                  f'<td class="per">{F.texto_periodo(F.periodo_desde_str(p["periodo"]))}</td>'
                  f'<td>{estado}{f"<span class=det>{escape(detalle)}</span>" if detalle else ""}</td>'
                  f'<td>{proxima}</td></tr>')
    return ('<table class="tabla t-est"><thead><tr><th>Publicación</th><th>En el monitor</th><th>Estado</th>'
            f'<th>Próxima</th></tr></thead><tbody>{filas}</tbody></table>')


# Bloque 3 (Agenda): filtros por organismo y por tipo. Grupo = organismo (las publicaciones del INDEC que no usa el
# monitor son un grupo aparte, oculto de entrada); tipo = qué clase de evento es.
GRUPOS = [("indec", "INDEC", "INDEC"), ("indec_otras", "INDEC: otras publicaciones", "INDEC: other releases"),
          ("bcra", "BCRA", "BCRA"), ("hacienda", "Hacienda", "Treasury Secretariat"),
          ("tesoro", "Finanzas", "Finance Secretariat"), ("deuda", "Finanzas: deuda", "Finance: debt"), ("pagos", "Deuda", "Debt"),
          ("fed", "FED", "Fed"), ("bce", "BCE", "ECB"), ("boj", "BoJ", "BoJ"), ("boe", "BoE", "BoE"),
          ("copom", "Copom (Brasil)", "Copom (Brazil)"), ("banxico", "Banxico (México)", "Banxico (Mexico)"),
          ("bea", "BEA (EE.UU.)", "BEA (US)"), ("census", "Census (EE.UU.)", "Census (US)"), ("bls", "BLS (EE.UU.)", "BLS (US)"), ("utdt", "UTDT", "UTDT"),
          ("bcra_com", "BCRA: comunicaciones A y B", "BCRA: communications A and B"),
          ("bcra_com_c", "BCRA: comunicaciones C", "BCRA: communications C")]
TIPOS = [("datos", "Datos", "Data"), ("tasas", "Política monetaria", "Monetary policy"), ("informes", "Informes", "Reports"),
         ("licitaciones", "Licitaciones", "Auctions"), ("pagos", "Pagos de deuda", "Debt payments"),
         ("normas", "Normativa", "Regulations")]
TIPO_DE = {"indec": "datos", "indec_otras": "datos", "fed": "tasas", "bce": "tasas", "boj": "tasas", "boe": "tasas",
           "bcra": "informes", "tesoro": "licitaciones", "pagos": "pagos", "hacienda": "datos", "deuda": "datos",
           "bea": "datos", "census": "datos", "copom": "tasas", "banxico": "tasas", "bls": "datos", "utdt": "datos", "bcra_com": "normas",
           "bcra_com_c": "normas"}


def grupo(p: dict) -> str:
    if p.get("externo"):
        return p.get("org") or "otros"
    return "indec" if p["pid"] else "indec_otras"


def _attrs(p: dict) -> str:
    g = grupo(p)
    return f' data-g="{escape(g)}" data-k="{TIPO_DE.get(g, "otros")}"'


def _titulo_ext(p: dict) -> tuple[str, str]:
    """Título de un evento externo con su inglés (`titulo_en`): (html del título, atributo data-en del contenedor)."""
    en = i18n.attr_en(p["titulo_en"]) if p.get("titulo_en") else ""
    if en and p.get("url"):   # data-en reemplaza el texto del elemento: va en el <a> para no perder el link
        return f'<a href="{escape(p["url"])}"{en}>{escape(p["titulo"])}</a>', ""
    return _link(p["titulo"], p.get("url")), en


def _item_mes(p: dict) -> str:
    if p.get("externo"):   # Bloque F1
        tit, en = _titulo_ext(p)
        hora = f' <span class="hx">· {escape(p["hora"])}</span>' if p["hora"] else ""
        an = ' <span class="an" data-en="· announced">· anunciado</span>' if p["estado_ext"] == "anunciado" else ""
        return (f'<div class="m-ext e-{p["estado_ext"]}"{_attrs(p)}><span class="org">{escape(p["organismo"])}</span>'
                f'<span{en}>{tit}</span>{hora}{an}</div>')
    if not p["pid"]:
        return f'<div class="m-otra"{_attrs(p)}>{_link(p["titulo"], p.get("url"))}</div>'
    mk, tit = MARCA.get(p["estado"] or "proximo", ("", ""))
    marca = f'<span class="mk" title="{escape(tit)}">{mk}</span>' if mk else ""
    return (f'<div class="m-pub e-{p["estado"] or "proximo"}" title="{escape(tit)}"{_attrs(p)}>{marca}'
            f'{_link(p["titulo"], p.get("url"))}</div>')


def _celda(d: dict) -> str:
    cls = "m-c" + (" m-hoy" if d["hoy"] else "") + (" m-fer" if d["feriado"] else "") + \
          (" m-fin" if date.fromisoformat(d["fecha"]).weekday() >= 5 and not d["feriado"] else "") + \
          (" m-pasado" if d["pasado"] else "")
    items = "".join(_item_mes(p) for p in d["publicaciones"])
    fer = f'<div class="m-fer-l">Feriado · sin rueda</div>' if d["feriado"] else ""
    hoy = '<span class="m-hoy-l" data-en="today">hoy</span>' if d["hoy"] else ""
    return f'<div class="{cls}"><div class="m-n">{d["numero"]}{hoy}</div>{fer}{items}</div>'


def _fila_lista(d: dict) -> str:
    if not (d["publicaciones"] or d["feriado"]):
        return ""
    items = "".join(_item_mes(p) for p in d["publicaciones"])
    solo_otras = not d["feriado"] and all(not p["pid"] and not p.get("externo") for p in d["publicaciones"])
    fer_l = f'<div class="m-fer-l">Feriado · {escape(d["feriado"])} · sin rueda</div>' if d["feriado"] else ""
    return (f'<div class="l-fila{" l-solo-otras" if solo_otras else ""}{" m-pasado" if d["pasado"] else ""}">'
            f'<span class="l-d">{d["dia"]} {d["numero"]:02d}/{d["fecha"][5:7]}</span>'
            f'<span class="l-t">{fer_l}{items}</span></div>')


def _mes(m: dict) -> str:
    if not m["disponible"]:
        return f'<p class="c-vacio">El calendario de {escape(m["nombre"])} no está en la caché.</p>'
    primero = date.fromisoformat(m["dias"][0]["fecha"])
    celdas = '<div class="m-c m-vacia"></div>' * primero.weekday() + "".join(_celda(d) for d in m["dias"])
    lista = "".join(_fila_lista(d) for d in m["dias"])
    cab = "".join(f'<div class="m-h">{x}</div>' for x in A.DIAS_SEMANA)
    return f'<div class="m-grid">{cab}{celdas}</div><div class="m-lista">{lista}</div>'


def _semanas(meses: list[dict], hoy: date) -> str:
    """Vista semana (Bloque 3): una semana de lunes a domingo por vez, con los días de los meses en la caché; arranca
    en la semana de hoy. Una semana que empieza o termina en un mes que no está en la caché sale con esos días vacíos."""
    dias = {d["fecha"]: d for m in meses if m["disponible"] for d in m["dias"]}
    if not dias:
        return '<p class="c-vacio">Sin calendario en la caché.</p>'
    ini = date.fromisoformat(min(dias))
    ini -= timedelta(days=ini.weekday())
    fin = date.fromisoformat(max(dias))
    cab = "".join(f'<div class="m-h">{x}</div>' for x in A.DIAS_SEMANA)
    salida = ""
    while ini <= fin:
        sem = [ini + timedelta(days=k) for k in range(7)]
        celdas = "".join(_celda(dias[d.isoformat()]) if d.isoformat() in dias else '<div class="m-c m-vacia"></div>'
                         for d in sem)
        lista = "".join(_fila_lista(dias[d.isoformat()]) for d in sem if d.isoformat() in dias)
        titulo = f"Semana del {sem[0]:%d/%m} al {sem[-1]:%d/%m}"
        salida += (f'<div class="sem" data-actual="{1 if sem[0] <= hoy <= sem[-1] else 0}">'
                   f'<h4 class="grupo"{i18n.attr_en(f"Week of {sem[0]:%d/%m} to {sem[-1]:%d/%m}")}>{titulo}</h4>'
                   f'<div class="m-grid">{cab}{celdas}</div><div class="m-lista">{lista or "<p class=c-vacio>Sin eventos.</p>"}</div></div>')
        ini += timedelta(days=7)
    nav = ('<div class="sem-nav"><button type="button" class="sem-ant"' + i18n.attr_en("← previous") + '>← anterior</button>'
           '<button type="button" class="sem-sig"' + i18n.attr_en("next →") + '>siguiente →</button></div>')
    return nav + salida


def _filtros(meses: list[dict]) -> str:
    hay = {grupo(p) for m in meses for d in m["dias"] for p in d["publicaciones"]}
    chip = lambda attrs, es, en: f'<button type="button" class="chip on" {attrs}{i18n.attr_en(en)}>{escape(es)}</button>'   # noqa: E731
    orgs = "".join(chip(f'data-f="{g}" data-k="{TIPO_DE.get(g, "otros")}"', es, en) for g, es, en in GRUPOS if g in hay)
    tipos = "".join(chip(f'data-t="{k}"', es, en) for k, es, en in TIPOS if any(TIPO_DE.get(g) == k for g in hay))
    todos = (f'<button type="button" class="chip-t" data-todos="1"{i18n.attr_en("All")}>Todos</button>'
             f'<button type="button" class="chip-t" data-todos="0"{i18n.attr_en("None")}>Ninguno</button>')
    return (f'<div class="filtros"><div class="fl"><span{i18n.attr_en("Agency:")}>Organismo:</span>{orgs}{todos}</div>'
            f'<div class="fl"><span{i18n.attr_en("Type:")}>Tipo:</span>{tipos}</div></div>')


def eventos_json(meses: list[dict]) -> list[dict]:
    """Los eventos de los meses mostrados, para el .ics del navegador (f fecha, h hora AR o None, t/te título, o
    organismo, u link, g grupo, k tipo)."""
    out = []
    for m in meses:
        for d in m["dias"]:
            for p in d["publicaciones"]:
                g = grupo(p)
                out.append({"f": d["fecha"], "h": p.get("hora_ar"), "t": p.get("titulo_indec") or p["titulo"],
                            "te": p.get("titulo_en"), "o": p.get("organismo") or "INDEC", "u": p.get("url"),
                            "g": g, "k": TIPO_DE.get(g, "otros")})
    return out


def html(agenda: dict | None, meses: list[dict], prox: dict, sin_cal: list[str], ctx: F.Contexto, cfg: dict) -> str:
    ahora_txt = ctx.ahora.strftime("%d/%m/%Y %H:%M")
    sub = f"Calendario de publicaciones · actualizado {ahora_txt}"
    if agenda is None:
        cuerpo = ('<h2 class="cal-h2">Calendario de publicaciones</h2>'
                  '<p class="aviso">Calendario del INDEC no disponible hoy: no se muestran fechas de publicación.</p>')
        return sitio.pagina(f"Calendario · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO, sub,
                            sitio.nav_sitio("../", sitio.NAV_AGENDA), cuerpo, css=CSS, pie=sitio.pie_sitio("../"),
                            ruta="calendario/", descripcion="Calendario de publicaciones del INDEC y de otros organismos que siguen la economía argentina: hoy, esta semana y el mes.")
    cal, publicaciones = agenda["calendario"], agenda["publicaciones"]
    dias = {d["fecha"]: d for m in meses for d in m["dias"]}
    actual = f"{ctx.hoy.year}-{ctx.hoy.month:02d}"
    aviso = ""
    if cal.get("estado") == "cache_vieja":
        aviso = (f'<p class="aviso">Fechas según el calendario del INDEC bajado el {escape(cal["bajado"])}: no se pudo '
                 'actualizar desde entonces.</p>')
    disponibles = [m for m in meses if m["disponible"]]
    tabs = "".join(f'<button class="tab{" activo" if m["clave"] == actual else ""}" data-mes="{m["clave"]}">'
                   f'{escape(m["nombre"].replace(" de " + str(ctx.hoy.year), ""))}</button>' for m in disponibles)
    meses_html = "".join(f'<div class="mes{" activo" if m["clave"] == actual else ""}" id="mes-{m["clave"]}">{_mes(m)}</div>'
                         for m in disponibles)
    leyenda = " · ".join(f"{mk} {t}" for mk, t in (MARCA["incorporado"], MARCA["publicado"], MARCA["atrasado"])) + \
        " · sin marca: todavía no se publicó. Todos los eventos llevan link: el informe si ya salió; si no, la página " \
        "oficial de la publicación o del organismo. Otros organismos: «anunciado», fecha anunciada sin publicación encontrada"
    ev_json = json.dumps(eventos_json(meses), ensure_ascii=False).replace("</", "<" + chr(92) + "/")
    cuerpo = f"""
<h2 class="cal-h2">Calendario de publicaciones</h2>
<p class="bajada"{i18n.attr_en(INTRO_AGENDA_EN)}>{escape(INTRO_AGENDA)}</p>
{aviso}
<div class="c-top">
  <section><h3 class="grupo">Hoy · {A.dia_corto(ctx.hoy)}</h3>{_hoy(cal, ctx)}</section>
  <section><h3 class="grupo">Esta semana</h3>{_semana(cal, ctx, dias, publicaciones)}
    <h3 class="grupo">Próxima semana</h3>{_semana(cal, ctx, dias, publicaciones, proxima=True)}</section>
</div>
<p class="ver-estado"><a href="../estado/"{i18n.attr_en("See the status of the series →")}>Ver estado de las series →</a></p>
<section id="calendario">
  <div class="mes-h"><h3 class="grupo">Calendario</h3>
    <div class="vistas"><button type="button" class="tab btn-vista" data-v="semana"{i18n.attr_en("Week")}>Semana</button><button type="button" class="tab btn-vista activo" data-v="mes"{i18n.attr_en("Month")}>Mes</button></div></div>
  {_filtros(meses)}
  <div class="acciones"><button type="button" id="copiar-enlace"{i18n.attr_en("Copy link (with this view and filters)")}>Copiar enlace (con esta vista y estos filtros)</button>
    <button type="button" id="bajar-ics"{i18n.attr_en("Download .ics (visible events)")}>Descargar .ics (los eventos visibles)</button>
    <a href="agenda.ics"{i18n.attr_en("Subscribe (.ics, everything)")}>Suscribirse (.ics, todo)</a><span class="ok-copia" id="ok-copia"></span></div>
  <div class="vista" id="vista-semana">{_semanas(meses, ctx.hoy)}</div>
  <div class="vista activo" id="vista-mes"><div class="tabs">{tabs}</div>
  {meses_html}</div>
  <p class="leyenda">{escape(leyenda)}</p>
</section>
<script type="application/json" id="eventos-json">{ev_json}</script>
"""
    externos = " · ".join(f'<a href="{escape(o["url"])}">{escape(o["organismo"])}</a>' for o in cfg.get("externos") or [])
    pie = (f'Fechas: <a href="{URL_CALENDARIO_INDEC}">calendario oficial del INDEC</a>'
           + (f'; otros organismos, de sus calendarios oficiales: {externos}; publicaciones de la FED, de su '
              f'<a href="{URL_RSS_FED}">RSS oficial</a>. Horas en hora argentina, con la local entre paréntesis (FED: hora '
              'del Este de EE.UU.); sin hora cuando la fuente no la da' if externos else "")
           + '. Días no hábiles: los días en que no operan el INDEC, el BCRA y BYMA (feriados nacionales y los '
           'especiales que alcanzan a esos organismos).')
    pie_en = (f'Dates: <a href="{URL_CALENDARIO_INDEC}">INDEC\'s official calendar</a>'
              + (f'; other agencies, from their official calendars: {externos}; Fed releases, from its '
                 f'<a href="{URL_RSS_FED}">official RSS</a>. Times in Argentine time, with local time in brackets (Fed: US '
                 'Eastern time); no time when the source does not give one' if externos else "")
              + '. Non-business days: days on which INDEC, the BCRA and BYMA do not operate (national holidays and the '
              'special ones that cover those agencies).')
    pie = f'<span{i18n.attr_en_html(pie_en)}>{pie}</span>'
    return sitio.pagina(f"Calendario · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO, sub,
                        sitio.nav_sitio("../", sitio.NAV_AGENDA), cuerpo, css=CSS, js=JS, pie=sitio.pie_sitio("../", pie),
                        ruta="calendario/", head=sitio.js_anclas(ANCLAS_ESTADO),
                        descripcion="Calendario de publicaciones del INDEC y de otros organismos que siguen la economía argentina: hoy, esta semana y el mes.")


BAJADA_ESTADO_EN = ('Which period of each INDEC release the monitor shows, whether it is up to date and when the next one '
                    'comes out; data delayed at the source; series and agencies without an official calendar; and where the '
                    'Agenda dates come from. The '
                    'release calendar is in the <a href="../calendario/">Agenda</a>.')


def html_estado(agenda: dict | None, prox: dict, sin_cal: list[str], ctx: F.Contexto, cfg: dict,
                bajado_txt: str | None = None) -> str:
    """Estado de las series (/estado/, menú Datos; ronda post-Twitter, Bloque 0.5/0.6): cada publicación del INDEC en el
    monitor (período, estado, próxima), datos demorados, series sin calendario oficial y organismos sin calendario
    verificable. Los mismos datos que antes estaban al pie de la Agenda."""
    ahora_txt = ctx.ahora.strftime("%d/%m/%Y %H:%M")
    sub = f"Estado de las series · actualizado {ahora_txt}"
    if agenda is None:
        cuerpo = ('<h2 class="cal-h2">Estado de las series</h2>'
                  '<p class="aviso">Calendario del INDEC no disponible hoy: no se muestra el estado de las publicaciones.</p>'
                  + _fuentes_agenda(None) + _sin_calendario_externo(cfg))
    else:
        atr = "".join(f'<li>{escape(a["texto"])}</li>' for a in agenda.get("atrasados", []))
        graves = "".join(f'<li><div class="cf grave">{escape(g["texto"])}</div></li>' for g in agenda.get("graves", []))
        n_atr, n_gr = len(agenda.get("atrasados", [])), len(agenda.get("graves", []))
        partes = ([f'{n_atr} {"publicación atrasada" if n_atr == 1 else "publicaciones atrasadas"}'] if n_atr else []) + (
            [f'{n_gr} {"serie" if n_gr == 1 else "series"} sin datos nuevos de la fuente hace más de 3 meses'] if n_gr else [])
        # Pre-lanzamiento (11/12/2026): el resumen cuenta lo mismo que lista abajo, todo.
        resumen = f'<p class="bajada">{" · ".join(partes)}</p>' if partes else ""
        demorados = resumen + (f'<ul class="avisos">{atr}</ul>' if atr else "") + (f'<ul class="graves">{graves}</ul>' if graves else "")
        if not demorados:
            demorados = '<p class="c-vacio">No hay datos demorados.</p>'
        sin_cal_en = ("Updated when the source publishes; the monitor does not make up a date for them: "
                      + escape(", ".join(i18n.traducir(n) or n for n in sin_cal)) + ".") if sin_cal else ""
        sin_cal_html = (f'<p class="bajada"{i18n.attr_en_html(sin_cal_en)}>Se actualizan cuando publica la fuente; el '
                        f'monitor no les inventa fecha: {escape(", ".join(sin_cal))}.</p>') if sin_cal else ""
        cuerpo = f"""
<h2 class="cal-h2">Estado de las series</h2>
<p class="bajada"{i18n.attr_en_html(BAJADA_ESTADO_EN)}>Qué período de cada publicación del INDEC muestra el monitor, si está al día y cuándo sale la próxima; los datos demorados en la fuente; las series y organismos sin calendario oficial; y de dónde salen las fechas de la Agenda. El calendario de publicaciones está en la <a href="../calendario/">Agenda</a>.</p>
<section id="publicaciones"><h3 class="grupo">Cada publicación en el monitor</h3>{_estado(cfg, agenda["publicaciones"], prox)}</section>
<section id="demorados"><h3 class="grupo">Datos demorados</h3>{demorados}</section>
{f'<section id="sin-calendario-oficial"><h3 class="grupo">Sin calendario oficial ({len(sin_cal)} series)</h3>{sin_cal_html}</section>' if sin_cal else ""}
{_fuentes_agenda(bajado_txt)}
{_sin_calendario_externo(cfg)}
"""
    return sitio.pagina(f"Estado de las series · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO, sub,
                        sitio.nav_sitio("../", sitio.NAV_DATOS), cuerpo, css=CSS, pie=sitio.pie_sitio("../"),
                        ruta="estado/", descripcion="Estado de las series del monitor: período de cada publicación del INDEC, datos demorados y series sin calendario oficial.")


def _sin_calendario_externo(cfg: dict) -> str:
    """Organismos sin calendario verificable (`sin_calendario_externo:` de calendario.yaml): nombre con link a su
    página oficial y el motivo; nunca una fecha estimada (Bloque 3)."""
    orgs = cfg.get("sin_calendario_externo") or []
    if not orgs:
        return ""
    def li(o, en=False):
        nombre = (o.get("organismo_en") or o["organismo"]) if en else o["organismo"]
        return f'<li><a href="{escape(o["url"])}">{escape(nombre)}</a>: {escape(o["motivo_en"] if en else o["motivo"])}</li>'
    es = "".join(li(o) for o in orgs)
    en = ("<p>We do not show dates for them or estimate any; see each one on its official page:</p><ul>"
          + "".join(li(o, True) for o in orgs) + "</ul>")
    return (f'<section id="sin-calendario"><h3 class="grupo"{i18n.attr_en("Agencies without a verifiable calendar")}>'
            f'Organismos sin calendario verificable</h3><div{i18n.attr_en_html(en)}><p>No mostramos fechas ni las '
            f'estimamos; cada uno en su página oficial:</p><ul>{es}</ul></div></section>')


def _ics_texto(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(eventos: list[dict], ahora: datetime) -> str:
    """Calendario .ics (RFC 5545) con todos los eventos de la página, para suscribirse (docs/calendario/agenda.ics).
    Con hora: en UTC (la hora AR + 3, sin horario de verano), 30 minutos; sin hora: evento de día completo."""
    sello = (ahora + timedelta(hours=3)).strftime("%Y%m%dT%H%M%SZ")
    lin = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//radAR//Agenda//ES", "CALSCALE:GREGORIAN",
           "X-WR-CALNAME:Agenda · radAR", "X-WR-TIMEZONE:America/Argentina/Buenos_Aires"]
    for i, e in enumerate(eventos):
        f = date.fromisoformat(e["f"])
        lin += ["BEGIN:VEVENT", f"UID:{f:%Y%m%d}-{e['g']}-{i}@monitor-coyuntura", f"DTSTAMP:{sello}"]
        if e["h"]:
            dt = datetime.combine(f, datetime.strptime(e["h"], "%H:%M").time()) + timedelta(hours=3)
            lin += [f"DTSTART:{dt:%Y%m%dT%H%M%SZ}", "DURATION:PT30M"]
        else:
            lin += [f"DTSTART;VALUE=DATE:{f:%Y%m%d}", f"DTEND;VALUE=DATE:{f + timedelta(days=1):%Y%m%d}"]
        lin.append("SUMMARY:" + _ics_texto(f"{e['o']}: {e['t']}"))
        if e.get("u"):
            lin += [f"URL:{e['u']}", "DESCRIPTION:" + _ics_texto(e["u"])]
        lin.append("END:VEVENT")
    lin.append("END:VCALENDAR")
    return "\r\n".join(lin) + "\r\n"


def generar(agenda: dict | None, meses: list[dict], prox: dict, sin_cal: list[str], ctx: F.Contexto, cfg: dict,
            ruta: Path = SALIDA, ruta_estado: Path = SALIDA_ESTADO) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(html(agenda, meses, prox, sin_cal, ctx, cfg), encoding="utf-8")
    ruta_estado.parent.mkdir(parents=True, exist_ok=True)
    ruta_estado.write_text(html_estado(agenda, prox, sin_cal, ctx, cfg, _bajado_txt(meses, ctx.hoy)), encoding="utf-8")
    if agenda is not None:
        (ruta.parent / "agenda.ics").write_text(ics(eventos_json(meses), ctx.ahora), encoding="utf-8", newline="")
    return ruta


def meses_a_mostrar(hoy: date, atras: int = 1, adelante: int = 2) -> list[str]:
    """El mes anterior, el actual y los dos siguientes (los que estén en la caché se muestran como pestañas)."""
    claves = []
    for n in range(-atras, adelante + 1):
        a, m = divmod(hoy.year * 12 + hoy.month - 1 + n, 12)
        claves.append(f"{a}-{m + 1:02d}")
    return claves
