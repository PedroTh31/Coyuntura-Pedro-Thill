"""Secretaría de Finanzas (ronda Twitter, Bloque 3b): fechas del reporte mensual de la deuda pública.

Fuente oficial (verificada el 06/12/2026): la página https://www.argentina.gob.ar/economia/finanzas/datos-mensuales-de-la-deuda
("Calendario de publicaciones" -> "Descargar calendario") linkea un PDF, hoy
/sites/default/files/calendario_de_publicaciones_2026.pdf:
    Calendario de publicaciones 2026: reporte mensual de la deuda pública
    Hora de publicación: 16:00hs
    Mes Día Serie mensual al
    Enero 15 31/12/2025
    ...
El link se toma de la página (no se arma a mano); la hora, del encabezado del PDF. "Serie mensual al" da el
período ({periodo} del título = mes de esa fecha). Falla ruidosamente ante un formato desconocido.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime

import requests

import calendario_externo as X
from fetchers import HEADERS

BASE = "https://www.argentina.gob.ar"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
_RE_FILA = re.compile(r"^(" + "|".join(MESES) + r")\s+(\d{1,2})\s+(\d{2}/\d{2}/\d{4})\s*$", re.I | re.M)


def link_pdf(pagina: str) -> str:
    i = pagina.find("Calendario de publicaciones")
    if i < 0:
        raise X.ExternoFormatoError("Deuda: la página no tiene la sección 'Calendario de publicaciones'")
    m = re.search(r'href="([^"]+\.pdf)"', pagina[i:i + 4000])
    if not m:
        raise X.ExternoFormatoError("Deuda: la sección 'Calendario de publicaciones' no linkea un PDF")
    h = m.group(1)
    return h if h.startswith("http") else BASE + h


def parsear_texto(texto: str, org: dict) -> list[dict]:
    if "reporte mensual de la deuda" not in texto.lower():
        raise X.ExternoFormatoError("Deuda: el PDF no es el calendario del reporte mensual de la deuda pública")
    mh = re.search(r"Hora de publicaci[oó]n:\s*(\d{1,2}):(\d{2})", texto)
    hora = f"{int(mh.group(1)):02d}:{mh.group(2)}" if mh else None
    ma = re.search(r"Calendario de publicaciones (\d{4})", texto)
    if not ma:
        raise X.ExternoFormatoError("Deuda: el PDF no dice el año del calendario")
    anio = int(ma.group(1))
    tipo = org["eventos"][0]["tipo"]
    eventos = []
    for mes, dia, serie in _RE_FILA.findall(texto):
        try:
            f = date(anio, MESES.index(mes.lower()) + 1, int(dia))
            s = datetime.strptime(serie, "%d/%m/%Y").date()
        except ValueError as e:
            raise X.ExternoFormatoError(f"Deuda: fila no reconocida {mes} {dia} {serie} ({e})") from e
        eventos.append({"tipo": tipo, "fecha": f.isoformat(), "hora": hora, "periodo": MESES[s.month - 1]})
    if len(eventos) != 12:
        raise X.ExternoFormatoError(f"Deuda: se esperaban 12 meses en el calendario {anio} y hay {len(eventos)}")
    return eventos


def _texto_pdf(contenido: bytes) -> str:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def _bajar_pdf(url: str, timeout: int = 30) -> bytes:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise X.ExternoFormatoError(f"Deuda: el calendario {url} no es un PDF (HTTP {r.status_code})")
    return r.content


def bajar_anunciados(org: dict, hoy: date, bajar=X.bajar, bajar_pdf=_bajar_pdf) -> tuple[list[dict], list[str]]:
    return parsear_texto(_texto_pdf(bajar_pdf(link_pdf(bajar(org["url"])))), org), []
