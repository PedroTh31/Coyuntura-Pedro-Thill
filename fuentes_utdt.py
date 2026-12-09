"""
fuentes_utdt.py
---------------
Índice de Confianza en el Gobierno (ICG) de la Escuela de Gobierno de la Universidad Torcuato Di Tella (ronda
post-Twitter, Bloque 10, decisiones de Pedro del 08/12/2026), directo de la UTDT:

- Página "Descarga de datos" del ICG (PAGINA_DATOS): dos links cuyo nombre de archivo cambia con cada publicación
  (se toman de la página, por el texto del link):
    * "Evolución Mensual del ICG, 2001 - Presente (Excel)": el ÍNDICE GENERAL mensual desde nov-2001, en dos hojas
      (2001-2022 y desde 2023), fila "ICG" bajo la fila de fechas. Es la serie oficial del monitor.
    * "Microdatos Encuestas Mensuales ICG, 2001 - Presente (Stata)": una fila por encuestado, con los 5 componentes
      ya en la escala 0-5 (eval_gob_rec, benef_gob_rec, adm_gp_rec, cor_gob_rec, resol_prob_rec), la ola de la
      encuesta y el ponderador de la UTDT (ponderacion_UTDT).
- Los COMPONENTES no se publican como serie: el monitor los calcula como el promedio ponderado (ponderacion_UTDT)
  de cada ola. Verificado el 08/12/2026: reproduce exacto los 5 componentes del informe de nov-2026 (1,69 / 1,60 /
  2,08 / 2,41 / 2,40) y el índice general del Excel en 291 de 301 meses (en los otros 10, hasta 0,05 puntos: el
  Excel es el que manda para el índice general). Cada ola es un mes: la k-ésima ola (ordenadas por número) es el
  k-ésimo mes del Excel (por eso tiene que haber tantas olas como meses; si no, falla).

Controles (fallan con UtdtError, nunca una serie vacía en silencio): los dos links en la página, meses consecutivos
desde nov-2001 en el Excel, valores entre 0 y 5, olas = meses, y el índice general de los microdatos del último mes
a menos de 0,02 del Excel.

Caché: data/_cache_utdt_icg.csv (fecha + icg + 5 componentes) + _meta.json con los links. En cada corrida se baja
la página (liviana); el Excel y los microdatos (~25 MB), sólo si cambió algún link. Si algo falla y hay caché, se usa
con un ::warning; si no hay, error.
"""
from __future__ import annotations

import html as _html
import io
import json
import re
from pathlib import Path
from urllib.parse import urljoin

import numpy as np
import pandas as pd
import requests

import fetchers

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
PAGINA_DATOS = "https://www.utdt.edu/listado_contenidos.php?id_item_menu=28756"
PAGINA_ICG = "https://www.utdt.edu/ver_contenido.php?id_contenido=1439&id_item_menu=2964"
CACHE = DATA / "_cache_utdt_icg.csv"
CACHE_META = DATA / "_cache_utdt_icg_meta.json"

# campo del yaml -> variable de los microdatos (nombres del informe mensual de la UTDT)
COMPONENTES = {"evaluacion": "eval_gob_rec", "interes": "benef_gob_rec", "eficiencia": "adm_gp_rec",
               "honestidad": "cor_gob_rec", "capacidad": "resol_prob_rec"}
PONDERADOR = "ponderacion_UTDT"
MESES_ABR = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "sept": 9,
             "oct": 10, "nov": 11, "dic": 12}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


class UtdtError(Exception):
    pass


def _texto(contenido: bytes) -> str:
    try:
        return contenido.decode("utf-8")
    except UnicodeDecodeError:
        return contenido.decode("latin-1")


def links_datos(html: str, base: str = PAGINA_DATOS) -> dict:
    """{"excel": url, "microdatos": url} de la página de descarga (por el texto de cada link)."""
    out = {}
    for m in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        txt = re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
        if re.search(r"Evoluci.n Mensual del ICG", txt, re.I) and re.search(r"\.xlsx?$", m.group(1), re.I):
            out.setdefault("excel", urljoin(base, m.group(1)))
        elif re.search(r"Microdatos Encuestas Mensuales ICG", txt, re.I) and m.group(1).lower().endswith(".dta"):
            out.setdefault("microdatos", urljoin(base, m.group(1)))
    falta = {"excel", "microdatos"} - set(out)
    if falta:
        raise UtdtError(f"UTDT: la página de descarga del ICG no tiene el link a {', '.join(sorted(falta))} ({base})")
    return out


def _fecha(v) -> pd.Timestamp | None:
    if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "year"):
        return pd.Timestamp(v).to_period("M").to_timestamp()
    m = re.fullmatch(r"\s*([a-záé]{3,4})[-./ ](\d{2}|\d{4})\s*", str(v).lower())
    if m and m.group(1) in MESES_ABR:
        anio = int(m.group(2)) + (2000 if len(m.group(2)) == 2 else 0)
        return pd.Timestamp(anio, MESES_ABR[m.group(1)], 1)
    return None


def parse_excel(contenido: bytes) -> pd.Series:
    """Índice general mensual (fecha = primer día del mes)."""
    hojas = pd.read_excel(io.BytesIO(contenido), sheet_name=None, header=None)
    datos = {}
    for nombre, df in hojas.items():
        filas = [i for i in range(len(df)) if str(df.iat[i, 1]).strip() == "ICG"]
        if len(filas) != 1 or filas[0] == 0:
            raise UtdtError(f"UTDT: la hoja {nombre!r} del Excel no tiene una única fila 'ICG' bajo las fechas")
        i = filas[0]
        for c in range(2, df.shape[1]):
            v = df.iat[i, c]
            if pd.isna(v):
                continue
            f = _fecha(df.iat[i - 1, c])
            if f is None:
                raise UtdtError(f"UTDT: fecha ilegible en la hoja {nombre!r}, columna {c}: {df.iat[i - 1, c]!r}")
            datos[f] = float(v)
    s = pd.Series(datos).sort_index()
    if s.empty or s.index[0] != pd.Timestamp("2001-11-01"):
        raise UtdtError("UTDT: el ICG del Excel no empieza en nov-2001")
    esperado = pd.date_range(s.index[0], s.index[-1], freq="MS")
    if len(esperado) != len(s):
        faltan = esperado.difference(s.index)
        raise UtdtError(f"UTDT: al ICG del Excel le faltan meses ({', '.join(f'{f:%m/%Y}' for f in faltan[:5])})")
    if ((s < 0) | (s > 5)).any():
        raise UtdtError("UTDT: hay valores del ICG fuera de la escala 0-5")
    return s


def componentes(contenido: bytes, meses: pd.DatetimeIndex) -> pd.DataFrame:
    """Promedio ponderado por ola de cada componente (y del ICG, para el control), indexado por mes."""
    cols = ["ola", PONDERADOR, "ICG", *COMPONENTES.values()]
    d = pd.read_stata(io.BytesIO(contenido), columns=cols, convert_categoricals=False)
    olas = sorted(d["ola"].dropna().unique())
    if len(olas) != len(meses):
        raise UtdtError(f"UTDT: los microdatos tienen {len(olas)} olas y el Excel {len(meses)} meses")
    mes_de = dict(zip(olas, meses))
    out = {}
    for campo, var in {**COMPONENTES, "icg_micro": "ICG"}.items():
        m = d[var].notna() & d[PONDERADOR].notna() & (d[PONDERADOR] > 0)
        x = d.loc[m]
        num = (x[var] * x[PONDERADOR]).groupby(x["ola"]).sum()
        den = x[PONDERADOR].groupby(x["ola"]).sum()
        out[campo] = (num / den).rename(index=mes_de)
    t = pd.DataFrame(out).sort_index()
    if ((t[list(COMPONENTES)] < 0) | (t[list(COMPONENTES)] > 5)).any().any():
        raise UtdtError("UTDT: un componente calculado quedó fuera de la escala 0-5")
    return t


def _get(url: str, timeout: int = 60) -> requests.Response:
    r = requests.get(url, headers=fetchers.HEADERS, timeout=timeout)
    r.raise_for_status()
    return r


def _armar(links: dict) -> pd.DataFrame:
    icg = parse_excel(_get(links["excel"]).content)
    comp = componentes(_get(links["microdatos"], timeout=180).content, icg.index)
    ult = icg.index[-1]
    if abs(comp.at[ult, "icg_micro"] - icg.iat[-1]) > 0.02:
        raise UtdtError(f"UTDT: el ICG de los microdatos de {ult:%m/%Y} ({comp.at[ult, 'icg_micro']:.3f}) no coincide "
                        f"con el del Excel ({icg.iat[-1]:.3f}): ¿cambió el ponderador o la ola?")
    t = comp.drop(columns="icg_micro")
    t.insert(0, "icg", icg)
    return t.rename_axis("fecha").reset_index()


_MEMO: dict = {}


def tabla() -> pd.DataFrame:
    """fecha + icg + componentes, con caché (Excel y microdatos sólo si cambian los links de la página). Una vez por
    corrida: las 7 series del yaml comparten la misma tabla."""
    if "t" not in _MEMO:
        _MEMO["t"] = _tabla()
    return _MEMO["t"].copy()


def _tabla() -> pd.DataFrame:
    meta = json.loads(CACHE_META.read_text(encoding="utf-8")) if CACHE_META.exists() else {}
    try:
        links = links_datos(_texto(_get(PAGINA_DATOS, timeout=40).content))
        if CACHE.exists() and meta.get("links") == links:
            return pd.read_csv(CACHE, parse_dates=["fecha"])
        t = _armar(links)
    except Exception as e:   # noqa: BLE001 -- red o formato: caché si hay
        if CACHE.exists():
            print(f"::warning title=UTDT (ICG)::no se pudo actualizar ({type(e).__name__}: {e}); se usa la caché del "
                  f"{meta.get('descarga')}")
            return pd.read_csv(CACHE, parse_dates=["fecha"])
        raise
    DATA.mkdir(exist_ok=True)
    t.to_csv(CACHE, index=False)
    CACHE_META.write_text(json.dumps({"descarga": fetchers.hoy_ar().date().isoformat(), "links": links,
                                      "ultimo_mes": f"{t['fecha'].iloc[-1]:%Y-%m}"}, ensure_ascii=False, indent=1),
                          encoding="utf-8")
    return t


def serie(campo: str = "icg") -> pd.DataFrame:
    """fecha (primer día del mes) | valor, toda la historia desde nov-2001."""
    t = tabla()
    if campo not in t.columns:
        raise UtdtError(f"UTDT: no existe el campo {campo!r} (hay: {', '.join(c for c in t.columns if c != 'fecha')})")
    s = t[["fecha", campo]].dropna()
    return pd.DataFrame({"fecha": pd.to_datetime(s["fecha"]), "valor": s[campo].astype(float)}).reset_index(drop=True)


# ---------------------------------------------------------------------------------------------
# Agenda: la UTDT no anuncia fechas; el informe mensual entra como PUBLICADO (cal_publicados.py)
# ---------------------------------------------------------------------------------------------
def informes(html: str, base: str = PAGINA_ICG) -> list[tuple[str, str]]:
    """[(periodo "AAAA-MM", url del PDF)] de los informes mensuales que lista la página del ICG ("Noviembre 2026").
    A veces el rótulo viene partido en dos links al mismo PDF ("Septiembre" + "&nbsp;2026"): se unen por URL."""
    textos: dict[str, str] = {}
    for m in re.finditer(r'<a[^>]*href="([^"]+\.pdf)"[^>]*>(.*?)</a>', html, re.S | re.I):
        textos[m.group(1)] = textos.get(m.group(1), "") + " " + _html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
    out = []
    for url, txt in textos.items():
        mm = re.fullmatch(r"([a-z]+)\s+(\d{4})", re.sub(r"\s+", " ", txt).strip().lower())
        if mm and mm.group(1) in MESES:
            out.append((f"{mm.group(2)}-{MESES.index(mm.group(1)) + 1:02d}", urljoin(base, url)))
    return sorted(out)
