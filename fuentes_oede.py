"""
fuentes_oede.py
---------------
Remuneración promedio de los trabajadores registrados del sector privado POR RAMA DE ACTIVIDAD (CIIU), del
"Boletín de remuneraciones" del Observatorio de Empleo y Dinámica Empresarial (OEDE) de la Secretaría de Trabajo
(mejoras de Norberto, Bloque 2: qué salario paga cada sector exportador).

Página: https://www.argentina.gob.ar/trabajo/estadisticas/oede-estadisticas-nacionales, link "Evolución de las
remuneraciones de los trabajadores registrados (Serie mensual)" -> nacional_serie_remuneraciones_mensual_<n>.xlsx
(el sufijo cambia con cada publicación: se toma el link de la página, que hoy viene como "blank:#/sites/...").
Hojas usadas (verificadas el 21/12/2026, datos desde ene-1995): "C 7" (rama a 2 dígitos del CIIU), "C 8" (3
dígitos) y "C 9" (4 dígitos; los códigos van con sus ceros: "0111"), remuneración por TODO concepto en pesos corrientes (incluye el aguinaldo: junio y
diciembre saltan). Celdas "s.d" (secreto estadístico) quedan sin dato. La fila "Total" de la C 7 es el promedio
del sector privado registrado (código "TOTAL").

Controles (fallan ruidosamente, `OedeFormatoError`): encabezado con "Rama de actividad" y fechas, meses
consecutivos, y que la rama pedida exista con datos. Caché: data/_cache_oede_rem.csv (sólo las ramas pedidas
alguna vez) + data/_cache_oede_rem_meta.json (link del Excel); el Excel se baja sólo si cambió el link o falta
una rama. Si la página o el Excel fallan, se usa la caché con warning; sin caché, el error sube y el histórico
queda intacto.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent
URL_PAGINA = "https://www.argentina.gob.ar/trabajo/estadisticas/oede-estadisticas-nacionales"
BASE = "https://www.argentina.gob.ar"
CACHE_CSV = RAIZ / "data" / "_cache_oede_rem.csv"
CACHE_META = RAIZ / "data" / "_cache_oede_rem_meta.json"
HOJAS = {"C 7": 2, "C 8": 3, "C 9": 4}   # hoja -> dígitos del CIIU
PATRON_LINK = r'href="[^"]*?(/sites/default/files/nacional_serie_remuneraciones_mensual[^"#?\s]*\.xlsx)"'


class OedeFormatoError(ValueError):
    """El Excel o la página del OEDE no tienen el formato verificado."""


# Memo de la corrida: la página y el Excel se bajan una sola vez aunque se pidan varias ramas.
_MEMO: dict = {}


def link_excel(html: str) -> str:
    rutas = sorted(set(re.findall(PATRON_LINK, html, re.I)))
    if len(rutas) != 1:
        raise OedeFormatoError(f"se esperaba un link a la serie mensual de remuneraciones y hay {len(rutas)}: {rutas}")
    return BASE + rutas[0]


def _codigo(v, ancho: int) -> str | None:
    """Código CIIU con sus ceros: la C 9 trae 0111 como el número 111, que en la C 8 es otra rama (petróleo)."""
    if v is None:
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d+(\.0)?", s):
        s = s.split(".")[0].zfill(ancho)
    return s or None


def parsear_excel(contenido: bytes) -> dict[str, pd.Series]:
    """{código CIIU (o "TOTAL"): serie mensual en $ corrientes, índice = 1.º de cada mes}."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    out: dict[str, pd.Series] = {}
    for hoja, ancho in HOJAS.items():
        if hoja not in wb.sheetnames:
            raise OedeFormatoError(f"falta la hoja {hoja!r} (hojas: {wb.sheetnames})")
        filas = list(wb[hoja].iter_rows(values_only=True))
        enc = next((k for k, f in enumerate(filas[:15])
                    if any(isinstance(x, str) and x.strip().lower() == "rama de actividad" for x in f)), None)
        if enc is None:
            raise OedeFormatoError(f"{hoja}: no está el encabezado 'Rama de actividad'")
        cols = [(j, x) for j, x in enumerate(filas[enc]) if isinstance(x, (dt.datetime, dt.date))]
        if len(cols) < 24:
            raise OedeFormatoError(f"{hoja}: el encabezado tiene {len(cols)} meses")
        meses = pd.DatetimeIndex([pd.Timestamp(x.year, x.month, 1) for _, x in cols])
        esperado = pd.date_range(meses[0], periods=len(meses), freq="MS")
        if not meses.equals(esperado):
            raise OedeFormatoError(f"{hoja}: los meses del encabezado no son consecutivos")
        for f in filas[enc + 1:]:
            if not f or len(f) <= cols[-1][0]:
                continue
            cod, nombre = _codigo(f[0], ancho), f[1]
            if cod is None and isinstance(nombre, str) and nombre.strip().lower() == "total":
                cod = "TOTAL"
            if cod is None or cod in out:
                continue
            vals = [f[j] if isinstance(f[j], (int, float)) else None for j, _ in cols]
            s = pd.Series(vals, index=meses, dtype=float).dropna()
            if not s.empty:
                out[cod] = s
    if "TOTAL" not in out:
        raise OedeFormatoError("la hoja C 7 no tiene la fila 'Total'")
    return out


def _cargar_cache() -> tuple[dict, pd.DataFrame]:
    meta = {}
    if CACHE_META.exists():
        try:
            meta = json.loads(CACHE_META.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
    if CACHE_CSV.exists():
        try:
            return meta, pd.read_csv(CACHE_CSV, dtype={"ciiu": str}, parse_dates=["fecha"])
        except (ValueError, OSError):
            pass
    return meta, pd.DataFrame(columns=["ciiu", "fecha", "valor"])


def _guardar_cache(meta: dict, df: pd.DataFrame):
    CACHE_CSV.parent.mkdir(exist_ok=True)
    df.sort_values(["ciiu", "fecha"]).to_csv(CACHE_CSV, index=False)
    CACHE_META.write_text(json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _de_cache(cache: pd.DataFrame, ciiu: str) -> pd.DataFrame:
    g = cache[cache["ciiu"] == ciiu]
    return g[["fecha", "valor"]].sort_values("fecha").reset_index(drop=True)


def serie(ciiu: str, start_date: str | None = None) -> pd.DataFrame:
    """fecha | valor: remuneración promedio mensual de la rama `ciiu` ("TOTAL" = todo el sector privado)."""
    import fetchers
    ciiu = str(ciiu).strip()
    meta, cache = _cargar_cache()
    try:
        if "link" not in _MEMO:
            _MEMO["link"] = link_excel(fetchers._get(URL_PAGINA).content.decode("utf-8", errors="replace"))
        link = _MEMO["link"]
        if link == meta.get("link") and ciiu in set(cache["ciiu"]):
            df = _de_cache(cache, ciiu)
        else:
            if "ramas" not in _MEMO:
                _MEMO["ramas"] = parsear_excel(fetchers._get(link).content)
            ramas = _MEMO["ramas"]
            if ciiu not in ramas:
                raise OedeFormatoError(f"la rama CIIU {ciiu} no está en el Excel (o no tiene datos)")
            pedidas = (set(cache["ciiu"]) | {ciiu}) & set(ramas)
            nuevo = pd.concat([pd.DataFrame({"ciiu": c, "fecha": ramas[c].index, "valor": ramas[c].values})
                               for c in sorted(pedidas)], ignore_index=True)
            _guardar_cache({"link": link, "descargado": str(fetchers.hoy_ar())}, nuevo)
            cache = nuevo
            df = _de_cache(nuevo, ciiu)
    except Exception as e:
        if ciiu not in set(cache["ciiu"]):
            raise
        print(f"::warning title=Remuneraciones por rama (OEDE)::no se pudo actualizar ({type(e).__name__}: {e}); "
              f"se usa la caché del {meta.get('descargado')}")
        df = _de_cache(cache, ciiu)
    if start_date:
        df = df[df["fecha"] >= pd.to_datetime(start_date)]
    return df.reset_index(drop=True)
