"""
deuda_pesos.py
--------------
Colocaciones del Tesoro en pesos (ronda post-Twitter, Bloque 10e, plan aprobado por Pedro el 09/12/2026): cuánto de lo
que el Tesoro colocó en las licitaciones por efectivo del año vence DESPUÉS de un corte (las elecciones de octubre de
2027, o 2028 en adelante), por tipo de instrumento, y el perfil de vencimientos de lo colocado.

- Fuente: los resultados oficiales de cada licitación de la Secretaría de Finanzas
  (argentina.gob.ar/economia/finanzas/noticias, paginado con ?page=N). Cada resultado trae, por título, el nombre
  oficial (con el vencimiento), el VNO adjudicado y el VALOR EFECTIVO adjudicado (millones de $; los títulos en dólar
  linked, en pesos al A3500 que dice la propia página). Se usa el valor efectivo: es lo que el Tesoro recibió, y en un
  CER o un dollar linked el VNO no dice cuánto se paga.
- Sólo licitaciones por efectivo. Afuera: conversiones/canjes (no son financiamiento nuevo), segundas vueltas de Bonar en
  dólares y cualquier título en dólares (no es deuda en pesos).
- Tipo por el nombre oficial (TIPOS); un nombre que no encaja en ninguno hace fallar el parseo (nunca se adivina).
- Caché permanente en data/deuda_pesos_licitaciones.json (un resultado publicado no cambia): sólo se bajan los nuevos.

Funciones puras salvo `actualizar` (red).
"""
from __future__ import annotations

import html as _html
import json
import re
from datetime import date
from html import escape
from pathlib import Path

import i18n
from tema import TEMA

URL_NOTICIAS = "https://www.argentina.gob.ar/economia/finanzas/noticias"
CACHE = Path(__file__).parent / "data" / "deuda_pesos_licitaciones.json"
MAX_PAGINAS = 15

# Corte: vence DESPUÉS de esa fecha (desde el día indicado inclusive).
CORTES = [("oct27", "Vence después de oct-2027", "Matures after Oct-2027", date(2027, 11, 1)),
          ("y28", "Vence en 2028 o después", "Matures in 2028 or later", date(2028, 1, 1))]

# (clave, rótulo ES, rótulo EN, regex sobre el nombre oficial en mayúsculas). El orden importa: los duales antes que
# sus patas. "usd" = título en dólares: no es deuda en pesos, se descarta.
TIPOS = [
    ("dual_tamar_cer", "Dual TAMAR/CER", "Dual TAMAR/CER", r"DUAL\s+CER\s*/\s*TAMAR|DUAL\s+TAMAR\s*/\s*CER"),
    ("dual_tamar_dl", "Dual TAMAR/dólar linked", "Dual TAMAR/dollar-linked", r"DUAL\s+TAMAR\s*/\s*D[OÓ]LAR\s+LINKED"),
    ("cer", "CER", "CER", r"AJUST[EA]\w*\s+(POR|AL)\s+CER|AJUSTE\s+POR\s+CER"),
    ("tamar", "TAMAR", "TAMAR", r"TASA\s+TAMAR"),
    ("dl", "Dólar linked", "Dollar-linked", r"VINCULAD[AO]\s+AL\s+D[OÓ]LAR|D[OÓ]LAR\s+LINKED"),
    ("fija", "Tasa fija", "Fixed rate", r"CAPITALIZABLE\s+EN\s+PESOS|TASA\s+FIJA"),
    ("usd", "", "", r"EN\s+D[OÓ]LARES\s+ESTADOUNIDENSES|BONAR"),
]
ORDEN = ["fija", "cer", "tamar", "dl", "dual_tamar_cer", "dual_tamar_dl"]   # orden de las capas y de la leyenda
ROTULO = {t[0]: (t[1], t[2]) for t in TIPOS}
COLORES = {"fija": TEMA["principal_1"], "cer": TEMA["principal_2"], "tamar": TEMA["principal_3"],
           "dual_tamar_cer": "#B9CBE2", "dl": TEMA["texto_3"], "dual_tamar_dl": "#C5CDD4"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
         "diciembre"]


class DeudaFormatoError(Exception):
    pass


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def es_efectivo(titulo: str) -> bool:
    """Resultado de una licitación por efectivo de instrumentos del Tesoro. Las que suman una conversión en la misma
    nota ("... y de la conversión de TZX26") entran: el parseo sólo cuenta el valor efectivo y lo controla contra el
    total por efectivo de la página. Las conversiones solas y las segundas vueltas de Bonar, no."""
    return bool(re.match(r"resultado de la licitaci[oó]n (por efectivo )?de instrumentos", titulo.strip().lower()))


def tipo_de(nombre: str) -> str:
    n = nombre.upper()
    for clave, _es, _en, rx in TIPOS:
        if re.search(rx, n):
            return clave
    raise DeudaFormatoError(f"Deuda en pesos: tipo de instrumento no reconocido: {nombre[:120]!r}")


def vencimiento(nombre: str) -> date:
    m = re.search(r"VENCIMIENTO\s+(?:EL\s+)?(\d{1,2})\s+DE\s+([A-ZÁÉÍÓÚ]+)\s+(?:DE\s+)?(\d{4})", nombre.upper())
    if not m or m.group(2).lower() not in MESES:
        raise DeudaFormatoError(f"Deuda en pesos: vencimiento no reconocido en {nombre[:120]!r}")
    return date(int(m.group(3)), MESES.index(m.group(2).lower()) + 1, int(m.group(1)))


def _monto(s: str) -> float:
    m = re.search(r"-?[\d.]+(?:,\d+)?", s.replace(" ", ""))
    if not m:
        raise DeudaFormatoError(f"Deuda en pesos: monto no reconocido {s!r}")
    return float(m.group(0).replace(".", "").replace(",", "."))


def parsear(contenido: str) -> list[dict]:
    """Títulos de un resultado: [{ticker, nombre, tipo, vencimiento, ve (millones de $)}] (sin los títulos en
    dólares). Controles que hacen fallar (nunca un número a medias): columna del valor efectivo según la cabecera de
    su tabla, valor efectivo en pesos y, si la página trae el "Total Valor Efectivo Adjudicado" en pesos, que la suma de
    los títulos leídos coincida (±0,5%). Filas repetidas (una tabla duplicada en la página) se cuentan una vez; un
    título "en dólares" dentro de la tabla de dólar linked es dólar linked. Una fila con el nombre partido en dos celdas (pasa en la página oficial del
    29/07/2026) se une antes de leerla."""
    filas, total = [], None
    corte = re.search(r"B\)\s*Licitaci(?:ó|&oacute;)n por la conversi", contenido)
    if corte:   # licitación por efectivo + conversión en la misma nota: sólo la parte A (efectivo)
        contenido = contenido[:corte.start()]
    for tabla in re.findall(r"<table.*?</table>", contenido, re.S):
        cab = None
        for tr in re.findall(r"<tr.*?</tr>", tabla, re.S):
            c = [_txt(x) for x in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
            if not c:
                continue
            if re.match(r"total valor efectivo adjudicado", c[0], re.I):
                pesos = [x for x in c[1:] if x.startswith("$")]
                if pesos and total is None:   # el primero: el de pesos + dólar linked (los Bonar van aparte)
                    total = _monto(pesos[-1])
                continue
            if not re.search(r"VENCIMIENTO", c[0], re.I):
                if any("fectivo" in x for x in c):
                    cab = c
                continue
            while len(c) > 1 and c[1] and not re.match(r"(\$|USD)", c[1]):   # nombre partido en dos celdas
                c = [c[0] + " " + c[1]] + c[2:]
            if not cab or len(c) < 4 or "fectivo" not in cab[3]:
                raise DeudaFormatoError(f"Deuda en pesos: tabla sin la columna de valor efectivo ({cab})")
            tipo = tipo_de(c[0])
            if tipo == "usd" and re.search(r"LINKED|VINCULAD", cab[0], re.I):
                tipo = "dl"   # TZV27 (25/02/2026): "EN DÓLARES ESTADOUNIDENSES" en la tabla de dólar linked
            if tipo == "usd":
                continue
            if not c[3].strip().startswith("$"):
                raise DeudaFormatoError(f"Deuda en pesos: valor efectivo que no está en pesos ({c[3]!r}, {c[0][:80]!r})")
            if any(f["nombre"] == c[0] and f["ve"] == _monto(c[3]) for f in filas):
                continue   # tabla repetida en la página oficial (25/02/2026)
            m = re.search(r"\(([A-Z0-9]{4,6})\s*[-–]", c[0])
            filas.append({"ticker": m.group(1).upper() if m else None, "nombre": c[0], "tipo": tipo,
                          "vencimiento": vencimiento(c[0]).isoformat(), "ve": _monto(c[3])})
    if not filas:
        raise DeudaFormatoError("Deuda en pesos: el resultado no trae ningún título en pesos")
    suma = sum(f["ve"] for f in filas)
    if total and abs(suma - total) > 0.005 * total:
        raise DeudaFormatoError(f"Deuda en pesos: la suma de los títulos ({suma:,.0f}) no coincide con el total "
                                f"adjudicado que informa la página ({total:,.0f})")
    return filas


def actualizar(bajar, listado, desde: date, cache: dict | None = None) -> tuple[dict, int]:
    """Baja los resultados por efectivo publicados desde `desde` que no estén en la caché. `bajar(url)` -> HTML;
    `listado(html)` -> [{url, fecha (date), titulo}] (cal_tesoro.listado). Devuelve (caché, nuevos)."""
    cache = dict(cache or {})
    nuevos = 0
    for p in range(MAX_PAGINAS):
        notas = listado(bajar(f"{URL_NOTICIAS}?page={p}"))
        res = [n for n in notas if n["fecha"] >= desde and es_efectivo(n["titulo"])]
        faltan = [n for n in res if n["url"] not in cache]
        for n in faltan:
            cache[n["url"]] = {"fecha": n["fecha"].isoformat(), "titulo": n["titulo"], "titulos": parsear(bajar(n["url"]))}
            nuevos += 1
        if min(n["fecha"] for n in notas) < desde or (res and not faltan and p > 0):
            break
    return cache, nuevos


def cargar_cache(ruta: Path = CACHE) -> dict:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_cache(cache: dict, ruta: Path = CACHE) -> None:
    ruta.write_text(json.dumps(dict(sorted(cache.items(), key=lambda kv: kv[1]["fecha"])), ensure_ascii=False, indent=1),
                    encoding="utf-8")


def armar(cache: dict, anio: int, hoy: date) -> dict | None:
    """Datos de los dos gráficos para las licitaciones de `anio`."""
    lics = sorted((v for v in cache.values() if v["fecha"].startswith(str(anio))), key=lambda v: v["fecha"])
    if not lics:
        return None
    fechas = [v["fecha"] for v in lics]
    total, acum_total = 0.0, []
    acum = {k: {t: [] for t in ORDEN} for k, *_ in CORTES}
    suma = {k: {t: 0.0 for t in ORDEN} for k, *_ in CORTES}
    venc: dict[str, dict[str, float]] = {}
    for v in lics:
        for x in v["titulos"]:
            total += x["ve"]
            vto = date.fromisoformat(x["vencimiento"])
            for k, *_r, corte in CORTES:
                if vto >= corte:
                    suma[k][x["tipo"]] += x["ve"]
            mes = x["vencimiento"][:7]
            venc.setdefault(mes, {t: 0.0 for t in ORDEN})[x["tipo"]] += x["ve"]
        acum_total.append(total / 1e6)
        for k in suma:
            for t in ORDEN:
                acum[k][t].append(suma[k][t] / 1e6)
    meses = []   # todos los meses entre el primer y el último vencimiento (sin saltear los vacíos: el eje es tiempo)
    if venc:
        a, b = min(venc), max(venc)
        y, m = int(a[:4]), int(a[5:])
        while f"{y:04d}-{m:02d}" <= b:
            meses.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    vacio = {t: 0.0 for t in ORDEN}
    resumen = {k: {"monto": sum(suma[k].values()) / 1e6, "pct": sum(suma[k].values()) / total * 100 if total else None}
               for k in suma}
    # Un corte que da exactamente lo mismo que el anterior no suma un botón: se une al anterior (en 2026 nada vence en
    # nov-dic 2027, así que "después de oct-2027" = "2028 o después").
    cortes = []
    for k, es, en, d in CORTES:
        if cortes and acum[k] == acum[cortes[-1]["k"]]:
            cortes[-1]["es"] += f" (desde {MESES[d.month - 1][:3]}-{d.year})"
            cortes[-1]["en"] += f" (from {d:%b}-{d.year})"
            continue
        cortes.append({"k": k, "es": es, "en": en, "desde": d.isoformat()})
    return {"anio": anio, "fechas": fechas, "n": len(lics), "total": total / 1e6, "acum_total": acum_total,
            "acum": acum, "resumen": resumen, "meses": meses,
            "venc": {t: [venc.get(m, vacio)[t] / 1e6 for m in meses] for t in ORDEN},
            "tipos": [{"k": t, "es": ROTULO[t][0], "en": ROTULO[t][1], "color": COLORES[t]} for t in ORDEN
                      if any(venc.get(m, vacio)[t] for m in meses)],
            "cortes": cortes,
            "ultima": fechas[-1], "hoy": hoy.isoformat()}


def _n(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


NOTA_ES = ("Fuente: resultados oficiales de las licitaciones por efectivo de la Secretaría de Finanzas de {anio} ({n} "
           "licitaciones, la última del {ultima}). Montos en valor efectivo adjudicado (lo que recibió el Tesoro), en "
           "billones de pesos; los títulos dollar linked, en pesos al A3500 que informa cada resultado. Tipo según el "
           "nombre oficial de cada título. No incluye conversiones ni canjes (no son financiamiento nuevo) ni los títulos "
           "en dólares. El perfil de vencimientos es el de lo colocado en {anio}: no incluye la deuda emitida antes que no "
           "se reabrió en el año, ni el pago al vencimiento (que en un CER o un dollar linked depende del índice o del "
           "dólar). El calendario de pagos de todos los títulos está en Pagos.")
NOTA_EN = ("Source: official results of the Finance Secretariat's cash auctions in {anio} ({n} auctions, the latest on "
           "{ultima}). Amounts in cash value awarded (what the Treasury received), in trillions of pesos; dollar-linked "
           "securities in pesos at the A3500 rate reported in each result. Type from each security's official name. "
           "Excludes conversions and swaps (not new financing) and dollar securities. The maturity profile is that of "
           "what was placed in {anio}: it does not include debt issued earlier that was not reopened during the year, "
           "nor the payment at maturity (which for CER or dollar-linked securities depends on the index or the dollar). "
           "The payment calendar for all securities is under Payments.")

CSS = """<style>
.dp-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 4px; font-size:14px; color:var(--texto-2); }
.dp-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:4px 7px; cursor:pointer; color:var(--texto-2); }
.dp-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
.dp-box { position:relative; height:340px; margin:6px 0 4px; }
.dp-res { font-size:15px; margin:8px 0 2px; } .dp-res b { color:var(--principal-1); }
.dp-ley { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:13px; color:var(--texto-2); margin:4px 0; }
.dp-ley i { display:inline-block; width:12px; height:12px; margin-right:5px; vertical-align:-1px; }
@media (max-width:760px) { .dp-box { height:280px; } }
</style>"""

JS = r"""<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en', L = (a, b) => en() ? b : a;
  const loc = () => window.LOC || 'es-AR', n = (v, d) => v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d});
  const dm = s => s.slice(8, 10) + '/' + s.slice(5, 7);
  const min = s => s.charAt(0).toLowerCase() + s.slice(1);
  const MES = L(['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'], ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']);
  const mes = s => MES[+s.slice(5, 7) - 1] + '-' + s.slice(2, 4);
  const root = document.getElementById('deuda-pesos');
  root.querySelector('.dp-ley').innerHTML = P.tipos.map(t => `<span><i style="background:${t.color}"></i>${L(t.es, t.en)}</span>`).join('');
  const tt = u => ({ mode:'index', intersect:false, callbacks:{ label:c => c.raw ? `${c.dataset.label}: ${n(c.raw, 2)} ${u}` : null } });
  const B = L('billones de $', 'ARS trillion');
  let corte = P.cortes[0].k, g1 = null;
  function dibujar() {
    const c = P.cortes.find(x => x.k === corte), r = P.resumen[corte];
    root.querySelector('.dp-res').innerHTML = L(`De los <b>${n(P.total, 1)} billones de $</b> colocados en ${P.anio}, <b>${n(r.monto, 1)}</b> (${n(r.pct, 0)}%) ${min(c.es)}.`,
      `Of the <b>ARS ${n(P.total, 1)} trillion</b> placed in ${P.anio}, <b>${n(r.monto, 1)}</b> (${n(r.pct, 0)}%) ${min(c.en)}.`);
    const ds = P.tipos.map(t => ({ type:'bar', label:L(t.es, t.en), data:P.acum[corte][t.k], backgroundColor:t.color, stack:'s', borderWidth:0 }));
    ds.push({ type:'line', label:L(`Total colocado en ${P.anio}`, `Total placed in ${P.anio}`), data:P.acum_total, borderColor:TEMA_DP.texto_2,
      borderDash:[4, 3], borderWidth:1.5, pointRadius:0, tension:0 });
    if (g1) g1.destroy();
    g1 = new Chart(root.querySelector('#dp-acum'), { data:{ labels:P.fechas.map(dm), datasets:ds },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, plugins:{ legend:{ display:false }, tooltip:tt(B) },
        scales:{ x:{ stacked:true, grid:{ display:false } }, y:{ stacked:true, title:{ display:true, text:B } } } } });
    root.querySelectorAll('.dp-sel button').forEach(b => b.classList.toggle('on', b.dataset.c === corte));
  }
  root.querySelectorAll('.dp-sel button').forEach(b => b.addEventListener('click', () => { corte = b.dataset.c; dibujar(); }));
  dibujar();
  const corteMes = P.cortes[0].desde.slice(0, 7);
  new Chart(root.querySelector('#dp-venc'), { type:'bar', data:{ labels:P.meses.map(mes),
      datasets:P.tipos.map(t => ({ label:L(t.es, t.en), data:P.venc[t.k], backgroundColor:t.color, stack:'s', borderWidth:0 })) },
    options:{ responsive:true, maintainAspectRatio:false, animation:false, plugins:{ legend:{ display:false }, tooltip:tt(B) },
      scales:{ x:{ stacked:true, grid:{ display:false } }, y:{ stacked:true, title:{ display:true, text:B } } } },
    plugins:[{ id:'corte', afterDatasetsDraw(ch) { const i = P.meses.findIndex(m => m >= corteMes); if (i < 0) return;
      const x = ch.scales.x, a = ch.chartArea, px = (x.getPixelForValue(i) + (i ? x.getPixelForValue(i - 1) : x.left)) / 2, k = ch.ctx;
      k.save(); k.strokeStyle = TEMA_DP.texto_3; k.setLineDash([3, 3]); k.beginPath(); k.moveTo(px, a.top); k.lineTo(px, a.bottom); k.stroke();
      k.fillStyle = TEMA_DP.texto_2; k.font = '11px ' + TEMA_DP.fuente; k.fillText(L('elecciones oct-2027 →', 'Oct-2027 elections →'), px + 4, a.top + 10); k.restore(); } }] });
});
</script>"""


def html(panel: dict | None) -> str:
    if not panel:
        return '<p class="nota">Resultados de las licitaciones del Tesoro no disponibles en esta corrida.</p>'
    ult = date.fromisoformat(panel["ultima"]).strftime("%d/%m/%Y")
    nota = NOTA_ES.format(anio=panel["anio"], n=panel["n"], ultima=ult)
    nota_en = NOTA_EN.format(anio=panel["anio"], n=panel["n"], ultima=ult)
    botones = "".join(f'<button type="button" data-c="{c["k"]}"{i18n.attr_en(c["en"])}>{escape(c["es"])}</button>'
                      for c in panel["cortes"])
    a = panel["anio"]
    tema_js = json.dumps({k: TEMA[k] for k in ("texto_2", "texto_3", "fuente")}, ensure_ascii=False)
    return (CSS + '<div id="deuda-pesos">'
            f'<h3 class="sub"{i18n.attr_en(f"Peso debt placed in {a} that matures after the cutoff")}>'
            f'Deuda en pesos colocada en {a} que vence después del corte</h3>'
            f'<div class="dp-sel"><span{i18n.attr_en("Cutoff:")}>Corte:</span>{botones}</div>'
            '<p class="dp-res"></p><div class="dp-ley"></div>'
            '<div class="dp-box"><canvas id="dp-acum"></canvas></div>'
            f'<p class="nota"{i18n.attr_en("Cumulative by auction, by type of security; dashed line: everything placed in the year.")}>'
            'Acumulado por licitación, por tipo de instrumento; línea punteada: todo lo colocado en el año.</p>'
            f'<h3 class="sub"{i18n.attr_en(f"Maturities of what was placed in {a}, by month")}>'
            f'Vencimientos de lo colocado en {a}, por mes</h3>'
            '<div class="dp-box"><canvas id="dp-venc"></canvas></div>'
            f'<p class="nota"{i18n.attr_en(nota_en)}>{escape(nota)}</p></div>'
            f'<script>const TEMA_DP = {tema_js};</script>'
            + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False)))
