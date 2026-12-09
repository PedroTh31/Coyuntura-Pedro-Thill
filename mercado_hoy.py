"""Portada de Mercado (ronda Twitter, Bloque 2.1, 02/12/2026): "Hoy en el mercado", arriba de /mercados/.

- Tiles (bloque `mercado_hoy:` de indicadores.yaml): último dato de cada serie del histórico (nunca uno con fecha
  futura, ej. el CER que el BCRA publica por adelantado) y su variación en el período que elige el lector (1 rueda,
  5 ruedas, 1 mes, 3 meses, en el año). La variación se calcula en el navegador con los datos embebidos: % para
  niveles, pp para tasas y brechas, pb para el riesgo país. Una serie con `aviso`/`ocultar_variacion` en el yaml
  (dato en revisión) muestra el valor sin variación.
- Banda cambiaria: distancia del A3500 al techo, (techo / A3500 − 1) × 100, con piso y techo debajo.
- Familias de bonos: mediana, por familia, de la variación de precio (sumando los pagos cobrados en el período, para
  que un corte de cupón no parezca una caída) y del cambio de TIR (pb), con los bonos del canje 2020 (bonos_usd).
- "El cierre": una línea por segmento, armada por reglas en ES y EN con la variación de 1 rueda.
Funciones puras; run.py (`_panel_mercado`) le pasa el histórico y los precios.
"""
from __future__ import annotations

import json
import statistics
from html import escape

import pandas as pd

import calendario_indec as C
import i18n
import vivo as V
import sitio

PERIODOS = [("r1", "1 rueda", "1 session"), ("r5", "5 ruedas", "5 sessions"), ("m1", "1 mes", "1 month"),
            ("m3", "3 meses", "3 months"), ("ytd", "En el año", "Year to date")]
DIAS_EMBEBIDOS = 400
UNIDAD_VAR = {"pct": "%", "pp": "pp", "pb": "pb"}
UMBRAL = {"pct": 0.005, "pp": 0.005, "pb": 0.5}   # debajo de esto, "sin cambios" (redondea a 0 con los decimales que se muestran)


# ------------------------------------------------------------------------------------------------
# Series y variaciones
# ------------------------------------------------------------------------------------------------
def serie(historico: pd.DataFrame, nombre: str, hoy: pd.Timestamp) -> pd.Series:
    g = historico[(historico["indicador"] == nombre)].copy()
    g["fecha"] = pd.to_datetime(g["fecha"])
    g = g[g["fecha"] <= hoy].dropna(subset=["valor"]).sort_values("fecha")
    return g.drop_duplicates("fecha", keep="last").set_index("fecha")["valor"].astype(float)


def referencia(s: pd.Series, periodo: str):
    """(fecha, valor) de referencia para la variación de `periodo`, o None si la serie no llega tan atrás."""
    if s.empty:
        return None
    ult = s.index[-1]
    if periodo in ("r1", "r5"):
        k = 1 if periodo == "r1" else 5
        return (s.index[-1 - k], s.iloc[-1 - k]) if len(s) > k else None
    if periodo == "ytd":
        tope = pd.Timestamp(year=ult.year - 1, month=12, day=31)
    else:
        tope = ult - pd.DateOffset(months=1 if periodo == "m1" else 3)
    x = s[s.index <= tope]
    return (x.index[-1], x.iloc[-1]) if len(x) else None


def variacion(v: float, ref: float, tipo: str) -> float | None:
    if ref is None or v is None:
        return None
    if tipo == "pct":
        return None if ref == 0 else (v / ref - 1) * 100
    return v - ref


# ------------------------------------------------------------------------------------------------
# Familias de bonos
# ------------------------------------------------------------------------------------------------
def retorno_bono(precios: pd.Series, flujos, t0: pd.Timestamp, t1: pd.Timestamp, no_habiles: set) -> float | None:
    """Variación % del precio entre t0 y t1 sumando los pagos cobrados en el medio: un pago está en el precio de t
    mientras la liquidación T+1 de t sea anterior a la fecha de pago (misma regla que la TIR, bonos_usd.historia)."""
    p0, p1 = precios.get(t0), precios.get(t1)
    if not p0 or not p1:
        return None
    l0 = pd.Timestamp(C.sumar_dias_habiles(t0.date(), 1, no_habiles))
    l1 = pd.Timestamp(C.sumar_dias_habiles(t1.date(), 1, no_habiles))
    cobrado = sum(cf for f, cf in flujos if l0 < f <= l1)
    return ((p1 + cobrado) / p0 - 1) * 100


def familias(bonos: list[dict], no_habiles: set) -> dict:
    """{periodo: [{familia, n, precio (mediana %), tir (mediana Δ pb), tir_nivel (mediana %)}]}. `bonos`: [{ticker,
    familia, precios: Series fecha->precio, tir: Series fecha->TIR %, flujos}] con las series ya alineadas a días hábiles."""
    out = {}
    for per, _, _ in PERIODOS:
        filas = []
        for fam in dict.fromkeys(b["familia"] for b in bonos):
            precios, tirs, niveles = [], [], []
            for b in (x for x in bonos if x["familia"] == fam):
                t = b["tir"]
                if t.empty:
                    continue
                ref = referencia(t, per)
                niveles.append(t.iloc[-1])
                if ref is None:
                    continue
                t0, t1 = ref[0], t.index[-1]
                r = retorno_bono(b["precios"], b["flujos"], t0, t1, no_habiles)
                if r is not None:
                    precios.append(r)
                tirs.append((t.iloc[-1] - ref[1]) * 100)
            if precios or tirs:
                filas.append({"familia": fam, "n": len(niveles),
                              "precio": round(statistics.median(precios), 2) if precios else None,
                              "tir": round(statistics.median(tirs), 0) if tirs else None,
                              "tir_nivel": round(statistics.median(niveles), 2) if niveles else None})
        out[per] = filas
    return out


# ------------------------------------------------------------------------------------------------
# Tiles y cierre
# ------------------------------------------------------------------------------------------------
def _ind(indicadores, nombre):
    return next((i for i in indicadores if i["nombre"] == nombre and not i.get("solo_referencia")), None) or \
        next((i for i in indicadores if i["nombre"] == nombre), {})


def tiles(cfg_tiles: list[dict], historico: pd.DataFrame, indicadores: list[dict], hoy: pd.Timestamp) -> list[dict]:
    desde = hoy - pd.Timedelta(days=DIAS_EMBEBIDOS)
    out = []
    for t in cfg_tiles:
        card = t.get("card") or t.get("serie")
        ind_card = _ind(indicadores, card)
        base = {"etiqueta": t["etiqueta"], "etiqueta_en": i18n.traducir(t["etiqueta"]) or t["etiqueta"],
                "href": f"serie/{sitio.slug(card, ind_card)}/", "dec": t.get("dec", 2), "prefijo": t.get("prefijo", ""),
                "sufijo": t.get("sufijo", ""), "var": t.get("var", "pct"), "vivo": t.get("vivo")}
        if t.get("banda"):
            b = t["banda"]
            tc, techo, piso = (serie(historico, b[k], hoy) for k in ("tc", "techo", "piso"))
            j = pd.concat([tc.rename("tc"), techo.rename("techo"), piso.rename("piso")], axis=1).dropna()
            if j.empty:
                continue
            dist = (j["techo"] / j["tc"] - 1) * 100
            s = dist[dist.index >= desde]
            ult = j.iloc[-1]
            out.append(dict(base, var="pp", sufijo="%", tipo="banda",
                            puntos=[[f.strftime("%Y-%m-%d"), round(v, 4)] for f, v in s.items()],
                            extra={"techo": round(ult["techo"], 2), "piso": round(ult["piso"], 2), "tc": round(ult["tc"], 2)}))
            continue
        s = serie(historico, t["serie"], hoy)
        if s.empty:
            continue
        ind = _ind(indicadores, t["serie"])
        revision = bool(ind.get("aviso") or ind.get("ocultar_variacion"))
        s = s[s.index >= desde]
        out.append(dict(base, tipo="serie", revision=revision,
                        puntos=[[f.strftime("%Y-%m-%d"), round(v, 6)] for f, v in s.items()]))
    return out


def _fmt(v: float, dec: int, en: bool) -> str:
    txt = f"{abs(v):,.{dec}f}"
    if not en:
        txt = txt.replace(",", "@").replace(".", ",").replace("@", ".")
    return ("−" if v < 0 else "") + txt


def _verbo(d: float, tipo: str, en: bool, plural: bool = False) -> str:
    if d is None:
        return ""
    if abs(d) < UMBRAL[tipo]:
        if en:
            return "are unchanged" if plural else "is unchanged"
        return "no cambian" if plural else "no cambia"
    u = {"pct": "%", "pp": " pp", "pb": " bp" if en else " pb"}[tipo]
    mag = _fmt(abs(d), 0 if tipo == "pb" else 2, en) + u
    if en:
        return f"{('rise' if plural else 'rises') if d > 0 else ('fall' if plural else 'falls')} {mag}"
    return f"{('suben' if plural else 'sube') if d > 0 else ('bajan' if plural else 'baja')} {mag}"


def _ultimo(t: dict):
    p = t["puntos"]
    if len(p) < 2:
        return None
    v, ref = p[-1][1], p[-2][1]
    return pd.Timestamp(p[-1][0]), v, variacion(v, ref, t["var"])


def cierre(ts: list[dict], fams: dict) -> list[dict]:
    """Líneas de "El cierre" (1 rueda), [{es, en, fecha}], en el orden de los segmentos."""
    por = {t["etiqueta"]: t for t in ts}
    lineas = []

    def val(t, v, en):
        return f"{t['prefijo']}{_fmt(v, t['dec'], en)}{t['sufijo']}" if not en or not t["prefijo"].startswith("$") \
            else f"ARS {_fmt(v, t['dec'], en)}{t['sufijo']}"

    mep, ccl, brecha = por.get("MEP"), por.get("CCL"), por.get("Brecha")
    if mep and ccl and _ultimo(mep) and _ultimo(ccl):
        fm_, vm, dm = _ultimo(mep)
        _, vc, dc = _ultimo(ccl)
        es = f"Dólar: el MEP {_verbo(dm, 'pct', False)} a {val(mep, vm, False)} y el CCL {_verbo(dc, 'pct', False)} a {val(ccl, vc, False)}"
        en = f"Dollar: the MEP rate {_verbo(dm, 'pct', True)} to {val(mep, vm, True)} and the CCL rate {_verbo(dc, 'pct', True)} to {val(ccl, vc, True)}"
        if brecha and _ultimo(brecha):
            vb = _ultimo(brecha)[1]
            es += f"; la brecha con el oficial queda en {_fmt(vb, 1, False)}%"
            en += f"; the gap with the official rate stands at {_fmt(vb, 1, True)}%"
        lineas.append({"es": es + ".", "en": en + ".", "fecha": fm_})
    banda = next((t for t in ts if t["tipo"] == "banda"), None)
    if banda and banda["puntos"]:
        x = banda["extra"]
        f = pd.Timestamp(banda["puntos"][-1][0])
        lineas.append({"es": f"Banda: el mayorista (A3500) cerró a $ {_fmt(x['tc'], 2, False)}; el techo de la banda "
                             f"($ {_fmt(x['techo'], 2, False)}) está {_fmt(banda['puntos'][-1][1], 1, False)}% por encima.",
                       "en": f"Band: the wholesale rate (A3500) closed at ARS {_fmt(x['tc'], 2, True)}; the band ceiling "
                             f"(ARS {_fmt(x['techo'], 2, True)}) is {_fmt(banda['puntos'][-1][1], 1, True)}% above it.",
                       "fecha": f})
    riesgo = por.get("Riesgo país")
    if riesgo and _ultimo(riesgo):
        f, v, d = _ultimo(riesgo)
        lineas.append({"es": f"Riesgo país: {_verbo(d, 'pb', False)} a {_fmt(v, 0, False)} pb.",
                       "en": f"Country risk: {_verbo(d, 'pb', True)} to {_fmt(v, 0, True)} bp.", "fecha": f})
    fam = {x["familia"]: x for x in fams.get("r1", [])}
    partes_es, partes_en = [], []
    for nombre, nombre_en in (("Globales", "Globales"), ("Bonares", "Bonares")):
        x = fam.get(nombre)
        if not x or x["precio"] is None or x["tir"] is None:
            continue
        partes_es.append(f"los {nombre} {_verbo(x['precio'], 'pct', False, plural=True)} (mediana) y su TIR {_verbo(x['tir'], 'pb', False)}, "
                         f"a {_fmt(x['tir_nivel'], 2, False)}%")
        partes_en.append(f"{nombre_en} {_verbo(x['precio'], 'pct', True, plural=True)} (median) and their yield {_verbo(x['tir'], 'pb', True)}, "
                         f"to {_fmt(x['tir_nivel'], 2, True)}%")
    if partes_es:
        lineas.append({"es": "Bonos en dólares: " + "; ".join(partes_es) + ".",
                       "en": "Dollar bonds: " + "; ".join(partes_en) + ".", "fecha": fams.get("fecha")})
    cau, tamar = por.get("Caución 1 día"), por.get("TAMAR")
    if cau and _ultimo(cau):
        f, v, d = _ultimo(cau)
        es = f"Tasas: la caución a 1 día {_verbo(d, 'pp', False)} a {_fmt(v, 2, False)}% TNA"
        en = f"Rates: the 1-day repo rate {_verbo(d, 'pp', True)} to {_fmt(v, 2, True)}% (annual nominal)"
        if tamar and _ultimo(tamar):
            vt = _ultimo(tamar)[1]
            es += f"; la TAMAR está en {_fmt(vt, 2, False)}%"
            en += f"; TAMAR stands at {_fmt(vt, 2, True)}%"
        lineas.append({"es": es + ".", "en": en + ".", "fecha": f})
    merval = por.get("MERVAL")
    if merval and _ultimo(merval):
        f, v, d = _ultimo(merval)
        if merval.get("revision"):
            lineas.append({"es": "Acciones: el S&P MERVAL está en revisión (posible cambio de escala en la fuente).",
                           "en": "Equities: the S&P MERVAL is under review (possible change of scale at the source).",
                           "fecha": f})
        else:
            lineas.append({"es": f"Acciones: el S&P MERVAL {_verbo(d, 'pct', False)}.",
                           "en": f"Equities: the S&P MERVAL {_verbo(d, 'pct', True)}.", "fecha": f})
    return lineas


HORA_CIERRE = (17, 10)   # desde esta hora (AR) la rueda del día cuenta como cerrada (Vivo deja de consultar a las 17:10)


def ultima_rueda(ahora: pd.Timestamp, no_habiles: set) -> pd.Timestamp:
    """Última rueda CERRADA a la hora `ahora` (AR, naive): hoy si es hábil y ya pasó HORA_CIERRE; si no, el hábil
    anterior. Días no hábiles = fines de semana + `no_habiles` (fechas)."""
    d = ahora.normalize()
    habil = lambda x: x.weekday() < 5 and x.date() not in no_habiles
    if habil(d) and (ahora.hour, ahora.minute) >= HORA_CIERRE:
        return d
    d -= pd.Timedelta(days=1)
    while not habil(d):
        d -= pd.Timedelta(days=1)
    return d


def armar(cfg: dict, historico: pd.DataFrame, indicadores: list[dict], hoy: pd.Timestamp, bonos: list[dict],
          no_habiles: set, ahora: pd.Timestamp | None = None) -> dict | None:
    """`ahora` (AR, con hora; por defecto `hoy` a las 00:00): fija la fecha de referencia del panel = la última rueda
    cerrada con datos (Bloque 10d.2 post-Twitter). Cada dato lleva su fecha; los anteriores a la referencia van
    marcados "dato del dd/mm" y los posteriores (la rueda en curso) "en rueda"."""
    ts = tiles(cfg.get("tiles", []), historico, indicadores, hoy)
    if not ts:
        return None
    fams = familias(bonos, no_habiles) if bonos else {}
    if bonos:
        fams["fecha"] = max(b["tir"].index[-1] for b in bonos if not b["tir"].empty)
    lineas = cierre(ts, fams)
    fechas = [pd.Timestamp(t["puntos"][-1][0]) for t in ts if t["puntos"]]
    tope = ultima_rueda(ahora if ahora is not None else hoy, no_habiles)
    previas = [x for x in fechas if x <= tope]
    fecha = max(previas) if previas else (min(fechas) if fechas else tope)   # la última rueda cerrada con datos
    for ln in lineas:
        if ln["fecha"] is not None and ln["fecha"] != fecha and ln["fecha"] != hoy.normalize():
            ln["es"] += f" (dato del {ln['fecha']:%d/%m})"
            ln["en"] += f" (data as of {ln['fecha']:%d/%m})"
        elif ln["fecha"] is not None and ln["fecha"] > fecha:
            ln["es"] += f" (en rueda, {ln['fecha']:%d/%m})"
            ln["en"] += f" (intraday, {ln['fecha']:%d/%m})"
        ln["fecha"] = None
    if fams.get("fecha") is not None:
        fams["fecha"] = pd.Timestamp(fams["fecha"]).strftime("%Y-%m-%d")
    return {"fecha": fecha.strftime("%Y-%m-%d"), "hoy": hoy.strftime("%Y-%m-%d"), "tiles": ts, "familias": fams, "cierre": lineas,
            "feriados": V.feriados(no_habiles, fecha.date())}


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .mh-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:4px 0 12px; font-size:13px; color:var(--texto-2); }
  .mh-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:6px 6px; cursor:pointer; color:var(--texto-2); }
  .mh-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .mh-tiles { display:grid; grid-template-columns:repeat(5, minmax(0, 1fr)); column-gap:24px; }
  .mh-t { display:block; border-top:1px solid var(--linea); padding:10px 0 12px; color:inherit; }
  .mh-t:hover { text-decoration:none; } .mh-t:hover .mh-n { text-decoration:underline; }
  .mh-n { font-size:13px; font-weight:700; color:var(--texto); }
  .mh-v { display:block; font-size:22px; font-weight:700; color:var(--principal-1); margin:3px 0 2px; white-space:nowrap; }
  .mh-d { font-size:12px; color:var(--texto-2); } .mh-d.neg { color:var(--negativo); }
  .mh-f { display:block; font-size:11px; color:var(--texto-3); margin-top:2px; }
  /* Bloque 10d.2: el dato que no es de la rueda de referencia, marcado (gris = anterior; en rueda = posterior). */
  .mh-f .mh-otro { display:inline-block; background:var(--franja-fondo); color:var(--texto-2); padding:0 5px; border-radius:2px; }
  .mh-f .mh-rueda { display:inline-block; border:1px solid var(--principal-2); color:var(--principal-2); padding:0 4px; border-radius:2px; }
  .mh-ffam { font-size:12px; color:var(--texto-3); margin:-4px 0 6px; }
  .mh-cierre { margin:14px 0 6px; padding:0; list-style:none; }
  .mh-cierre li { padding:7px 0; border-top:1px solid var(--linea); font-size:14px; line-height:1.45; }
  .mh-fam td, .mh-fam th { white-space:nowrap; }
  @media (max-width:900px) { .mh-tiles { grid-template-columns:repeat(2, minmax(0, 1fr)); } }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __DATOS__, en = () => document.documentElement.lang === 'en';
  const L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : Math.abs(v).toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d});
  const sg = v => v < 0 ? '−' : (v > 0 ? '+' : '');
  const root = document.getElementById('mercado-hoy');
  let per = 'r1';
  function ref(pts, p) {
    const k = pts.length - 1; if (k < 0) return null;
    if (p === 'r1' || p === 'r5') { const j = k - (p === 'r1' ? 1 : 5); return j >= 0 ? pts[j] : null; }
    const u = new Date(pts[k][0] + 'T00:00:00'); let tope;
    if (p === 'ytd') tope = new Date(u.getFullYear() - 1, 11, 31);
    else { tope = new Date(u); tope.setMonth(tope.getMonth() - (p === 'm1' ? 1 : 3)); }
    for (let j = k; j >= 0; j--) if (new Date(pts[j][0] + 'T00:00:00') <= tope) return pts[j];
    return null;
  }
  const fecha = s => s.slice(8, 10) + '/' + s.slice(5, 7);
  // Bloque 10d.2: misma fecha visible en todos; marcado si no es la rueda de referencia (P.fecha).
  const marca = s => s === P.fecha ? `${L('al', 'as of')} ${fecha(s)}`
    : s > P.fecha && s === (window.Vivo ? Vivo.hoy() : P.hoy) ? `<span class="mh-rueda">${L('en rueda', 'intraday')} · ${fecha(s)}</span>`
    : `<span class="mh-otro">${L('dato del', 'data as of')} ${fecha(s)}</span>`;
  function tiles() {
    root.querySelector('.mh-tiles').innerHTML = P.tiles.map(t => {
      const pts = t.puntos, u = pts[pts.length - 1], r = ref(pts, per);
      const pre = en() && t.prefijo.startsWith('$') ? 'ARS ' : t.prefijo;
      const suf = en() ? t.sufijo.replace(' pb', ' bp') : t.sufijo;
      const val = (u[1] < 0 ? '−' : '') + (t.tipo === 'banda' ? '' : pre) + n(u[1], t.dec) + suf;
      let d = '', cls = '';
      if (t.revision) d = L('en revisión', 'under review');
      else if (r) {
        const x = t.var === 'pct' ? (r[1] ? (u[1] / r[1] - 1) * 100 : null) : u[1] - r[1];
        if (x != null) { const dec = t.var === 'pb' ? 0 : 2; d = sg(Math.abs(x) < (t.var === 'pb' ? .5 : .005) ? 0 : x) + n(x, dec) +
          (t.var === 'pct' ? '%' : t.var === 'pp' ? ' pp' : L(' pb', ' bp')) + ' ' + L('desde el ', 'since ') + fecha(r[0]);
          if (x < 0 && Math.abs(x) >= (t.var === 'pb' ? .5 : .005)) cls = ' neg'; }
      } else d = L('sin dato para el período', 'no data for the period');
      const extra = t.tipo === 'banda' ? `<span class="mh-f">${L('Piso', 'Floor')} ${pre}${n(t.extra.piso, 2)} · ${L('Techo', 'Ceiling')} ${pre}${n(t.extra.techo, 2)}</span>` : '';
      const nom = en() ? t.etiqueta_en : t.etiqueta;
      return `<a class="mh-t" href="${P.raiz}${t.href}"><span class="mh-n">${nom}</span><span class="mh-v">${val}</span>
        <span class="mh-d${cls}">${d}</span>${extra}<span class="mh-f">${marca(u[0])}</span></a>`; }).join('');
  }
  function fam() {
    const f = P.familias[per] || [], nom = {Bonares:['Bonares (ley argentina)', 'Bonares (Argentine law)'], Globales:['Globales (ley Nueva York)', 'Globales (New York law)']};
    const tb = root.querySelector('.mh-fam'), ff = root.querySelector('.mh-ffam');
    if (ff) ff.innerHTML = P.ffam ? marca(P.ffam) : '';
    if (!f.length) { tb.innerHTML = ''; return; }
    tb.innerHTML = `<thead><tr><th>${L('Familia', 'Family')}</th><th class="num">${L('Bonos', 'Bonds')}</th><th class="num">${L('Precio (mediana)', 'Price (median)')}</th>
      <th class="num">${L('TIR (mediana)', 'Yield (median)')}</th><th class="num">${L('Cambio de TIR', 'Yield change')}</th></tr></thead><tbody>` +
      f.map(x => `<tr><td class="sec">${L(...(nom[x.familia] || [x.familia, x.familia]))}</td><td class="num">${x.n}</td>
        <td class="num${x.precio < 0 ? ' neg' : ''}">${x.precio == null ? '–' : sg(x.precio) + n(x.precio, 2) + '%'}</td>
        <td class="num">${n(x.tir_nivel, 2)}%</td><td class="num">${x.tir == null ? '–' : sg(x.tir) + n(x.tir, 0) + L(' pb', ' bp')}</td></tr>`).join('') + '</tbody>';
  }
  function todo() { tiles(); fam(); root.querySelectorAll('.mh-sel button').forEach(b => b.classList.toggle('on', b.dataset.per === per)); }
  root.querySelectorAll('.mh-sel button').forEach(b => b.addEventListener('click', () => { per = b.dataset.per; todo(); }));
  todo();
  // En rueda (vivo.py): los tiles con `vivo` (casas de DolarApi) suman el dato de hoy, sólo si DolarApi lo actualizó hoy.
  Vivo.iniciar({raiz:root, urls:[Vivo.DOLARAPI], feriados:P.feriados || [], cierre:P.fecha, aplicar:ds => {
    const hoy = Vivo.hoy(), casa = c => (ds[0] || []).find(x => x.casa === c && x.venta && x.fechaActualizacion && Vivo.fechaAR(x.fechaActualizacion) === hoy);
    let k = 0;
    P.tiles.forEach(t => { if (!t.vivo || t.revision) return;
      const cs = t.vivo.map(casa); if (cs.some(x => !x)) return;
      const v = cs.length === 1 ? cs[0].venta : (cs[0].venta / cs[1].venta - 1) * 100;
      const u = t.puntos[t.puntos.length - 1];
      if (u && u[0] === hoy) u[1] = v; else t.puntos.push([hoy, v]);
      k++; });
    if (!k) return false;
    tiles(); }});
});
</script>"""

NOTA_ES = ("Último dato de cada serie, con su fecha (las fuentes publican en momentos distintos). Variación contra el "
           "dato de 1 o 5 ruedas antes, o contra el último dato a 1 o 3 meses o al cierre del año anterior: en % para "
           "niveles, en puntos porcentuales para tasas y brecha, en puntos básicos para el riesgo país. Banda: distancia "
           "del A3500 al techo, (techo / A3500 − 1) × 100. Familias de bonos: mediana de los bonos del canje 2020 de cada "
           "familia (cierres de data912 en dólares MEP); la variación de precio suma los pagos cobrados en el período, "
           "para que un corte de cupón o una amortización no parezcan una caída. \"El cierre\" se arma por reglas con la "
           "variación de 1 rueda. Detalle y fuente de cada serie en su página.")
NOTA_EN = ("Latest value of each series, with its date (sources publish at different times). Change against the value 1 "
           "or 5 sessions earlier, or against the latest value 1 or 3 months earlier or at the previous year-end: in % "
           "for levels, in percentage points for rates and the gap, in basis points for country risk. Band: distance "
           "from the A3500 to the ceiling, (ceiling / A3500 − 1) × 100. Bond families: median of each family's 2020 "
           "exchange bonds (data912 closes in MEP dollars); the price change adds the payments received in the period, so "
           "that a coupon or amortization payment does not look like a drop. \"The close\" is built by rules from the "
           "1-session change. Details and source of each series on its page.")


def html(panel: dict | None, raiz: str = "../") -> str:
    if not panel:
        return ""
    f = pd.Timestamp(panel["fecha"]).strftime("%d/%m/%Y")
    on = ' class="on"'
    botones = "".join(f'<button type="button" data-per="{k}"{i18n.attr_en(en)}{on if k == "r1" else ""}>{es}</button>'
                      for k, es, en in PERIODOS)
    cierre_li = "".join(f'<li{i18n.attr_en(x["en"])}>{escape(x["es"])}</li>' for x in panel["cierre"])
    fams = {k: v for k, v in panel["familias"].items() if k != "fecha"}
    datos = json.dumps(dict(panel, familias=fams, raiz=raiz, ffam=panel["familias"].get("fecha")), ensure_ascii=False,
                       default=float)
    return (CSS + '<div id="mercado-hoy">'
            f'<h3 class="sub"{i18n.attr_en("The close · " + f)}>El cierre · {f}</h3>'
            f'<ul class="mh-cierre">{cierre_li}</ul>'
            f'<div class="mh-sel"><span{i18n.attr_en("Change over:")}>Variación en:</span>{botones}</div>'
            f'{V.html_sello(panel["fecha"])}<div class="mh-tiles"></div>'
            f'<h3 class="sub"{i18n.attr_en("Dollar bonds by family")}>Bonos en dólares por familia</h3>'
            '<p class="mh-ffam"></p><div class="tabla-scroll"><table class="tabla mh-fam"></table></div>'
            f'<p class="nota"{i18n.attr_en(NOTA_EN)}>{escape(NOTA_ES)}</p>{V.html_nota()}</div>'
            + V.incluir() + JS.replace("__DATOS__", datos))
