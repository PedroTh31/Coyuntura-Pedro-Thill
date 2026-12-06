"""EE.UU. (ronda Twitter, Bloque 3c): PBI y PCE (BEA) y ventas minoristas (Census). CPI y empleo son del BLS, que
bloquea las descargas automáticas, y el ISM pide inicio de sesión: quedan en `sin_calendario_externo:` del yaml.

BEA (verificado el 06/12/2026): suscripción oficial https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics
(la que ofrece https://www.bea.gov/news/schedule, "Online Calendar Subscription"): un VEVENT por publicación, DTSTART en
UTC, de 2025 a fin del año siguiente. Se toman:
  - PBI: "GDP (Advance Estimate), 3rd Quarter 2026", "GDP (Third Estimate), Industries, ..., 3rd Quarter 2026",
    "GDP (Second Estimate) and Corporate Profits, 1st Quarter 2026", "Gross Domestic Product, 4th Quarter and Year 2024
    (Advance Estimate)" (formato viejo); NO "GDP by County/State".
  - PCE: "Personal Income and Outlays, November 2026" (también "October and November 2025").
Census (verificado el 06/12/2026): https://www.census.gov/economic-indicators/calendar-listview.html (año en curso de
la Census; linkea los otros años, ej. calendar-listview-2026.html), una fila por publicación con
sorttable_customkey = AAAAMMDDHHMM en hora del Este y el período ("November 2026"). Se toma "Advance Monthly Sales
for Retail and Food Services".

Cada evento lleva `periodo` y `periodo_en` (para "{periodo}" / "{periodo_en}" del título). Hora local del Este de
EE.UU. (zona del yaml). Fallan ruidosamente ante un formato desconocido.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import calendario_externo as X

ET = ZoneInfo("America/New_York")
MESES_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
            "november", "december"]
MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
            "noviembre", "diciembre"]
ESTIMACION = {"advance": ("estimación adelantada", "advance estimate"), "second": ("segunda estimación", "second estimate"),
              "third": ("tercera estimación", "third estimate"), "updated": ("estimación actualizada", "updated estimate")}
_EST = r"\((Advance|Second|Third|Updated) Estimate\)"
_RE_PBI = re.compile(r"^(?:GDP|Gross Domestic Product)(?: " + _EST + r")?(?: and [^,]+)?,.*?\b([1-4])(?:st|nd|rd|th) Quarter"
                     r"(?: and Year)? (\d{4})(?: " + _EST + r")?")
_RE_PCE = re.compile(r"^Personal Income and Outlays, (.+?)\s*$")
_RE_MESES = re.compile(r"^((?:[A-Z][a-z]+)(?: and [A-Z][a-z]+)?) (\d{4})$")


def meses_es(texto: str) -> str:
    """'November 2026' -> 'noviembre de 2026'; 'October and November 2025' -> 'octubre y noviembre de 2025'."""
    m = _RE_MESES.match(texto.strip())
    if not m:
        raise X.ExternoFormatoError(f"EE.UU.: período no reconocido {texto!r}")
    try:
        meses = [MESES_ES[MESES_EN.index(x.lower())] for x in m.group(1).split(" and ")]
    except ValueError as e:
        raise X.ExternoFormatoError(f"EE.UU.: mes no reconocido en {texto!r}") from e
    return f'{" y ".join(meses)} de {m.group(2)}'


# ---------------------------------------------------------------------------------------------
# BEA
# ---------------------------------------------------------------------------------------------
def _vevents(ics: str) -> list[dict]:
    ics = re.sub(r"\r?\n[ \t]", "", ics)   # líneas plegadas (RFC 5545)
    out = []
    for bloque in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics, re.S):
        campos = {}
        for lin in bloque.strip().splitlines():
            k, _, v = lin.partition(":")
            campos[k.split(";")[0]] = v.strip()
        out.append(campos)
    return out


def _texto_ics(v: str) -> str:
    return v.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").replace("\\\\", "\\").strip()


def parsear_bea(ics: str, org: dict) -> list[dict]:
    if "BEGIN:VCALENDAR" not in ics:
        raise X.ExternoFormatoError("BEA: la suscripción no es un calendario .ics")
    tipos = {e["tipo"] for e in org["eventos"]}
    eventos = []
    for c in _vevents(ics):
        resumen, inicio = _texto_ics(c.get("SUMMARY", "")), c.get("DTSTART", "")
        try:
            dt = datetime.strptime(inicio, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(ET)
        except ValueError as e:
            raise X.ExternoFormatoError(f"BEA: DTSTART no reconocido {inicio!r} ({resumen!r})") from e
        base = {"fecha": dt.date().isoformat(), "hora": dt.strftime("%H:%M")}
        m = _RE_PBI.match(resumen)
        if m and "pbi" in tipos:
            est = (m.group(1) or m.group(4) or "").lower()
            es, en = ESTIMACION[est] if est else ("", "")
            eventos.append(dict(base, tipo="pbi", periodo=f"{m.group(2)}T-{m.group(3)}" + (f", {es}" if es else ""),
                                periodo_en=f"Q{m.group(2)} {m.group(3)}" + (f", {en}" if en else "")))
            continue
        m = _RE_PCE.match(resumen)
        if m and "pce" in tipos:
            eventos.append(dict(base, tipo="pce", periodo=meses_es(m.group(1)), periodo_en=m.group(1)))
    if not eventos:
        raise X.ExternoFormatoError("BEA: ninguna publicación del PBI ni del PCE (¿cambiaron los títulos?)")
    return eventos


def bajar_bea(org: dict, hoy: date, bajar=X.bajar) -> tuple[list[dict], list[str]]:
    return parsear_bea(bajar(org["url"]), org), []


# ---------------------------------------------------------------------------------------------
# Census
# ---------------------------------------------------------------------------------------------
_RE_FILA_CENSUS = re.compile(r'<a href="[^"]*">\s*Advance Monthly Sales for Retail and Food Services\s*</a>\s*</td>\s*'
                             r'<td sorttable_customkey="(\d{12})">[^<]*</td>\s*<td>[^<]*</td>\s*<td>([^<]+)</td>')


def parsear_census(pagina: str, org: dict) -> list[dict]:
    if "Economic Indicator" not in pagina:
        raise X.ExternoFormatoError("Census: la página no es el calendario de indicadores económicos")
    tipo = org["eventos"][0]["tipo"]
    eventos = []
    for clave, periodo in _RE_FILA_CENSUS.findall(pagina):
        dt = datetime.strptime(clave, "%Y%m%d%H%M")
        eventos.append({"tipo": tipo, "fecha": dt.date().isoformat(), "hora": dt.strftime("%H:%M"),
                        "periodo": meses_es(periodo), "periodo_en": periodo.strip()})
    if not eventos:
        raise X.ExternoFormatoError("Census: sin filas de 'Advance Monthly Sales for Retail and Food Services'")
    return eventos


def otros_anios(pagina: str) -> list[str]:
    """Links a los calendarios de otros años que lista la página ("calendar-listview-2026.html")."""
    return sorted({"https://www.census.gov" + h for h in re.findall(r'href="(/economic-indicators/calendar-listview-\d{4}\.html)"', pagina)})


def bajar_census(org: dict, hoy: date, bajar=X.bajar) -> tuple[list[dict], list[str]]:
    principal = bajar(org["url"])
    eventos = parsear_census(principal, org)
    for u in otros_anios(principal):
        eventos += parsear_census(bajar(u), org)
    return sorted({(e["fecha"], e["tipo"]): e for e in eventos}.values(), key=lambda e: e["fecha"]), []


class _Modulo:
    def __init__(self, f):
        self.bajar_anunciados = f


BEA = _Modulo(bajar_bea)
CENSUS = _Modulo(bajar_census)
