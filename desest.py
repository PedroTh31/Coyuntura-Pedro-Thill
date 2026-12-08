"""
desest.py
---------
Desestacionalización propia del monitor (Bloque 5 de la ronda Twitter, método elegido por Pedro el 07/12/2026):
STL robusto (Cleveland et al., 1990; statsmodels.tsa.seasonal.STL) sobre el logaritmo de la serie mensual.

- Sólo series mensuales con todos los valores > 0 y al menos `MIN_ANIOS` años completos de historia.
- log(y) = tendencia + estacional + resto; desestacionalizada = exp(log(y) − estacional). Multiplicativo: la
  amplitud estacional escala con el nivel (como en las series de actividad del INDEC).
- `robust=True`: los atípicos (abr-2020) pesan menos al estimar el patrón estacional.
- No corrige por días hábiles, feriados móviles ni Semana Santa (STL no lo hace): diferencia conocida con X-13
  del INDEC, va en la nota. Los últimos meses se revisan cuando entra un dato nuevo (como cualquier filtro).
- Se rotula siempre "(desest. propia)": nunca se presenta como la serie oficial.

Parámetros elegidos por validación contra las desestacionalizadas OFICIALES del INDEC (IPI manufacturero e IPI
minero, ISAC, supermercados, autoservicios mayoristas y centros de compras): ver `validar()` y
docs_internos/DESEST_VALIDACION.md.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

PERIODO = 12
VENTANA_ESTACIONAL = 13      # largo (impar) del suavizado estacional; ver la validación
MIN_ANIOS = 5
ROTULO = "desest. propia"


def aplicable(serie: pd.Series) -> bool:
    """Serie mensual (índice de fechas), positiva y con historia suficiente."""
    s = serie.dropna()
    if len(s) < MIN_ANIOS * PERIODO or (s <= 0).any():
        return False
    idx = pd.DatetimeIndex(s.index)
    meses = idx.to_period("M")
    return meses.is_unique and len(pd.period_range(meses.min(), meses.max(), freq="M")) == len(meses)


def desestacionalizar(serie: pd.Series, ventana: int = VENTANA_ESTACIONAL) -> pd.Series:
    """Serie mensual (índice de fechas, sin huecos) -> desestacionalizada con STL robusto sobre el log.
    ValueError si no es aplicable (nunca devuelve una serie a medias)."""
    from statsmodels.tsa.seasonal import STL

    s = serie.dropna().sort_index()
    if not aplicable(s):
        raise ValueError("desest: la serie no es mensual completa, positiva y de al menos "
                         f"{MIN_ANIOS} años")
    res = STL(np.log(s.to_numpy(dtype=float)), period=PERIODO, seasonal=ventana, robust=True).fit()
    return pd.Series(np.exp(np.log(s.to_numpy(dtype=float)) - res.seasonal), index=s.index, name=s.name)


def variacion_mensual(sa: pd.Series) -> pd.Series:
    return (sa / sa.shift(1) - 1) * 100


def validar(original: pd.Series, oficial: pd.Series, ventana: int = VENTANA_ESTACIONAL,
            ultimos: int = 36) -> dict:
    """Compara la desestacionalización propia con la oficial en los últimos `ultimos` meses: correlación y
    diferencia absoluta media de las variaciones mensuales, coincidencia de signo y diferencia de nivel."""
    propia = desestacionalizar(original, ventana)
    comun = propia.index.intersection(oficial.dropna().index)
    vp, vo = variacion_mensual(propia).reindex(comun), variacion_mensual(oficial).reindex(comun)
    ok = vp.notna() & vo.notna()
    vp, vo = vp[ok].tail(ultimos), vo[ok].tail(ultimos)
    nivel = (propia.reindex(vp.index) / oficial.reindex(vp.index) - 1) * 100
    return {"meses": len(vp), "corr_mm": round(float(vp.corr(vo)), 3),
            "dif_abs_media_pp": round(float((vp - vo).abs().mean()), 2),
            "signo_coincide_pct": round(float(((vp > 0) == (vo > 0)).mean() * 100), 1),
            "dif_nivel_pct_max": round(float(nivel.abs().max()), 2)}
