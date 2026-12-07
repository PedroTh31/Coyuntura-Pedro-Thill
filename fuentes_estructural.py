"""
fuentes_estructural.py
----------------------
Series estructurales, anuales y de historia larga (Bloque 4 de la ronda Twitter, tema Estructural):

- ARKLEMS+LAND (Ariel Coremberg, Centro de Estudios de la Productividad, https://arklems.org): dos planillas que
  linkea la portada del sitio (el nombre del archivo cambia con cada actualización: se toma el link de la página).
    * "BASE ARKLEMS 1 PBI LARGO PLAZO": PBI per cápita y PBI a precios constantes de 2004 (Törnqvist) y PBI a
      precios corrientes, desde 1900.
    * "BASE ARKLEMS 2 FUENTES DEL CRECIMIENTO Y PRODUCTIVIDAD LARGO PLAZO": Y (producto a precios constantes de
      2004), K (capital), L (trabajo) y PTF (2004 = 100), desde 1950. La planilla no rotula la unidad de K y L: el
      monitor sólo los muestra como índices (rebasados al dibujar), nunca en una unidad que la fuente no declara.
- Penn World Table 11.0 (Feenstra, Inklaar y Timmer, Groningen Growth and Development Centre; Dataverse,
  doi:10.34894/FABVLR, licencia CC-BY 4.0): archivo pwt110.xlsx, hoja "Data", filas de Argentina (1950-2023).
  Una versión nueva de la PWT sale con otro DOI: hay que cambiar `PWT_DOI`/`PWT_ARCHIVO` a mano (y revisar
  las bases de las variables, que se validan contra la hoja "Legend").

Controles (fallan con EstructuralError, nunca devuelven una serie vacía en silencio): encabezados esperados en
cada planilla, años enteros consecutivos, sin valores no numéricos en los años con dato, y en la PWT la
definición de cada variable usada tiene que ser la esperada (la base de la PTF, "2021=1", cambia entre
versiones).

Caché: data/_cache_estructural_<fuente>.csv + _meta.json, renovada una vez por semana (las fuentes se
actualizan una vez por año). Si la descarga falla y hay caché, se usa con un ::warning; si no hay, error.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pandas as pd
import requests

import fetchers

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
FRESCURA_DIAS = 7

ARKLEMS_HOME = "https://arklems.org/"
PWT_DOI = "doi:10.34894/FABVLR"
PWT_ARCHIVO = "pwt110.xlsx"
PWT_API = "https://dataverse.nl/api/datasets/:persistentId/?persistentId=" + PWT_DOI
PWT_DESCARGA = "https://dataverse.nl/api/access/datafile/{id}"

# Definiciones de la hoja "Legend" de la PWT 11.0 para las variables que usa el monitor.
PWT_VARIABLES = {
    "rtfpna": "TFP at constant national prices (2021=1)",
    "ctfp": "TFP level at current PPPs (USA=1)",
    "hc": "Human capital index, based on years of schooling and returns to education",
    "rgdpo": "Output-side real GDP at chained PPPs (in mil. 2021US$)",
    "pop": "Population (in millions)",
}
ARKLEMS1_COLUMNAS = {"pbi_pc": "PBI per capita", "pbi_corriente": "PBI \na precios corrientes",
                     "pbi_constante": "PBI \na p constantes"}
ARKLEMS2_COLUMNAS = ("Y", "K", "L", "PTF")


class EstructuralError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------
# Parsers (sin red)
# ---------------------------------------------------------------------------------------------
def links_arklems(html: str) -> dict:
    """{1: url de la base 1, 2: url de la base 2} desde la portada de arklems.org (el más nuevo si hay varios)."""
    out = {}
    for n in (1, 2):
        urls = sorted(set(re.findall(rf'href="(https?://[^"]*/basearklems{n}[^"/]*\.xlsx)"', html)))
        if not urls:
            raise EstructuralError(f"ARKLEMS: la portada no linkea la base {n} (basearklems{n}*.xlsx)")
        out[n] = urls[-1]   # .../uploads/AAAA/MM/...: el orden alfabético es el cronológico
    return out


def _filas(contenido: bytes) -> list[tuple]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    return [tuple(r) for r in wb.worksheets[0].iter_rows(values_only=True)]


def _anios(filas: list[tuple], ncols: int, nombre: str) -> pd.DataFrame:
    datos = [r[:ncols] for r in filas if isinstance(r[0], (int, float)) and 1800 <= r[0] <= 2100]
    if not datos:
        raise EstructuralError(f"{nombre}: no hay filas con año en la primera columna")
    df = pd.DataFrame(datos)
    anios = df[0].astype(int)
    if (anios.diff().dropna() != 1).any():
        raise EstructuralError(f"{nombre}: los años no son consecutivos")
    for c in df.columns[1:]:
        if df[c].map(lambda v: v is not None and not isinstance(v, (int, float))).any():
            raise EstructuralError(f"{nombre}: valores no numéricos en la columna {c}")
    df[0] = anios
    return df


def parse_arklems1(contenido: bytes) -> pd.DataFrame:
    filas = _filas(contenido)
    enc = [str(x or "") for x in filas[0]]
    if "BASE ARKLEMS 1 PBI LARGO PLAZO" not in " ".join(enc):
        raise EstructuralError("ARKLEMS base 1: no está el título 'BASE ARKLEMS 1 PBI LARGO PLAZO'")
    cols = {}
    for campo, prefijo in ARKLEMS1_COLUMNAS.items():
        j = [i for i, t in enumerate(enc) if t.startswith(prefijo)]
        if len(j) != 1:
            raise EstructuralError(f"ARKLEMS base 1: encabezado '{prefijo!r}' no encontrado (o repetido)")
        cols[campo] = j[0]
    if "precios de 2004" not in str(filas[1][cols["pbi_constante"]]):
        raise EstructuralError("ARKLEMS base 1: el PBI constante ya no está a precios de 2004")
    df = _anios(filas, max(cols.values()) + 1, "ARKLEMS base 1")
    return pd.DataFrame({"anio": df[0], **{c: pd.to_numeric(df[j]) for c, j in cols.items()}})


def parse_arklems2(contenido: bytes) -> pd.DataFrame:
    filas = _filas(contenido)
    if "BASE ARKLEMS 2" not in " ".join(str(x or "") for x in filas[0]):
        raise EstructuralError("ARKLEMS base 2: no está el título 'BASE ARKLEMS 2'")
    enc = [str(x or "").strip() for x in filas[2]]
    if enc[1:5] != list(ARKLEMS2_COLUMNAS):
        raise EstructuralError(f"ARKLEMS base 2: encabezados {enc[1:5]} (se esperaban Y, K, L, PTF)")
    if str(filas[3][4] or "").strip() != "2004=100" or "2004" not in str(filas[3][1] or ""):
        raise EstructuralError("ARKLEMS base 2: la PTF ya no es 2004=100 o Y ya no está a precios de 2004")
    df = _anios(filas, 5, "ARKLEMS base 2")
    return pd.DataFrame({"anio": df[0], **{c: pd.to_numeric(df[i + 1]) for i, c in enumerate(ARKLEMS2_COLUMNAS)}})


def parse_pwt(contenido: bytes, pais: str = "ARG") -> pd.DataFrame:
    x = pd.ExcelFile(io.BytesIO(contenido))
    leyenda = x.parse("Legend")
    defs = dict(zip(leyenda.iloc[:, 0].astype(str).str.strip(), leyenda.iloc[:, 1].astype(str)))
    for v, esperado in PWT_VARIABLES.items():
        if not defs.get(v, "").startswith(esperado):
            raise EstructuralError(f"PWT: la variable {v} cambió de definición: {defs.get(v)!r} (se esperaba {esperado!r})")
    datos = x.parse("Data")
    a = datos[datos["countrycode"] == pais].sort_values("year")
    if a.empty:
        raise EstructuralError(f"PWT: no hay filas de {pais}")
    if (a["year"].diff().dropna() != 1).any():
        raise EstructuralError("PWT: los años no son consecutivos")
    return a[["year", *PWT_VARIABLES]].rename(columns={"year": "anio"}).reset_index(drop=True)


# ---------------------------------------------------------------------------------------------
# Descarga con caché semanal
# ---------------------------------------------------------------------------------------------
def _get(url: str) -> requests.Response:
    r = requests.get(url, headers=fetchers.HEADERS, timeout=120)
    r.raise_for_status()
    return r


def _bajar_arklems() -> tuple[pd.DataFrame, dict]:
    links = links_arklems(_get(ARKLEMS_HOME).text)
    b1 = parse_arklems1(_get(links[1]).content)
    b2 = parse_arklems2(_get(links[2]).content)
    return b1.merge(b2, on="anio", how="outer").sort_values("anio"), {"urls": [links[1], links[2]]}


def _bajar_pwt() -> tuple[pd.DataFrame, dict]:
    archivos = _get(PWT_API).json()["data"]["latestVersion"]["files"]
    ids = [f["dataFile"]["id"] for f in archivos if f["dataFile"]["filename"] == PWT_ARCHIVO]
    if len(ids) != 1:
        raise EstructuralError(f"PWT: el dataset {PWT_DOI} no tiene un único {PWT_ARCHIVO}")
    url = PWT_DESCARGA.format(id=ids[0])
    return parse_pwt(_get(url).content), {"urls": [url]}


def tabla(fuente: str, hoy: pd.Timestamp | None = None) -> pd.DataFrame:
    """Tabla anual (columna `anio` + variables) de `arklems` o `pwt`, con caché semanal."""
    bajar = {"arklems": _bajar_arklems, "pwt": _bajar_pwt}[fuente]
    cache, meta_p = DATA / f"_cache_estructural_{fuente}.csv", DATA / f"_cache_estructural_{fuente}_meta.json"
    hoy = hoy or pd.Timestamp(fetchers.hoy_ar())
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    if cache.exists() and meta.get("descarga") and (hoy - pd.Timestamp(meta["descarga"])).days < FRESCURA_DIAS:
        return pd.read_csv(cache)
    try:
        df, info = bajar()
    except Exception as e:   # noqa: BLE001 -- cualquier falla de red o de formato: caché si hay
        if cache.exists():
            print(f"::warning title=Estructural ({fuente})::no se pudo actualizar ({type(e).__name__}: {e}); "
                  f"se usa la caché del {meta.get('descarga')}")
            return pd.read_csv(cache)
        raise
    DATA.mkdir(exist_ok=True)
    df.to_csv(cache, index=False)
    meta_p.write_text(json.dumps({"descarga": hoy.date().isoformat(), **info}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    return df


def serie(fuente: str, campo: str) -> pd.DataFrame:
    """fecha (1 de enero de cada año) | valor, toda la historia (no se recorta con start_date: es de largo plazo)."""
    t = tabla(fuente)
    if campo not in t.columns:
        raise EstructuralError(f"{fuente}: no existe el campo {campo!r} (hay: {', '.join(c for c in t.columns if c != 'anio')})")
    s = t[["anio", campo]].dropna()
    return pd.DataFrame({"fecha": pd.to_datetime(s["anio"].astype(int).astype(str) + "-01-01"),
                         "valor": s[campo].astype(float)}).reset_index(drop=True)
