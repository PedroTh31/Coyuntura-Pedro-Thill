"""Líneas de gobierno en los gráficos (ronda post-Twitter, Bloque 6.1, decisiones de Pedro del 08/12/2026).

`gobiernos.yaml` = un cambio de presidente por línea (fecha oficial de asunción, rótulo ES/EN, fuente). Las cards con
`gobiernos: true` en indicadores.yaml llevan, en su página de serie, el botón "Gobiernos" (apagado de entrada; el
navegador recuerda la elección): líneas grises punteadas, iguales para todos, con el rótulo arriba (plugin
`lineasGobierno` de dashboard.py). Sólo se dibujan las que caen dentro del rango visible.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

RUTA = Path(__file__).resolve().parent / "gobiernos.yaml"

NOTA_ES = ("Líneas de gobierno: fecha de asunción de cada presidente según su página oficial en Casa Rosada; en los "
           "gobiernos de facto, la fecha del derrocamiento del presidente anterior, con todos los presidentes de facto del "
           "período. Sin línea propia: las reelecciones (Perón en 1952, Menem en 1995, Fernández de Kirchner en 2011) y "
           "los interinos de períodos constitucionales (Lastiri, del 13/07 al 12/10/1973; Puerta, Rodríguez Saá y Camaño, "
           "del 21/12/2001 al 01/01/2002).")
NOTA_EN = ("Government lines: each president's inauguration date according to their official page at Casa Rosada; for de "
           "facto governments, the date the previous president was overthrown, listing all de facto presidents of the "
           "period. No line of their own: re-elections (Perón in 1952, Menem in 1995, Fernández de Kirchner in 2011) and "
           "interim presidents in constitutional periods (Lastiri, 13/07 to 12/10/1973; Puerta, Rodríguez Saá and Camaño, "
           "21/12/2001 to 01/01/2002).")


@lru_cache(maxsize=1)
def cargar(ruta: Path = RUTA) -> tuple[dict, ...]:
    with open(ruta, encoding="utf-8") as f:
        filas = yaml.safe_load(f)["gobiernos"]
    fechas = [str(g["fecha"]) for g in filas]
    if fechas != sorted(fechas) or len(set(fechas)) != len(fechas):
        raise ValueError("gobiernos.yaml: las fechas tienen que estar ordenadas y sin repetir")
    return tuple(filas)


CORTO_DE_FACTO = ("Gob. de facto", "De facto gov.")


def para_js() -> list[dict]:
    """[{fecha, es, en, corto, corto_en}] para el plugin del navegador. Los rótulos van horizontales (mejoras de
    Norberto, Bloque 1.3): en el gráfico, los gobiernos de facto van con la forma corta; la lista, en la nota."""
    out = []
    for g in cargar():
        d = {"fecha": str(g["fecha"]), "es": g["es"], "en": g["en"]}
        if g.get("de_facto"):
            d["corto"], d["corto_en"] = CORTO_DE_FACTO
        out.append(d)
    return out
