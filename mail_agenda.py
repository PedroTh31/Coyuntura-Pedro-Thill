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
    # El día en 5 datos (dia5.py): sólo el de hoy; nunca el de otro día como si fuera el de hoy.
    d5 = uc.get("dia5") if uc.get("fecha") == hoy_iso else None
    vista["dia5"] = d5 if d5 and d5.get("fecha") == hoy_iso and d5.get("items") else None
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


def _titulo_seccion(texto: str, sub: str = "") -> str:
    sub = f' <span style="font-weight:400;color:{T["texto_3"]};font-size:12px">· {escape(sub)}</span>' if sub else ""
    return (f'<tr><td colspan="3" style="padding:0 0 4px;font-size:15px;font-weight:700;'
            f'color:{T["texto"]}">{escape(texto)}{sub}</td></tr>')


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


def _bloque_dato_nuevo(p: dict, dashboard_url: str) -> str:
    ap = p["apertura"]
    cab = f'Dato nuevo · {escape(p["fuente"])}' + (f', publicado el {escape(p["publicado"])}' if p.get("publicado") else "")
    filas = (f'<tr><td colspan="3" style="padding:6px 12px 0;font-size:11px;color:{T["texto_3"]};'
             f'letter-spacing:.04em;text-transform:uppercase">{cab}</td></tr>'
             f'<tr><td colspan="3" style="padding:2px 12px 8px;font-size:20px;font-weight:700;'
             f'color:{T["principal_1"]}">{escape(ap["titular"])}</td></tr>')
    if ap.get("detalle"):
        filas += (f'<tr><td colspan="3" style="padding:0 12px 6px;font-size:13px;color:{T["texto_2"]}">'
                  f'{escape(ap["detalle"])}</td></tr>')
    for f in ap["filas"]:
        comp = " · ".join(escape(x) for x in (f.get("ref"), f.get("var")) if x)
        filas += (f'<tr><td style="padding:3px 12px;font-size:13px;color:{T["texto_2"]};width:150px">{escape(f["etiqueta"])}</td>'
                  f'<td style="padding:3px 8px 3px 0;font-size:14px;color:{T["texto"]};font-weight:700;width:95px;'
                  f'white-space:nowrap">{escape(f["valor"])}</td>'
                  f'<td style="padding:3px 0;font-size:13px;color:{T["texto_2"]}">{comp}</td></tr>')
    if p.get("url") or p.get("ancla"):   # E4: la página de la serie; si no hay, el #ancla de siempre
        url = f'{dashboard_url}{p["url"]}' if p.get("url") else f'{dashboard_url}#{p["ancla"]}'
        filas += (f'<tr><td colspan="3" style="padding:6px 12px 8px;font-size:12px"><a href="{escape(url)}" '
                  f'style="color:{T["principal_2"]};text-decoration:none">ver gráfico →</a></td></tr>')
    else:
        filas += '<tr><td colspan="3" style="height:8px;line-height:8px;font-size:0">&nbsp;</td></tr>'
    return _tabla(filas, f'margin-top:12px;border-left:4px solid {T["principal_1"]}')


BLOQUES = "▁▂▃▄▅▆▇█"


def spark_texto(valores: list, n: int = 12) -> str:
    """Tendencia con caracteres de bloque (los clientes de mail no muestran SVG): hasta `n` puntos, tomados parejos de
    la serie, el último siempre incluido."""
    v = [x for x in (valores or []) if x is not None]
    if len(v) < 2:
        return ""
    if len(v) > n:
        paso = (len(v) - 1) / (n - 1)
        v = [v[round(k * paso)] for k in range(n)]
    lo, hi = min(v), max(v)
    rng = (hi - lo) or 1
    return "".join(BLOQUES[round((x - lo) / rng * (len(BLOQUES) - 1))] for x in v)


FS = T["fuente_titulares"].replace('"', "'")   # serif dentro de style="..." (las comillas dobles lo cortarían)


def html_dia5(vista: dict, dashboard_url: str) -> str:
    """El día en 5 datos (las mismas filas de la home, Bloque 3 post-Twitter, alternativa C), arriba de todo. "" si no
    es de hoy."""
    d5 = vista.get("dia5")
    if not d5:
        return ""
    chips = {"nuevo": (f'background:{T["principal_1"]};color:#FFFFFF', "● Nuevo · INDEC"),
             "movimiento": (f'border:1px solid {T["principal_3"]};color:{T["principal_2"]}', "↕ Se movió")}
    sub = d5.get("sub") or (d5["cabecera"].split(" · ", 1)[1] if " · " in d5["cabecera"] else "")
    filas = _titulo_seccion(d5.get("titulo", "El día en 5 datos"), sub)
    for k, it in enumerate(d5["items"], 1):
        lead = k == 1
        chip = ""
        if it["tipo"] in chips:
            estilo, txt = chips[it["tipo"]]
            chip = (f' <span style="{estilo};font-size:9px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;'
                    f'border-radius:8px;padding:0 6px;white-space:nowrap">{txt}</span>')
        lbl = (f'<div style="font-size:10px;font-weight:700;color:{T["texto_3"]};letter-spacing:.06em;text-transform:uppercase">'
               f'{escape(it.get("etiqueta") or "")}{chip}</div>')
        texto = escape(it["texto"])
        if it.get("href"):
            texto = (f'<a href="{escape(dashboard_url + it["href"])}" style="color:{T["texto"]};text-decoration:none">'
                     f'{texto}</a>')
        var = ""
        if it.get("var_txt"):
            sube = it.get("dir", 0) > 0
            var = (f'<span style="color:{T["principal_1"] if sube else T["negativo"]}">{"▲" if sube else "▼"} '
                   f'{escape(it["var_txt"])}</span>')
        borde = f'border-bottom:1px solid {T["texto"] if lead else T["principal_contexto"]}'
        filas += (f'<tr><td style="padding:8px 8px 8px 0;width:20px;{borde};font-family:{FS};'
                  f'font-size:{20 if lead else 17}px;font-weight:700;color:{T["principal_1"] if lead else T["principal_3"]}">{k}</td>'
                  f'<td style="padding:8px 10px 8px 0;{borde}">{lbl}<div style="font-family:{FS};'
                  f'font-size:{17 if lead else 15}px;line-height:1.3;color:{T["texto"]}">{texto}</div></td>'
                  f'<td style="padding:8px 0;{borde};text-align:right;white-space:nowrap">'
                  f'<div style="font-size:{22 if lead else 17}px;font-weight:700;color:{T["principal_1"]}">{escape(it.get("valor_txt") or "")}</div>'
                  f'<div style="font-size:{14 if lead else 12}px;font-weight:700">{var}</div>'
                  f'<div style="font-size:10px;line-height:1;color:{T["principal_3"]};letter-spacing:-1px">{spark_texto(it.get("spark"))}</div></td></tr>')
    return _tabla(filas, "margin-top:14px")


def html_apertura(vista: dict, dashboard_url: str) -> str:
    salida = "".join(_bloque_dato_nuevo(p, dashboard_url) for p in vista["nuevos"])
    for p in vista["pendientes"]:
        titulo = p.get("titulo_publicado") or p["nombre_corto"]
        salida += _tabla(
            f'<tr><td style="padding:8px 12px;font-size:13px;color:{T["texto"]};border-top:1px solid {T["principal_contexto"]};'
            f'border-bottom:1px solid {T["principal_contexto"]}"><b style="color:{T["principal_1"]}">{escape(titulo)}</b> · '
            f'{escape(p["linea"])}</td></tr>', f'margin-top:12px;border-left:4px solid {T["principal_3"]}')
    return salida


def html_calendario(vista: dict) -> str:
    cal = vista.get("calendario") or {"estado": "no_disponible"}
    if cal["estado"] == "no_disponible":
        return (f'<p style="font-family:{F};color:{T["texto_2"]};font-size:13px;margin:14px 0 0">'
                'Calendario del INDEC no disponible hoy: no se muestran fechas de publicación.</p>')
    salida = ""
    if cal["hoy"]:
        filas = (f'<tr><td style="padding:8px 12px 2px;font-size:12px;font-weight:700;color:{T["principal_1"]};'
                 'letter-spacing:.04em;text-transform:uppercase">Hoy se publica</td></tr>')
        for it in cal["hoy"]:
            if it.get("externo"):   # Bloque F1: mismo formato, sin "el dato llega" (no actualiza el dashboard)
                hora = f' · {escape(it["hora"])}' if it["hora"] else ""
                filas += (f'<tr><td style="padding:2px 12px 9px;font-size:15px;color:{T["texto"]}">'
                          f'<b style="color:{T["principal_1"]}">{_link(it["titulo"], it.get("url"))}</b> · '
                          f'{escape(it["fuente"])}{hora}</td></tr>')
                continue
            filas += (f'<tr><td style="padding:2px 12px 9px;font-size:15px;color:{T["texto"]}">'
                      f'<b style="color:{T["principal_1"]}">{escape(it["titulo"])}</b> · {escape(it["fuente"])} · '
                      f'{escape(it["hora"])} <span style="font-size:12px;color:{T["texto_2"]}">· el dato llega en el '
                      'próximo mail</span></td></tr>')
        salida += _tabla(filas, f'margin-top:12px;background:{T["principal_contexto"]}')
    # Ronda post-Twitter, Bloque 1: Esta semana (mañana al viernes) y Próxima semana (lunes a viernes), sólo días con
    # eventos; una sección vacía no se imprime (el viernes queda sólo la próxima).
    borde = f'border-top:1px solid {T["principal_contexto"]}'
    filas = ""
    for clave, titulo, sub in (("esta_semana", "Esta semana", "publicaciones del INDEC y de otros organismos"),
                               ("proxima_semana", "Próxima semana", "")):
        items = cal.get(clave)
        if items is None and clave == "esta_semana":   # agenda de una versión anterior
            items = cal.get("semana") or []
        if not items:
            continue
        if filas:   # aire entre las dos semanas
            filas += '<tr><td colspan="3" style="padding:0;height:12px;line-height:12px;font-size:1px">&nbsp;</td></tr>'
        filas += _titulo_seccion(titulo, sub)
        for it in items:
            filas += (f'<tr><td style="padding:4px 0;width:80px;font-size:13px;color:{T["texto_2"]};{borde};vertical-align:top">'
                      f'{escape(it["dia"])}</td><td style="padding:4px 8px 4px 0;width:44px;white-space:nowrap;font-size:13px;color:{T["texto_2"]};'
                      f'{borde};vertical-align:top">{escape(it["hora"])}</td><td style="padding:4px 0;font-size:13px;'
                      f'color:{T["texto"]};{borde}">{"<br>".join(_link(t, u) for t, u in zip(it["titulos"], it.get("urls") or [None] * len(it["titulos"])))}</td></tr>')
    if not filas:
        filas = _titulo_seccion("Esta semana", "publicaciones del INDEC y de otros organismos")
        texto = "Sin eventos en lo que queda de la semana ni en la próxima."
        if cal.get("proxima"):
            pr = cal["proxima"]
            texto += f' Próxima: {pr["titulo"]} · {pr["dia"]} · {pr["hora"]}.'
        filas += f'<tr><td colspan="3" style="padding:4px 0;font-size:13px;color:{T["texto_2"]};{borde}">{escape(texto)}</td></tr>'
    if cal["estado"] == "cache_vieja":
        filas += (f'<tr><td colspan="3" style="padding:4px 0 0;font-size:12px;color:{T["texto_3"]}">Fechas según el '
                  f'calendario del INDEC bajado el {escape(cal["bajado"])} (no se pudo actualizar desde entonces).</td></tr>')
    return salida + _tabla(filas, "margin-top:14px")

