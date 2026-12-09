"""Ronda post-Twitter, Bloque 10d.5: pobreza e indigencia del Observatorio de la Deuda Social Argentina (UCA), fuente
PRIVADA, para mostrar junto a la del INDEC.

La UCA no publica la serie en Excel ni CSV (los microdatos de la EDSA, en SPSS y sólo 2017-2024, están en el repositorio
del CONICET; calcular la pobreza desde ahí sería una estimación propia, no la de la UCA). La serie oficial de la UCA está
como tabla de texto en su documento estadístico "Cambios en las privaciones socio-económicas de los hogares urbanos de
la Argentina (2010-2025)" (2026), figuras 2.2 (personas en hogares en situación de indigencia) y 2.4 (pobreza): una
fila de años y, bajo TOTALES, "Límite inferior", "Estadístico" y "Límite superior" (intervalo de confianza del 95%).

`parsear` falla ruidosamente (UcaFormatoError) ante cualquier cambio de formato. Caché: data/_cache_uca_pobreza.csv
(+ _meta.json); el PDF se vuelve a bajar a los 30 días (la EDSA es anual). Si la descarga o el parseo fallan, queda la
caché con warning. Fecha de cada dato: 1 de julio del año (el trabajo de campo es de julio a octubre, en el 2.º
semestre: el punto cae en el mismo lugar del eje que el 2.º semestre de la EPH)."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pandas as pd
import requests

import fetchers

URL_PDF = ("https://wadmin.uca.edu.ar/public/ckeditor/Observatorio%20Deuda%20Social/Documentos/2026/"
           "Observatorio_Doc_Estadistico_Pobreza_2010-2025.pdf")
URL_PAGINA = "https://uca.edu.ar/es/noticias/documentos-estadisticos-edsa-2010-2025"
DATA = Path(__file__).parent / "data"
CACHE = DATA / "_cache_uca_pobreza.csv"
CACHE_META = DATA / "_cache_uca_pobreza_meta.json"
FRESCURA_DIAS = 30
FIGURAS = {"indigencia": r"Figura 2\.2 Personas en hogares en situaci[oó]n de indigencia",
           "pobreza": r"Figura 2\.4 Personas en hogares en situaci[oó]n de pobreza"}
FILAS = {"Límite inferior": "inf", "Estadístico": "", "Límite superior": "sup"}
CAMPOS = [f"{m}{'_' + s if s else ''}" for m in FIGURAS for s in FILAS.values()]


class UcaFormatoError(Exception):
    pass


def _num(x: str) -> float:
    return float(x.replace(".", "").replace(",", "."))


def parsear_pagina(texto: str, medida: str) -> pd.DataFrame:
    """Tabla de una figura: índice = año, columnas = medida, medida_inf, medida_sup."""
    lineas = texto.splitlines()
    anios = None
    for l in lineas:
        ys = re.findall(r"(20\d\d)\**", l)
        if len(ys) >= 10 and re.fullmatch(r"[\d\s*]+", l.strip()):
            anios = [int(y) for y in ys]
            break
    if not anios or anios != list(range(anios[0], anios[0] + len(anios))):
        raise UcaFormatoError(f"UCA: no se encontró la fila de años consecutivos en la figura de {medida}")
    try:
        i0 = next(i for i, l in enumerate(lineas) if l.strip() == "TOTALES")
    except StopIteration:
        raise UcaFormatoError(f"UCA: falta el bloque TOTALES en la figura de {medida}") from None
    out = {}
    for l in lineas[i0 + 1:i0 + 4]:
        rot = next((r for r in FILAS if l.startswith(r)), None)
        if rot is None:
            raise UcaFormatoError(f"UCA: fila inesperada bajo TOTALES ({l[:40]!r}) en la figura de {medida}")
        vals = [_num(v) for v in re.findall(r"\d+,\d", l[len(rot):])]
        if len(vals) != len(anios):
            raise UcaFormatoError(f"UCA: {rot} de {medida} tiene {len(vals)} valores para {len(anios)} años")
        out[medida + ("_" + FILAS[rot] if FILAS[rot] else "")] = vals
    if len(out) != 3:
        raise UcaFormatoError(f"UCA: faltan filas bajo TOTALES en la figura de {medida}")
    t = pd.DataFrame(out, index=anios)
    if not ((t[f"{medida}_inf"] <= t[medida]) & (t[medida] <= t[f"{medida}_sup"])).all() \
            or ((t < 0) | (t > 100)).any().any():
        raise UcaFormatoError(f"UCA: valores de {medida} fuera de orden (inferior <= estadístico <= superior) o de 0-100")
    return t


def parsear(contenido: bytes) -> pd.DataFrame:
    """Las dos figuras del PDF -> DataFrame con columna fecha (1 de julio de cada año) y CAMPOS."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        textos = [p.extract_text() or "" for p in pdf.pages]
    partes = []
    for medida, patron in FIGURAS.items():
        pags = [t for t in textos if re.search(patron, t)]
        if len(pags) != 1:
            raise UcaFormatoError(f"UCA: la figura de {medida} aparece en {len(pags)} páginas (se esperaba 1)")
        partes.append(parsear_pagina(pags[0], medida))
    t = pd.concat(partes, axis=1)
    if t.isna().any().any():
        raise UcaFormatoError("UCA: pobreza e indigencia no cubren los mismos años")
    if not (t["indigencia"] < t["pobreza"]).all():
        raise UcaFormatoError("UCA: la indigencia no es menor que la pobreza en todos los años")
    t.index = pd.to_datetime([f"{a}-07-01" for a in t.index])
    return t.rename_axis("fecha").reset_index()


_MEMO: dict = {}


def tabla() -> pd.DataFrame:
    if "t" not in _MEMO:
        _MEMO["t"] = _tabla()
    return _MEMO["t"].copy()


def _tabla() -> pd.DataFrame:
    meta = json.loads(CACHE_META.read_text(encoding="utf-8")) if CACHE_META.exists() else {}
    hoy = fetchers.hoy_ar().date()
    if CACHE.exists() and meta.get("descarga") and \
            (hoy - pd.Timestamp(meta["descarga"]).date()).days < FRESCURA_DIAS:
        return pd.read_csv(CACHE, parse_dates=["fecha"])
    try:
        r = requests.get(URL_PDF, headers=fetchers.HEADERS, timeout=90)
        r.raise_for_status()
        t = parsear(r.content)
    except Exception as e:   # noqa: BLE001 -- red o formato: caché si hay
        if CACHE.exists():
            print(f"::warning title=UCA (pobreza)::no se pudo actualizar ({type(e).__name__}: {e}); se usa la caché del "
                  f"{meta.get('descarga')}")
            return pd.read_csv(CACHE, parse_dates=["fecha"])
        raise
    DATA.mkdir(exist_ok=True)
    t.to_csv(CACHE, index=False)
    CACHE_META.write_text(json.dumps({"descarga": hoy.isoformat(), "url": URL_PDF,
                                      "ultimo_anio": int(t["fecha"].iloc[-1].year)}, indent=1), encoding="utf-8")
    return t


def serie(campo: str = "pobreza") -> pd.DataFrame:
    """fecha (1 de julio del año) | valor, en % de personas."""
    if campo not in CAMPOS:
        raise UcaFormatoError(f"UCA: no existe el campo {campo!r} (hay: {', '.join(CAMPOS)})")
    t = tabla()
    return pd.DataFrame({"fecha": pd.to_datetime(t["fecha"]), "valor": t[campo].astype(float)})
