"""Bonos en dólares (ronda Twitter, Bloque 2.2; decisiones de Pedro del 02/12/2026): panel del día de Bonares,
Globales y Bopreales en /bonos-en-dolares/.

- Universo: bloque `bonos_usd:` de indicadores.yaml (tickers verificados contra BYMA, data912 y el MAE el
  02/12/2026; AN29, BPOA8 y BPOB8 desde el 11/12/2026, con su flujo de las condiciones oficiales).
- Flujos por 100 de VN original: el MAE (`emisiones/flujofondos/{ticker}`, sólo pagos futuros) o, si el MAE no lo
  publica, las condiciones de emisión transcriptas del llamado oficial (fuentes/flujos_bonos_oficiales.yaml).
- Precios: data912 en vivo (pesos, MEP = "D", CCL = "C"; a las 06:30 es el cierre del día hábil anterior), con el
  precio MEP cruzado contra el cierre de BYMA ("<símbolo>D 24HS"): si difieren más de 1%, warning y aviso en la nota.
- Métricas con la convención verificada contra el MAE (#28): TIR efectiva anual ACT/365, liquidación T+1 hábil,
  precio tal cual (sin corrido); MD = Macaulay / (1 + TIR/2); convexidad = Σ CF·t·(t+1)/(1+TIR)^(t+2) / precio.
  En pesos: precio en pesos / dólar MEP del monitor.
- Curva ajustada: Nelson-Siegel por familia (Bonares, Globales), λ por grilla y betas por mínimos cuadrados.
- Spread de ley: TIR del Bonar − TIR del Global de igual vencimiento, en puntos básicos.
- Tramos: TIR mediana por familia y por duración (< 3 / ≥ 3 años; Bopreales, corte en 1,5).
"""
from __future__ import annotations

import json
import math
import statistics
from html import escape
from pathlib import Path

import pandas as pd
import yaml

import calendario_indec as C
import fuentes_mercados as fm
import i18n
import vivo as V

RAIZ = Path(__file__).resolve().parent
OFICIALES = RAIZ / "fuentes" / "flujos_bonos_oficiales.yaml"
COND_2020 = RAIZ / "fuentes" / "condiciones_bonos_2020.yaml"
HIST_DESDE = "2021-09-01"   # data912 tiene cierres sin ajustar de los soberanos desde el 23-24/09/2021
TOL_MAE = 0.01              # diferencia máxima por pago entre el flujo reconstruido y el del MAE (por 100 de VN)
MONEDAS = ("mep", "ccl", "ars")
TOL_BYMA = 0.01
CORTE = {"Bopreales": 1.5}
CORTE_DEFECTO = 3.0


# ------------------------------------------------------------------------------------------------
# Flujos
# ------------------------------------------------------------------------------------------------
def _dias_30e_360(a: pd.Timestamp, b: pd.Timestamp) -> int:
    d1, d2 = min(a.day, 30), min(b.day, 30)
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + (d2 - d1)


def flujos_oficiales(cond: dict) -> list[tuple[pd.Timestamp, float]]:
    """Flujo por 100 de VN de un bono bullet con cupón fijo, desde sus condiciones de emisión: cupón de cada
    fecha = TNA × días 30E/360 desde la fecha anterior (la primera, desde la emisión) / 360; amortización 100 al
    vencimiento. Sólo `integra_al_vencimiento` y base 30/360 (lo que dicen los llamados transcriptos)."""
    if cond.get("amortizacion") != "integra_al_vencimiento" or cond.get("base") != "30/360":
        raise ValueError(f"condiciones no soportadas: {cond.get('amortizacion')} / {cond.get('base')}")
    fechas = [pd.Timestamp(f) for f in cond["fechas_interes"]]
    venc = pd.Timestamp(cond["vencimiento"])
    if fechas != sorted(fechas) or fechas[-1] != venc:
        raise ValueError("las fechas de interés no están ordenadas o no terminan en el vencimiento")
    out, ant = [], pd.Timestamp(cond["emision"])
    for f in fechas:
        cup = cond["tna"] * _dias_30e_360(ant, f) / 360
        out.append((f, cup + (100.0 if f == venc else 0.0)))
        ant = f
    return out


def cargar_oficiales(ruta: Path = OFICIALES) -> dict:
    return yaml.safe_load(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}


def _semestres(desde: pd.Timestamp, hasta: pd.Timestamp) -> list[pd.Timestamp]:
    """9 de enero y 9 de julio entre `desde` y `hasta` (inclusive), de 6 en 6 meses."""
    out, f = [], pd.Timestamp(desde)
    while f <= hasta:
        out.append(f)
        f = f + pd.DateOffset(months=6)
    return out


def flujos_2020(cond: dict) -> list[tuple[pd.Timestamp, float]]:
    """Flujo COMPLETO (pagos hechos y futuros) por 100 de VN original de un bono del canje 2020, desde sus
    condiciones de emisión (fuentes/condiciones_bonos_2020.yaml): pagos el 9/1 y el 9/7 desde el 9/7/2021;
    interés = saldo × tasa vigente al inicio del período × días 30E/360 / 360 (el primero desde la emisión, 4/9/2020);
    amortización en cuotas iguales desde `primera` (salvo `primera_pct`)."""
    venc = pd.Timestamp(cond["vencimiento"])
    pagos = _semestres(pd.Timestamp("2021-07-09"), venc)
    am = cond["amortizacion"]
    fechas_am = _semestres(pd.Timestamp(am["primera"]), venc)
    if len(fechas_am) != am["cuotas"]:
        raise ValueError(f"{len(fechas_am)} fechas de amortización para {am['cuotas']} cuotas")
    if am.get("primera_pct") is not None:
        resto = (100.0 - am["primera_pct"]) / (am["cuotas"] - 1)
        pct = {f: resto for f in fechas_am[1:]}
        pct[fechas_am[0]] = float(am["primera_pct"])
    else:
        pct = {f: 100.0 / am["cuotas"] for f in fechas_am}
    tasas = sorted((pd.Timestamp(d), float(t)) for d, t in cond["tasas"])
    saldo, ant, out = 100.0, pd.Timestamp("2020-09-04"), []
    for f in pagos:
        tasa = [t for d, t in tasas if d <= ant][-1]
        interes = saldo * tasa / 100 * _dias_30e_360(ant, f) / 360
        amort = pct.get(f, 0.0)
        out.append((f, interes + amort))
        saldo -= amort
        ant = f
    if abs(saldo) > 1e-9:
        raise ValueError(f"la amortización no suma 100 (saldo {saldo})")
    return out


def cargar_condiciones_2020(ruta: Path = COND_2020) -> dict:
    """{ticker: condiciones} de los bonos del canje 2020 (con la URL oficial en `fuente`)."""
    if not ruta.exists():
        return {}
    y = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    out = {}
    for c in y["bonos"].values():
        for t, ley in c["tickers"].items():
            out[t] = dict(c, fuente=y["fuentes"][ley])
    return out


def flujos_completos(ticker: str):
    """(flujo con los pagos ya hechos, URL oficial) de un bono con condiciones transcriptas; (None, None) si no."""
    c20 = cargar_condiciones_2020()
    if ticker in c20:
        return flujos_2020(c20[ticker]), c20[ticker]["fuente"]
    of = cargar_oficiales()
    if ticker in of:
        return flujos_oficiales(of[ticker]), of[ticker]["fuente"]
    return None, None


def diferencias_mae(flujos, ff_mae: dict, hoy: pd.Timestamp) -> list[str]:
    """Pagos futuros en que el flujo reconstruido y el del MAE difieren en más de TOL_MAE (o faltan de un lado)."""
    mae = {f: cf for f, cf in fm.flujos_bono(ff_mae) if f > hoy}
    nuestro = {f: cf for f, cf in flujos if f > hoy}
    out = []
    for f in sorted(set(mae) | set(nuestro)):
        a, b = nuestro.get(f), mae.get(f)
        if a is None or b is None or abs(a - b) > TOL_MAE:
            out.append(f"{f:%d/%m/%Y}: {a} vs. MAE {b}")
    return out


# ------------------------------------------------------------------------------------------------
# Historia (data912, cierres sin ajustar)
# ------------------------------------------------------------------------------------------------
def historia(precios: pd.DataFrame, flujos, no_habiles: set, desde: pd.Timestamp, hoy: pd.Timestamp) -> pd.DataFrame:
    """TIR y MD por día (función pura) con cierres SIN ajustar por pagos (data912). Liquidación T+1 hábil y sólo
    pagos posteriores a la liquidación: el precio cae el día hábil anterior al pago (ex-cupón), que es justo cuando
    la liquidación pasa a ser el día del pago o después; ese pago deja de contar el mismo día en que deja de estar
    en el precio. Días sin pagos por delante o con precio fuera de rango: sin dato."""
    filas = []
    for f, p in zip(pd.to_datetime(precios["fecha"]), precios["precio"]):
        if f < desde or f > hoy or pd.isna(p) or p <= 0 or f.weekday() >= 5 or f.date() in no_habiles:
            continue
        liq = pd.Timestamp(C.sumar_dias_habiles(f.date(), 1, no_habiles))
        m = metricas(float(p), liq, flujos)
        if m:
            filas.append({"fecha": f, "tir": m["tir"], "md": m["md"]})
    return pd.DataFrame(filas, columns=["fecha", "tir", "md"])


_CACHE_HIST: dict = {}
_CACHE_PRECIOS: dict = {}   # ticker -> (precios Series, flujos), para mercado_hoy


def serie(ticker: str, campo: str = "tir", desde: str | None = None, simbolo: str | None = None) -> pd.DataFrame:
    """`fuente: bono_usd` -> fecha | valor ("tir" % anual o "md" años) desde 2021: cierres sin ajustar de data912
    ("<símbolo>D") + flujo completo de las condiciones oficiales. Controles (warning; nunca inventa): el flujo futuro
    reconstruido contra el del MAE y los cierres desde el último pago contra BYMA. Vacía si falta el flujo o falla
    data912 (el histórico guardado queda como está)."""
    if campo not in ("tir", "md"):
        raise ValueError(f"bono_usd: campo {campo!r} (tir|md)")
    clave = (ticker, desde)
    if clave not in _CACHE_HIST:
        import fetchers
        res = {}
        try:
            flujos, origen = flujos_completos(ticker)
            if flujos is None:
                raise RuntimeError("sin condiciones de emisión transcriptas")
            hoy = pd.Timestamp(fetchers.hoy_ar()).normalize()
            no_habiles = C.feriados(C.cargar_config())
            difs = []
            if ticker in cargar_condiciones_2020():   # los AO no están en el MAE: su flujo es el del llamado
                try:
                    ff = fetchers.fetch_mae_flujofondos_ticker(ticker)
                    difs = diferencias_mae(flujos, ff, hoy) if ff and ff.get("detalle") else ["el MAE no devolvió el flujo"]
                except Exception as e:
                    difs = [f"MAE: {type(e).__name__}"]
            if difs:
                print(f"::warning title=Bonos en dólares::{ticker}: el flujo oficial no coincide con el del MAE: {difs[:3]}")
            sim = (simbolo or ticker) + "D"
            datos = fetchers._get(f"https://data912.com/historical/bonds/{sim}").json()
            if not isinstance(datos, list) or not datos:
                raise RuntimeError(f"data912 sin historia de {sim}")
            precios = pd.DataFrame({"fecha": pd.to_datetime([x["date"] for x in datos]),
                                    "precio": [x.get("c") for x in datos]})
            df = historia(precios, flujos, no_habiles, pd.Timestamp(desde or HIST_DESDE), hoy)
            _CACHE_PRECIOS[ticker] = (precios.dropna().drop_duplicates("fecha", keep="last").set_index("fecha")["precio"]
                                      .astype(float), flujos)
            # Cruce con BYMA: desde el último pago sus cierres son los mismos que los de data912 (antes, BYMA los ajusta).
            try:
                ult = max(f for f, _ in flujos if f <= hoy)
                b = fm.fetch_byma_cierres(simbolo or ticker, ult + pd.Timedelta(days=1)).set_index("fecha")["precio"]
                j = pd.concat([b, precios.set_index("fecha")["precio"]], axis=1, join="inner").dropna()
                malos = int(((j.iloc[:, 1] / j.iloc[:, 0] - 1).abs() > TOL_BYMA).sum())
                if malos:
                    print(f"::warning title=Bonos en dólares::{ticker}: {malos} cierres de data912 difieren de BYMA en más de 1%")
                res["byma_cruce"] = {"dias": len(j), "distintos": malos}
            except Exception as e:
                res["byma_cruce"] = {"error": f"{type(e).__name__}: {e}"}
            res.update({"filas": len(df), "desde": df["fecha"].min().date().isoformat() if len(df) else None,
                        "ultimo": df["fecha"].max().date().isoformat() if len(df) else None,
                        "flujo": origen, "difs_mae": len(difs)})
        except Exception as e:
            print(f"  [ADVERTENCIA] bono_usd {ticker}: {type(e).__name__}: {e}")
            res = {"error": f"{type(e).__name__}: {e}"}
            df = pd.DataFrame(columns=["fecha", "tir", "md"])
        fm.RESUMEN[f"bono_usd:{ticker}"] = res
        _CACHE_HIST[clave] = df
    df = _CACHE_HIST[clave]
    return df[["fecha", campo]].rename(columns={campo: "valor"}).reset_index(drop=True)


def bonos_para_familias(universo: list[dict]) -> list[dict]:
    """[{ticker, familia, precios, tir, flujos}] de los bonos del canje 2020 del universo (los únicos con historia:
    los AO no están en data912 y los Bopreales no tienen sus pagos pasados transcriptos), para mercado_hoy.familias."""
    c20 = cargar_condiciones_2020()
    out = []
    for b in universo:
        t = b["ticker"]
        if t not in c20:
            continue
        tir = serie(t, "tir")
        if t not in _CACHE_PRECIOS or tir.empty:
            continue
        precios, flujos = _CACHE_PRECIOS[t]
        out.append({"ticker": t, "familia": b["familia"], "precios": precios, "flujos": flujos,
                    "tir": tir.set_index("fecha")["valor"].astype(float)})
    return out


# ------------------------------------------------------------------------------------------------
# Métricas
# ------------------------------------------------------------------------------------------------
def convexidad(tir_pct: float, liq: pd.Timestamp, flujos) -> float:
    y = tir_pct / 100
    t, cf = fm._futuros(flujos, liq)
    p = sum(c / (1 + y) ** ti for c, ti in zip(cf, t))
    return sum(c * ti * (ti + 1) / (1 + y) ** (ti + 2) for c, ti in zip(cf, t)) / p


def metricas(precio: float | None, liq: pd.Timestamp, flujos) -> dict | None:
    if precio is None or pd.isna(precio) or precio <= 0:
        return None
    try:
        tir = fm.tir_efectiva(precio, liq, flujos)
    except ValueError:
        return None
    return {"tir": round(tir, 4), "md": round(fm.duracion_modificada(tir, liq, flujos), 4),
            "cvx": round(convexidad(tir, liq, flujos), 4)}


def nelson_siegel(md: list[float], tir: list[float], puntos: int = 40) -> dict | None:
    """Ajuste NS de TIR contra duración: y(m) = b0 + b1·f1(m/τ) + b2·f2(m/τ); τ por grilla, betas por mínimos
    cuadrados. None con menos de 4 bonos. Devuelve la curva muestreada entre la menor y la mayor duración."""
    import numpy as np
    if len(md) < 4:
        return None
    m, y = np.array(md, float), np.array(tir, float)

    def base(mm, tau):
        x = mm / tau
        f1 = (1 - np.exp(-x)) / x
        return np.column_stack([np.ones_like(mm), f1, f1 - np.exp(-x)])

    mejor = None
    for tau in np.round(np.arange(0.25, 15.01, 0.25), 2):
        X = base(m, tau)
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        err = float(((X @ b - y) ** 2).sum())
        if mejor is None or err < mejor[0]:
            mejor = (err, tau, b)
    err, tau, b = mejor
    xs = np.linspace(m.min(), m.max(), puntos)
    ys = base(xs, tau) @ b
    return {"tau": float(tau), "betas": [round(float(v), 4) for v in b],
            "rmse": round(math.sqrt(err / len(m)), 4),
            "x": [round(float(v), 3) for v in xs], "y": [round(float(v), 3) for v in ys]}


def _mediana(vs):
    vs = [v for v in vs if v is not None]
    return round(statistics.median(vs), 2) if vs else None


def tramos(filas: list[dict], moneda: str) -> list[dict]:
    out = []
    for fam in dict.fromkeys(f["familia"] for f in filas):
        corte = CORTE.get(fam, CORTE_DEFECTO)
        ms = [f[moneda] for f in filas if f["familia"] == fam and f.get(moneda)]
        out.append({"familia": fam, "corte": corte, "n": len(ms),
                    "mediana": _mediana([x["tir"] for x in ms]),
                    "corto": _mediana([x["tir"] for x in ms if x["md"] < corte]),
                    "largo": _mediana([x["tir"] for x in ms if x["md"] >= corte])})
    return out


def spreads_ley(filas: list[dict], moneda: str) -> list[dict]:
    """TIR del Bonar − TIR del Global con el mismo `par` del yaml, en puntos básicos."""
    por_par: dict = {}
    for f in filas:
        if f.get("par") and f.get(moneda):
            por_par.setdefault(f["par"], {})[f["ley"]] = f
    out = []
    for par, d in sorted(por_par.items()):
        if "ARG" in d and "NY" in d:
            out.append({"par": par, "bonar": d["ARG"]["ticker"], "global": d["NY"]["ticker"],
                        "pb": round((d["ARG"][moneda]["tir"] - d["NY"][moneda]["tir"]) * 100, 1)})
    return out


# ------------------------------------------------------------------------------------------------
# Panel
# ------------------------------------------------------------------------------------------------
def _precio(vivo: dict, simbolo: str):
    x = vivo.get(simbolo) or {}
    c = x.get("c")
    return (float(c), x.get("pct_change")) if c not in (None, 0) else (None, None)


def armar(universo: list[dict], vivo: dict, fecha_cierre: pd.Timestamp, no_habiles: set, mep: float | None,
          flujo_mae, oficiales: dict, cierres_byma: dict | None = None, hora: str | None = None) -> dict:
    """Panel del día. `vivo`: {símbolo: fila de data912}; `flujo_mae(ticker)` -> dict del MAE; `cierres_byma`:
    {símbolo base: último cierre MEP de BYMA} para el cruce. Nunca inventa: un bono sin flujo o sin precio queda
    con métricas None y su motivo en `faltan`."""
    liq = pd.Timestamp(C.sumar_dias_habiles(fecha_cierre.date(), 1, no_habiles))
    filas, faltan, cruces = [], [], []
    for b in universo:
        t, sim = b["ticker"], b.get("simbolo", b["ticker"])
        try:
            if t in oficiales:
                fl, origen = flujos_oficiales(oficiales[t]), "oficial"
            else:
                ff = flujo_mae(t)
                fl, origen = (fm.flujos_bono(ff) if ff and ff.get("detalle") else []), "MAE"
        except Exception as e:
            fl, origen = [], f"error: {type(e).__name__}"
        if not [f for f, _ in fl if f > liq]:
            faltan.append({"ticker": t, "motivo": "sin flujo de fondos"})
            continue
        p_mep, v_mep = _precio(vivo, sim + "D")
        p_ccl, v_ccl = _precio(vivo, sim + "C")
        p_ars, v_ars = _precio(vivo, t)
        fila = {"ticker": t, "simbolo": sim, "familia": b["familia"], "ley": b.get("ley"), "par": b.get("par"), "origen": origen,
                # flujos futuros (después del cierre) para recalcular en rueda con la liquidación del día (vivo.py)
                "flujos": [[f.strftime("%Y-%m-%d"), round(float(cf), 6)] for f, cf in fl if f > fecha_cierre],
                "vencimiento": max(f for f, _ in fl).strftime("%Y-%m-%d"),
                "precio": {"mep": p_mep, "ccl": p_ccl, "ars": p_ars}, "var": {"mep": v_mep, "ccl": v_ccl, "ars": v_ars},
                "mep": metricas(p_mep, liq, fl), "ccl": metricas(p_ccl, liq, fl),
                "ars": metricas(p_ars / mep if p_ars and mep else None, liq, fl)}
        if fila["mep"] is None:
            faltan.append({"ticker": t, "motivo": "sin precio MEP en data912"})
        byma = (cierres_byma or {}).get(sim)
        if byma and p_mep and abs(p_mep / byma - 1) > TOL_BYMA:
            cruces.append({"ticker": t, "data912": p_mep, "byma": byma})
        filas.append(fila)
    curvas, spreads, trs = {}, {}, {}
    for mon in MONEDAS:
        curvas[mon] = {}
        for fam in ("Bonares", "Globales"):
            pts = [(f[mon]["md"], f[mon]["tir"]) for f in filas if f["familia"] == fam and f.get(mon)]
            curvas[mon][fam] = nelson_siegel([p[0] for p in pts], [p[1] for p in pts])
        spreads[mon] = spreads_ley(filas, mon)
        trs[mon] = tramos(filas, mon)
    return {"fecha": fecha_cierre.strftime("%Y-%m-%d"), "hora": hora, "liquidacion": liq.strftime("%Y-%m-%d"), "mep": mep,
            "feriados": V.feriados(no_habiles, fecha_cierre.date()),
            "filas": filas, "curvas": curvas, "spreads": spreads, "tramos": trs, "faltan": faltan, "cruces": cruces}


# ------------------------------------------------------------------------------------------------
# HTML (se inyecta como ítem especial del tema, igual que la tabla de acciones)
# ------------------------------------------------------------------------------------------------
CSS = """
<style>
  .bu-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 10px; font-size:13px; color:var(--texto-2); }
  .bu-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:6px 6px; cursor:pointer; color:var(--texto-2); }
  .bu-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  .bu-tramos { display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); column-gap:30px; margin:6px 0 16px; }
  .bu-tr { border-top:1px solid var(--linea); padding:10px 0; }
  .bu-tr b { font-size:13px; } .bu-tr .cv { font-size:24px; font-weight:700; color:var(--principal-1); display:block; margin:2px 0; }
  .bu-tr span { font-size:12px; color:var(--texto-2); }
  .bu-graf { display:grid; grid-template-columns:3fr 2fr; column-gap:36px; }
  .bu-box { position:relative; height:340px; }
  .bu-t td, .bu-t th { white-space:nowrap; text-align:left; font-weight:400; }
  .bu-t td.num, .bu-t th.num { text-align:right; }
  .bu-t td.sec { font-weight:700; }
  .bu-t td.neg { color:var(--negativo); }
  @media (max-width:760px) { .bu-tramos, .bu-graf { grid-template-columns:minmax(0, 1fr); } .bu-box { height:280px; } }
</style>"""

JS = r"""
<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en';
  const L = (es, eng) => en() ? eng : es;
  const loc = () => window.LOC || 'es-AR';
  const n = (v, d) => v == null ? '–' : v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d}).replace('-', '−');
  const fam = {Bonares:['Bonares (ley argentina)', 'Bonares (Argentine law)'], Globales:['Globales (ley Nueva York)', 'Globales (New York law)'], Bopreales:['Bopreales (BCRA)', 'Bopreales (BCRA)']};
  const color = {Bonares:TEMA.principal_1, Globales:TEMA.principal_3, Bopreales:TEMA.texto_3};
  const pct = v => v == null ? '–' : n(v, 2) + '%';
  let mon = 'mep', sc = null, sp = null;
  const root = document.getElementById('bonos-usd');
  function tramos() {
    root.querySelector('.bu-tramos').innerHTML = P.tramos[mon].map(t => `<div class="bu-tr"><b>${L(fam[t.familia][0], fam[t.familia][1])}</b>
      <span class="cv">${n(t.mediana, 2)}%</span><span>${L('TIR mediana', 'Median yield')} · ${L('MD', 'MD')} &lt; ${n(t.corte, 1)}: ${pct(t.corto)} · ≥ ${n(t.corte, 1)}: ${pct(t.largo)}</span></div>`).join('');
  }
  function tabla() {
    const u = mon === 'ars' ? '$' : 'USD';
    const filas = P.filas.map(f => { const m = f[mon] || {}, v = f.var[mon];
      return `<tr><td class="sec">${f.ticker}</td><td>${L(f.familia, f.familia)}</td><td>${f.vencimiento.split('-').reverse().join('/')}</td>
      <td class="num">${n(f.precio[mon], mon === 'ars' ? 0 : 2)}</td><td class="num${v < 0 ? ' neg' : ''}">${v == null ? '–' : n(v, 2) + '%'}</td>
      <td class="num">${m.tir == null ? '–' : n(m.tir, 2) + '%'}</td><td class="num">${n(m.md, 2)}</td><td class="num">${n(m.cvx, 2)}</td></tr>`; }).join('');
    root.querySelector('.bu-t').innerHTML = `<thead><tr><th>${L('Bono', 'Bond')}</th><th>${L('Familia', 'Family')}</th><th>${L('Vencimiento', 'Maturity')}</th>
      <th class="num">${L('Precio', 'Price')} (${u})</th><th class="num">${L('Var. diaria', 'Daily chg.')}</th><th class="num">${L('TIR', 'Yield')}</th><th class="num">MD</th><th class="num">${L('Convexidad', 'Convexity')}</th></tr></thead><tbody>${filas}</tbody>`;
  }
  function scatter() {
    const ds = [];
    ['Bonares', 'Globales', 'Bopreales'].forEach(fa => {
      const pts = P.filas.filter(f => f.familia === fa && f[mon]).map(f => ({x:f[mon].md, y:f[mon].tir, t:f.ticker}));
      if (!pts.length) return;
      ds.push({type:'scatter', label:L(fam[fa][0], fam[fa][1]), data:pts, backgroundColor:color[fa], borderColor:color[fa], pointRadius:4.5, pointHoverRadius:6});
      const c = (P.curvas[mon] || {})[fa];
      if (c) ds.push({type:'line', label:L('Curva ', 'Fitted curve, ') + fa, data:c.x.map((x, k) => ({x, y:c.y[k]})), borderColor:color[fa], borderWidth:1.5, borderDash:[5, 4], pointRadius:0, tension:0});
    });
    if (sc) sc.destroy();
    sc = new Chart(root.querySelector('#bu-scatter'), { data:{ datasets:ds }, options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(),
      plugins:{ legend:{ display:true, position:'bottom', labels:{ boxWidth:10, filter:i => !/Curva|Fitted/.test(i.text) } },
        tooltip:{ callbacks:{ label:c => c.raw.t ? `${c.raw.t}: ${L('TIR', 'yield')} ${n(c.raw.y, 2)}% · MD ${n(c.raw.x, 2)}` : null } } },
      scales:{ x:{ type:'linear', title:{ display:true, text:L('Duración modificada (años)', 'Modified duration (years)') } },
               y:{ title:{ display:true, text:L('TIR (% anual)', 'Yield (% p.a.)') } } } } });
  }
  function spreads() {
    const s = P.spreads[mon] || [];
    if (sp) sp.destroy();
    sp = new Chart(root.querySelector('#bu-spread'), { type:'bar', data:{ labels:s.map(x => `${x.bonar} − ${x.global}`),
      datasets:[{ data:s.map(x => x.pb), backgroundColor:s.map(x => x.pb < 0 ? TEMA.negativo : TEMA.principal_1), borderRadius:1 }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(), plugins:{ legend:{ display:false },
        tooltip:{ callbacks:{ label:c => n(c.raw, 0) + ' ' + L('pb', 'bp') } } },
        scales:{ y:{ title:{ display:true, text:L('puntos básicos', 'basis points') } }, x:{ ticks:{ autoSkip:false, maxRotation:60, minRotation:0 } } } } });
  }
  function todo() { tramos(); tabla(); scatter(); spreads();
    root.querySelectorAll('.bu-sel button').forEach(b => b.classList.toggle('on', b.dataset.mon === mon)); }
  root.querySelectorAll('.bu-sel button').forEach(b => b.addEventListener('click', () => { mon = b.dataset.mon; todo(); }));
  todo();
  // En rueda (vivo.py): precios de data912 y MEP de DolarApi; TIR, MD, convexidad, curvas, spreads y tramos, recalculados.
  Vivo.iniciar({raiz:root, urls:[Vivo.DATA912 + 'arg_bonds', Vivo.DOLARAPI], feriados:P.feriados || [], cierre:P.fecha, aplicar:ds => {
    const vv = {}; (ds[0] || []).forEach(x => { if (x && x.c) vv[x.symbol] = x; });
    const b = (ds[1] || []).find(x => x.casa === 'bolsa'), mep = b && b.venta ? b.venta : P.mep;
    const liq = Vivo.liquidacion(P.feriados || []); let k = 0;
    P.filas.forEach(f => [['mep', vv[f.simbolo + 'D']], ['ccl', vv[f.simbolo + 'C']], ['ars', vv[f.ticker]]].forEach(([m, x]) => {
      if (!x || !f.flujos) return;
      const r = Vivo.metricas(m === 'ars' ? (mep ? x.c / mep : null) : x.c, liq, f.flujos);
      if (!r) return;
      f.precio[m] = x.c; f.var[m] = x.pct_change; f[m] = r; k++; }));
    if (!k) return false;
    ['mep', 'ccl', 'ars'].forEach(m => {
      ['Bonares', 'Globales'].forEach(fa => { const pts = P.filas.filter(f => f.familia === fa && f[m]);
        P.curvas[m] = P.curvas[m] || {}; P.curvas[m][fa] = Vivo.ns(pts.map(f => f[m].md), pts.map(f => f[m].tir)); });
      const por = {}; P.filas.forEach(f => { por[f.ticker] = f; });
      (P.spreads[m] || []).forEach(s => { const a = por[s.bonar][m], g = por[s.global][m]; if (a && g) s.pb = (a.tir - g.tir) * 100; });
      (P.tramos[m] || []).forEach(t => { const ms = P.filas.filter(f => f.familia === t.familia && f[m]).map(f => f[m]);
        t.n = ms.length; t.mediana = Vivo.mediana(ms.map(x => x.tir));
        t.corto = Vivo.mediana(ms.filter(x => x.md < t.corte).map(x => x.tir)); t.largo = Vivo.mediana(ms.filter(x => x.md >= t.corte).map(x => x.tir)); });
    });
    P.mep = mep; todo(); }});
});
</script>"""


def _fecha(iso: str) -> str:
    return pd.Timestamp(iso).strftime("%d/%m/%Y")


NOTA_ES = ("{momento} (data912: último precio de cada bono en pesos, MEP y CCL; el MEP se cruza contra el "
           "cierre de BYMA). Liquidación T+1 ({liq}). TIR efectiva anual, base ACT/365, sobre el precio tal cual (sin "
           "cupón corrido); duración modificada = duración de Macaulay / (1 + TIR/2) y convexidad = Σ CF·t·(t+1) / "
           "(1 + TIR)^(t+2) / precio. Convención verificada contra el MAE el 02/12/2026: con el mismo precio, la TIR "
           "difiere en menos de 0,013 pp en AL30, GD30 y GD35, y la duración en 0,001 años. En pesos: precio en pesos "
           "dividido por el dólar MEP del monitor ({mep}). Flujos por 100 de valor nominal original: del MAE "
           "(emisiones/flujofondos) y, para los que el MAE no publica, de sus condiciones de emisión oficiales: AO27, AO28 y "
           "AO29 de su llamado a licitación (cupón 6% anual, mensual), AN29 de la Resolución Conjunta 62/2025 (6,50% "
           "anual, semestral) y BOPREAL Serie 4A y 4B (BPOA8, BPOB8) de la Com. \"B\" 13014 del BCRA (3% anual, "
           "semestral); todos base 30/360 y amortización al vencimiento. Curva: "
           "ajuste de Nelson-Siegel por familia (λ por grilla, betas por mínimos cuadrados). Spread de ley: TIR del "
           "Bonar menos TIR del Global del mismo vencimiento. Bopreales: TIR al vencimiento, sin las opciones de "
           "rescate anticipado.")
NOTA_EN = ("{momento} (data912: last price of each bond in pesos, MEP and CCL; the MEP price is cross-checked "
           "against the BYMA close). T+1 settlement ({liq}). Effective annual yield, ACT/365, on the clean price (no "
           "accrued interest); modified duration = Macaulay duration / (1 + yield/2) and convexity = Σ CF·t·(t+1) / "
           "(1 + yield)^(t+2) / price. Convention verified against the MAE on 02/12/2026: with the same price, the yield "
           "differs by less than 0.013 pp for AL30, GD30 and GD35, and the duration by 0.001 years. In pesos: peso price "
           "divided by the monitor's MEP dollar ({mep}). Cash flows per 100 of original face value: from the MAE "
           "(emisiones/flujofondos) and, for those the MAE does not publish, from their official issuance terms: AO27, AO28 "
           "and AO29 from their auction notice (6% annual coupon, monthly), AN29 from Joint Resolution 62/2025 (6.50% "
           "annual, semiannual) and BOPREAL Series 4A and 4B (BPOA8, BPOB8) from BCRA Communication \"B\" 13014 (3% "
           "annual, semiannual); all 30/360 and bullet. Curve: Nelson-Siegel fit per "
           "family (λ by grid, betas by least squares). Governing-law spread: Bonar yield minus the Global yield of the "
           "same maturity. Bopreales: yield to maturity, ignoring their early-redemption options.")


def _encabezado(panel: dict) -> str:
    """"Cierre del dd/mm/aaaa" o, si la corrida es durante la rueda, "Precios del dd/mm/aaaa, HH:MM (rueda en curso)"."""
    f = _fecha(panel["fecha"])
    if panel.get("hora"):
        es, en = f"Precios del {f}, {panel['hora']} (rueda en curso)", f"Prices of {f}, {panel['hora']} (market open)"
    else:
        es, en = f"Cierre del {f}", f"Close of {f}"
    return f'<h3 class="sub">{V.html_sello(panel["fecha"], es, en)}</h3>'


def html(panel: dict | None) -> str:
    if not panel or not panel.get("filas"):
        return '<p class="nota">Panel de bonos en dólares no disponible en esta corrida.</p>'
    mep_txt = f'$ {panel["mep"]:,.2f}'.replace(",", "@").replace(".", ",").replace("@", ".") if panel.get("mep") else "s/d"
    mep_en = f'ARS {panel["mep"]:,.2f}' if panel.get("mep") else "n/a"
    f, h = _fecha(panel["fecha"]), panel.get("hora")
    nota = NOTA_ES.format(momento=f"Precios del {f}, {h}" if h else f"Cierre del {f}",
                          liq=_fecha(panel["liquidacion"]), mep=mep_txt)
    nota_en = NOTA_EN.format(momento=f"Prices of {f}, {h}" if h else f"Close of {f}",
                             liq=_fecha(panel["liquidacion"]), mep=mep_en)
    if panel.get("cruces"):
        t = ", ".join(c["ticker"] for c in panel["cruces"])
        nota += f" Precio MEP distinto del cierre de BYMA en más de 1%: {t}."
        nota_en += f" MEP price more than 1% away from the BYMA close: {t}."
    datos = json.dumps(panel, ensure_ascii=False)
    return (CSS + f'<div id="bonos-usd">'
            + _encabezado(panel) +
            '<div class="bu-sel"><span>Precios en:</span><button type="button" data-mon="mep" class="on">MEP</button>'
            '<button type="button" data-mon="ccl">CCL</button><button type="button" data-mon="ars">Pesos</button></div>'
            '<div class="bu-tramos"></div>'
            '<div class="bu-graf"><div><h3 class="sub">TIR y duración</h3><div class="bu-box"><canvas id="bu-scatter"></canvas></div></div>'
            '<div><h3 class="sub">Spread de ley (Bonar − Global)</h3><div class="bu-box"><canvas id="bu-spread"></canvas></div></div></div>'
            '<div class="tabla-scroll"><table class="tabla bu-t"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p>{V.html_nota()}</div>'
            + V.incluir() + JS.replace("__PANEL__", datos))
