"""El día en 5 datos (ronda Twitter, Bloque 1; lógica nueva de la ronda post-Twitter, Bloque 0.2/0.9, 08/12/2026).

Hasta cinco líneas, en español y en inglés, arriba de todo en la home, en el mail diario y para compartir en X
(texto de hasta 280 caracteres + imagen PNG). Reglas (decisión de Pedro):

- **Fecha de referencia = la última rueda real** (`rueda_de_referencia`): el último día hábil (calendario de
  feriados de calendario.yaml: no operan INDEC, BCRA ni BYMA) con datos de alguna serie candidata. Un día hábil
  cuenta recién desde las `HORA_CIERRE` (antes, su rueda no cerró). Los datos fechados en fines de semana o
  feriados (ArgentinaDatos repite el dólar todos los días) no se miran nunca.
- **Variación contra la rueda anterior** (no contra el día calendario anterior), con todas las series en la MISMA
  fecha: una serie sin dato en la rueda de referencia o en la anterior queda afuera.
- **La semana en 5 datos** si entre la rueda de referencia y hoy hay un fin de semana o 2+ días sin rueda: la
  variación es contra la última rueda de una semana antes. Los feriados de lunes a viernes se aclaran en la
  cabecera ("sin rueda lun 07 y mar 08 por feriado").
- **Selección** (bloque `home: dia_en_5:` del yaml): primero las categorías `fijos` (hoy dólar y riesgo país),
  sólo si se movieron; después los datos del INDEC publicados en el período (titular de "Último dato, en
  contexto", el mismo del "Dato nuevo" del mail); después la serie que más se movió de cada categoría que falte,
  y recién entonces una segunda de una categoría ya usada (nunca dos de `dolar`). "Se movió" = la variación
  redondeada como se muestra no es 0. "Lo que más se movió" = |variación| / desvío de las variaciones del mismo
  horizonte en las últimas 250 ruedas.
- Las series con `aviso:` u `ocultar_variacion:` (en la serie o en su card) no entran nunca.

Es una función de los datos: la corrida de las 06:30 del día siguiente arma lo mismo que la de la tarde (misma
rueda de referencia), con las fuentes que publican el cierre más tarde ya completas.
"""
from __future__ import annotations

from datetime import date, time, timedelta

import pandas as pd

import calendario_indec as C
import i18n
import sitio
import titulares as T

DIAS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
DIAS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LIMITE_TUIT = 280
LARGO_URL_TUIT = 23        # X cuenta cualquier link como 23 caracteres
VENTANA_MOVIMIENTO = 250   # variaciones con las que se mide la "habitual"
MIN_VARIACIONES = 30
HORA_CIERRE = time(17, 0)  # antes de esta hora, la rueda de hoy no cerró
MAX_DIAS_ATRAS = 15
NOTA = ("Cierre de la última rueda contra la anterior (o contra la semana, después de un fin de semana o de feriados): "
        "un solo dólar, sólo lo que se movió, primero lo que más se apartó de su variación habitual, y los datos del "
        "INDEC publicados en el período.")
NOTA_EN = ("Close of the last trading day against the previous one (or against the week, after a weekend or holidays): "
           "a single dollar rate, only what moved, first what moved most relative to its usual change, plus INDEC "
           "releases of the period.")


# ------------------------------------------------------------------------------------------------
# Calendario de ruedas
# ------------------------------------------------------------------------------------------------
def _habil(d: date, no_habiles: set) -> bool:
    return C.es_habil(d, no_habiles)


def rueda_anterior(d: date, no_habiles: set) -> date:
    d -= timedelta(days=1)
    while not _habil(d, no_habiles):
        d -= timedelta(days=1)
    return d


def rueda_de_referencia(fechas_con_datos: set, hoy: date, hora: time | None, no_habiles: set) -> date | None:
    """Última rueda con datos: día hábil <= hoy (hoy sólo desde HORA_CIERRE) en el que alguna serie candidata
    tiene un dato. None si no hay ninguna en MAX_DIAS_ATRAS días."""
    limite = hoy
    if hora is not None and hora < HORA_CIERRE:
        limite = hoy - timedelta(days=1)
    d = limite
    for _ in range(MAX_DIAS_ATRAS):
        if _habil(d, no_habiles) and d in fechas_con_datos:
            return d
        d -= timedelta(days=1)
    return None


def modo_semana(ref: date, hoy: date, no_habiles: set) -> bool:
    """True si entre la rueda de referencia y hoy (inclusive) hay un fin de semana o 2+ días sin rueda."""
    sin = [ref + timedelta(days=k) for k in range(1, (hoy - ref).days + 1)]
    sin = [d for d in sin if not _habil(d, no_habiles)]
    return any(d.weekday() >= 5 for d in sin) or len(sin) >= 2


def rueda_comparacion(ref: date, semana: bool, no_habiles: set) -> date:
    """La rueda anterior a la de referencia o, en modo semana, la última rueda de una semana antes."""
    if not semana:
        return rueda_anterior(ref, no_habiles)
    d = ref - timedelta(days=7)
    while not _habil(d, no_habiles):
        d -= timedelta(days=1)
    return d


def feriados_entre(desde: date, hasta: date, no_habiles: set) -> list[date]:
    """Días de lunes a viernes sin rueda en (desde, hasta]."""
    return [desde + timedelta(days=k) for k in range(1, (hasta - desde).days + 1)
            if (desde + timedelta(days=k)).weekday() < 5 and (desde + timedelta(days=k)) in no_habiles]


def _lista_dias(ds: list[date], dias: list[str], y: str) -> str:
    t = [f"{dias[d.weekday()]} {d:%d}" for d in ds]
    return t[0] if len(t) == 1 else ", ".join(t[:-1]) + f" {y} " + t[-1]


# ------------------------------------------------------------------------------------------------
# Variaciones
# ------------------------------------------------------------------------------------------------
def tipo_cambio(unidad: str) -> str:
    """'pp' (tasas y %), 'pb' (puntos básicos: diferencia en puntos) o 'pct' (niveles: variación %)."""
    u = (unidad or "").lower()
    if T.es_porcentaje(unidad):
        return "pp"
    if "básicos" in u or u.strip() == "pb":
        return "pb"
    return "pct"


def _dec_cambio(kind: str, unidad: str) -> int:
    return 0 if kind == "pb" else (T.decimales(unidad) if kind == "pp" else 1)


def cambio(v: float, v0: float, kind: str) -> float | None:
    if kind == "pct":
        return None if not v0 or v0 <= 0 or v <= 0 else (v / v0 - 1) * 100
    return v - v0


def puntaje_movimiento(valores: pd.Series, kind: str, paso: int = 1) -> float | None:
    """|último Δ| / desvío de los Δ anteriores del mismo horizonte (`paso` ruedas, hasta 250). None con menos de
    30 variaciones."""
    s = pd.Series(valores, dtype=float).dropna()
    if len(s) < MIN_VARIACIONES + paso + 1:
        return None
    s = s.tail(VENTANA_MOVIMIENTO + paso + 1)
    d = s.pct_change(paso) * 100 if kind == "pct" else s.diff(paso)
    d = d.dropna()
    ultimo, previos = d.iloc[-1], d.iloc[:-1]
    desvio = previos.std()
    if not desvio or pd.isna(desvio):
        return None
    return abs(float(ultimo)) / float(desvio)


def _ruedas(historico: pd.DataFrame, serie: str, hasta: date, no_habiles: set) -> pd.Series:
    """Valores de la serie sólo en días con rueda, hasta `hasta` inclusive."""
    g = historico[historico["indicador"] == serie]
    s = pd.Series(g["valor"].values, index=pd.to_datetime(g["fecha"].values).date).dropna()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s[[(d <= hasta and _habil(d, no_habiles)) for d in s.index]]


# ------------------------------------------------------------------------------------------------
# Textos
# ------------------------------------------------------------------------------------------------
def _sujeto_en(sujeto: str) -> str:
    return i18n.traducir(sujeto) or sujeto


def texto_linea(sujeto: str, cfg: dict, unidad: str, valor: float, var: float, kind: str,
                semana: bool) -> tuple[str, str]:
    """("El dólar MEP sube 1,2% a $ 1.480", "The MEP dollar rises 1.2% to ARS 1,480")."""
    dec = _dec_cambio(kind, unidad)
    sube = var > 0
    verbo = T._v(sujeto, "sube" if sube else "baja", "suben" if sube else "bajan")
    plural = T._genero_numero(sujeto)[1] == "p"
    verbo_en = ("rise" if plural else "rises") if sube else ("fall" if plural else "falls")
    if kind == "pct":
        c_es, c_en = T.fmt(abs(var), dec) + "%", T.fmt_en(abs(var), dec) + "%"
    elif kind == "pp":
        c_es, c_en = T.fmt(abs(var), dec) + " pp", T.fmt_en(abs(var), dec) + " pp"
    else:
        c_es, c_en = T.fmt(abs(var), 0) + " puntos", T.fmt_en(abs(var), 0) + " points"
    if kind == "pb":
        n_es, n_en = T.fmt(valor, 0), T.fmt_en(valor, 0)
    else:
        n_es, n_en = T._nivel(cfg, valor, unidad), T._nivel_en(cfg, valor, unidad)
    per_es, per_en = (" en la semana", " this week") if semana else ("", "")
    return (f"{sujeto} {verbo} {c_es}{per_es} a {n_es}",
            T._mayus(f"{_sujeto_en(sujeto)} {verbo_en} {c_en}{per_en} to {n_en}"))


# ------------------------------------------------------------------------------------------------
# Presentación (ronda post-Twitter, Bloque 3, alternativa C elegida por Pedro): rótulo, valor, variación con signo
# y la tendencia (últimas SPARK_RUEDAS ruedas; datos del INDEC, últimos SPARK_PERIODOS períodos)
# ------------------------------------------------------------------------------------------------
SPARK_RUEDAS, SPARK_PERIODOS = 22, 12


def etiquetas(texto: str, texto_en: str | None = None) -> tuple[str, str]:
    return texto, texto_en or i18n.traducir(texto) or texto


def var_txt(var: float, kind: str, unidad: str) -> tuple[str, str]:
    """("−2,4 pp", "−2.4 pp"): con signo (− tipográfico), en la unidad del cambio."""
    dec = _dec_cambio(kind, unidad)
    signo = "+" if var > 0 else "−"
    suf, suf_en = {"pct": ("%", "%"), "pp": (" pp", " pp"), "pb": (" pb", " bp")}[kind]
    return signo + T.fmt(abs(var), dec) + suf, signo + T.fmt_en(abs(var), dec) + suf_en


def valor_txt(v: float, kind: str, unidad: str, fmt_cfg: dict) -> tuple[str, str]:
    if kind == "pb":
        return T.fmt(v, 0), T.fmt_en(v, 0)
    return T._nivel(fmt_cfg, v, unidad), T._nivel_en(fmt_cfg, v, unidad)


def _spark(valores) -> list[float]:
    return [round(float(x), 4) for x in valores]


def _desde_fila(fila: dict) -> tuple[str, str, int]:
    """Variación de una fila de apertura ("▲ 0,3 pp") -> ("+0,3 pp", "+0.3 pp", 1)."""
    v = (fila.get("var") or "").strip()
    if not v or v[0] not in "▲▼":
        return "", "", 0
    d = 1 if v[0] == "▲" else -1
    resto = v[1:].strip()
    es = ("+" if d > 0 else "−") + resto
    return es, es.replace(".", "@").replace(",", ".").replace("@", ","), d


# ------------------------------------------------------------------------------------------------
# Candidatas
# ------------------------------------------------------------------------------------------------
def _contenedora(serie: str, indicadores: list[dict]) -> dict | None:
    """La card que muestra la serie: la propia (si tiene card) o la primera vista que la nombra."""
    for ind in indicadores:
        if ind["nombre"] == serie and not ind.get("solo_componente") and not ind.get("solo_referencia"):
            return ind
    for ind in indicadores:
        barras = ind.get("barras") if isinstance(ind.get("barras"), list) else []   # `barras: true` = barras simples
        nombres = list(ind.get("series") or []) + [b.get("serie") for b in barras if isinstance(b, dict)]
        nombres += [ind.get(k) for k in ("linea", "linea_izq", "linea_der")]
        if serie in nombres:
            return ind
    return None


def linea_serie(entrada: dict, por_nombre: dict, indicadores: list[dict], historico: pd.DataFrame, ref: date,
                comp: date, semana: bool, no_habiles: set) -> dict | None:
    """Línea de una serie candidata, o None si no tiene dato en las dos ruedas, no se movió o está en revisión."""
    serie = entrada["serie"]
    ind = por_nombre.get(serie)
    card = _contenedora(serie, indicadores)
    if ind is None:
        return None
    for x in (ind, card):
        if x and (x.get("aviso") or x.get("ocultar_variacion")):
            return None
    s = _ruedas(historico, serie, ref, no_habiles)
    if ref not in s.index or comp not in s.index:
        return None
    unidad = ind.get("unidad", "")
    kind = tipo_cambio(unidad)
    v, v0 = float(s[ref]), float(s[comp])
    var = cambio(v, v0, kind)
    if var is None or T.redondear(var, _dec_cambio(kind, unidad)) == 0:
        return None
    sujeto = entrada.get("sujeto") or ind.get("titular_sujeto") or serie
    fmt_cfg = {"titular_formato": entrada.get("formato") or ind.get("titular_formato")}
    es, en = texto_linea(sujeto, fmt_cfg, unidad, v, var, kind, semana)
    paso = max(1, len([d for d in s.index if comp < d <= ref]))
    p = puntaje_movimiento(s[s.index <= ref].values, kind, paso)
    href = f"serie/{sitio.slug(card['nombre'], card)}/" if card else None
    et, et_en = etiquetas(entrada.get("etiqueta") or serie, entrada.get("etiqueta_en"))
    vt, vt_en = valor_txt(v, kind, unidad, fmt_cfg)
    ct, ct_en = var_txt(var, kind, unidad)
    return {"tipo": "movimiento", "serie": serie, "texto": es, "texto_en": en, "href": href,
            "valor": round(v, 4), "variacion": round(var, 4), "kind": kind, "puntaje": round(p, 2) if p else 0.0,
            "etiqueta": et, "etiqueta_en": et_en, "valor_txt": vt, "valor_txt_en": vt_en, "var_txt": ct,
            "var_txt_en": ct_en, "dir": 1 if var > 0 else -1, "spark": _spark(s[s.index <= ref].tail(SPARK_RUEDAS).values)}


def nuevos(publicaciones: dict | None, desde: date, hasta: date, historico: pd.DataFrame | None = None) -> list[dict]:
    """Publicaciones del INDEC incorporadas al monitor y publicadas en (desde, hasta], de la más reciente a la más
    vieja. Sólo las que tienen titular de apertura. Valor, variación y tendencia: la primera fila de la apertura."""
    out = []
    for p in (publicaciones or {}).values():
        iso, ap = p.get("publicado_iso"), p.get("apertura") or {}
        if not iso or not ap.get("titular"):
            continue
        d = date.fromisoformat(iso)
        if desde < d <= hasta:
            out.append((d, p))
    out.sort(key=lambda x: x[0], reverse=True)
    items = []
    for d, p in out:
        fila = (p["apertura"].get("filas") or [{}])[0]
        serie_fila = (p["apertura"].get("series") or [None])[0]
        ct, ct_en, dr = _desde_fila(fila)
        spark = []
        if historico is not None and serie_fila:
            g = historico[historico["indicador"] == serie_fila].sort_values("fecha")
            spark = _spark(g["valor"].dropna().tail(SPARK_PERIODOS).values)
        et, et_en = etiquetas(p.get("nombre_corto") or "INDEC")
        vt = fila.get("valor") or ""
        items.append({"tipo": "nuevo", "texto": p["apertura"]["titular"],
                      "texto_en": p["apertura"].get("titular_en") or p["apertura"]["titular"],
                      "href": p.get("url"), "publicado": d.isoformat(), "etiqueta": et, "etiqueta_en": et_en,
                      "valor_txt": vt, "valor_txt_en": vt.replace(".", "@").replace(",", ".").replace("@", ","),
                      "var_txt": ct, "var_txt_en": ct_en, "dir": dr, "spark": spark})
    return items


def seleccionar(por_cat: dict[str, list[dict]], fijos: list[str], nuevos_: list[dict], maximo: int,
                una_sola: set, max_por_categoria: int = 2) -> list[dict]:
    """Fijas (si se movieron) -> datos nuevos -> la mejor de cada categoría que falte -> segundas (nunca de
    `una_sola`, a lo sumo `max_por_categoria` por categoría). Dentro de cada paso, por puntaje."""
    orden = {c: sorted(ls, key=lambda x: -x["puntaje"]) for c, ls in por_cat.items()}
    items, usadas = [], set()
    for c in fijos:
        if orden.get(c) and len(items) < maximo:
            items.append(dict(orden[c][0], tipo="fijo", categoria=c))
            usadas.add(c)
    items += nuevos_[:maximo - len(items)]
    resto = sorted(((c, ls[0]) for c, ls in orden.items() if ls and c not in usadas), key=lambda x: -x[1]["puntaje"])
    for c, it in resto:
        if len(items) >= maximo:
            break
        items.append(dict(it, categoria=c))
        usadas.add(c)
    segundas = sorted(((c, it) for c, ls in orden.items() if c not in una_sola for it in ls[1:max_por_categoria]),
                      key=lambda x: -x[1]["puntaje"])
    for c, it in segundas:
        if len(items) >= maximo:
            break
        items.append(dict(it, categoria=c))
    return items


# ------------------------------------------------------------------------------------------------
# Armado
# ------------------------------------------------------------------------------------------------
def tuit(cabecera: str, lineas: list[str], url: str) -> str:
    """Texto para X de hasta 280 caracteres (el link cuenta 23). Si no entra, saca líneas desde la última."""
    def armar_(ls):
        return cabecera + "\n\n" + "\n".join(f"• {l}" for l in ls) + "\n\n" + url

    def largo(ls):
        return len(armar_(ls)) - len(url) + LARGO_URL_TUIT

    ls = list(lineas)
    while len(ls) > 1 and largo(ls) > LIMITE_TUIT:
        ls.pop()
    return armar_(ls)


def armar(cfg: dict, indicadores: list[dict], historico: pd.DataFrame, publicaciones: dict | None, hoy: date,
          no_habiles: set, url_sitio: str, hora: time | None = None) -> dict | None:
    """{fecha, cierre, comparacion, semana, titulo(_en), sub(_en), cabecera(_en), items, tuit(_en), nota(_en)}.
    `cfg` = `home: dia_en_5:` del yaml; `indicadores` = todas las listas (macro y financiera, con los
    solo_componente). None si no hay rueda de referencia o ninguna línea."""
    if not cfg or not cfg.get("categorias"):
        return None
    por_nombre = {}
    for ind in indicadores:
        por_nombre.setdefault(ind["nombre"], ind)
    cats = cfg["categorias"]
    series = [e["serie"] for ls in cats.values() for e in ls]
    fechas = set(pd.to_datetime(historico.loc[historico["indicador"].isin(series), "fecha"]).dt.date)
    ref = rueda_de_referencia(fechas, hoy, hora, no_habiles)
    if ref is None:
        return None
    semana = modo_semana(ref, hoy, no_habiles)
    comp = rueda_comparacion(ref, semana, no_habiles)
    por_cat = {}
    for c, ls in cats.items():
        lineas = [linea_serie(e, por_nombre, indicadores, historico, ref, comp, semana, no_habiles) for e in ls]
        por_cat[c] = [x for x in lineas if x]
    maximo = int(cfg.get("maximo", 5))
    items = seleccionar(por_cat, list(cfg.get("fijos", [])), nuevos(publicaciones, comp, max(ref, hoy), historico), maximo,
                        set(cfg.get("una_sola", ["dolar"])), int(cfg.get("max_por_categoria", 2)))
    if not items:
        return None
    feriados = feriados_entre(comp if not semana else ref, hoy, no_habiles)
    if semana:
        titulo, titulo_en = "La semana en 5 datos", "The week in 5 figures"
        sub, sub_en = (f"al cierre del {DIAS_ES[ref.weekday()]} {ref:%d/%m}",
                       f"as of {DIAS_EN[ref.weekday()]} {ref:%d/%m} close")
    else:
        titulo, titulo_en = "El día en 5 datos", "The day in 5 figures"
        sub, sub_en = (f"cierre del {DIAS_ES[ref.weekday()]} {ref:%d/%m}", f"{DIAS_EN[ref.weekday()]} {ref:%d/%m} close")
    if feriados:
        sub += f" · sin rueda {_lista_dias(feriados, DIAS_ES, 'y')} por feriado"
        sub_en += f" · no trading {_lista_dias(feriados, DIAS_EN, 'and')} (holiday)"
    cab, cab_en = f"{titulo} · {sub}", f"{titulo_en} · {sub_en}"
    return {
        "fecha": hoy.isoformat(), "cierre": ref.isoformat(), "comparacion": comp.isoformat(), "semana": semana,
        "titulo": titulo, "titulo_en": titulo_en, "sub": sub, "sub_en": sub_en,
        "cabecera": cab, "cabecera_en": cab_en, "items": items, "nota": NOTA, "nota_en": NOTA_EN,
        "tuit": tuit(cab, [i["texto"] for i in items], url_sitio),
        "tuit_en": tuit(cab_en, [i["texto_en"] for i in items], url_sitio + "?lang=en"),
    }


