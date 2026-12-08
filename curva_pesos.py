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
Etapa 2 (04/12/2026, supuestos decididos por Pedro):
- tamar: LETAMAR/BONTAM. Pago = 100 × (1 + TAMAR TEM)^(días 30/360 / 30), TAMAR TEM de las Resoluciones Conjuntas
  (ver `tamar_tem`), TAMAR de bancos privados promediada en la ventana del título; lo que falta publicar, constante en
  el último valor. Margen de la licitación de emisión en `fuentes/tamar_pesos.yaml`. El dual tasa fija/TAMAR (TTD26)
  va con ellos: paga el mayor.
- dual: CER/TAMAR + 3%. Pata CER proyectada con el REM (`inflacion_rem`, `cer_proyectado`); breakeven de inflación.
  El dual TAMAR/dólar linked (TMVE8) queda afuera hasta verificar su Resolución Conjunta.
- cer_cupon: TX28, TX31 (`fuentes/cupones_pesos.yaml`), TIR real con todos los flujos.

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
import vivo as V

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
    ("cer_cupon", r"(CON AJUSTE|AJUSTADO) POR CER \d"),
    ("dl", r"VINCULAD[OA] AL D[OÓ]LAR"),
)
# Poca liquidez (pedido de Pedro del 04/12/2026): un título con menos de MIN_OPERACIONES operaciones en la rueda
# (campo q_op de data912) se marca en la tabla y en el gráfico; su precio puede no reflejar el mercado. Sólo con el
# cierre: con la rueda en curso el conteo es parcial y no se marca.
MIN_OPERACIONES = 50

CLASES_PANEL = ("tasa_fija", "cer", "cer_cupon", "tamar", "dual", "dl")
TAMAR_COND = RAIZ / "fuentes" / "tamar_pesos.yaml"
CUPONES_COND = RAIZ / "fuentes" / "cupones_pesos.yaml"
REZAGO_CER = 10     # días hábiles
REZAGO_A3500 = 3    # días hábiles
REZAGO_TAMAR = 10   # días hábiles (ventana del promedio de la TAMAR)
K_TAMAR = 365 / 32  # Resoluciones Conjuntas: TAMAR TEM = [(1 + (TAMAR + MARGEN) / (365/32))^(365/32)]^(1/12) − 1
VARIABLE_REM_IPC = "Precios minoristas (IPC nivel general; INDEC)"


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
                              "var": x.get("pct_change"), "ops": x.get("q_op")}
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


# ------------------------------------------------------------------------------------------------
# TAMAR (etapa 2): la pata TAMAR de LETAMAR/BONTAM y de los duales
# ------------------------------------------------------------------------------------------------
def tamar_tem(tamar_pct: float, margen_pct: float) -> float:
    """TAMAR TEM (%) de las Resoluciones Conjuntas: [(1 + (TAMAR + MARGEN) / (365/32))^(365/32)]^(1/12) − 1."""
    return (((1 + (tamar_pct + margen_pct) / 100 / K_TAMAR) ** K_TAMAR) ** (1 / 12) - 1) * 100


def tamar_promedio(tamar: pd.Series, desde: date, hasta: date, no_habiles: set,
                   futura: float | None = None) -> dict | None:
    """Promedio simple de la TAMAR de bancos privados entre `desde` y `hasta` (10 hábiles antes de la emisión y del
    vencimiento). Los datos publicados se usan tal cual; cada día hábil posterior al último publicado, hasta `hasta`,
    vale `futura` (por defecto, el último valor publicado: supuesto de TAMAR constante, decisión de Pedro)."""
    s = tamar.dropna().sort_index()
    if s.empty:
        return None
    obs = s[(s.index >= pd.Timestamp(desde)) & (s.index <= pd.Timestamp(hasta))]
    ultimo_dia, ultimo = s.index[-1].date(), float(s.iloc[-1])
    futura = ultimo if futura is None else futura
    d, n_proy = max(ultimo_dia, desde - timedelta(days=1)), 0
    while d < hasta:
        d += timedelta(days=1)
        if C.es_habil(d, no_habiles):
            n_proy += 1
    n = len(obs) + n_proy
    if n == 0:
        return None
    return {"promedio": (float(obs.sum()) + futura * n_proy) / n, "publicados": len(obs), "proyectados": n_proy,
            "ultimo": ultimo, "ultimo_dia": ultimo_dia.isoformat()}


def pago_tamar(emi: date, vto: date, tamar_pct: float, margen_pct: float) -> float:
    """VPV por 100 de VNO = 100 × (1 + TAMAR TEM)^((días 30/360 / 360) × 12)."""
    return 100 * (1 + tamar_tem(tamar_pct, margen_pct) / 100) ** (dias_30_360(emi, vto) / 30)


def _biseccion(f, lo: float, hi: float, iter_: int = 100) -> float | None:
    """Raíz de una f creciente en [lo, hi]; None si no cambia de signo."""
    flo, fhi = f(lo), f(hi)
    if flo > 0 or fhi < 0:
        return None
    for _ in range(iter_):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ------------------------------------------------------------------------------------------------
# CER proyectado con el REM (duales CER/TAMAR)
# ------------------------------------------------------------------------------------------------
def inflacion_rem(rem: pd.DataFrame | None, ipc_real: dict) -> dict:
    """{pd.Period mensual: inflación % esperada} de la última encuesta del REM:
    - los meses con pronóstico mensual ("var. % mensual"), tal cual;
    - los demás meses de un año con pronóstico diciembre contra diciembre ("var. % i.a.; dic-AA"): la misma tasa
      mensual para todos, la que cierra ese pronóstico junto con los meses ya publicados (`ipc_real`) o pronosticados;
    - los años posteriores al último pronóstico anual: la tasa mensual equivalente de ese último año.
    `ipc_real` ({Period: %}) manda sobre el REM en los meses ya publicados."""
    if rem is None or rem.empty:
        return {}
    v = rem[rem["variable"] == VARIABLE_REM_IPC]
    mens = {pd.Period(str(p)[:7], "M"): float(x) for p, r, x in zip(v["periodo"], v["referencia"], v["valor"])
            if r == "var. % mensual"}
    anual = {int(p): float(x) for p, r, x in zip(v["periodo"], v["referencia"], v["valor"])
             if str(r).startswith("var. % i.a.; dic-") and str(p).isdigit()}
    out = dict(mens)
    if not anual:
        return out
    for y in sorted(anual):
        meses = [pd.Period(year=y, month=m, freq="M") for m in range(1, 13)]
        conocidos = [ipc_real.get(m, out.get(m)) for m in meses]
        faltan = [m for m, c in zip(meses, conocidos) if c is None]
        if faltan:
            f = (1 + anual[y] / 100)
            for c in conocidos:
                if c is not None:
                    f /= 1 + c / 100
            tasa = (f ** (1 / len(faltan)) - 1) * 100
            for m in faltan:
                out[m] = tasa
    out["_resto"] = ((1 + anual[max(anual)] / 100) ** (1 / 12) - 1) * 100
    return out


def _tasa_mes(m: pd.Period, ipc_real: dict, esperada) -> float:
    if m in ipc_real:
        return ipc_real[m]
    if callable(esperada):
        return esperada(m)
    if m in esperada:
        return esperada[m]
    return esperada.get("_resto", 0.0)


def cer_proyectado(cer: pd.Series, objetivo: date, ipc_real: dict, esperada) -> float | None:
    """CER en `objetivo` siguiendo la metodología del BCRA (verificada con la serie: del 15 de un mes al 15 del
    siguiente el CER crece con el IPC del mes anterior al primero, interpolado de forma geométrica día a día).
    Desde el último CER publicado, cada día usa el IPC publicado de su mes y, si no está, `esperada` ({Period: %} o
    una función del mes)."""
    s = cer.dropna().sort_index()
    if s.empty:
        return None
    d, v = s.index[-1].date(), float(s.iloc[-1])
    if objetivo <= d:
        return valor_en(s, objetivo)
    while d < objetivo:
        d += timedelta(days=1)
        base = pd.Period(year=d.year, month=d.month, freq="M") - (0 if d.day >= 16 else 1)
        pi = _tasa_mes(base - 1, ipc_real, esperada)
        v *= (1 + pi / 100) ** (1 / base.days_in_month)
    return v


# ------------------------------------------------------------------------------------------------
# Bonos CER con cupón (etapa 2)
# ------------------------------------------------------------------------------------------------
def _sumar_meses(d: date, n: int) -> date:
    p = pd.Period(year=d.year, month=d.month, freq="M") + n
    return date(p.year, p.month, min(d.day, p.days_in_month))


def flujos_cupon(cond: dict) -> list[dict]:
    """[{fecha, interes, amortizacion}] por 100 de VNO, en unidades de capital SIN ajustar (el ajuste por CER se
    aplica después): cuotas iguales de amortización y cupón semestral = tasa / 2 × saldo (30/360)."""
    am = cond["amortizacion"]
    primera = _fecha(cond["primer_interes"])
    desde_am = _fecha(am["desde"])
    cuota = 100 / am["cuotas"]
    out, saldo, d, pagadas = [], 100.0, primera, 0
    while pagadas < am["cuotas"]:
        amort = cuota if d >= desde_am else 0.0
        out.append({"fecha": d, "interes": cond["tasa"] / 2 * saldo / 100, "amortizacion": amort})
        saldo -= amort
        pagadas += amort > 0
        d = _sumar_meses(d, 6)
    return out


def tir_flujos(precio: float, flujos: list[tuple[date, float]], liq: date) -> float | None:
    """TIR efectiva anual (%) ACT/365 de flujos [(fecha de pago, monto)] contra el precio, liquidación `liq`."""
    fl = [(max((f - liq).days, 0) / 365, m) for f, m in flujos if f > liq]
    if not fl or precio <= 0:
        return None
    vp = lambda r: sum(m / (1 + r) ** t for t, m in fl) - precio   # noqa: E731 - decreciente en r
    r = _biseccion(lambda x: -vp(x), -0.5, 5.0)
    return None if r is None else r * 100


def armar(vivo: dict, cache: dict, fecha_cierre: date, no_habiles: set, cer: pd.Series, a3500: float | None,
          tem_transcriptas: dict, hora: str | None = None, tamar: pd.Series | None = None,
          ipc_real: dict | None = None, rem: pd.DataFrame | None = None, cond_tamar: dict | None = None,
          cond_cupon: dict | None = None) -> dict:
    liq = C.sumar_dias_habiles(fecha_cierre, 1, no_habiles)
    ref_cer = valor_en(cer, restar_habiles(liq, REZAGO_CER, no_habiles))
    tamar = tamar if tamar is not None else pd.Series(dtype=float)
    ipc_real = ipc_real or {}
    esperada = inflacion_rem(rem, ipc_real)
    cond_tamar, cond_cupon = cond_tamar or {}, cond_cupon or {}
    filas, faltan = [], []
    for b in universo(vivo, cache):
        if b["clase"] not in CLASES_PANEL:
            continue
        f = b["ficha"]
        emi, vto = _fecha(f["fechaEmision"]), _fecha(f["fechaVencimiento"])
        pago = habil_o_siguiente(vto, no_habiles)
        if pago <= liq:
            continue
        fila = {"ticker": b["ticker"], "clase": b["clase"], "vencimiento": vto.isoformat(), "precio": b["precio"],
                "var": b["var"], "ops": b.get("ops"), "nombre": f["denominacion"]}
        if b["clase"] in ("tamar", "dual"):
            r = _armar_tamar(b, fila, emi, vto, pago, liq, no_habiles, cer, tamar, ipc_real, esperada,
                             _condicion(cond_tamar, b, cache))
            if isinstance(r, str):
                faltan.append({"ticker": b["ticker"], "motivo": r})
            elif r:
                filas.append(r)
            continue
        if b["clase"] == "cer_cupon":
            r = _armar_cupon(b, fila, emi, liq, no_habiles, cer, ref_cer, _condicion(cond_cupon, b, cache))
            if isinstance(r, str):
                faltan.append({"ticker": b["ticker"], "motivo": r})
            elif r:
                filas.append(r)
            continue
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
        fila.update(vf=round(vf, 6), pago=pago.isoformat())     # para recalcular en rueda (vivo.py)
        filas.append(fila)
    s_t = tamar.dropna().sort_index()
    rem_fecha = None
    if rem is not None and not rem.empty:
        rem_fecha = pd.Timestamp(rem["encuesta"].iloc[0]).strftime("%Y-%m-%d")
    return {"fecha": fecha_cierre.isoformat(), "hora": hora, "liquidacion": liq.isoformat(), "filas": filas,
            "faltan": faltan, "cer_ref": ref_cer, "a3500": a3500,
            "tamar_ultimo": None if s_t.empty else float(s_t.iloc[-1]),
            "tamar_fecha": None if s_t.empty else s_t.index[-1].strftime("%Y-%m-%d"), "rem_encuesta": rem_fecha,
            "min_ops": MIN_OPERACIONES, "feriados": V.feriados(no_habiles, fecha_cierre)}


def _condicion(tabla: dict, b: dict, cache: dict) -> dict | None:
    """Condiciones transcriptas de un título: por su ticker o por cualquier otro símbolo con el mismo ISIN (data912
    lista cada título en varias líneas y la de pesos no siempre se llama como el ticker oficial)."""
    if b["ticker"] in tabla:
        return tabla[b["ticker"]]
    isin = b["ficha"].get("codigoIsin")
    for s, f in cache.items():
        if s in tabla and f and isin and f.get("codigoIsin") == isin:
            return tabla[s]
    return None


def _armar_tamar(b, fila, emi, vto, pago, liq, no_habiles, cer, tamar, ipc_real, esperada, cond):
    """Fila de un título a TAMAR o dual. Devuelve la fila, un motivo (str) para dejarlo afuera, o None."""
    den = (b["ficha"].get("denominacion") or "").upper()
    if b["clase"] == "dual" and re.search(r"D[OÓ]LAR", den):
        return ("dual TAMAR / dólar linked: sin la Resolución Conjunta de emisión verificada (Tipo de Cambio "
                "Inicial y Aplicable): NO VERIFICADO")
    if not cond:
        return "margen sobre TAMAR no verificado (no está en fuentes/tamar_pesos.yaml): NO VERIFICADO"
    desde, hasta = restar_habiles(emi, REZAGO_TAMAR, no_habiles), restar_habiles(vto, REZAGO_TAMAR, no_habiles)
    tp = tamar_promedio(tamar, desde, hasta, no_habiles)
    if tp is None:
        return "sin TAMAR de bancos privados"
    margen = float(cond["margen"])
    vf_tamar = pago_tamar(emi, vto, tp["promedio"], margen)
    fila.update(margen=margen, tamar_prom=round(tp["promedio"], 4), dias_proyectados=tp["proyectados"],
                pago_tamar=round(vf_tamar, 4))
    vf = vf_tamar
    if "tasa_fija" in cond:                                # dual tasa fija / TAMAR: va con los TAMAR
        fija = float(cond["tasa_fija"])
        vf_fija = pago_tasa_fija(emi, vto, fija)
        fila.update(clase="tamar", subclase="fija_tamar", tasa_fija=fija, pago_fija=round(vf_fija, 4),
                    pata="TAMAR" if vf_tamar >= vf_fija else "fija")
        if tp["proyectados"]:
            be = _biseccion(lambda t: pago_tamar(emi, vto, tamar_promedio(tamar, desde, hasta, no_habiles, t)["promedio"],
                                                 margen) - vf_fija, -50.0, 300.0)
            fila["breakeven_tamar"] = None if be is None else round(be, 2)
        vf = max(vf_tamar, vf_fija)
    elif b["clase"] == "dual":                             # dual CER / TAMAR
        base = valor_en(cer, restar_habiles(emi, REZAGO_CER, no_habiles))
        if not base:
            return "sin CER para la emisión"
        obj = restar_habiles(vto, REZAGO_CER, no_habiles)

        def pata_cer(pi):
            return 100 * cer_proyectado(cer, obj, ipc_real, lambda m: pi) / base
        be = _biseccion(lambda pi: pata_cer(pi) - vf_tamar, -5.0, 20.0, 60)
        fila.update(subclase="cer_tamar", breakeven_mensual=None if be is None else round(be, 4))
        mt = metricas(vf_tamar, b["precio"], liq, pago)
        fila["tir_tamar"] = None if mt is None else round(mt["tir"], 4)
        if esperada:
            vf_cer = 100 * cer_proyectado(cer, obj, ipc_real, esperada) / base
            rem_eq = _biseccion(lambda pi: pata_cer(pi) - vf_cer, -5.0, 20.0, 60)
            fila.update(pago_cer_rem=round(vf_cer, 4), rem_mensual=None if rem_eq is None else round(rem_eq, 4),
                        pata="CER" if vf_cer > vf_tamar else "TAMAR")
            vf = max(vf_cer, vf_tamar)
        else:
            fila["pata"] = None
    m = metricas(vf, b["precio"], liq, pago)
    if m is None:
        return None
    fila["pago_final"] = round(vf, 4)
    fila.update({k: round(v, 4) for k, v in m.items()})
    fila.update(vf=round(vf, 6), pago=pago.isoformat())         # para recalcular en rueda (vivo.py)
    return fila


def _armar_cupon(b, fila, emi, liq, no_habiles, cer, ref_cer, cond):
    """Fila de un bono CER con cupón: TIR real (ACT/365) con los flujos ajustados al CER de la liquidación."""
    if not cond:
        return "condiciones de cupón no transcriptas (fuentes/cupones_pesos.yaml): NO VERIFICADO"
    base = valor_en(cer, restar_habiles(emi, REZAGO_CER, no_habiles))
    if not base or not ref_cer:
        return "sin CER para la emisión o la liquidación"
    k = ref_cer / base
    fut = [(habil_o_siguiente(x["fecha"], no_habiles), x) for x in flujos_cupon(cond)]
    fut = [(d, x) for d, x in fut if d > liq]
    if not fut:
        return None
    flujos = [(d, (x["interes"] + x["amortizacion"]) * k) for d, x in fut]
    tir = tir_flujos(b["precio"], flujos, liq)
    if tir is None:
        return None
    r = tir / 100
    mac = sum((d - liq).days / 365 * m / (1 + r) ** ((d - liq).days / 365) for d, m in flujos) / b["precio"]
    residual = sum(x["amortizacion"] for _, x in fut)
    fila.update(tasa_cupon=float(cond["tasa"]), residual=round(residual, 2), capital_ajustado=round(residual * k, 4),
                dias=(fut[-1][0] - liq).days, tir=round(tir, 4), tem=round(((1 + r) ** (30 / 365) - 1) * 100, 4),
                tna=None, md=round(mac / (1 + r), 2),
                flujos=[[d.isoformat(), round(m, 6)] for d, m in flujos])   # para recalcular en rueda (vivo.py)
    return fila


def cargar_condiciones(ruta: Path) -> dict:
    try:
        return (yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}).get("titulos") or {}
    except OSError:
        return {}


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
  .cp-liq { color:var(--texto-2); font-weight:700; font-size:1.25em; line-height:1; cursor:help; }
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
  const fecha = s => s ? s.split('-').reverse().join('/') : '–';
  const MESES = ['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'], MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const mes = s => s ? (en() ? MONTHS : MESES)[+s.slice(5, 7) - 1] + '-' + s.slice(2, 4) : '–';
  const CL = {
    tasa_fija: {nom:['Tasa fija', 'Fixed rate'], tem:['TEM', 'Monthly rate'], tir:['TIR', 'Yield'],
      bajada:['LECAP y BONCAP: pago al vencimiento con la TEM de emisión, en pesos.', 'LECAP and BONCAP: final payment at the issue monthly rate, in pesos.']},
    cer: {nom:['CER', 'CER'], tem:['TEM real', 'Real monthly rate'], tir:['TIR real', 'Real yield'],
      bajada:['BONCER y LECER cero cupón: rendimiento por encima del CER.', 'Zero-coupon BONCER and LECER: yield over CER.']},
    dl: {nom:['Dollar linked', 'Dollar linked'], tem:['TEM en USD', 'Monthly rate in USD'], tir:['TIR en USD', 'Yield in USD'],
      bajada:['Pagan en pesos al A3500: rendimiento en dólares con el último A3500.', 'Paid in pesos at the A3500: yield in dollars at the latest A3500.']},
    tamar: {nom:['TAMAR', 'TAMAR'], tem:['TEM', 'Monthly rate'], tir:['TIR', 'Yield'],
      bajada:[`LETAMAR y BONTAM: pagan la TAMAR de bancos privados más un margen. Supuesto: TAMAR constante en su último valor (${n(P.tamar_ultimo, 2)}% TNA, ${fecha(P.tamar_fecha || '')}) hasta el vencimiento.`,
              `LETAMAR and BONTAM: pay the private-bank TAMAR plus a margin. Assumption: TAMAR stays at its latest value (${n(P.tamar_ultimo, 2)}% APR, ${fecha(P.tamar_fecha || '')}) until maturity.`]},
    dual: {nom:['Duales', 'Duals'], tem:['TEM esperada', 'Expected monthly rate'], tir:['TIR esperada', 'Expected yield'],
      bajada:[`Duales CER / TAMAR: pagan lo mayor entre el capital ajustado por CER y la pata TAMAR + 3%. Supuestos: TAMAR constante en ${n(P.tamar_ultimo, 2)}% y el CER proyectado con la inflación esperada del REM (encuesta de ${mes(P.rem_encuesta)}). Breakeven: la inflación mensual constante con la que las dos patas pagan lo mismo.`,
              `CER / TAMAR duals: pay the higher of the CER-adjusted principal and the TAMAR + 3% leg. Assumptions: TAMAR constant at ${n(P.tamar_ultimo, 2)}% and CER projected with the REM expected inflation (survey of ${mes(P.rem_encuesta)}). Breakeven: the constant monthly inflation at which both legs pay the same.`]},
    cer_cupon: {nom:['CER con cupón', 'CER with coupon'], tem:['TEM real', 'Real monthly rate'], tir:['TIR real', 'Real yield'],
      bajada:['Bonos CER que pagan cupón y amortizan: rendimiento por encima del CER con todos los flujos que faltan.', 'CER bonds paying coupons and amortizing: yield over CER with all remaining cash flows.']}
  };
  // Columnas propias de cada segmento: [encabezado ES, EN, valor, tooltip ES, EN]
  const pct = (v, d) => v == null ? '–' : n(v, d) + '%';
  const SUP_T = [`Supuesto: TAMAR constante en ${n(P.tamar_ultimo, 2)}% TNA hasta el vencimiento.`, `Assumption: TAMAR constant at ${n(P.tamar_ultimo, 2)}% APR until maturity.`];
  const SUP_R = [`Supuesto: CER proyectado con la inflación esperada del REM (encuesta de ${mes(P.rem_encuesta)}).`, `Assumption: CER projected with the REM expected inflation (survey of ${mes(P.rem_encuesta)}).`];
  const EXT = {
    tasa_fija: [['TEM de emisión', 'Issue monthly rate', x => pct(x.tem_emision, 2)], ['Pago final', 'Final payment', x => n(x.pago_final, 2)]],
    cer: [['Capital ajustado', 'Adjusted principal', x => n(x.capital_ajustado, 2)]],
    dl: [],
    tamar: [['Margen', 'Margin', x => x.subclase === 'fija_tamar' ? L(`Dual fija ${n(x.tasa_fija, 2)}%`, `Dual fixed ${n(x.tasa_fija, 2)}%`) : pct(x.margen, 2), 'Margen sobre la TAMAR (TNA) de la licitación de emisión.', 'Margin over TAMAR (APR) set at the issue auction.'],
            ['TAMAR promedio', 'Average TAMAR', x => pct(x.tamar_prom, 2), 'Promedio de la ventana del título: datos publicados y, después del último, la TAMAR constante. ' + SUP_T[0], 'Average over the security\'s window: published data and, after the latest, constant TAMAR. ' + SUP_T[1]],
            ['Pago estimado', 'Estimated payment', x => n(x.pago_final, 2), SUP_T[0], SUP_T[1]]],
    dual: [['Breakeven (inflación mensual)', 'Breakeven (monthly inflation)', x => pct(x.breakeven_mensual, 2), 'Inflación mensual constante, desde el último IPC publicado, con la que la pata CER iguala a la pata TAMAR. ' + SUP_T[0], 'Constant monthly inflation, from the latest published CPI, at which the CER leg matches the TAMAR leg. ' + SUP_T[1]],
           ['REM (inflación mensual)', 'REM (monthly inflation)', x => pct(x.rem_mensual, 2), 'La inflación mensual constante equivalente a la trayectoria del REM hasta el vencimiento. ' + SUP_R[0], 'The constant monthly inflation equivalent to the REM path until maturity. ' + SUP_R[1]],
           ['Paga (REM)', 'Pays (REM)', x => x.pata || '–', SUP_T[0] + ' ' + SUP_R[0], SUP_T[1] + ' ' + SUP_R[1]],
           ['TIR pata TAMAR', 'TAMAR leg yield', x => pct(x.tir_tamar, 2), SUP_T[0], SUP_T[1]]],
    cer_cupon: [['Cupón', 'Coupon', x => pct(x.tasa_cupon, 2)], ['Residual', 'Outstanding', x => pct(x.residual, 0), '% del valor nominal original que falta amortizar.', '% of original face value still outstanding.'],
                ['Capital ajustado', 'Adjusted principal', x => n(x.capital_ajustado, 2)], ['Duración mod.', 'Mod. duration', x => n(x.md, 2), 'En años.', 'In years.']]
  };
  const poca = x => !P.hora && x.ops != null && x.ops < P.min_ops;
  const LIQ = [`Poca liquidez: #N# operaciones en la rueda (menos de ${P.min_ops}); el precio puede no reflejar el mercado.`,
               `Low liquidity: #N# trades in the session (fewer than ${P.min_ops}); the price may not reflect the market.`];
  const liqTxt = x => L(...LIQ).replace('#N#', n(x.ops, 0));
  let cl = 'tasa_fija', ch = null;
  const root = document.getElementById('curva-pesos');
  function grafico() {
    const f = P.filas.filter(x => x.clase === cl).sort((a, b) => a.dias - b.dias);
    if (ch) ch.destroy();
    const sup = cl === 'tamar' ? ' · ' + L(...SUP_T) : cl === 'dual' ? ' · ' + L('TIR esperada con el REM y TAMAR constante', 'expected yield with REM and constant TAMAR') : '';
    ch = new Chart(root.querySelector('#cp-curva'), { type:'line', data:{ datasets:[{ data:f.map(x => ({x:x.dias, y:x.tem, t:x.ticker, liq:poca(x) ? liqTxt(x) : ''})),
      borderColor:TEMA.principal_1, backgroundColor:f.map(x => poca(x) ? '#fff' : TEMA.principal_1), pointBorderWidth:1.5,
      borderWidth:1.5, pointRadius:4, pointHoverRadius:6, tension:0 }] },
      options:{ responsive:true, maintainAspectRatio:false, animation:false, locale:loc(), plugins:{ legend:{ display:false },
        tooltip:{ callbacks:{ label:c => `${c.raw.t}: ${L(...CL[cl].tem)} ${n(c.raw.y, 2)}% · ${n(c.raw.x, 0)} ${L('días', 'days')}`, afterLabel:c => [sup, c.raw.liq].filter(Boolean).join('\n') } } },
        scales:{ x:{ type:'linear', title:{ display:true, text:L('Días al vencimiento', 'Days to maturity') } },
                 y:{ title:{ display:true, text:L(...CL[cl].tem) + ' (%)' } } } } });
  }
  function tabla() {
    const f = P.filas.filter(x => x.clase === cl);
    const u = cl === 'dl' ? L('$ por USD 100', 'ARS per USD 100') : L('$ por 100', 'ARS per 100');
    const ext = EXT[cl] || [];
    const tt = c => c[3] ? ` title="${L(c[3], c[4]).replace(/"/g, '&quot;')}"` : '';
    const neg = v => v != null && v < 0 ? ' neg' : '';
    root.querySelector('.cp-t').innerHTML = `<thead><tr><th>${L('Título', 'Security')}</th><th>${L('Vencimiento', 'Maturity')}</th><th class="num">${L('Días', 'Days')}</th>
      <th class="num">${L('Precio', 'Price')} (${u})</th><th class="num">${L('Var. diaria', 'Daily chg.')}</th><th class="num">${L('Operaciones', 'Trades')}</th>${ext.map(c => `<th class="num"${tt(c)}>${L(c[0], c[1])}</th>`).join('')}
      <th class="num"${cl === 'dual' ? tt([0, 0, 0, SUP_T[0] + ' ' + SUP_R[0], SUP_T[1] + ' ' + SUP_R[1]]) : cl === 'tamar' ? tt([0, 0, 0, ...SUP_T]) : ''}>${L(...CL[cl].tir)}</th><th class="num">${L(...CL[cl].tem)}</th><th class="num">${L('TNA', 'APR')}</th></tr></thead><tbody>` +
      f.map(x => `<tr><td class="sec">${x.ticker}${poca(x) ? ` <span class="cp-liq" title="${liqTxt(x)}">◦</span>` : ''}</td><td>${fecha(x.vencimiento)}</td><td class="num">${x.dias}</td>
        <td class="num">${n(x.precio, cl === 'dl' ? 0 : 2)}</td><td class="num${neg(x.var)}">${pct(x.var, 2)}</td><td class="num">${n(x.ops, 0)}</td>
        ${ext.map(c => `<td class="num">${c[2](x)}</td>`).join('')}
        <td class="num${neg(x.tir)}">${pct(x.tir, 2)}</td><td class="num${neg(x.tem)}">${pct(x.tem, 2)}</td><td class="num${neg(x.tna)}">${pct(x.tna, 2)}</td></tr>`).join('') + '</tbody>';
    root.querySelector('.cp-bajada').textContent = L(...CL[cl].bajada) + (f.some(poca)
      ? L(` ◦ = poca liquidez (menos de ${P.min_ops} operaciones en la rueda; punto hueco en el gráfico).`, ` ◦ = low liquidity (fewer than ${P.min_ops} trades in the session; hollow dot in the chart).`) : '');
  }
  function tasas() {
    const t = root.querySelector('.cp-tasas'); if (!P.tasas.length) return;
    t.innerHTML = `<thead><tr><th>${L('Tasa', 'Rate')}</th><th class="num">${L('Plazo (días)', 'Term (days)')}</th><th class="num">${L('TNA', 'APR')}</th><th class="num">${L('TEM', 'Monthly rate')}</th><th class="num">${L('Dato del', 'As of')}</th></tr></thead><tbody>` +
      P.tasas.map(x => `<tr><td class="sec">${en() ? x.etiqueta_en : x.etiqueta}</td><td class="num">${x.plazo}</td><td class="num">${n(x.tna, 2)}%</td><td class="num">${n(x.tem, 2)}%</td><td class="num">${fecha(x.fecha)}</td></tr>`).join('') + '</tbody>';
  }
  function todo() { grafico(); tabla(); root.querySelectorAll('.cp-sel button').forEach(b => b.classList.toggle('on', b.dataset.cl === cl)); }
  root.querySelectorAll('.cp-sel button').forEach(b => b.addEventListener('click', () => { cl = b.dataset.cl; todo(); }));
  tasas(); todo();
  // En rueda (vivo.py): precio de data912 y TIR, TEM y TNA recalculadas con la liquidación del día y el mismo pago final
  // del cierre (CER, A3500 y TAMAR del cierre); los CER con cupón, con sus flujos.
  Vivo.iniciar({raiz:root, urls:[Vivo.DATA912 + 'arg_notes', Vivo.DATA912 + 'arg_bonds'], feriados:P.feriados || [], cierre:P.fecha, aplicar:ds => {
    const vv = {}; ds.forEach(l => (l || []).forEach(x => { if (x && x.c) vv[x.symbol] = x; }));
    const liq = Vivo.liquidacion(P.feriados || []); let k = 0;
    P.filas.forEach(x => {
      const v = vv[x.ticker]; if (!v) return;
      if (x.flujos) {
        const r = Vivo.tirFlujos(v.c, liq, x.flujos); if (r == null) return;
        const y = r / 100, fut = x.flujos.filter(([f]) => f > liq);
        const mac = fut.reduce((s, [f, m]) => { const tt = Vivo.dias(liq, f) / 365; return s + tt * m / Math.pow(1 + y, tt); }, 0) / v.c;
        Object.assign(x, {tir:r, tem:(Math.pow(1 + y, 30 / 365) - 1) * 100, md:mac / (1 + y), dias:Vivo.dias(liq, fut[fut.length - 1][0])});
      } else if (x.vf && x.pago) {
        const m = Vivo.simple(x.vf, v.c, liq, x.pago); if (!m) return;
        Object.assign(x, m);
        if (x.pago_tamar != null && x.tir_tamar != null) { const t = Vivo.simple(x.pago_tamar, v.c, liq, x.pago); x.tir_tamar = t ? t.tir : null; }
      } else return;
      x.precio = v.c; x.var = v.pct_change; x.ops = v.q_op; k++;
    });
    if (!k) return false;
    P.hora = Vivo.ahora().hhmm; P.liquidacion = liq; todo(); }});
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
           "hábil siguiente). Convención única del monitor: TIR efectiva anual ACT/365 (días corridos sobre 365), la misma "
           "en todos los paneles; Finanzas publica la TIREA de sus licitaciones en 30/360. TAMAR (LETAMAR, BONTAM): pago = "
           "100 × (1 + TAMAR TEM)^(días 30/360 / 30), TAMAR TEM = [(1 + (TAMAR + margen) / (365/32))^(365/32)]^(1/12) − 1 "
           "(Resoluciones Conjuntas de emisión), con la TAMAR de bancos privados promediada desde 10 días hábiles antes de la "
           "emisión hasta 10 días hábiles antes del vencimiento y el margen de la licitación de emisión "
           "(fuentes/tamar_pesos.yaml). SUPUESTO: la TAMAR que falta publicar queda constante en su último valor "
           "({tamar}). Dual tasa fija/TAMAR (TTD26): el mayor de los dos pagos. Duales CER/TAMAR (+3%): el mayor entre el "
           "capital ajustado por CER y la pata TAMAR; SUPUESTO: el CER se proyecta con el IPC publicado y, después, con la "
           "inflación esperada del REM ({rem}: los meses con pronóstico mensual tal cual; el resto de cada año con la tasa "
           "mensual que cierra su pronóstico diciembre contra diciembre; después del último año, la tasa de ese año), con la "
           "metodología del BCRA (del 15 de un mes al 15 del siguiente el CER crece con el IPC del mes anterior, interpolado "
           "día a día). Breakeven: la inflación mensual constante con la que las dos patas pagan lo mismo. CER con cupón "
           "(TX28, TX31): TIR real con todos los flujos que faltan (cupón semestral 30/360 y amortizaciones, capital "
           "ajustado al CER de la liquidación; fuentes/cupones_pesos.yaml). Tasas de referencia (BCRA y MAE): TEM = (1 + "
           "TNA × plazo / 365)^(30 / plazo) − 1. Poca liquidez (◦, punto hueco): menos de {min_ops} operaciones en la rueda "
           "(data912); su precio puede no reflejar el mercado. Con la rueda en curso no se marca.{faltan}")
NOTA_EN = ("{momento} (data912: last price of the peso line; T+1 settlement, on {liq}). Universe: the National "
           "Treasury securities listed by data912, classified by BYMA's official term sheet (name, issue and maturity "
           "dates). Fixed rate (LECAP, BONCAP): final payment = 100 × (1 + issue monthly rate)^(30/360 days / 30), "
           "issued at par under their Joint Resolutions; the issue monthly rate comes from the BYMA term sheet. CER "
           "(zero coupon): adjusted principal = 100 × CER 10 business days before settlement ({cer}) / CER 10 business "
           "days before issue (BCRA); the yield is real. Dollar linked (zero coupon): they pay USD 100 in pesos at the "
           "A3500 of the third business day before payment; the dollar yield uses the latest A3500 ({a3500}). For all: "
           "yield = (payment / price)^(365 / days) − 1, monthly rate = (payment / price)^(30 / days) − 1 and APR = "
           "(payment / price − 1) × 365 / days, using calendar days from settlement to payment (a maturity on a "
           "non-business day is paid the next business day). One convention across the monitor: effective annual yield "
           "ACT/365 (calendar days over 365), the same in every panel; Finanzas reports its auction yields (TIREA) in "
           "30/360. TAMAR (LETAMAR, BONTAM): payment = 100 × (1 + TAMAR TEM)^(30/360 days / 30), TAMAR TEM = [(1 + (TAMAR "
           "+ margin) / (365/32))^(365/32)]^(1/12) − 1 (issue Joint Resolutions), with the private-bank TAMAR averaged from "
           "10 business days before issue to 10 business days before maturity and the margin of the issue auction "
           "(fuentes/tamar_pesos.yaml). ASSUMPTION: the TAMAR not yet published stays at its latest value ({tamar}). Fixed "
           "rate/TAMAR dual (TTD26): the higher of both payments. CER/TAMAR duals (+3%): the higher of the CER-adjusted "
           "principal and the TAMAR leg; ASSUMPTION: CER is projected with the published CPI and then with the REM expected "
           "inflation ({rem}: months with a monthly forecast as is; the rest of each year at the monthly rate that matches "
           "its December-on-December forecast; after the last year, that year's rate), following the BCRA method (from "
           "the 15th of a month to the 15th of the next, CER grows with the previous month's CPI, interpolated daily). "
           "Breakeven: the constant monthly inflation at which both legs pay the same. CER with coupon (TX28, TX31): real "
           "yield with all remaining cash flows (semiannual 30/360 coupon and amortizations, principal adjusted to the "
           "settlement CER; fuentes/cupones_pesos.yaml). Reference rates (BCRA and MAE): monthly rate = (1 + APR × term / "
           "365)^(30 / term) − 1. Low liquidity (◦, hollow dot): fewer than {min_ops} trades in the session (data912); its "
           "price may not reflect the market. Not marked while the market is open.{faltan}")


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
    t = panel.get("tamar_ultimo")
    tam = f"{_num(t, 2, False)}% TNA del {_f(panel['tamar_fecha'])}" if t else "s/d"
    tam_en = f"{_num(t, 2, True)}% APR as of {_f(panel['tamar_fecha'])}" if t else "n/a"
    r = panel.get("rem_encuesta")
    rem = f"encuesta del {_f(r)}" if r else "REM no disponible en esta corrida"
    rem_en = f"survey of {_f(r)}" if r else "REM not available in this run"
    nota = NOTA_ES.format(min_ops=MIN_OPERACIONES, momento=enc_es, liq=_f(panel["liquidacion"]), cer=cer, a3500=a, tamar=tam, rem=rem,
                          faltan=f" Afuera por no tener sus condiciones verificadas (NO VERIFICADO): {', '.join(faltan)}."
                          if faltan else "")
    nota_en = NOTA_EN.format(min_ops=MIN_OPERACIONES, momento=enc_en, liq=_f(panel["liquidacion"]), cer=cer_en, a3500=a_en, tamar=tam_en, rem=rem_en,
                             faltan=f" Left out because their terms are not verified: {', '.join(faltan)}." if faltan else "")
    hay = [c for c in CLASES_PANEL if any(x["clase"] == c for x in panel["filas"])]
    nombres = {"tasa_fija": ("Tasa fija", "Fixed rate"), "cer": ("CER", "CER"), "cer_cupon": ("CER con cupón", "CER with coupon"),
               "tamar": ("TAMAR", "TAMAR"), "dual": ("Duales", "Duals"), "dl": ("Dollar linked", "Dollar linked")}
    botones = "".join(f'<button type="button" data-cl="{c}"{i18n.attr_en(nombres[c][1])}{_on(k)}>{nombres[c][0]}</button>'
                      for k, c in enumerate(hay))
    datos = json.dumps(panel, ensure_ascii=False, default=float)
    return (CSS + '<div id="curva-pesos">'
            f'<h3 class="sub">{V.html_sello(panel["fecha"], enc_es, enc_en)}</h3>'
            f'<div class="cp-sel"><span{i18n.attr_en("Segment:")}>Segmento:</span>{botones}</div>'
            '<p class="cp-bajada"></p>'
            '<div class="cp-box"><canvas id="cp-curva"></canvas></div>'
            '<div class="tabla-scroll"><table class="tabla cp-t"></table></div>'
            f'<h3 class="sub"{i18n.attr_en("Reference rates")}>Tasas de referencia</h3>'
            '<div class="tabla-scroll"><table class="tabla cp-t cp-tasas"></table></div>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en))}>{escape(nota)}</p>{V.html_nota()}</div>'
            + V.incluir() + JS.replace("__PANEL__", datos))


def _on(k: int) -> str:
    return ' class="on"' if k == 0 else ""
