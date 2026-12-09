"""Organismos sin calendario anunciado que la Agenda muestra como PUBLICADOS (ronda post-Twitter, Bloque 0.8,
decisión de Pedro del 08/12/2026). Mismo modelo que los publicados de la FED (calendario_externo.py): sólo
`bajar_publicados`; `bajar_anunciados` devuelve nada y el yaml los marca `solo_publicados: true` (sin alerta de
"no tiene fechas anunciadas").

BCRA, comunicaciones "A", "B" y "C" (verificado el 08/12/2026): el BCRA no anuncia cuándo salen, pero cada una es
un PDF con número correlativo por letra, https://www.bcra.gob.ar/archivos/Pdfs/comytexord/<letra><número>.pdf
(la ruta vieja /Pdfs/comytexord/ redirige ahí). En cada corrida se prueban (HEAD) los números siguientes al último
conocido (el de la caché o, la primera vez, `desde:` del yaml) y de cada PDF nuevo se leen la letra, el número, la
FECHA (la que trae el encabezado, "COMUNICACIÓN “A” 8490 08/10/2026") y el asunto ("Ref.: ..."). Falla
ruidosamente (ExternoFormatoError) si el último número conocido deja de responder (¿cambió la ruta?) o si un PDF no
trae ese encabezado.

BLS (EE.UU.: CPI y empleo): su calendario bloquea las descargas automáticas (sigue en `sin_calendario_externo:`),
pero su API pública de datos (https://api.bls.gov/publicAPI/v2/, sin clave: 25 consultas por día; acá una por
corrida) informa el último mes de cada serie. Cuando aparece un mes posterior al último conocido, se registra como
publicado con la fecha en que lo detectó el monitor: la BLS no la informa en la API y el monitor no la estima, así
que el título lo dice ("ya publicado, detectado el DD/MM").

UTDT, Índice de Confianza en el Gobierno (Bloque 10 post-Twitter): la UTDT no anuncia fechas. La página del ICG lista
los informes mensuales en PDF ("Noviembre 2026"); cuando aparece un mes posterior al último conocido se registra
como publicado, con la fecha en que lo detectó el monitor y el link al informe.
"""
from __future__ import annotations

import io
import re
from datetime import date

import requests

import calendario_externo as X
from fetchers import HEADERS

BASE_BCRA = "https://www.bcra.gob.ar/archivos/Pdfs/comytexord/"
MAX_NUEVAS = 40          # por letra y por corrida (la primera vez, o tras varios días sin correr)
HUECO_MAX = 2            # números seguidos sin PDF que cortan la búsqueda (tolera un número salteado)
API_BLS = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
MESES_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December"]
_ENCABEZADO = re.compile(r"COMUNICACI[OÓ]N\s+[“\"”]\s*([ABC])\s*[”\"“]\s+(\d+)\s+(\d{2})/(\d{2})/(\d{4})")
_CODIGOS = re.compile(r"^(?:Circular\s+)?(?:[A-Z]{4,6}\s+\d+\s*-\s*\d+\s*[,:]\s*)+")


def url_bcra(letra: str, numero: int) -> str:
    return f"{BASE_BCRA}{letra}{numero}.pdf"


def _existe(sesion, url: str) -> bool:
    r = sesion.head(url, timeout=20, allow_redirects=True)
    return r.status_code == 200 and "pdf" in r.headers.get("Content-Type", "").lower()


def asunto(texto: str) -> str:
    """El asunto de la comunicación: lo que sigue a "Ref.:" hasta la línea de guiones bajos, sin los códigos de
    circular ("CONAU 1-1741, ..."), en una línea y sin cortes de palabra."""
    m = re.search(r"Ref\.:\s*(.*?)\n\s*_{5,}", texto, re.S)
    if not m:
        return ""
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", m.group(1))     # "Capi-\ntales" -> "Capitales"
    s = re.sub(r"\s+", " ", s).strip()
    s = _CODIGOS.sub("", s).strip()
    s = re.sub(r"^Circular\s+", "", s).strip().rstrip(".")
    return s[:117].rstrip() + "…" if len(s) > 118 else s


def leer_comunicacion(contenido: bytes, letra: str, numero: int) -> dict:
    """Ítem publicado de un PDF de comunicación. ExternoFormatoError si el encabezado no está o no coincide."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenido)) as pdf:
        texto = pdf.pages[0].extract_text() or ""
    m = _ENCABEZADO.search(texto)
    if not m:
        raise X.ExternoFormatoError(f"BCRA: {letra}{numero}.pdf no trae el encabezado 'COMUNICACIÓN “{letra}” {numero} DD/MM/AAAA'")
    if m.group(1) != letra or int(m.group(2)) != numero:
        raise X.ExternoFormatoError(f"BCRA: {letra}{numero}.pdf dice ser la comunicación {m.group(1)} {m.group(2)}")
    fecha = date(int(m.group(5)), int(m.group(4)), int(m.group(3)))
    ref = asunto(texto)
    base = f"Comunicación “{letra}” {numero}"
    return {"tipo": letra, "fecha": fecha.isoformat(), "hora": None, "url": url_bcra(letra, numero), "numero": numero,
            "titulo_fuente": ref, "titulo": f"{base}: {ref}" if ref else base,
            "titulo_en": f"BCRA Communication “{letra}” {numero}" + (f" (in Spanish): {ref}" if ref else "")}


def bajar_bcra(org: dict, previos=(), sesion=None) -> list[dict]:
    sesion = sesion or requests.Session()
    sesion.headers.update(HEADERS)
    salida = []
    for letra, desde in org["publicados"]["desde"].items():
        ultimo = max([int(desde)] + [p["numero"] for p in previos if p.get("tipo") == letra and p.get("numero")])
        if not _existe(sesion, url_bcra(letra, ultimo)):
            raise X.ExternoFormatoError(f"BCRA: la comunicación {letra}{ultimo}, la última conocida, ya no responde en "
                                        f"{url_bcra(letra, ultimo)} (¿cambió la ruta de los PDF?)")
        n, huecos = ultimo, 0
        while huecos < HUECO_MAX and n - ultimo < MAX_NUEVAS:
            n += 1
            if not _existe(sesion, url_bcra(letra, n)):
                huecos += 1
                continue
            huecos = 0
            r = sesion.get(url_bcra(letra, n), timeout=40)
            r.raise_for_status()
            salida.append(leer_comunicacion(r.content, letra, n))
    return salida


def bajar_bls(org: dict, previos=(), hoy: date | None = None, post=None) -> list[dict]:
    """Un ítem por serie cuyo último mes en la API es posterior al último conocido (caché o `desde:` del yaml)."""
    from fetchers import hoy_ar
    hoy = hoy or hoy_ar().date()
    series = org["publicados"]["series"]
    post = post or (lambda url, **kw: requests.post(url, headers=HEADERS, timeout=30, **kw))
    r = post(API_BLS, json={"seriesid": [s["id"] for s in series], "startyear": str(hoy.year - 1), "endyear": str(hoy.year)})
    r.raise_for_status()
    j = r.json()
    if j.get("status") != "REQUEST_SUCCEEDED":
        raise X.ExternoFormatoError(f"BLS: la API respondió {j.get('status')}: {'; '.join(j.get('message') or [])}")
    por_id = {s["seriesID"]: s for s in j["Results"]["series"]}
    salida = []
    for s in series:
        datos = [d for d in (por_id.get(s["id"]) or {}).get("data", []) if re.fullmatch(r"M(0[1-9]|1[0-2])", d.get("period", ""))]
        if not datos:
            raise X.ExternoFormatoError(f"BLS: la API no trajo datos mensuales de {s['id']}")
        d = max(datos, key=lambda x: (x["year"], x["period"]))
        periodo = f"{d['year']}-{d['period'][1:]}"
        conocidos = [s.get("desde", "")] + [p.get("periodo_iso", "") for p in previos if p.get("tipo") == s["tipo"]]
        if periodo <= max(conocidos):
            continue
        mes = int(d["period"][1:])
        per, per_en = f"{MESES[mes - 1]} de {d['year']}", f"{MESES_EN[mes - 1]} {d['year']}"
        salida.append({"tipo": s["tipo"], "fecha": hoy.isoformat(), "hora": None, "url": f"{s['url']}#{periodo}",
                       "periodo_iso": periodo, "titulo_fuente": f"{s['id']} {periodo}",
                       "titulo": f"{s['titulo']} de {per}: ya publicado (detectado el {hoy:%d/%m})",
                       "titulo_en": f"{s['titulo_en']}, {per_en}: already out (detected on {hoy:%m/%d})"})
    return salida


def bajar_utdt(org: dict, previos=(), hoy: date | None = None, get=None) -> list[dict]:
    """El último informe mensual del ICG, si es posterior al último conocido (caché o `desde:` del yaml)."""
    import fuentes_utdt
    from fetchers import hoy_ar
    hoy = hoy or hoy_ar().date()
    get = get or (lambda url: requests.get(url, headers=HEADERS, timeout=40))
    r = get(fuentes_utdt.PAGINA_ICG)
    r.raise_for_status()
    lista = fuentes_utdt.informes(fuentes_utdt._texto(r.content))
    if not lista:
        raise X.ExternoFormatoError("UTDT: la página del ICG no lista informes mensuales (\"<Mes> <Año>\")")
    periodo, url = max(lista)
    pub = org["publicados"]
    conocidos = [pub.get("desde", "")] + [p.get("periodo_iso", "") for p in previos if p.get("tipo") == "icg"]
    if periodo <= max(conocidos):
        return []
    anio, mes = int(periodo[:4]), int(periodo[5:])
    per, per_en = f"{MESES[mes - 1]} de {anio}", f"{MESES_EN[mes - 1]} {anio}"
    return [{"tipo": "icg", "fecha": hoy.isoformat(), "hora": None, "url": url, "periodo_iso": periodo,
             "titulo_fuente": f"ICG {periodo}",
             "titulo": f"Confianza en el Gobierno (UTDT) de {per}: ya publicado (detectado el {hoy:%d/%m})",
             "titulo_en": f"Trust in Government (UTDT), {per_en}: already out (detected on {hoy:%m/%d})"}]


class _SoloPublicados:
    USA_PREVIOS = True

    def __init__(self, f):
        self._f = f

    def bajar_anunciados(self, org: dict, hoy: date):
        return [], []

    def bajar_publicados(self, org: dict, previos=()):
        return self._f(org, previos)


BCRA_COM = _SoloPublicados(bajar_bcra)
BLS = _SoloPublicados(bajar_bls)
UTDT = _SoloPublicados(bajar_utdt)
