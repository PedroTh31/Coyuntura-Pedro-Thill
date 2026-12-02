"""El día en 5 datos (ronda Twitter, Bloque 1; criterio híbrido elegido por Pedro el 02/12/2026).

Cinco líneas, en español y en inglés, arriba de todo en la home, en el mail diario y para compartir en X
(texto de hasta 280 caracteres + imagen PNG):
  - FIJAS (bloque `home: dia_en_5: fijos:` del yaml): el titular por reglas de esas cards, todos los días.
  - VARIABLES (`variables:`, hoy 2): primero las publicaciones de la agenda del INDEC que entraron al monitor y
    salieron hace a lo sumo `ventana_habiles` días hábiles (su titular de "Último dato, en contexto", el mismo
    del "Dato nuevo" del mail), de la más reciente a la más vieja; si no alcanzan, las series diarias con
    titular que más se movieron en su último dato respecto de su variación habitual (|Δ| / desvío de las
    variaciones de los últimos 250 datos; Δ en % para niveles positivos, en diferencia para tasas, % y puntos).

Nada se recalcula: los textos son los titulares que ya muestra cada card (`titular`/`titular_en`) y la apertura
de la agenda (`agenda.armar_apertura`). Las cards con `aviso:` u `ocultar_variacion:` (datos en revisión) no
entran nunca como variables.
"""
from __future__ import annotations

import re
from datetime import date

import pandas as pd

import calendario_indec as C
import i18n

DIAS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
DIAS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LIMITE_TUIT = 280
LARGO_URL_TUIT = 23        # X cuenta cualquier link como 23 caracteres
VENTANA_MOVIMIENTO = 250   # variaciones con las que se mide la "habitual"
MIN_VARIACIONES = 30


def _num_en(t: str) -> str:
    return t.replace(".", "@").replace(",", ".").replace("@", ",")


def _es_tasa(unidad: str) -> bool:
    u = (unidad or "").lower()
    return "%" in u or "p.p" in u or u == "pp" or "puntos" in u or u == "pb"


def puntaje_movimiento(valores: pd.Series, unidad: str) -> float | None:
    """|último Δ| / desvío de los Δ anteriores (hasta 250). None si hay menos de 30 variaciones."""
    s = pd.Series(valores, dtype=float).dropna()
    if len(s) < MIN_VARIACIONES + 2:
        return None
    s = s.tail(VENTANA_MOVIMIENTO + 2)
    d = s.diff() if _es_tasa(unidad) or (s <= 0).any() else s.pct_change() * 100
    d = d.dropna()
    ultimo, previos = d.iloc[-1], d.iloc[:-1]
    desvio = previos.std()
    if not desvio or pd.isna(desvio):
        return None
    return abs(float(ultimo)) / float(desvio)


def _linea_card(card: dict) -> tuple[str, str]:
    """(ES, EN) de una card: su titular; si no tiene (rezago grave, sin dato de comparación), nombre y valor."""
    tit = card.get("titular")
    if tit and tit != card.get("nombre"):
        return tit, card.get("titular_en") or tit
    valor, unidad = str(card.get("valor") or ""), card.get("unidad") or ""
    es = f'{card["nombre"]}: {valor} {unidad}'.strip()
    en = f'{i18n.traducir(card["nombre"]) or card["nombre"]}: {_num_en(valor)} {i18n.traducir(unidad) or unidad}'.strip()
    return es, en


def _ultima_fecha(historico: pd.DataFrame, nombre: str):
    f = historico.loc[historico["indicador"] == nombre, "fecha"]
    return pd.to_datetime(f).max().date() if not f.empty else None


def _serie(historico: pd.DataFrame, nombre: str) -> pd.Series:
    g = historico[historico["indicador"] == nombre].sort_values("fecha")
    return pd.Series(g["valor"].values, index=pd.to_datetime(g["fecha"].values))


def nuevos(publicaciones: dict | None, hoy: date, ventana_habiles: int, no_habiles: set) -> list[dict]:
    """Publicaciones de la agenda incorporadas al monitor y publicadas hace <= `ventana_habiles` días hábiles,
    de la más reciente a la más vieja. Sólo las que tienen titular de apertura."""
    out = []
    for p in (publicaciones or {}).values():
        iso, ap = p.get("publicado_iso"), p.get("apertura") or {}
        if not iso or not ap.get("titular"):
            continue
        d = date.fromisoformat(iso)
        if d > hoy or C.sumar_dias_habiles(d, ventana_habiles, no_habiles) < hoy:
            continue
        out.append((d, p))
    out.sort(key=lambda x: x[0], reverse=True)
    return [{"tipo": "nuevo", "texto": p["apertura"]["titular"],
             "texto_en": p["apertura"].get("titular_en") or p["apertura"]["titular"],
             "href": p.get("url"), "publicado": d.isoformat()} for d, p in out]


def movimientos(cards: dict, indicadores: list[dict], historico: pd.DataFrame, excluir: set, cierre: date | None,
                frecuencia_de, serie_resumen) -> list[dict]:
    """Cards diarias con titular, ordenadas por puntaje de movimiento (mayor primero). Sólo las que tienen dato
    del mismo cierre que las fijas (ni más viejo: sería el movimiento de otro día)."""
    out = []
    for ind in indicadores:
        nombre = ind["nombre"]
        card = cards.get(nombre)
        if (card is None or nombre in excluir or not ind.get("titular_regla") or ind.get("aviso")
                or ind.get("ocultar_variacion") or ind.get("solo_referencia")):
            continue
        tit = card.get("titular")
        if not tit or tit == card.get("nombre"):
            continue
        resumen = serie_resumen(ind)
        s = _serie(historico, resumen)
        if s.empty or frecuencia_de(ind, pd.Series(s.index)) != "diaria":
            continue
        if cierre is not None and s.index.max().date() < cierre:
            continue
        p = puntaje_movimiento(s.values, card.get("unidad") or ind.get("unidad", ""))
        if p is None:
            continue
        out.append((p, {"tipo": "movimiento", "texto": tit, "texto_en": card.get("titular_en") or tit,
                        "href": f'serie/{card.get("slug", "")}/', "puntaje": round(p, 2)}))
    out.sort(key=lambda x: x[0], reverse=True)
    return [x for _, x in out]


def tuit(cabecera: str, lineas: list[str], url: str, patron_fecha: str) -> str:
    """Texto para X de hasta 280 caracteres (el link cuenta 23). Si no entra: primero saca de las líneas lo que
    matchea `patron_fecha` (la fecha del cierre, que ya está en la cabecera), después saca líneas desde la última."""
    def armar(ls):
        return cabecera + "\n\n" + "\n".join(f"• {l}" for l in ls) + "\n\n" + url

    def largo(ls):
        return len(armar(ls)) - len(url) + LARGO_URL_TUIT

    ls = list(lineas)
    if largo(ls) > LIMITE_TUIT:
        ls = [re.sub(patron_fecha, "", l) for l in ls]
    while len(ls) > 1 and largo(ls) > LIMITE_TUIT:
        ls.pop()
    return armar(ls)


def _fecha_cierre(conector: str, cierre: date | None) -> str:
    """Patrón de " el 01/12" / " on 01/12" (la fecha del cierre, no la de otro día); sin cierre, nada."""
    if cierre is None:
        return r"(?!)"
    return re.escape(f"{conector}{cierre:%d/%m}") + r"(?!\d)"


def armar(cfg: dict, cards: dict, indicadores: list[dict], historico: pd.DataFrame, publicaciones: dict | None,
          hoy: date, no_habiles: set, url_sitio: str, frecuencia_de, serie_resumen) -> dict | None:
    """{fecha, cierre, cabecera, cabecera_en, items: [{tipo, texto, texto_en, href}], tuit, tuit_en}.
    `cfg` = `home: dia_en_5:` del yaml. None si no hay ninguna línea."""
    if not cfg:
        return None
    por_nombre = {i["nombre"]: i for i in indicadores}
    items, cierres = [], []
    for nombre in cfg.get("fijos", []):
        card = cards.get(nombre)
        if card is None:
            print(f"::warning title=El día en 5 datos::'{nombre}' no tiene card en esta corrida")
            continue
        es, en = _linea_card(card)
        items.append({"tipo": "fijo", "texto": es, "texto_en": en, "href": f'serie/{card.get("slug", "")}/'})
        ind = por_nombre.get(nombre)
        f = _ultima_fecha(historico, serie_resumen(ind)) if ind else None
        if f:
            cierres.append(f)
    cierre = max(cierres) if cierres else None
    n_var = int(cfg.get("variables", 2))
    variables = nuevos(publicaciones, hoy, int(cfg.get("ventana_habiles", 3)), no_habiles)[:n_var]
    if len(variables) < n_var:
        variables += movimientos(cards, indicadores, historico, set(cfg.get("fijos", [])), cierre,
                                 frecuencia_de, serie_resumen)[:n_var - len(variables)]
    items += variables
    if not items:
        return None
    if cierre:
        cab = f"El día en 5 datos · cierre del {DIAS_ES[cierre.weekday()]} {cierre:%d/%m}"
        cab_en = f"The day in 5 figures · {DIAS_EN[cierre.weekday()]} {cierre:%d/%m} close"
    else:
        cab, cab_en = "El día en 5 datos", "The day in 5 figures"
    return {
        "fecha": hoy.isoformat(), "cierre": cierre.isoformat() if cierre else None,
        "cabecera": cab, "cabecera_en": cab_en, "items": items,
        # Si no entra, sólo se saca la fecha del cierre (ya está en la cabecera); un dato de otro día la conserva.
        "tuit": tuit(cab, [i["texto"] for i in items], url_sitio, _fecha_cierre(" el ", cierre)),
        "tuit_en": tuit(cab_en, [i["texto_en"] for i in items], url_sitio + "?lang=en", _fecha_cierre(" on ", cierre)),
    }
