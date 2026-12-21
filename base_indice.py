"""Base común de los índices (mejoras de Norberto, Bloque 1.1): toda serie en índice se dibuja con
dic-2023 = 100 (inicio del gobierno actual), en vez de la base de la fuente (2004, dic-2016, 2017, ...).

Se rebasa SÓLO al dibujar (copia del histórico de la página, igual que `dashboard.rebase_vista`): el histórico
guardado, los CSV de /descargas/ y el diccionario conservan la base de la fuente. Una serie entra si su `unidad`
empieza con "índice" y no tiene `base_propia: true` en el yaml (coeficientes legales como el CER o el ICL, índices
de opinión como el de confianza del consumidor y las series de largo plazo de ARKLEMS/PWT, con base en su
primer año para contar el largo plazo).
La base es el promedio de la serie en el período que contiene dic-2023 según su frecuencia (diciembre para las
diarias y mensuales, el 4.º trimestre, el 2.º semestre o el año 2023). Una serie sin dato en ese período no se
rebasa y queda listada (`sin_base`) para avisar.
"""
from __future__ import annotations

import pandas as pd

import titulares

BASE = pd.Timestamp("2023-12-01")
ROTULO = "dic-2023 = 100"
UNIDAD = f"índice {ROTULO}"
NOTA_ES = ("Índice rebasado por el monitor a dic-2023 = 100 (inicio del gobierno actual) para comparar todas las "
           "series desde el mismo punto; los datos descargables conservan la base de la fuente.")
NOTA_EN = ("Index rebased by the monitor to Dec-2023 = 100 (start of the current administration) so that every series "
           "is compared from the same point; downloadable data keep the source's base.")

_VENTANA = {   # frecuencia -> inicio del período que contiene dic-2023
    "diaria": "2023-12-01", "mensual": "2023-12-01", "trimestral": "2023-10-01",
    "semestral": "2023-07-01", "anual": "2023-01-01",
}
_VISTAS_CON_SERIES = ("overlay", "incidencia_stack")


def es_indice(ind: dict) -> bool:
    return (str(ind.get("unidad", "")).strip().lower().startswith("índice")
            and not ind.get("base_propia") and not ind.get("rebase_vista"))


def base_de(fechas: pd.Series, valores: pd.Series) -> float | None:
    """Promedio de la serie en el período (según su frecuencia) que contiene dic-2023; None si no hay dato."""
    idx = pd.DatetimeIndex(pd.to_datetime(fechas)).sort_values()
    freq = titulares.frecuencia(idx) if len(idx) >= 2 else "mensual"
    desde = pd.Timestamp(_VENTANA.get(freq, "2023-12-01"))
    f = pd.to_datetime(fechas)
    m = (f >= desde) & (f <= pd.Timestamp("2023-12-31")) & valores.notna()
    if not m.any():
        return None
    b = float(valores[m].mean())
    return b if b else None


def rebasar(historico: pd.DataFrame, indicadores: list[dict]) -> tuple[pd.DataFrame, list[dict], list[str]]:
    """(histórico rebasado, copia de los indicadores con la unidad nueva, nombres sin dato en dic-2023).
    Una vista (overlay de índices, combo con un eje en índice) toma la unidad nueva si TODAS sus series en índice
    se rebasaron."""
    por_nombre = {i["nombre"]: i for i in indicadores}
    datos = [i for i in indicadores if not i.get("vista") and es_indice(i)]
    if not datos:
        return historico, indicadores, []
    h = historico.copy()
    rebasadas, sin_base = set(), []
    for ind in datos:
        filas = h["indicador"] == ind["nombre"]
        if not filas.any():
            continue
        b = base_de(h.loc[filas, "fecha"], h.loc[filas, "valor"])
        if b is None:
            sin_base.append(ind["nombre"])
            continue
        h.loc[filas, "valor"] = h.loc[filas, "valor"] / b * 100
        rebasadas.add(ind["nombre"])

    def ok(nombres):
        idx = [n for n in nombres if n and es_indice(por_nombre.get(n, {}))]
        return bool(idx) and all(n in rebasadas for n in idx)

    out = []
    for ind in indicadores:
        nuevo = ind
        if ind["nombre"] in rebasadas:
            nuevo = dict(ind, unidad=UNIDAD, base_comun=True)
        elif ind.get("rebase_vista") and not ind.get("base_propia"):   # dashboard.rebase_vista usa la misma base
            nuevo = dict(ind, unidad=UNIDAD, base_comun=True)
        elif ind.get("vista") in _VISTAS_CON_SERIES and es_indice(ind) and ok(ind.get("series", [])):
            resto = ind["unidad"].split("/", 1)[1].strip() if "/" in ind["unidad"] else ""
            nuevo = dict(ind, unidad=f"{UNIDAD} / {resto}" if resto else UNIDAD, base_comun=True)
        elif ind.get("vista"):
            cambios = {}
            for campo, serie in (("unidad_izq", ind.get("linea_izq")), ("unidad_der", ind.get("linea_der")),
                                 ("unidad_linea", ind.get("linea"))):
                if str(ind.get(campo, "")).lower().startswith("índice") and ok([serie]):
                    cambios[campo] = UNIDAD
            if cambios:
                if str(ind.get("unidad", "")).lower().startswith("índice"):
                    cambios["unidad"] = UNIDAD
                nuevo = dict(ind, **cambios, base_comun=True)
        out.append(nuevo)
    return h, out, sin_base
