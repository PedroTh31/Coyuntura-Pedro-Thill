"""Secretaría de Hacienda (ronda Twitter, Bloque 3b): fechas de publicación del resultado fiscal y de la recaudación.

Fuente oficial (verificada el 06/12/2026): https://www.argentina.gob.ar/economia/sechacienda/calendariodepublicacion
("Calendario de publicaciones de resultados fiscales y recaudación 2026"). La página dibuja un calendario con el
mismo componente que el de feriados de argentina.gob.ar, desde una lista embebida en el HTML:
    const holidays2026 = [ { "date": "16/01/2026", "label": "Resultado fiscal de diciembre", "type": "Resultado Fiscal" }, ...
Se leen todas las listas `holidaysAAAA` (cuando publiquen 2027, entra sola). Sin hora: la fuente no la da.
El tipo sale del campo "type" ("Resultado Fiscal" / "Recaudación", mapeado por `tipo_fuente` en el yaml) y el
período ("diciembre") del "label": va al título por "{periodo}". Falla ruidosamente ante un formato desconocido.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

import calendario_externo as X

_RE_LISTA = re.compile(r"const\s+holidays(\d{4})\s*=\s*\[(.*?)\];", re.S)
_RE_ITEM = re.compile(r"\{[^{}]*\}")
_MESES = ("enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre")
_RE_PERIODO = re.compile(r"\bde (" + _MESES + r")\s*$", re.I)


def parsear(contenido: str, org: dict) -> list[dict]:
    listas = _RE_LISTA.findall(contenido)
    if not listas:
        raise X.ExternoFormatoError("Hacienda: la página no tiene la lista 'const holidaysAAAA = [...]' del calendario")
    por_tipo = {e["tipo_fuente"]: e for e in org["eventos"]}
    eventos = []
    for anio, cuerpo in listas:
        items = _RE_ITEM.findall(cuerpo)
        if not items:
            raise X.ExternoFormatoError(f"Hacienda: la lista de {anio} está vacía")
        for txt in items:
            try:
                it = json.loads(txt)
                f = datetime.strptime(it["date"], "%d/%m/%Y").date()
            except (ValueError, KeyError) as e:
                raise X.ExternoFormatoError(f"Hacienda: ítem no reconocido {txt!r} ({e})") from e
            ev = por_tipo.get(it.get("type"))
            if ev is None:
                raise X.ExternoFormatoError(f"Hacienda: tipo desconocido {it.get('type')!r} en {txt!r}")
            m = _RE_PERIODO.search(it.get("label", ""))
            if not m:
                raise X.ExternoFormatoError(f"Hacienda: sin mes en el rótulo {it.get('label')!r}")
            eventos.append({"tipo": ev["tipo"], "fecha": f.isoformat(), "hora": None, "periodo": m.group(1).lower()})
    return eventos


def bajar_anunciados(org: dict, hoy: date, bajar=X.bajar) -> tuple[list[dict], list[str]]:
    return parsear(bajar(org["url"]), org), []
