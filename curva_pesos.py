"""Bonos en pesos (ronda Twitter, Bloque 2.3, primera etapa, 03/12/2026): tasa fija, CER y dollar linked del Tesoro
Nacional, más las tasas de referencia en TNA y TEM.

Universo (no hardcodeado): todo lo que data912 lista en /live/arg_notes y /live/arg_bonds, clasificado por la ficha
técnica oficial de BYMA (`bnown/fichatecnica/especies/general`: denominación, emisión, vencimiento, interés). Sólo
emisor "Gobierno Nacional". Cada título cotiza en varias líneas (pesos, MEP, CCL) con la misma ficha: se agrupa por
ISIN y queda la línea en pesos (la de mayor precio). Las fichas no cambian: caché permanente en
`data/fichas_byma.json` (sólo se piden las que faltan).

Clases (por la denominación oficial):
- tasa_fija: "CAPITALIZABLE EN PESOS" (LECAP/BONCAP). Pago al vencimiento = 100 × (1 + TEM)^(días 30/360 / 30),
  emitidas a la par (Resoluciones Conjuntas de emisión: TEM capitalizable mensualmente, base 30/360). TEM de emisión:
  de la ficha de BYMA ("Tasa efectiva mensual: 2,10 %") o, si la ficha no la trae, de `fuentes/tem_lecaps.yaml`
  (transcripta del resultado de la licitación, con link). Sin TEM verificada, el título queda afuera con un aviso.
- cer: cero cupón con ajuste por CER (BONCER/LECER). Capital ajustado = 100 × CER(t − 10 hábiles) / CER(emisión − 10
  hábiles), como dice la ficha. TIR real con el capital ajustado a la fecha de liquidación.
- dl: vinculados al dólar, cero cupón. Pagan 100 USD al A3500 del tercer día hábil previo al pago (ficha del TZV27).
  TIR en dólares con el último A3500 publicado.
Quedan para la etapa siguiente (necesitan supuestos que decide Pedro): TAMAR, duales y los que pagan cupón.

Métricas (liquidación T+1 hábil; el pago de un vencimiento en día inhábil pasa al hábil siguiente):
TIR = (VF / P)^(365 / días) − 1 (efectiva anual), TEM = (VF / P)^(30 / días) − 1, TNA = (VF / P − 1) × 365 / días.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import yaml

import calendario_indec as C
import i18n

RAIZ = Path(__file__).resolve().parent
CACHE_FICHAS = RAIZ / "data" / "fichas_byma.json"
TEM_TRANSCRIPTAS = RAIZ / "fuentes" / "tem_lecaps.yaml"
URL_FICHA = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/bnown/fichatecnica/especies/general"
CAMPOS_FICHA = ("denominacion", "fechaEmision", "fechaVencimiento", "moneda", "interes", "formaAmortizacion",
                "codigoIsin", "emisor")
CLASES = (  # orden: la primera que matchea (los duales mencionan CER/TAMAR/dólar en el nombre)
    ("dual", r"\bDUAL\b"),
    ("tamar", r"A TASA TAMAR"),
    ("tasa_fija", r"CAPITALIZABLE EN PESOS"),
    ("cer", r"CERO CUP[OÓ]N (CON )?AJUST(E|ABLE) POR CER|AJUSTADA POR CER A DESCUENTO"),
    ("dl", r"VINCULAD[OA] AL D[OÓ]LAR"),
)
CLASES_ETAPA_1 = ("tasa_fija", "cer", "dl")
REZAGO_CER = 10     # días hábiles
REZAGO_A3500 = 3    # días hábiles


# ------------------------------------------------------------------------------------------------
# Fichas y universo
# ------------------------------------------------------------------------------------------------
def cargar_cache(ruta: Path = CACHE_FICHAS) -> dict:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_cache(cache: dict, ruta: Path = CACHE_FICHAS) -> None:
    ruta.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")


def bajar_ficha(simbolo: str, post) -> dict | None:
    """Ficha técnica de BYMA de un símbolo, con los campos que se usan; None si BYMA no la tiene."""
    r = post(URL_FICHA, {"symbol": simbolo, "Content-Type": "application/json"})
    datos = (r or {}).get("data") or []
    if not datos:
        return None
    return {k: datos[0].get(k) for k in CAMPOS_FICHA}


def fichas(simbolos: list[str], cache: dict, post, maximo: int = 300) -> tuple[dict, list[str]]:
    """Completa la caché con las fichas que faltan (las vacías se vuelven a pedir: puede ser una emisión nueva que
    BYMA todavía no cargó). Devuelve (caché, símbolos sin ficha)."""
    sin = []
    pedidos = 0
    for s in simbolos:
        if cache.get(s):
            continue
        if pedidos >= maximo:
            sin.append(s)
            continue
        pedidos += 1
        try:
            f = bajar_ficha(s, post)
        except Exception as e:   # noqa: BLE001 - una ficha que falla no corta el resto
            print(f"  [bonos en pesos] ficha {s}: {type(e).__name__}: {e}")
            f = None
        if f:
            cache[s] = f
        else:
            sin.append(s)
    return cache, sin


def clase(denominacion: str) -> str | None:
    d = (denominacion or "").upper()
    for nombre, patron in CLASES:
        if re.search(patron, d):
            return nombre
    return None


def universo(vivo: dict, cache: dict) -> list[dict]:
    """[{ticker, clase, ficha, precio, var}] de los títulos del Tesoro Nacional, una línea por ISIN (la de pesos)."""
    por_isin: dict[str, dict] = {}
    for s, x in vivo.items():
        f = cache.get(s)
        if not f or f.get("emisor") != "Gobierno Nacional" or not x.get("c"):
            continue
        k = clase(f.get("denominacion"))
        if k is None:
            continue
        isin = f.get("codigoIsin") or s
        actual = por_isin.get(isin)
        if actual is None or float(x["c"]) > actual["precio"]:
            por_isin[isin] = {"ticker": s, "clase": k, "ficha": f, "precio": float(x["c"]),
                              "var": x.get("pct_change")}
    return sorted(por_isin.values(), key=lambda b: (b["clase"], b["ficha"]["fechaVencimiento"]))


# ------------------------------------------------------------------------------------------------
# Flujos y métricas
# ------------------------------------------------------------------------------------------------
def _fecha(txt: str) -> date:
    return date.fromisoformat(str(txt)[:10])


def dias_30_360(a: date, b: date) -> int:
    """30/360 (convención europea, la de las Resoluciones Conjuntas de las LECAP/BONCAP)."""
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + (min(b.day, 30) - min(a.day, 30))


def tem_de_ficha(interes: str | None) -> float | None:
    """TEM de emisión (%) del campo "interes" de la ficha: "Tasa efectiva mensual: 2,10 %" o sólo "2,58%"."""
    m = re.search(r"(\d+,\d+)\s*%", interes or "")
    return float(m.group(1).replace(",", ".")) if m else None


def pago_tasa_fija(emision: date, vencimiento: date, tem_pct: float) -> float:
    return 100 * (1 + tem_pct / 100) ** (dias_30_360(emision, vencimiento) / 30)


def habil_o_siguiente(d: date, no_habiles: set) -> date:
    while not C.es_habil(d, no_habiles):
        d += timedelta(days=1)
    return d


def restar_habiles(d: date, n: int, no_habiles: set) -> date:
    while n > 0:
        d -= timedelta(days=1)
        if C.es_habil(d, no_habiles):
            n -= 1
    return d


def valor_en(serie: pd.Series, d: date) -> float | None:
    """Valor de una serie diaria en la fecha `d` exacta (el CER del BCRA tiene todos los días corridos)."""
    v = serie.get(pd.Timestamp(d))
    return None if v is None or pd.isna(v) else float(v)


def metricas(vf: float, precio: float, liq: date, pago: date) -> dict | None:
    dias = (pago - liq).days
    if dias <= 0 or not precio or precio <= 0 or not vf:
        return None
    x = vf / precio
    return {"dias": dias, "tir": (x ** (365 / dias) - 1) * 100, "tem": (x ** (30 / dias) - 1) * 100,
            "tna": (x - 1) * 365 / dias * 100}


def armar(vivo: dict, cache: dict, fecha_cierre: date, no_habiles: set, cer: pd.Series, a3500: float | None,
          tem_transcriptas: dict, hora: str | None = None) -> dict:
    liq = C.sumar_dias_habiles(fecha_cierre, 1, no_habiles)
    ref_cer = valor_en(cer, restar_habiles(liq, REZAGO_CER, no_habiles))
    filas, faltan = [], []
    for b in universo(vivo, cache):
        if b["clase"] not in CLASES_ETAPA_1:
            continue
        f = b["ficha"]
        emi, vto = _fecha(f["fechaEmision"]), _fecha(f["fechaVencimiento"])
        pago = habil_o_siguiente(vto, no_habiles)
        if pago <= liq:
            continue
        fila = {"ticker": b["ticker"], "clase": b["clase"], "vencimiento": vto.isoformat(), "precio": b["precio"],
                "var": b["var"], "nombre": f["denominacion"]}
        if b["clase"] == "tasa_fija":
            tem, fuente = tem_de_ficha(f.get("interes")), "BYMA"
            if tem is None and b["ticker"] in tem_transcriptas:
                tem, fuente = float(tem_transcriptas[b["ticker"]]["tem"]), "transcripta"
            if tem is None:
                faltan.append({"ticker": b["ticker"], "motivo": "TEM de emisión no verificada (ni en la ficha de BYMA "
                                                                "ni en fuentes/tem_lecaps.yaml): NO VERIFICADO"})
                continue
            vf = pago_tasa_fija(emi, vto, tem)
            fila.update(tem_emision=tem, fuente_tem=fuente, pago_final=round(vf, 4))
        elif b["clase"] == "cer":
            base = valor_en(cer, restar_habiles(emi, REZAGO_CER, no_habiles))
            if not base or not ref_cer:
                faltan.append({"ticker": b["ticker"], "motivo": "sin CER para la emisión o la liquidación"})
                continue
            vf = 100 * ref_cer / base          # capital ajustado hoy: la TIR que sigue es real
            fila.update(cer_base=round(base, 4), capital_ajustado=round(vf, 4))
        else:
            if not a3500:
                faltan.append({"ticker": b["ticker"], "motivo": "sin A3500"})
                continue
            vf = 100 * a3500                   # 100 USD al último A3500: la TIR que sigue es en dólares
        m = metricas(vf, b["precio"], liq, pago)
        if m is None:
            continue
        fila.update({k: round(v, 4) for k, v in m.items()})
        filas.append(fila)
    return {"fecha": fecha_cierre.isoformat(), "hora": hora, "liquidacion": liq.isoformat(), "filas": filas,
            "faltan": faltan, "cer_ref": ref_cer, "a3500": a3500}


def tasas_referencia(historico: pd.DataFrame, series: list[dict]) -> list[dict]:
    """TNA → TEM de las tasas de referencia: TEM = (1 + TNA × plazo / 365)^(30 / plazo) − 1 (la TNA capitalizada
    al plazo de la operación: 1 día la caución, 30 días el plazo fijo, la TAMAR y la BADLAR)."""
    out = []
    for s in series:
        g = historico[historico["indicador"] == s["serie"]].dropna(subset=["valor"]).sort_values("fecha")
        if g.empty:
            continue
        tna, plazo = float(g["valor"].iloc[-1]), s["plazo"]
        tem = ((1 + tna / 100 * plazo / 365) ** (30 / plazo) - 1) * 100
        out.append({"etiqueta": s["etiqueta"], "etiqueta_en": i18n.traducir(s["etiqueta"]) or s["etiqueta"],
                    "plazo": plazo, "tna": round(tna, 2), "tem": round(tem, 2),
                    "fecha": pd.Timestamp(g["fecha"].iloc[-1]).strftime("%Y-%m-%d")})
    return out


def cargar_transcriptas(ruta: Path = TEM_TRANSCRIPTAS) -> dict:
    try:
        return (yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}).get("tem") or {}
    except OSError:
        return {}


# ------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .cp-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 10px; font-size:13px; color:var(--texto-2); }
  .cp-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:6px 6px; cursor:pointer; color:var(--texto-2); }
  .cp-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .cp-box { position:relative; height:330px; margin-bottom:6px; }
  .cp-t td, .cp-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .cp-t td.num, .cp-t th.num { text-align:right; }
  .cp-t td.sec { font-weight:700; } .cp-t td.neg { color:var(--negativo); }
  .cp-bajada { font-size:13px; color:var(--texto-2); margin:0 0 8px; }
  @media (max-width:760px) { .cp-box { height:270px; } }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en';
  const L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
  const CL = {
    tasa_fija: {nom:['Tasa fija', 'Fixed rate'], tem:['TEM', 'Monthly rate'], tir:['TIR', 'Yield'],
      bajada:['LECAP y BONCAP: pago al vencimiento con la TEM de emisión, en pesos.', 'LECAP and BONCAP: final payment at the issue monthly rate, in pesos.']},
    cer: {nom:['CER', 'CER'], tem:['TEM real', 'Real monthly rate'], tir:['TIR real', 'Real yield'],
      bajada:['BONCER y LECER cero cupón: rendimiento por encima del CER.', 'Zero-coupon BONCER and LECER: yield over CER.']},
    dl: {nom:['Dollar linked', 'Dollar linked'], tem:['TEM en USD', 'Monthly rate in USD'], tir:['TIR en USD', 'Yield in USD'],
      bajada:['Pagan en pesos al A3500: rendimiento en dólares con el último A3500.', 'Paid in pesos at the A3500: yield in dollars at the latest A3500.']}
  };
  let cl = 'tasa_fija', ch = null;
  const root = document.getElementById('curva-pesos');
  const fecha = s => s.split('-').reverse().join('/');
  function grafico() {
    const f = P.filas.filter(x => x.clase === cl).sort((a, b) => a.dias - b.dias);
    if (ch) ch.destroy();
    ch = new Chart(root.querySelector('#cp-curva'), { type:'line', data:{ datasets:[{ data:f.map(x => ({x:x.dias, y:x.tem, t:x.ticker})),
      borderColor:TEMA.principal_1, backgroundColor:TEMA.principal_1, borderWidth:1.5, pointRadius:4, pointHoverRadius:6, tension:0 }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(), plugins:{ legend:{ display:false },
        tooltip:{ callbacks:{ label:c => `${c.raw.t}: ${L(...CL[cl].tem)} ${n(c.raw.y, 2)}% · ${n(c.raw.x, 0)} ${L('días', 'days')}` } } },
        scales:{ x:{ type:'linear', title:{ display:true, text:L('Días al vencimiento', 'Days to maturity') } },
                 y:{ title:{ display:true, text:L(...CL[cl].tem) + ' (%)' } } } } });
  }
  function tabla() {
    const f = P.filas.filter(x => x.clase === cl);
    const u = cl === 'dl' ? L('$ por USD 100', 'ARS per USD 100') : L('$ por 100', 'ARS per 100');
    const ext = cl === 'tasa_fija' ? [L('TEM de emisión', 'Issue monthly rate'), x => n(x.tem_emision, 2) + '%', L('Pago final', 'Final payment'), x => n(x.pago_final, 2)]
      : cl === 'cer' ? [L('Capital ajustado', 'Adjusted principal'), x => n(x.capital_ajustado, 2), null, null] : [null, null, null, null];
    const th = (t, c) => t ? `<th class="num">${t}</th>` : '';
    root.querySelector('.cp-t').innerHTML = `<thead><tr><th>${L('Título', 'Security')}</th><th>${L('Vencimiento', 'Maturity')}</th><th class="num">${L('Días', 'Days')}</th>
      <th class="num">${L('Precio', 'Price')} (${u})</th><th class="num">${L('Var. diaria', 'Daily chg.')}</th>${th(ext[0])}${th(ext[2])}
      <th class="num">${L(...CL[cl].tir)}</th><th class="num">${L(...CL[cl].tem)}</th><th class="num">${L('TNA', 'APR')}</th></tr></thead><tbody>` +
      f.map(x => `<tr><td class="sec">${x.ticker}</td><td>${fecha(x.vencimiento)}</td><td class="num">${x.dias}</td>
        <td class="num">${n(x.precio, cl === 'dl' ? 0 : 2)}</td><td class="num${x.var < 0 ? ' neg' : ''}">${x.var == null ? '–' : n(x.var, 2) + '%'}</td>
        ${ext[0] ? `<td class="num">${ext[1](x)}</td>` : ''}${ext[2] ? `<td class="num">${ext[3](x)}</td>` : ''}
        <td class="num${x.tir < 0 ? ' neg' : ''}">${n(x.tir, 2)}%</td><td class="num${x.tem < 0 ? ' neg' : ''}">${n(x.tem, 2)}%</td><td class="num${x.tna < 0 ? ' neg' : ''}">${n(x.tna, 2)}%</td></tr>`).join('') + '</tbody>';
    root.querySelector('.cp-bajada').textContent = L(...CL[cl].bajada);
  }
  function tasas() {
    const t = root.querySelector('.cp-tasas'); if (!P.tasas.length) return;
    t.innerHTML = `<thead><tr><th>${L('Tasa', 'Rate')}</th><th class="num">${L('Plazo (días)', 'Term (days)')}</th><th class="num">${L('TNA', 'APR')}</th><th class="num">${L('TEM', 'Monthly rate')}</th><th class="num">${L('Dato del', 'As of')}</th></tr></thead><tbody>` +
      P.tasas.map(x => `<tr><td class="sec">${en() ? x.etiqueta_en : x.etiqueta}</td><td class="num">${x.plazo}</td><td class="num">${n(x.tna, 2)}%</td><td class="num">${n(x.tem, 2)}%</td><td class="num">${fecha(x.fecha)}</td></tr>`).join('') + '</tbody>';
  }
  function todo() { grafico(); tabla(); root.querySelectorAll('.cp-sel button').forEach(b => b.classList.toggle('on', b.dataset.cl === cl)); }
  root.querySelectorAll('.cp-sel button').forEach(b => b.addEventListener('click', () => { cl = b.dataset.cl; todo(); }));
  tasas(); todo();
});
</script>"""

NOTA_ES = ("{momento} (data912: último precio de la línea en pesos; liquidación T+1, el {liq}). Universo: los títulos "
           "del Tesoro Nacional que lista data912, clasificados por la ficha técnica oficial de BYMA (denominación, "
           "emisión, vencimiento). Tasa fija (LECAP, BONCAP): pago al vencimiento = 100 × (1 + TEM de emisión)^(días "
           "30/360 / 30), emitidas a la par según sus Resoluciones Conjuntas; la TEM de emisión sale de la ficha de BYMA. "
           "CER (cero cupón): capital ajustado = 100 × CER de 10 días hábiles antes de la liquidación ({cer}) / CER de 10 "
           "días hábiles antes de la emisión (BCRA); la TIR es real. Dollar linked (cero cupón): pagan 100 USD en pesos al "
           "A3500 del tercer día hábil previo al pago; la TIR en dólares usa el último A3500 publicado ({a3500}). Para "
           "todos: TIR = (pago / precio)^(365 / días) − 1, TEM = (pago / precio)^(30 / días) − 1 y TNA = (pago / precio − "
           "1) × 365 / días, con los días corridos de la liquidación al pago (un vencimiento en día inhábil se paga el "
           "hábil siguiente). Tasas de referencia (BCRA y MAE): TEM = (1 + TNA × plazo / 365)^(30 / plazo) − 1. Todavía "
           "no están los títulos a TAMAR, los duales ni los que pagan cupón.{faltan}")
NOTA_EN = ("{momento} (data912: last price of the peso line; T+1 settlement, on {liq}). Universe: the National "
           "Treasury securities listed by data912, classified by BYMA's official term sheet (name, issue and maturity "
           "dates). Fixed rate (LECAP, BONCAP): final payment = 100 × (1 + issue monthly rate)^(30/360 days / 30), "
           "issued at par under their Joint Resolutions; the issue monthly rate comes from the BYMA term sheet. CER "
           "(zero coupon): adjusted principal = 100 × CER 10 business days before settlement ({cer}) / CER 10 business "
           "days before issue (BCRA); the yield is real. Dollar linked (zero coupon): they pay USD 100 in pesos at the "
           "A3500 of the third business day before payment; the dollar yield uses the latest A3500 ({a3500}). For all: "
           "yield = (payment / price)^(365 / days) − 1, monthly rate = (payment / price)^(30 / days) − 1 and APR = "
           "(payment / price − 1) × 365 / days, using calendar days from settlement to payment (a maturity on a "
           "non-business day is paid the next business day). Reference rates (BCRA and MAE): monthly rate = (1 + APR × "
           "term / 365)^(30 / term) − 1. TAMAR-linked, dual and coupon-paying securities are not included yet.{faltan}")


def _f(iso: str) -> str:
    return pd.Timestamp(iso).strftime("%d/%m/%Y")


def _num(v: float, dec: int, en: bool) -> str:
    t = f"{v:,.{dec}f}"
    return t if en else t.replace(",", "@").replace(".", ",").replace("@", ".")


def html(panel: dict | None) -> str:
    if not panel or not panel.get("filas"):
        return '<p class="nota">Panel de bonos en pesos no disponible en esta corrida.</p>'
    f, h = _f(panel["fecha"]), panel.get("hora")
    enc_es = f"Precios del {f}, {h} (rueda en curso)" if h else f"Cierre del {f}"
    enc_en = f"Prices of {f}, {h} (market open)" if h else f"Close of {f}"
    faltan = [x["ticker"] for x in panel["faltan"]]
    cer = _num(panel["cer_ref"], 4, False) if panel.get("cer_ref") else "s/d"
    cer_en = _num(panel["cer_ref"], 4, True) if panel.get("cer_ref") else "n/a"
    a = f"$ {_num(panel['a3500'], 2, False)}" if panel.get("a3500") else "s/d"
    a_en = f"ARS {_num(panel['a3500'], 2, True)}" if panel.get("a3500") else "n/a"
    nota = NOTA_ES.format(momento=enc_es, liq=_f(panel["liquidacion"]), cer=cer, a3500=a,
                          faltan=f" Afuera por no tener la TEM de emisión verificada: {', '.join(faltan)}." if faltan else "")
    nota_en = NOTA_EN.format(momento=enc_en, liq=_f(panel["liquidacion"]), cer=cer_en, a3500=a_en,
                             faltan=f" Left out because their issue monthly rate is not verified: {', '.join(faltan)}." if faltan else "")
    hay = [c for c in CLASES_ETAPA_1 if any(x["clase"] == c for x in panel["filas"])]
    nombres = {"tasa_fija": ("Tasa fija", "Fixed rate"), "cer": ("CER", "CER"), "dl": ("Dollar linked", "Dollar linked")}
    botones = "".join(f'<button type="button" data-cl="{c}"{i18n.attr_en(nombres[c][1])}{_on(k)}>{nombres[c][0]}</button>'
                      for k, c in enumerate(hay))
    datos = json.dumps(panel, ensure_ascii=False, default=float)
    return (CSS + '<div id="curva-pesos">'
            f'<h3 class="sub"{i18n.attr_en(enc_en)}>{escape(enc_es)}</h3>'
            f'<div class="cp-sel"><span{i18n.attr_en("Segment:")}>Segmento:</span>{botones}</div>'
            '<p class="cp-bajada"></p>'
            '<div class="cp-box"><canvas id="cp-curva"></canvas></div>'
            '<div class="tabla-scroll"><table class="tabla cp-t"></table></div>'
            f'<h3 class="sub"{i18n.attr_en("Reference rates")}>Tasas de referencia</h3>'
            '<div class="tabla-scroll"><table class="tabla cp-t cp-tasas"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p></div>'
            + JS.replace("__PANEL__", datos))


def _on(k: int) -> str:
    return ' class="on"' if k == 0 else ""
