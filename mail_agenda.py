"""Secciones del mail diario del Bloque B3 (PROMPT_ronda_macro_indec.md, diseño aprobado por Pedro el
07/11/2026): "Dato nuevo", "Hoy se publica" y "Esta semana". La sección "Datos demorados" se sacó del mail
el 11/11/2026 (decisión de Pedro: no va nunca, ni con datos muy viejos); sigue en la página del calendario
(/estado/#demorados) y en el aviso semanal de atrasados a Pedro (agenda.avisar_atrasados).

No recalcula nada: lee la clave "agenda" que run.py dejó en data/ultima_corrida.json (ver agenda.py)
y el estado del último envío (data/mail_enviado.json, que commitea email_diario.yml):
  - periodos_anunciados: último período anunciado de cada publicación. Un "Dato nuevo" abre el mail
    el PRIMER envío en que el período del dashboard supera al anunciado (aunque el pipeline lo haya
    levantado tarde). Si la clave no existe (primer envío con este código, o una publicación nueva en
    calendario.yaml), se inicializa sin anunciar nada.
Funciones puras: `seleccionar` (qué se muestra + estado a registrar) y `html_*` (HTML con tablas y CSS
inline, 640 px como el resto del mail hasta el Bloque 2 de PROMPT_mail_v3.md).
"""
from __future__ import annotations

from html import escape

from tema import TEMA as T

F = T["fuente"]


# ---------------------------------------------------------------------------------------------
# Selección
# ---------------------------------------------------------------------------------------------
def seleccionar(uc: dict, hoy_iso: str, estado_mail: dict) -> tuple[dict, dict]:
    """(vista, estado a registrar en mail_enviado.json si el envío sale bien)."""
    ag = uc.get("agenda") if uc.get("fecha") == hoy_iso else None
    vista = {"calendario": None, "feriado": None, "nuevos": [], "pendientes": []}
    if not ag:
        # La agenda no es de hoy (o falta): nunca mostrar la de otro día como si fuera la de hoy.
        vista["calendario"] = {"estado": "no_disponible"}
        return vista, {}
    cal = ag.get("calendario") or {"estado": "no_disponible"}
    vista["calendario"], vista["feriado"] = cal, cal.get("feriado_hoy")

    previos = estado_mail.get("periodos_anunciados")
    anunciados = dict(previos or {})
    for pid, p in (ag.get("publicaciones") or {}).items():
        prev = (previos or {}).get(pid)
        if prev is not None and p["periodo"] > prev:
            vista["nuevos"].append(p)
        elif p.get("estado") == "publicado":
            vista["pendientes"].append(p)
        if prev is None or p["periodo"] > prev:
            anunciados[pid] = p["periodo"]
    return vista, {"periodos_anunciados": anunciados}


# ---------------------------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------------------------
def _tabla(filas: str, extra: str = "") -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" '
            f'style="width:100%;border-collapse:collapse;font-family:{F};{extra}">{filas}</table>')


def _link(titulo: str, url: str | None) -> str:
    """Título (escapado), con link si el evento lo tiene (hoy: licitaciones del Tesoro y publicados de la FED)."""
    if not url:
        return escape(titulo)
    return f'<a href="{escape(url)}" style="color:inherit;text-decoration:underline">{escape(titulo)}</a>'


def html_feriado(vista: dict) -> str:
    if not vista.get("feriado"):
        return ""
    return (f'<p style="font-family:{F};color:{T["texto_2"]};font-size:13px;margin:6px 0 0">Hoy es feriado '
            f'({escape(vista["feriado"])}): no publica el INDEC ni operan el BCRA y BYMA.</p>')


def html_apertura(vista: dict, dashboard_url: str) -> str:
    """"Dato nuevo" (Bloque 10c post-Twitter, decisión de Pedro): una franja de una línea por publicación nueva, con link
    a su serie, sólo los días en que hay una. Las publicadas que todavía no entraron ya no van (las cubre la agenda)."""
    salida = ""
    for p in vista["nuevos"]:
        titular = escape(p["apertura"]["titular"])
        url = (f'{dashboard_url}{p["url"]}' if p.get("url") else
               f'{dashboard_url}#{p["ancla"]}' if p.get("ancla") else None)
        if url:
            titular = f'<a href="{escape(url)}" style="color:{T["texto"]}">{titular}</a>'
        salida += (f'<div style="margin-top:14px;padding:10px 12px;background:{T["principal_contexto"]};font-family:{F};'
                   f'font-size:14px;color:{T["texto"]}"><b style="color:{T["principal_1"]}">Dato nuevo</b> · {titular}</div>')
    return salida


# Agenda del mail (Bloque 10c post-Twitter): hoy y esta semana hábil, a lo sumo MAX_EVENTOS, los más relevantes según
# el organismo (INDEC > decisiones de tasa de la FED y el BCE > licitaciones del Tesoro > BCRA y Hacienda > el resto),
# mostrados en orden de fecha.
MAX_EVENTOS = 5
PRIORIDAD = {"INDEC": 0, "FED": 1, "BCE": 1, "Finanzas": 2, "BCRA": 3, "Hacienda": 3}


def _eventos(cal: dict) -> list[dict]:
    ev = []
    for it in cal.get("hoy") or []:
        ev.append({"dia": "Hoy", "hora": it.get("hora") or "", "org": it.get("fuente") or "INDEC",
                   "titulos": [it["titulo"]], "urls": [it.get("url")]})
    semana = cal.get("esta_semana")
    if semana is None:   # agenda de una versión anterior
        semana = cal.get("semana") or []
    for it in semana:
        ev.append({"dia": it["dia"], "hora": it.get("hora") or "", "org": it.get("fuente") or "INDEC",
                   "titulos": it["titulos"], "urls": it.get("urls") or [None] * len(it["titulos"])})
    for k, e in enumerate(ev):
        e["orden"] = k
    return ev


def seleccion_agenda(cal: dict, maximo: int = MAX_EVENTOS) -> list[dict]:
    ev = _eventos(cal)
    elegidos = sorted(ev, key=lambda e: (PRIORIDAD.get(e["org"], 9), e["orden"]))[:maximo]
    return sorted(elegidos, key=lambda e: e["orden"])


def html_calendario(vista: dict, url_agenda: str | None = None) -> str:
    cal = vista.get("calendario") or {"estado": "no_disponible"}
    ver = (f'<div style="margin-top:6px;font-family:{F};font-size:13px"><a href="{escape(url_agenda)}" '
           f'style="color:{T["principal_2"]};text-decoration:none">Ver agenda completa →</a></div>') if url_agenda else ""
    cab = (f'<div style="margin:26px 0 6px;font-family:{F};font-size:12px;font-weight:700;letter-spacing:.06em;'
           f'text-transform:uppercase;color:{T["principal_1"]}">Agenda<span style="font-weight:400;color:{T["texto_3"]};'
           f'font-size:12px;text-transform:none;letter-spacing:0"> · hoy y esta semana</span></div>')
    if cal["estado"] == "no_disponible":
        return (cab + f'<p style="font-family:{F};color:{T["texto_2"]};font-size:13px;margin:4px 0 0">'
                'Calendario del INDEC no disponible hoy: no se muestran fechas de publicación.</p>' + ver)
    b = f'border-top:1px solid {T["principal_contexto"]}'
    filas = ""
    eventos = seleccion_agenda(cal)
    if not (cal.get("hoy")):
        filas += (f'<tr><td colspan="2" style="padding:4px 0 6px;font-size:13px;color:{T["texto_2"]}">'
                  'Hoy: sin publicaciones.</td></tr>')
    for e in eventos:
        titulos = " · ".join(_link(t, u) for t, u in zip(e["titulos"], e["urls"]))
        meta = " · ".join(escape(x) for x in (e["org"], e["hora"]) if x)
        filas += (f'<tr><td style="padding:6px 0;{b};width:74px;font-size:13px;color:{T["texto_2"]};vertical-align:top">'
                  f'{escape(e["dia"])}</td><td style="padding:6px 0;{b};font-size:14px;color:{T["texto"]}">{titulos}'
                  f'<span style="color:{T["texto_3"]};font-size:12px"> · {meta}</span></td></tr>')
    if not eventos:
        texto = "Sin eventos en lo que queda de la semana."
        if cal.get("proxima"):
            pr = cal["proxima"]
            texto += f' Próxima: {pr["titulo"]} · {pr["dia"]} · {pr["hora"]}.'
        filas += f'<tr><td colspan="2" style="padding:6px 0;font-size:13px;color:{T["texto_2"]};{b}">{escape(texto)}</td></tr>'
    if cal["estado"] == "cache_vieja":
        filas += (f'<tr><td colspan="2" style="padding:4px 0 0;font-size:12px;color:{T["texto_3"]}">Fechas según el '
                  f'calendario del INDEC bajado el {escape(cal["bajado"])} (no se pudo actualizar desde entonces).</td></tr>')
    return cab + _tabla(filas) + ver
