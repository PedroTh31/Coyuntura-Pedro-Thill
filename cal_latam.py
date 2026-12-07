"""Bancos centrales de la región (ronda Twitter, Bloque 3d): Copom (Brasil) y Banxico (México). El Banco Central de
Chile queda en `sin_calendario_externo:` del yaml: su sitio responde con un desafío anti-bot (Incapsula) y no se esquiva.

Copom (verificado el 06/12/2026): el BCB publica calendarios oficiales en .ics (https://www.bcb.gov.br/acessoinformacao/calendariobc_ics):
  - "Reuniões do Copom": un VEVENT "Reunião do Copom" por DÍA de reunión (dos días seguidos, sin hora). La decisión se
    anuncia el último día de cada reunión: se agrupan los días consecutivos y se toma el último (sin hora: la fuente
    no la da).
  - "Atas e Comunicados do Copom": "Ata da Reunião do Copom" con hora (08:00 de Brasilia).
Banxico (verificado el 06/12/2026): la página de anuncios de política monetaria linkea el "calendario de decisiones de
política monetaria", un PDF con una tabla mes x (anuncios, minutas, informes, reportes). Las columnas se separan por la
posición del encabezado y se descartan los superíndices de las notas (letra más chica). La hora de los anuncios sale
de la nota al pie ("en jueves a las 13:00 horas"); las minutas, sin hora.
Fallan ruidosamente ante un formato desconocido.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta

import requests

import calendario_externo as X
from fetchers import HEADERS

URL_ICS_BCB = "https://www.bcb.gov.br/api/exportarics/sitebcb/agendaics"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


# ---------------------------------------------------------------------------------------------
# Copom
# ---------------------------------------------------------------------------------------------
def _inicios(ics: str, resumen: str) -> list[datetime]:
    if "BEGIN:VCALENDAR" not in ics:
        raise X.ExternoFormatoError("Copom: la respuesta no es un calendario .ics")
    ics = re.sub(r"\r?\n[ \t]", "", ics)
    out = []
    for bloque in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics, re.S):
        if not re.search(r"^SUMMARY:" + re.escape(resumen) + r"\s*$", bloque, re.M):
            continue
        m = re.search(r"^DTSTART(?:;TZID=America/Sao_Paulo)?:(\d{8}T\d{6})\s*$", bloque, re.M)
        if not m:
            raise X.ExternoFormatoError(f"Copom: DTSTART no reconocido en {bloque.strip()[:120]!r}")
        out.append(datetime.strptime(m.group(1), "%Y%m%dT%H%M%S"))
    if not out:
        raise X.ExternoFormatoError(f"Copom: ningún evento '{resumen}' en el calendario")
    return sorted(out)


def decisiones_copom(ics: str) -> list[dict]:
    """Último día de cada reunión (días consecutivos = una reunión)."""
    dias = sorted({d.date() for d in _inicios(ics, "Reunião do Copom")})
    out = []
    for i, d in enumerate(dias):
        if i + 1 < len(dias) and dias[i + 1] - d == timedelta(days=1):
            continue
        out.append({"tipo": "decision", "fecha": d.isoformat(), "hora": None})
    return out


def atas_copom(ics: str) -> list[dict]:
    return [{"tipo": "minutas", "fecha": d.date().isoformat(), "hora": d.strftime("%H:%M") if d.hour or d.minute else None}
            for d in _inicios(ics, "Ata da Reunião do Copom")]


def _bajar_ics(lista: str, timeout: int = 30) -> str:
    r = requests.get(URL_ICS_BCB, params={"lista": lista}, headers=HEADERS, timeout=timeout)
    if r.status_code != 200:
        raise X.ExternoFormatoError(f"Copom: HTTP {r.status_code} desde {r.url}")
    r.encoding = "utf-8"
    return r.text


def bajar_copom(org: dict, hoy: date, bajar_ics=_bajar_ics) -> tuple[list[dict], list[str]]:
    return decisiones_copom(bajar_ics("Reuniões do Copom")) + atas_copom(bajar_ics("Atas e Comunicados do Copom")), []


# ---------------------------------------------------------------------------------------------
# Banxico
# ---------------------------------------------------------------------------------------------
BASE_BANXICO = "https://www.banxico.org.mx"


def link_pdf_banxico(pagina: str) -> str:
    for h, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', pagina, re.S):
        if re.search(r"calendario de decisiones de pol[ií]tica monetaria", X.texto(t), re.I):
            return h if h.startswith("http") else BASE_BANXICO + h
    raise X.ExternoFormatoError("Banxico: la página de anuncios no linkea el 'calendario de decisiones de política monetaria'")


def parsear_pdf_banxico(contenido: bytes) -> list[dict]:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        texto = "\n".join(p.extract_text() or "" for p in pdf.pages)
        palabras = pdf.pages[0].extract_words(extra_attrs=["size"])
    ma = re.search(r"Calendario (\d{4}) para los anuncios de las decisiones de pol[ií]tica", texto)
    if not ma:
        raise X.ExternoFormatoError("Banxico: el PDF no es el calendario de anuncios de política monetaria")
    anio = int(ma.group(1))
    mh = re.search(r"a las (\d{1,2}):(\d{2}) horas", texto)
    hora = f"{int(mh.group(1)):02d}:{mh.group(2)}" if mh else None
    # columnas: x de los encabezados "Anuncios" y "Minutas" (fila de títulos, misma altura)
    enc = {w["text"]: w for w in palabras if w["text"] in ("Anuncios", "Minutas", "Informes")}
    if len(enc) < 3:
        raise X.ExternoFormatoError("Banxico: no encuentro los encabezados Anuncios / Minutas / Informes")
    x_min, x_inf = enc["Minutas"]["x0"] - 10, enc["Informes"]["x0"] - 10
    tam = max(w["size"] for w in palabras if w["text"] == "Anuncios")
    filas = {}
    for w in palabras:
        # filas de la tabla: el mes con mayúscula inicial en la primera columna (las notas al pie dicen "enero" en minúscula)
        if w["text"][:1].isupper() and w["text"].lower() in MESES and w["x0"] < enc["Anuncios"]["x0"] - 40 \
                and w["top"] > enc["Anuncios"]["top"]:
            filas[round(w["top"])] = MESES.index(w["text"].lower()) + 1
    if len(filas) != 12:
        raise X.ExternoFormatoError(f"Banxico: se esperaban 12 meses en la tabla y hay {len(filas)}")
    eventos = []
    for w in palabras:
        if not re.fullmatch(r"\d{1,2}", w["text"]) or w["size"] < tam - 0.5:   # superíndices de notas: más chicos
            continue
        fila = next((m for t, m in filas.items() if abs(t - w["top"]) <= 3), None)
        if fila is None or w["x0"] >= x_inf:
            continue
        tipo = "decision" if w["x0"] < x_min else "minutas"
        try:
            f = date(anio, fila, int(w["text"]))
        except ValueError as e:
            raise X.ExternoFormatoError(f"Banxico: fecha inválida {w['text']}/{fila}/{anio}") from e
        eventos.append({"tipo": tipo, "fecha": f.isoformat(), "hora": hora if tipo == "decision" else None})
    if not any(e["tipo"] == "decision" for e in eventos):
        raise X.ExternoFormatoError("Banxico: ninguna fecha de anuncio en el calendario")
    return sorted(eventos, key=lambda e: (e["fecha"], e["tipo"]))


def _bajar_pdf(url: str, timeout: int = 30) -> bytes:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise X.ExternoFormatoError(f"Banxico: el calendario {url} no es un PDF (HTTP {r.status_code})")
    return r.content


def bajar_banxico(org: dict, hoy: date, bajar=X.bajar, bajar_pdf=_bajar_pdf) -> tuple[list[dict], list[str]]:
    return parsear_pdf_banxico(bajar_pdf(link_pdf_banxico(bajar(org["url"])))), []


class _Modulo:
    def __init__(self, f):
        self.bajar_anunciados = f


COPOM = _Modulo(bajar_copom)
BANXICO = _Modulo(bajar_banxico)
