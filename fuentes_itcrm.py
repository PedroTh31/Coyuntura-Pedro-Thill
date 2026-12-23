"""Tipo de cambio real multilateral (ITCRM) y bilaterales: planilla oficial del BCRA + extensión propia hasta hoy
(ronda dic-26, Bloque 4, tanda 1; decisiones de Pedro del 23/12/2026).

- Oficial: `ITCRMSerie.xlsx` del BCRA (diaria desde 1997, 13 socios, ponderadores por mes). Reemplaza a la serie de
  datos.gob.ar (116.4_TCRZE_2015_D_36_4), frenada en ene-2026.
- Estimación propia: desde el ANCLA (último día de la planilla con precios relativos actualizados) hasta hoy.
  bilateral(t) = bilateral(ancla) × cotización(t)/cotización(ancla) × IPC del socio / IPC argentino
  y el multilateral encadena los 13 bilaterales con media geométrica y los ponderadores oficiales más recientes.
  Convención de la planilla, verificada el 23/12/2026: usa las cotizaciones de la API cambiaria del BCRA (el dólar
  "USD", no el A3500) y reparte la variación mensual de precios en partes iguales entre los días del mes.
- **El ancla no es el último día de la planilla:** desde el 01/08/2026 la planilla deja los precios relativos fijos (la
  variación por precios es exactamente 0 en los 13 socios), así que ese tramo no descuenta la inflación. `ancla` lo
  detecta en cada corrida; cuando el BCRA actualice los precios, se corre sola.
- IPC de los socios: OCDE (11) y FMI (Uruguay y Vietnam). Un mes sin publicar repite la última variación mensual
  conocida; el IPC argentino que falta sale de la mediana de la última encuesta del REM.
Falla ruidosamente (`ItcrmError`) ante cualquier formato desconocido: el histórico queda intacto.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import urllib3

import fetchers

URL_PLANILLA = "https://www.bcra.gob.ar/Pdfs/PublicacionesEstadisticas/ITCRMSerie.xlsx"
URL_COTIZ = "https://api.bcra.gob.ar/estadisticascambiarias/v1.0/Cotizaciones/"
URL_OCDE = "https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,{flujo}/.M.N.CPI.IX._T.N._Z"
# La OCDE reparte los países entre la clasificación nueva (COICOP 2018) y la vieja: hacen falta las dos.
FLUJOS_OCDE = ("DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0", "DSD_PRICES@DF_PRICES_ALL,1.0")
URL_FMI = "https://api.imf.org/external/sdmx/2.1/data/CPI/URY+VNM.CPI._T.IX.M"
ESTADO = Path(__file__).parent / "data" / "itcrm_estado.json"
CABECERAS = {"User-Agent": "coyuntura-tracker/1.0 (uso academico)"}

# socio (columna de "Ponderadores", y "ITCRB <socio>" en la hoja diaria) -> (moneda en la API del BCRA, país del IPC)
SOCIOS = {"Brasil": ("BRL", "BRA"), "Canadá": ("CAD", "CAN"), "Chile": ("CLP", "CHL"), "Estados Unidos": ("USD", "USA"),
          "México": ("MXP", "MEX"), "Uruguay": ("UYU", "URY"), "China": ("CNY", "CHN"), "India": ("INR", "IND"),
          "Japón": ("JPY", "JPN"), "Reino Unido": ("GBP", "GBR"), "Suiza": ("CHF", "CHE"), "Zona Euro": ("EUR", "EA"),
          "Vietnam": ("VND", "VNM")}
MULTI = "ITCRM"
PESO_MAX_SIN_IPC = 0.05     # socios sin IPC disponible que se toleran (se renormalizan los ponderadores)
UMBRAL_PRECIOS = 1e-5       # variación diaria por precios (log) debajo de la cual un mes está "congelado"


class ItcrmError(RuntimeError):
    pass


# ------------------------------------------------------------------ descargas
def _get(url, **kw):
    if "bcra.gob.ar" in url:   # certificado del BCRA fuera del bundle de certifi: mismo criterio que fetchers
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        kw["verify"] = False
    r = requests.get(url, headers=CABECERAS, timeout=60, **kw)
    r.raise_for_status()
    return r


def leer_planilla(contenido: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(índices diarios con columnas ITCRM y cada socio, ponderadores mensuales por socio que suman 1)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)

    def hoja(nombre):
        if nombre not in wb.sheetnames:
            raise ItcrmError(f"la planilla no tiene la hoja '{nombre}' ({wb.sheetnames})")
        cab, fechas, filas = None, [], []
        for f in wb[nombre].iter_rows(values_only=True):
            if f and str(f[0]).strip() == "Período":
                cab = [str(c).strip() if c is not None else "" for c in f[1:]]
            elif cab and f and isinstance(f[0], dt.datetime):
                fechas.append(f[0])
                filas.append(f[1:])
        if not cab or not filas:
            raise ItcrmError(f"hoja '{nombre}' sin encabezado 'Período' o sin datos")
        return pd.DataFrame(filas, index=pd.DatetimeIndex(fechas), columns=cab)

    d = hoja("ITCRM y bilaterales").rename(columns={f"ITCRB {s}": s for s in SOCIOS})
    w = hoja("Ponderadores")
    faltan = [c for c in (MULTI, *SOCIOS) if c not in d.columns] + [c for c in SOCIOS if c not in w.columns]
    if faltan:
        raise ItcrmError(f"la planilla cambió de columnas: faltan {faltan}")
    d = d[[MULTI, *SOCIOS]].astype(float).dropna(how="all").sort_index()
    w = w[list(SOCIOS)].astype(float).dropna().sort_index()
    if not (w.sum(axis=1) - 100).abs().max() < 0.5:
        raise ItcrmError("los ponderadores no suman 100")
    return d, w.div(w.sum(axis=1), axis=0)


@lru_cache(maxsize=64)
def cotizaciones(moneda: str, desde: str, hasta: str) -> pd.Series:
    """Pesos por unidad de `moneda` (`tipoCotizacion`), días hábiles, de la API de estadísticas cambiarias del BCRA.
    De a 1000 datos por pedido: se parte en ventanas de 3 años."""
    out = {}
    ini, fin = pd.Timestamp(desde), pd.Timestamp(hasta)
    while ini <= fin:
        corte = min(ini + pd.DateOffset(years=3), fin)
        res = _get(URL_COTIZ + moneda, params={"fechadesde": f"{ini:%Y-%m-%d}", "fechahasta": f"{corte:%Y-%m-%d}",
                                               "limit": 1000}).json().get("results") or []
        for x in res:
            for det in x.get("detalle") or []:
                if det.get("tipoCotizacion"):
                    out[pd.Timestamp(x["fecha"])] = float(det["tipoCotizacion"])
        ini = corte + pd.Timedelta(days=1)
    if not out:
        raise ItcrmError(f"sin cotizaciones de {moneda} en la API del BCRA")
    return pd.Series(out).sort_index()


def leer_ocde(texto: str) -> dict[str, pd.Series]:
    filas = list(csv.DictReader(io.StringIO(texto)))
    if not filas or not {"REF_AREA", "TIME_PERIOD", "OBS_VALUE"} <= set(filas[0]):
        raise ItcrmError("respuesta de la OCDE con otro formato")
    df = pd.DataFrame([(f["REF_AREA"], f["TIME_PERIOD"], float(f["OBS_VALUE"])) for f in filas if f["OBS_VALUE"]],
                      columns=["pais", "mes", "v"])
    return {p: pd.Series(g["v"].values, index=pd.PeriodIndex(g["mes"], freq="M")).sort_index()
            for p, g in df.groupby("pais")}


def leer_fmi(xml: str) -> dict[str, pd.Series]:
    out = {}
    for m in re.finditer(r"<Series\b([^>]*)>(.*?)</Series>", xml, re.S):
        pais = re.search(r'COUNTRY="(\w+)"', m[1])
        obs = {}
        for o in re.finditer(r"<Obs\b([^>]*)>", m[2]):
            t, v = re.search(r'TIME_PERIOD="(\d{4})-M(\d{2})"', o[1]), re.search(r'OBS_VALUE="([\d.]+)"', o[1])
            if t and v:
                obs[pd.Period(f"{t[1]}-{t[2]}", "M")] = float(v[1])
        if pais and obs:
            out[pais[1]] = pd.Series(obs).sort_index()
    return out


def ipc_socios(desde: str) -> dict[str, pd.Series]:
    """IPC (índice, sin desestacionalizar) por país. Una fuente caída queda con warning; quién falta lo decide `extender`."""
    out = {}
    pedidos = [("OCDE", URL_OCDE.format(flujo=f), leer_ocde, {"startPeriod": desde, "format": "csvfile"}) for f in FLUJOS_OCDE]
    pedidos.append(("FMI", URL_FMI, leer_fmi, {"startPeriod": desde}))
    for nombre, url, leer, params in pedidos:
        try:
            for p, s in leer(_get(url, params=params).text).items():
                out.setdefault(p, s)
        except (requests.RequestException, ItcrmError, ValueError) as e:
            print(f"::warning title=Tipo de cambio real::IPC de los socios, {nombre}: {type(e).__name__}: {e}")
    return {p: out[p] for _, p in SOCIOS.values() if p in out}


# ------------------------------------------------------------------ cálculo (funciones puras)
def variaciones(ipc: pd.Series, meses: pd.PeriodIndex, esperada: dict | None = None) -> pd.Series:
    """Variación mensual (log) para cada mes de `meses`. Hueco interno: se reparte parejo (ej. oct-2025 de EE.UU., sin
    dato por el cierre del gobierno). Después del último dato: `esperada` ({Period: %}, REM) o la última conocida."""
    completo = pd.period_range(min(ipc.index[0], meses[0]), max(ipc.index[-1], meses[-1]), freq="M")
    v = np.log(ipc.astype(float)).reindex(completo).interpolate(limit_area="inside").diff()
    for m in completo[completo > ipc.index[-1]]:
        if esperada and m in esperada:
            v[m] = np.log(1 + esperada[m] / 100)
    return v.ffill().reindex(meses)


def _diaria(var: pd.Series, dias: pd.DatetimeIndex) -> pd.Series:
    """Precio (log) acumulado día por día: la variación del mes en partes iguales, como la planilla."""
    per = dias.to_period("M")
    return pd.Series(var.reindex(per).values / per.days_in_month.values, index=dias).cumsum()


def ancla(oficial: pd.DataFrame, fx: dict[str, pd.Series]) -> pd.Timestamp:
    """Último día de la planilla con precios relativos actualizados: el último mes en que la variación diaria del
    bilateral neta del tipo de cambio no es 0 (mediana de los socios). Si es el mes final, el último día publicado."""
    ult = oficial.index[-1]
    dias = pd.date_range(ult - pd.DateOffset(months=14), ult)
    pasos = {}
    for s, (mon, _) in SOCIOS.items():
        if mon in fx:
            e = fx[mon].reindex(fx[mon].index.union(dias)).ffill().reindex(dias)
            pasos[s] = (np.log(oficial[s].reindex(dias)) - np.log(e)).diff().abs()
    p = pd.DataFrame(pasos)
    por_mes = p.groupby(p.index.to_period("M")).median().median(axis=1).dropna()
    con = por_mes[por_mes > UMBRAL_PRECIOS]
    if con.empty:
        raise ItcrmError("la planilla no muestra variación de precios en los últimos 14 meses")
    return min(con.index[-1].end_time.normalize(), ult)


def extender(oficial: pd.DataFrame, pond: pd.DataFrame, fx: dict[str, pd.Series], ipc: dict[str, pd.Series],
             ipc_arg: pd.Series, rem: dict | None, desde: pd.Timestamp, hasta: pd.Timestamp) -> pd.DataFrame:
    """Índices estimados (mismas columnas que la planilla), un valor por día corrido desde `desde` + 1 hasta `hasta`."""
    dias = pd.date_range(desde, hasta)
    if len(dias) < 2:
        return oficial.iloc[0:0]
    meses = pd.period_range(desde, hasta, freq="M")
    usan = [s for s, (mon, pais) in SOCIOS.items() if mon in fx and pais in ipc]
    sin = 1 - float(pond.iloc[-1][usan].sum())
    if sin > PESO_MAX_SIN_IPC:
        raise ItcrmError(f"faltan precios o cotización de socios que pesan {sin:.0%} del comercio")
    p_arg = _diaria(variaciones(ipc_arg, meses, rem), dias)
    log = {}
    for s in usan:
        mon, pais = SOCIOS[s]
        e = np.log(fx[mon].reindex(fx[mon].index.union(dias)).ffill().reindex(dias))
        log[s] = e + _diaria(variaciones(ipc[pais], meses), dias) - p_arg
    b = pd.DataFrame(log)
    if b.isna().any().any():
        raise ItcrmError("huecos en cotizaciones o precios del tramo estimado")
    d = b.diff().iloc[1:]
    w = pond[usan].copy()
    w.index = w.index.to_period("M")
    w = w[~w.index.duplicated(keep="last")]
    w = w.reindex(w.index.union(meses)).ffill().reindex(d.index.to_period("M"))
    w = w.div(w.sum(axis=1), axis=0)
    out = pd.DataFrame(index=d.index)
    out[MULTI] = oficial.at[desde, MULTI] * np.exp((d * w.values).sum(axis=1).cumsum())
    for s in usan:
        out[s] = oficial.at[desde, s] * np.exp(d[s].cumsum())
    return out


def mensual(s: pd.Series, hoy: pd.Timestamp) -> pd.Series:
    """Promedio mensual (días corridos, como la planilla), sin el mes en curso."""
    m = s.dropna().groupby(s.dropna().index.to_period("M")).mean()
    m = m[m.index < hoy.to_period("M")]
    m.index = m.index.to_timestamp()
    return m


def variaciones_reales(s: pd.Series, meses=(1, 3, 12)) -> dict:
    """{meses: % del índice contra el mismo día de N meses antes}."""
    f = s.index[-1]
    return {str(m): float(s.iloc[-1] / s.asof(f - pd.DateOffset(months=m)) - 1) * 100 for m in meses}


# ------------------------------------------------------------------ corrida
_CORRIDA: dict = {}


def oficial() -> tuple[pd.DataFrame, pd.DataFrame]:
    if "planilla" not in _CORRIDA:
        _CORRIDA["planilla"] = leer_planilla(_get(URL_PLANILLA).content)
    return _CORRIDA["planilla"]


def completa(ipc_arg: pd.DataFrame) -> pd.DataFrame:
    """Planilla hasta el ancla + estimación propia hasta hoy (una sola vez por corrida). Deja el estado en
    data/itcrm_estado.json, de donde las páginas toman desde cuándo es estimación."""
    if "completa" in _CORRIDA:
        return _CORRIDA["completa"]
    if "error" in _CORRIDA:   # ya falló con otra serie de esta corrida: no se vuelve a esperar a las fuentes
        raise ItcrmError(_CORRIDA["error"])
    try:
        ofi, pond = oficial()
        hoy = pd.Timestamp(fetchers.hoy_ar())
        ini = (ofi.index[-1] - pd.DateOffset(months=15)).strftime("%Y-%m-%d")
        with ThreadPoolExecutor(4) as ex:
            mons = [m for m, _ in SOCIOS.values()]
            fx = dict(zip(mons, ex.map(lambda m: cotizaciones(m, ini, f"{hoy:%Y-%m-%d}"), mons)))
        a = ancla(ofi, fx)
        ipc = ipc_socios((a - pd.DateOffset(months=4)).strftime("%Y-%m"))
        g = ipc_arg.dropna(subset=["valor"]).sort_values("fecha")
        arg = pd.Series(g["valor"].astype(float).values, index=pd.PeriodIndex(pd.to_datetime(g["fecha"]), freq="M"))
        rem = _rem(arg)
        hasta = min(s.index[-1] for s in fx.values())
        est = extender(ofi, pond, fx, ipc, arg, rem, a, hasta)
        s = pd.concat([ofi.loc[:a], est])
    except Exception as e:
        _CORRIDA["error"] = f"{type(e).__name__}: {e}"
        raise
    _CORRIDA["completa"] = s
    ESTADO.write_text(json.dumps({
        "ancla": f"{a:%Y-%m-%d}", "ultimo_oficial": f"{ofi.index[-1]:%Y-%m-%d}", "hasta": f"{s.index[-1]:%Y-%m-%d}",
        "ponderadores": f"{pond.index[-1]:%Y-%m}", "ipc_hasta": {p: str(x.index[-1]) for p, x in ipc.items()},
        "ipc_argentina": str(arg.index[-1]),
        "real": {k: variaciones_reales(s[k].dropna()) for k in SOCIOS if pd.notna(s[k].iloc[-1])},
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"  [info]   Tipo de cambio real: planilla con precios hasta {a:%d/%m/%Y} (publicada hasta "
          f"{ofi.index[-1]:%d/%m/%Y}); estimación propia hasta {s.index[-1]:%d/%m/%Y}")
    return s


def _rem(arg: pd.Series) -> dict:
    try:
        import curva_pesos
        real = {m: float(v) for m, v in (arg.pct_change() * 100).dropna().items()}
        return curva_pesos.inflacion_rem(fetchers.fetch_rem_ultima_encuesta(), real)
    except Exception as e:   # sin REM: `variaciones` repite la última inflación publicada
        print(f"::warning title=Tipo de cambio real::sin REM, se repite la última inflación: {type(e).__name__}: {e}")
        return {}


def _df(s: pd.Series, start: str | None) -> pd.DataFrame:
    s = s.dropna()
    if start:
        s = s[s.index >= pd.Timestamp(start)]
    return pd.DataFrame({"fecha": s.index, "valor": s.values})


def serie_oficial(campo: str, start: str | None) -> pd.DataFrame:
    d, _ = oficial()
    if campo not in d.columns:
        raise ItcrmError(f"campo desconocido: {campo}")
    return _df(d[campo], start)


def serie_estimada(campo: str, ipc_arg: pd.DataFrame, start: str | None, por_mes: bool = False) -> pd.DataFrame:
    """Oficial hasta el ancla y estimación propia después; `por_mes` = promedio mensual."""
    s = completa(ipc_arg)[campo].dropna()
    return _df(mensual(s, pd.Timestamp(fetchers.hoy_ar())) if por_mes else s, start)


def estado() -> dict:
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def marcar(indicadores: list[dict]) -> None:
    """Cards con `estimado: itcrm`: desde cuándo la línea es estimación propia (la dibuja punteada dashboard.py) y el
    subtítulo que lo dice. Sale del estado de la última corrida que la calculó (también sirve en una liviana)."""
    e = estado()
    if not e.get("ancla"):
        return
    a = pd.Timestamp(e["ancla"])
    for ind in indicadores:
        if ind.get("estimado") == "itcrm" and pd.Timestamp(e["hasta"]) > a:
            ind["estimado_desde"] = e["ancla"]
            ind["subtitulo"] = f"Oficial del BCRA hasta el {a:%d/%m/%Y}; después, estimación propia"
