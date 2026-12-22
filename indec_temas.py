"""Página temática del INDEC de cada publicación del calendario (ronda dic-26, Bloque 3).

Un evento del INDEC linkea al informe que trae el calendario si ya salió; si no, a la página temática de esa
estadística (`fuentes/indec_temas.yaml`, cada una verificada); si el título no está mapeado, a "Informes técnicos"
del INDEC (y verificar_calendario.py avisa a Pedro). Nunca al calendario del INDEC: para eso está la Agenda."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

ARCHIVO = Path(__file__).resolve().parent / "fuentes" / "indec_temas.yaml"
URL_INFORMES_TECNICOS = "https://www.indec.gob.ar/indec/web/Institucional-Indec-InformesTecnicos"


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip()).casefold()


@lru_cache(maxsize=1)
def cargar(archivo: Path = ARCHIVO) -> tuple:
    """[(comienzo normalizado, url)], del más largo al más corto (gana el más específico)."""
    temas = (yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}).get("temas") or []
    return tuple(sorted(((_norm(t["empieza"]), t["url"]) for t in temas), key=lambda x: -len(x[0])))


def url_tema(titulo: str | None, temas: tuple | None = None) -> str | None:
    """Página temática del título del calendario del INDEC, o None si no está mapeado."""
    t = _norm(titulo)
    for comienzo, url in (temas if temas is not None else cargar()):
        if t.startswith(comienzo):
            return url
    return None


def link(d: dict, temas: tuple | None = None) -> str:
    """Link de una publicación del calendario ({titulo, link?}): informe publicado > página temática > Informes
    técnicos del INDEC."""
    return d.get("link") or url_tema(d.get("titulo"), temas) or URL_INFORMES_TECNICOS


def sin_tema(titulos, temas: tuple | None = None) -> list[str]:
    """Títulos (sin repetir, en orden) que no tienen página temática."""
    vistos, out = set(), []
    for t in titulos:
        if t not in vistos and url_tema(t, temas) is None:
            vistos.add(t)
            out.append(t)
    return out
