"""
transformaciones.py
-------------------
Botones de transformación de la página de cada serie (Bloque 5 de la ronda Twitter): "Ver: Nivel · m/m · i.a. ·
Acum. año · t/t · Media móvil 3m · Desest. propia · m/m desest. · 3m/3m desest. · Real". Sólo los que tienen
sentido para cada serie (`opciones`):

- Series que ya son una variación, una tasa o un spread (unidad con %, pp o puntos básicos): sólo la media móvil
  de 3 meses (mensuales). Nunca la variación de una variación.
- Mensuales en niveles: m/m, i.a. y acumulado en el año (sólo si todos los valores son > 0), media móvil 3m, y la
  desestacionalización propia (desest.py, STL) sólo en las cards de UNA serie que no son ya desestacionalizadas.
  Donde el INDEC publica la desestacionalizada, la card ya la dibuja: el monitor no le suma la propia.
- Trimestrales en niveles: t/t, i.a., acumulado en el año. Anuales: variación anual.
- Diarias y semestrales: ninguno (el selector no aparece).
- Real: sólo series marcadas `nominal_pesos: true` (pesos corrientes), mensuales o trimestrales, deflactadas por el
  IPC nivel general a pesos del último mes con IPC publicado (trimestrales: IPC promedio del trimestre).

Funciones puras: entran Series de pandas (índice de fechas), salen Series con el mismo índice (NaN donde no se
puede calcular: nunca se completa un dato que falta). acumulado en el año = suma de los meses (o trimestres)
del año hasta el período contra los mismos del año anterior; con todos presentes, igual al cociente de promedios.
"""
from __future__ import annotations

import pandas as pd

import desest

ROTULOS = {"nivel": "Nivel", "mm": "m/m", "tt": "t/t", "ia": "i.a.", "anual": "var. anual", "acum": "Acum. año",
           "mm3": "Media móvil 3m", "desest": "Desest. propia", "mm_desest": "m/m desest.",
           "t3_desest": "3m/3m desest.", "real": "Real"}
UNIDAD = {"mm": "% m/m", "tt": "% t/t", "ia": "% i.a.", "anual": "% anual", "acum": "% i.a. acumulado en el año",
          "mm_desest": "% m/m desest.", "t3_desest": "% 3m/3m desest."}
NOTAS = {
    "desest": "Desestacionalización propia del monitor (STL robusto sobre el logaritmo, Cleveland et al., 1990): no corrige por días hábiles, feriados ni Semana Santa, y los últimos meses se revisan con cada dato nuevo. No es la serie oficial.",
    "real": "En pesos constantes del último mes con IPC publicado: deflactada por el IPC nivel general del INDEC (trimestrales: IPC promedio del trimestre).",
    "acum": "Acumulado en el año: suma de los períodos del año hasta el último dato contra los mismos períodos del año anterior.",
}
NOTAS["mm_desest"] = NOTAS["t3_desest"] = NOTAS["desest"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
FREQ_PERIODO = {"mensual": "M", "trimestral": "Q", "anual": "Y"}


def es_variacion(unidad: str) -> bool:
    u = (unidad or "").lower()
    return "%" in u or "pp" in u or "p.p." in u or "puntos básicos" in u or u.strip() in ("pb", "p.b.")


def _por_periodo(s: pd.Series, freq: str) -> pd.Series:
    s = s.dropna().sort_index()
    p = pd.DatetimeIndex(s.index).to_period(FREQ_PERIODO[freq])
    return pd.Series(s.to_numpy(dtype=float), index=p)[~p.duplicated(keep="last")]


def _volver(v: pd.Series, s: pd.Series, freq: str) -> pd.Series:
    """Del índice por período al índice de fechas original de `s`."""
    p = pd.DatetimeIndex(s.index).to_period(FREQ_PERIODO[freq])
    return pd.Series(v.reindex(p).to_numpy(), index=s.index)


def _var(v: pd.Series, k: int) -> pd.Series:
    prev = v.reindex(v.index - k)
    return pd.Series((v.to_numpy() / prev.to_numpy() - 1) * 100, index=v.index)


def variacion(s: pd.Series, freq: str, k: int) -> pd.Series:
    """Variación % contra k períodos antes (el período exacto: sin dato, NaN)."""
    return _volver(_var(_por_periodo(s, freq), k), s, freq)


def acumulado_anio(s: pd.Series, freq: str) -> pd.Series:
    v = _por_periodo(s, freq)
    out = {}
    for p in v.index:
        actual = [x for x in v.index if x.year == p.year and x <= p]
        n = p.month if freq == "mensual" else p.quarter
        if len(actual) != n:
            continue
        previos = [x - (12 if freq == "mensual" else 4) for x in actual]
        if not all(x in v.index for x in previos):
            continue
        out[p] = (v[actual].sum() / v[previos].sum() - 1) * 100
    return _volver(pd.Series(out, dtype=float), s, freq)


def media_movil(s: pd.Series, freq: str, n: int = 3) -> pd.Series:
    v = _por_periodo(s, freq)
    completos = v.reindex(pd.period_range(v.index.min(), v.index.max(), freq=v.index.freq))
    return _volver(completos.rolling(n, min_periods=n).mean(), s, freq)


def desestacionalizada(s: pd.Series) -> pd.Series:
    v = _por_periodo(s, "mensual")
    sa = desest.desestacionalizar(pd.Series(v.to_numpy(), index=v.index.to_timestamp()))
    return _volver(pd.Series(sa.to_numpy(), index=v.index), s, "mensual")


def tres_meses(sa: pd.Series) -> pd.Series:
    """Promedio de los últimos 3 meses contra los 3 anteriores, en %."""
    v = _por_periodo(sa, "mensual")
    v = v.reindex(pd.period_range(v.index.min(), v.index.max(), freq="M"))
    prom = v.rolling(3, min_periods=3).mean()
    return _volver((prom / prom.shift(3) - 1) * 100, sa, "mensual")


def real(s: pd.Series, freq: str, ipc: pd.Series) -> tuple[pd.Series, str]:
    """Pesos constantes del último mes con IPC: s × IPC(base) / IPC(t) (trimestrales: IPC promedio del trimestre,
    sólo trimestres con los 3 meses). Devuelve la serie y el mes base ("oct-26")."""
    im = _por_periodo(ipc, "mensual")
    base = im.index.max()
    deflactor = im
    if freq == "trimestral":
        g = im.groupby(im.index.asfreq("Q")).agg(["mean", "count"])
        deflactor = g.loc[g["count"] == 3, "mean"]
    v = _por_periodo(s, freq)
    r = v * im[base] / deflactor.reindex(v.index)
    return _volver(r, s, freq), f"{MESES[base.month - 1]}-{base.year % 100:02d}"


def opciones(cfg: dict, unidad: str, freq: str, series: list[pd.Series], hay_ipc: bool) -> list[str]:
    if freq not in ("mensual", "trimestral", "anual") or not series:
        return []
    if es_variacion(unidad):
        return ["mm3"] if freq == "mensual" else []
    positivas = all(len(s.dropna()) and (s.dropna() > 0).all() for s in series)
    out = []
    if freq == "mensual":
        if positivas:
            out += ["mm", "ia", "acum"]
        out.append("mm3")
        nombre = cfg.get("nombre", "").lower()
        if (len(series) == 1 and positivas and "desestacionaliz" not in nombre and cfg.get("desest", True)
                and desest.aplicable(_por_periodo(series[0], "mensual").pipe(lambda v: pd.Series(
                    v.to_numpy(), index=v.index.to_timestamp())))):
            out += ["desest", "mm_desest", "t3_desest"]
    elif freq == "trimestral" and positivas:
        out += ["tt", "ia", "acum"]
    elif freq == "anual" and positivas:
        out.append("anual")
    if cfg.get("nominal_pesos") and hay_ipc and freq in ("mensual", "trimestral"):
        out.append("real")
    if cfg.get("transformaciones") is not None:   # lista del yaml: sólo esas (ej. un índice de opinión, sin "acumulado")
        out = [k for k in out if k in cfg["transformaciones"]]
    return out


def calcular(clave: str, s: pd.Series, freq: str, unidad: str, ipc: pd.Series | None = None) -> tuple[pd.Series, str]:
    """(serie transformada, unidad) para una clave de `opciones`."""
    if clave == "mm":
        return variacion(s, freq, 1), UNIDAD["mm"]
    if clave == "tt":
        return variacion(s, freq, 1), UNIDAD["tt"]
    if clave == "ia":
        return variacion(s, freq, 12 if freq == "mensual" else 4), UNIDAD["ia"]
    if clave == "anual":
        return variacion(s, freq, 1), UNIDAD["anual"]
    if clave == "acum":
        return acumulado_anio(s, freq), UNIDAD["acum"]
    if clave == "mm3":
        return media_movil(s, freq), unidad
    if clave == "desest":
        return desestacionalizada(s), f"{unidad} ({desest.ROTULO})"
    if clave == "mm_desest":
        return variacion(desestacionalizada(s), freq, 1), UNIDAD["mm_desest"]
    if clave == "t3_desest":
        return tres_meses(desestacionalizada(s)), UNIDAD["t3_desest"]
    if clave == "real":
        r, base = real(s, freq, ipc)
        return r, f"{unidad} de {base}"
    raise ValueError(f"transformación desconocida: {clave}")
