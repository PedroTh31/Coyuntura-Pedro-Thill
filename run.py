"""
run.py  ·  Punto de entrada.  Corré:  python run.py

Flujo:
  1. lee indicadores.yaml
  2. trae cada serie de su fuente (con la historia completa)
  3. calcula las series DERIVADAS (M1 = suma de componentes; salario real = nominal/IPC)
  4. mergea con el histórico guardado (sin perder datos viejos)
  5. regenera los CSV (largo + ancho) y el dashboard HTML
"""
import dataclasses
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import yaml
import pandas as pd

from fetchers import (traer, fetch_datos_gob, fetch_dolar, fetch_bcra,
                       fetch_bcra_organismos_internacionales, fetch_bcra_swap_china,
                       fetch_deuda_bruta, fetch_mae_bono_campo, fetch_mae_flujofondos_ticker,
                       fetch_data912, hoy_ar)
import storage
import bonos_usd
import mercado_hoy
import acciones
import cruces
import curva_pesos
import futuros
import pagos
import deuda_pesos
import vencimientos_deuda
import informes
import comex_resumen
import comex_sectores
import deuda_tenedores
import cal_tesoro
import calendario_externo
import fetchers
import requests
import dashboard
import frescura
import agenda
import calendario_indec
import pagina_calendario
import pagina_home
import descargas
import i18n
import sitio
import temas
import fuentes_indec
import fuentes_datos_gob
import fuentes_trabajo
import fuentes_mercados
import fuentes_itcrm
import monedas
import red
import corridas

RAIZ = Path(__file__).resolve().parent
CONFIG = RAIZ / "indicadores.yaml"
# Marca de la última corrida completa del pipeline. La lee enviar_mail.py para decidir si
# puede mandar con los datos ya commiteados o si tiene que correr run.py como fallback
# (PROMPT_mail_v3.md, Bloque 1.2). Sólo se escribe si el pipeline llegó al final.
ULTIMA_CORRIDA = RAIZ / "data" / "ultima_corrida.json"
ZONA_AR = ZoneInfo("America/Argentina/Buenos_Aires")
# Resolver de series del INDEC (API primaria + fallback, Bloque A de PROMPT_ronda_macro_indec.md).
# Se crea en main(); _dg() lo usa en lugar de fetch_datos_gob() para los ids con equivalencia.
_RESOLVER = None
# Fallback de la API de series de datos.gob.ar al CSV de distribución (#21 de PENDIENTES): toda serie de
# datos.gob.ar pasa por acá (directas, componentes de `calculo:` y el fallback de las del INDEC).
_RESOLVER_DG = None


def _dg(serie_id, start):
    """fetch_datos_gob con la API del INDEC como primaria si el id tiene equivalencia en el yaml."""
    return _RESOLVER.serie_dg(serie_id, start) if _RESOLVER else fetch_datos_gob(serie_id, start)


def _dg_directo(serie_id, start):
    """datos.gob.ar sin pasar por la API del INDEC, con el fallback al CSV de distribución."""
    return _RESOLVER_DG.serie(serie_id, start) if _RESOLVER_DG else fetch_datos_gob(serie_id, start)


def _fuente_de(ind: dict) -> str:
    """Etiqueta de fuente para agrupar el estado de la corrida (ej. 'datos_gob', 'calculo:real')."""
    if "calculo" in ind:
        return f"calculo:{ind['calculo']}"
    if ind.get("fuente_primaria"):
        return ind["fuente_primaria"]
    return ind.get("fuente", "desconocida")


def escribir_ultima_corrida(por_fuente: dict, problemas: list, estado: str, fuentes_indec_usadas=None,
                            agenda_mail=None, datos_gob_csv=None, datos_gob_descartados=None, trabajo_ripte=None,
                            mercados=None, modo="completa", previa=None, reintentados=None):
    ahora = datetime.now(ZONA_AR)
    # Bloque 7 (post-Twitter): una corrida liviana conserva los datos de la última completa (la que decide si la
    # próxima puede ser liviana y si el mail tiene datos frescos).
    if modo == "completa":
        ultima_completa = {"fecha": ahora.date().isoformat(), "hora": ahora.strftime("%H:%M:%S"), "estado": estado}
    else:
        ultima_completa = corridas.ultima_completa(previa)
    datos = {
        "fecha": ahora.date().isoformat(),
        "hora": ahora.strftime("%H:%M:%S"),
        "zona": "America/Argentina/Buenos_Aires",
        "estado": estado,  # "ok" | "parcial" | "sin_datos"
        "modo": modo,      # "completa" | "liviana" (corridas.py)
        "ultima_completa": ultima_completa,
        "reintentados": sorted(reintentados) if reintentados is not None else None,
        "disparo": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "por_fuente": dict(sorted(por_fuente.items())),
        "problemas": [{"indicador": n, "motivo": m} for n, m in problemas],
        # Qué fuente se usó en ESTA corrida para cada serie del INDEC (API o fallback, y por qué).
        "fuentes_indec": fuentes_indec_usadas or {},
        # Series de datos.gob.ar que en ESTA corrida salieron del CSV de distribución: motivo,
        # indicadores que las usan y racha de corridas seguidas (fuentes_datos_gob.py).
        "datos_gob_csv": datos_gob_csv or {},
        # Períodos del CSV descartados porque repetían exactamente el valor anterior (guarda anti-RIPTE).
        "datos_gob_csv_descartados": datos_gob_descartados or {},
        # RIPTE de la Secretaría de Trabajo (fuentes_trabajo.py): de dónde salió en ESTA corrida (pdf, pdf_cache,
        # tabla o error), motivo y racha de corridas seguidas sin el PDF.
        "trabajo_ripte": trabajo_ripte,
        # Mercados (fuentes_mercados.py): de dónde salió el UST (tesoro, h15 o error), extras de run.py
        # mostrados con su último dato válido y las alertas de la corrida.
        "mercados": mercados,
        # Bloque B3: calendario, estado de cada publicación y avisos de frescura para el mail diario
        # (agenda.py). El mail no recalcula nada: si falta (o la corrida no es de hoy), no muestra fechas.
        "agenda": agenda_mail,
        # Servidores que fallaron red.UMBRAL veces seguidas: el resto de la corrida no les pidió (red.py).
        "servidores_caidos": red.caidos(),
    }
    ULTIMA_CORRIDA.parent.mkdir(exist_ok=True)
    ULTIMA_CORRIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Estado de la corrida -> {ULTIMA_CORRIDA.relative_to(RAIZ)} ({estado})")


# Snapshots del día (sin historia propia en la fuente): nunca se guardan puntos de fines de semana ni feriados
# (bloque MAE, decisión de Pedro del 08/11/2026). Las cauciones salen del histórico de cierre del MAE, que sólo
# trae días operados, pero pasan igual por la guarda.
FUENTES_SNAPSHOT = {"mae_bono", "mae_resumen", "mae_caucion"}
CALCULOS_SNAPSHOT: set[str] = set()   # el spread dejó de ser snapshot: la TIR sale de cierres de BYMA con fecha (#28)


def es_snapshot_diario(ind: dict) -> bool:
    return ind.get("fuente") in FUENTES_SNAPSHOT or ind.get("calculo") in CALCULOS_SNAPSHOT


def solo_habiles(serie: pd.DataFrame, no_habiles: set) -> tuple[pd.DataFrame, list]:
    """(serie sin las filas de días no hábiles, fechas descartadas)."""
    habil = serie["fecha"].map(lambda f: calendario_indec.es_habil(pd.Timestamp(f).date(), no_habiles))
    return serie[habil], [pd.Timestamp(f).date() for f in serie.loc[~habil, "fecha"]]


def _fila(serie, ind):
    return (serie.assign(indicador=ind["nombre"], bloque=ind["bloque"],
                         unidad=ind.get("unidad", ""))
            [["fecha", "indicador", "bloque", "unidad", "valor"]])


def _lado(ind, clave, start):
    """Un lado de un cálculo: `<clave>: {fuente...}` (sub-indicador: `fuente_primaria: indec_api` va por el resolver del
    INDEC, el resto por `traer`), `<clave>_ids: [...]` (suma de varios ids de datos.gob.ar, por fecha) o `<clave>_id`."""
    sub = ind.get(clave)
    if isinstance(sub, dict):
        if sub.get("fuente_primaria") == "indec_api":
            return _RESOLVER.serie_directa(dict(sub, nombre=sub.get("nombre") or f"{ind['nombre']} ({clave})"), start)
        return traer(sub, start)
    if ind.get(f"{clave}_ids"):
        partes = [_dg(i, start).set_index("fecha")["valor"] for i in ind[f"{clave}_ids"]]
        s = pd.concat(partes, axis=1, join="inner").sum(axis=1)
        return s.rename_axis("fecha").reset_index(name="valor")
    return _dg(ind[f"{clave}_id"], start)


def _pct_pbi(num, pbi, flujo):
    """Bloque 8 post-Twitter: % del PBI nominal anual. El PIB trimestral a precios corrientes del INDEC (dataset 4.4) viene
    en VALORES ANUALIZADOS (cada trimestre ~ el PBI de un año), así que el PBI anual es el PROMEDIO de los últimos 4
    trimestres. Una serie mensual: un STOCK (base monetaria, M2) entra como promedio del trimestre; un FLUJO
    (recaudación), como la suma de los últimos 12 meses; sólo trimestres completos. Una serie ya trimestral del mismo
    dataset (inversión, también anualizada) entra como promedio de los últimos 4 trimestres."""
    s = num.assign(fecha=pd.to_datetime(num["fecha"])).set_index("fecha")["valor"].sort_index()
    mensual = len(s) > 1 and s.index.to_series().diff().median() < pd.Timedelta(days=45)
    q = s.resample("QS")
    n = q.count()
    trim = (q.sum() if flujo and mensual else q.mean())[n >= (3 if mensual else 1)]
    if flujo and mensual:
        trim = trim.rolling(4, min_periods=4).sum()
    elif not mensual:
        trim = trim.rolling(4, min_periods=4).mean()
    p = pbi.assign(fecha=pd.to_datetime(pbi["fecha"])).set_index("fecha")["valor"].sort_index()
    anual = p.rolling(4, min_periods=4).mean()
    r = (trim / anual * 100).dropna()
    return r.rename_axis("fecha").reset_index(name="valor")


def empalmar(nueva: pd.DataFrame, vieja: pd.DataFrame, anio_enlace: int) -> pd.DataFrame:
    """Bloque 10b post-Twitter: empalme hacia atrás. Desde el año de enlace, la serie nueva tal cual; antes, la vieja
    multiplicada por (promedio de la nueva en el año de enlace / promedio de la vieja en ese año): conserva las
    variaciones de la vieja y no tiene salto en el enlace. Promedio del año entero para no mezclar estacionalidad."""
    n = nueva.assign(fecha=pd.to_datetime(nueva["fecha"])).set_index("fecha")["valor"].sort_index()
    v = vieja.assign(fecha=pd.to_datetime(vieja["fecha"])).set_index("fecha")["valor"].sort_index()
    an, av = n[n.index.year == anio_enlace], v[v.index.year == anio_enlace]
    if len(an) == 0 or len(an) != len(av):
        raise ValueError(f"empalme: el año {anio_enlace} no está completo en las dos series")
    previa = v[v.index.year < anio_enlace] * (an.mean() / av.mean())
    return pd.concat([previa, n[n.index.year >= anio_enlace]]).rename_axis("fecha").reset_index(name="valor")


def contribucion_ia(partes: list[tuple[pd.DataFrame, int]], pbi: pd.DataFrame, resto: bool = False) -> pd.DataFrame:
    """Bloque 10b post-Twitter: contribución al crecimiento interanual del PBI real, en puntos porcentuales:
    (X_t − X_{t−1 año}) / PBI_{t−1 año} × 100, con X = suma de las partes con su signo (importaciones: −1). Con
    `resto`, X = PBI − esa suma (variación de existencias, discrepancia estadística y objetos valiosos): así las
    contribuciones suman exactamente el crecimiento del PBI."""
    p = pbi.assign(fecha=pd.to_datetime(pbi["fecha"])).set_index("fecha")["valor"].sort_index()
    x = None
    for df, signo in partes:
        s = df.assign(fecha=pd.to_datetime(df["fecha"])).set_index("fecha")["valor"].sort_index() * signo
        x = s if x is None else x.add(s, fill_value=None)
    x = (p - x) if resto else x
    x, p = x.dropna(), p.reindex(x.dropna().index)
    prev = lambda s: s.rename(index=lambda f: f + pd.DateOffset(years=1))
    r = ((x - prev(x).reindex(x.index)) / prev(p).reindex(x.index) * 100).dropna()
    return r.rename_axis("fecha").reset_index(name="valor")


def _calcular(ind, start):
    """Series derivadas: 'suma' (ej. M1) o 'real' (ej. salario real deflactado por IPC)."""
    tipo = ind["calculo"]
    if tipo == "empalme":   # `nueva` y `vieja` (lados de _lado: `<lado>_id` o `<lado>: {...}`) + `anio_enlace`
        desde = ind.get("desde_historia") or start
        return empalmar(_lado(ind, "nueva", desde), _lado(ind, "vieja", desde), int(ind["anio_enlace"]))
    if tipo == "itcrm":   # planilla del BCRA hasta el último mes con precios + estimación propia (fuentes_itcrm.py)
        return fuentes_itcrm.serie_estimada(ind["campo"], _dg(ind["ipc_id"], None), ind.get("desde_historia") or start,
                                            por_mes=ind.get("agregacion_mensual") == "promedio_corridos")
    if tipo == "contribucion_ia":   # `componentes: [{id, signo}]` + `pbi_id` (+ `resto: true`)
        partes = [(_dg(c["id"], start), int(c.get("signo", 1))) for c in ind["componentes"]]
        return contribucion_ia(partes, _dg(ind["pbi_id"], start), bool(ind.get("resto")))
    if tipo == "promedio_historico":
        # Bloque 10 post-Twitter: línea de referencia = promedio de TODA la historia de `base` (repetido en cada fecha;
        # cambia un poco con cada dato nuevo y el merge pisa las fechas repetidas).
        b = _lado(ind, "base", start)
        return b.assign(valor=float(b["valor"].mean()))[["fecha", "valor"]]
    if tipo == "pct_pbi":
        # `numerador` (como en `ratio`) sobre el PBI nominal anual (`pbi_id`, trimestral); `flujo: true` = suma.
        return _pct_pbi(_lado(ind, "numerador", start), _dg(ind["pbi_id"], start), bool(ind.get("flujo")))
    if tipo == "suma":
        partes = [_dg(cid, start) for cid in ind["componentes"]]
        s = partes[0].rename(columns={"valor": "v0"})[["fecha", "v0"]]
        for k, d in enumerate(partes[1:], 1):
            s = s.merge(d.rename(columns={"valor": f"v{k}"})[["fecha", f"v{k}"]],
                        on="fecha", how="inner")
        cols = [c for c in s.columns if c.startswith("v")]
        s["valor"] = s[cols].sum(axis=1)
        return s[["fecha", "valor"]]
    if tipo == "resta":
        a = _dg(ind["minuendo_id"], start).rename(columns={"valor": "a"})
        b = _dg(ind["sustraendo_id"], start).rename(columns={"valor": "b"})
        s = a.merge(b, on="fecha", how="inner")
        s["valor"] = s["a"] - s["b"]
        return s[["fecha", "valor"]]
    if tipo == "ratio":
        # Cociente de dos series (ej. salario / costo de una canasta): numerador / denominador, sin
        # rebase ni indexar -- el valor crudo del cociente es la unidad que importa (ej. "canastas que
        # compra un salario"). Cada lado es un id de datos_gob (`numerador_id`) o una fuente propia
        # declarada como sub-indicador (`numerador: {fuente: ...}`, ej. el RIPTE de la Secretaría de Trabajo).
        num = _lado(ind, "numerador", start).rename(columns={"valor": "num"})
        den = _lado(ind, "denominador", start).rename(columns={"valor": "den"})
        s = num.merge(den, on="fecha", how="inner").sort_values("fecha")
        s = s[s["den"] > 0]
        s["valor"] = s["num"] / s["den"]
        return s[["fecha", "valor"]].dropna().reset_index(drop=True)
    if tipo == "deuda_pbi":
        # Deuda pública bruta (USD, mensual, fetch_deuda_bruta) / PBI nominal (pesos
        # corrientes, trimestral, id en 'pbi_id') convertido a USD con el tipo de cambio
        # OFICIAL PROMEDIO de cada trimestre (decisión de Pedro: promedio trimestral, no
        # tipo de cambio de cierre -- mismo criterio que usan comparaciones internacionales
        # tipo FMI, evita que un salto puntual del dólar en la fecha de corte distorsione
        # el ratio). Resultado en %. No es un 'calculo' genérico como 'ratio': mezcla 3
        # fuentes de frecuencias distintas (mensual/trimestral/diaria) con una conversión
        # de moneda de por medio, específico para este ratio.
        deuda = fetch_deuda_bruta(start).rename(columns={"valor": "deuda_usd"})
        pbi = _dg(ind["pbi_id"], start).rename(columns={"valor": "pbi_ars"}).sort_values("fecha")
        dolar = fetch_dolar("oficial", start).sort_values("fecha")
        tc_prom_trim = dolar.set_index("fecha")["valor"].resample("QS").mean()
        pbi["tc_prom"] = pbi["fecha"].map(tc_prom_trim)
        # La deuda es mensual: se toma el mes de CIERRE de cada trimestre (stock a fin de
        # período, mismo criterio de "foto" que usa el resto del proyecto para stocks).
        pbi["fecha_deuda"] = pbi["fecha"] + pd.DateOffset(months=2)
        s = pbi.merge(deuda.rename(columns={"fecha": "fecha_deuda"}), on="fecha_deuda", how="inner")
        s = s[(s["tc_prom"] > 0) & (s["pbi_ars"] > 0)]
        s["pbi_usd"] = s["pbi_ars"] / s["tc_prom"]
        s["valor"] = s["deuda_usd"] / s["pbi_usd"] * 100
        return s[["fecha", "valor"]].dropna().sort_values("fecha").reset_index(drop=True)
    if tipo == "real":
        # La nominal es un id de datos_gob (`nominal_id`) o una fuente propia (`nominal: {fuente: ...}`,
        # ej. préstamos por línea del BCRA promediados por mes), igual que el numerador de `ratio`.
        nom = _lado(ind, "nominal", start).rename(columns={"valor": "nom"})
        ipc = _dg(ind["deflactor_id"], start).rename(columns={"valor": "ipc"})
        s = nom.merge(ipc, on="fecha", how="inner")
        s = s[s["ipc"] > 0].sort_values("fecha")
        if s.empty:
            return s.assign(valor=[])[["fecha", "valor"]]
        base_fecha = ind.get("base_fecha")
        if base_fecha:
            # Pesos constantes de un mes base fijo: nominal × IPC(base) / IPC(t). El IPC del mes
            # base sale de la serie de IPC (no de la unión con la nominal): la nominal puede no
            # tener dato ese mes. Mes base fijo (no "el último disponible") para que la nota
            # metodológica del yaml que lo nombra siga siendo cierta en cada corrida.
            ipc_base = ipc.loc[ipc["fecha"] == pd.Timestamp(base_fecha), "ipc"]
            if ipc_base.empty or not ipc_base.iloc[0] > 0:
                raise ValueError(f"'base_fecha' {base_fecha} sin dato de IPC ({ind['deflactor_id']}) en {ind['nombre']}")
            s["valor"] = s["nom"] * ipc_base.iloc[0] / s["ipc"]
            if ind.get("acumular_12m"):   # Bloque 8: flujo en pesos constantes, suma de los últimos 12 meses
                s["valor"] = s["valor"].rolling(12, min_periods=12).sum()
            return s[["fecha", "valor"]].dropna()
        s["valor"] = s["nom"] / s["ipc"]
        if ind.get("base_indice"):   # pre-lanzamiento (11/12/2026): base fija y nombrada en la unidad ("dic-2016 = 100")
            b = s.loc[s["fecha"] == pd.Timestamp(ind["base_indice"]), "valor"]
            if b.empty or not b.iloc[0] > 0:
                raise ValueError(f"'base_indice' {ind['base_indice']} sin dato en {ind['nombre']}")
            s["valor"] = s["valor"] / b.iloc[0] * 100
        else:
            s["valor"] = s["valor"] / s["valor"].iloc[0] * 100   # base 100 al inicio de la serie
        return s[["fecha", "valor"]]
    if tipo == "brecha":
        # brecha = (paralelo / oficial - 1) * 100, sobre cotizaciones diarias
        alto = fetch_dolar(ind["casa_alta"], start).rename(columns={"valor": "alto"})
        base = fetch_dolar(ind["casa_base"], start).rename(columns={"valor": "base"})
        s = alto.merge(base, on="fecha", how="inner").sort_values("fecha")
        s = s[s["base"] > 0]
        s["valor"] = (s["alto"] / s["base"] - 1) * 100
        return s[["fecha", "valor"]]
    if tipo == "interanual":
        # Variación interanual: (valor_t / valor_t-12m - 1) * 100 (o -1año si frecuencia no es mensual)
        base_id = ind.get("base_id")
        if not base_id:
            raise ValueError(f"Cálculo 'interanual' requiere 'base_id' en {ind['nombre']}")
        publicada = _variacion_publicada(base_id, "interanual", start)
        if publicada is not None:
            return publicada
        return _interanual_desde_indice(_dg(base_id, start))
    if tipo == "__interanual_desde_indice__":
        # Cálculo interanual sobre una serie ya traída (lo usa _interanual_desde_indice).
        s = ind["_serie"]
        s = s[s["valor"] > 0]
        if len(s) < 2:
            return s.assign(valor=[])[["fecha", "valor"]]
        # Crear serie lagged (12 meses antes)
        s_prev = s.rename(columns={"valor": "valor_prev"})[["fecha", "valor_prev"]].copy()
        s_prev["fecha"] = s_prev["fecha"] + pd.DateOffset(years=1)
        m = pd.merge_asof(s, s_prev, on="fecha", direction="nearest", tolerance=pd.Timedelta(days=20))
        m = m.dropna(subset=["valor_prev"])
        m = m[m["valor_prev"] > 0]
        m["valor"] = (m["valor"] / m["valor_prev"] - 1) * 100
        return m[["fecha", "valor"]].dropna().reset_index(drop=True)
    if tipo == "mensual":
        # Variación mes a mes: (valor_t / valor_t-1 - 1) * 100, de un índice de nivel
        base_id = ind.get("base_id")
        if not base_id:
            raise ValueError(f"Cálculo 'mensual' requiere 'base_id' en {ind['nombre']}")
        publicada = _variacion_publicada(base_id, "mensual", start)
        if publicada is not None:
            return publicada
        return _mensual_desde_indice(_dg(base_id, start))
    if tipo == "acumulado_12m":
        # Suma móvil de los últimos 12 meses de una serie de datos_gob (ej. resultado fiscal
        # acumulado de 12 meses, para comparar con series de flujo/nivel de otra frecuencia
        # como riesgo país). A diferencia de 'interanual', no filtra valores <= 0: series como
        # el resultado fiscal son negativas en meses de déficit, sin que eso sea un dato inválido.
        base_id = ind.get("base_id")
        if not base_id:
            raise ValueError(f"Cálculo 'acumulado_12m' requiere 'base_id' en {ind['nombre']}")
        s = _dg(base_id, start).sort_values("fecha").copy()
        s["valor"] = s["valor"].rolling(12, min_periods=12).sum()
        return s[["fecha", "valor"]].dropna().reset_index(drop=True)
    if tipo == "variacion_real_mensual":
        # Variación % mensual REAL: deflacta la serie nominal por IPC antes de calcular la
        # variación mes a mes, con media móvil opcional (en meses) para suavizar.
        nominal_id = ind.get("nominal_id")
        deflactor_id = ind.get("deflactor_id")
        nominal = ind.get("nominal")   # fuente propia, como en `real` (ej. préstamos del BCRA)
        if not (nominal_id or isinstance(nominal, dict)) or not deflactor_id:
            raise ValueError(f"Cálculo 'variacion_real_mensual' requiere 'nominal_id' (o 'nominal') y 'deflactor_id' en {ind['nombre']}")
        nom = (traer(nominal, start) if isinstance(nominal, dict) else _dg(nominal_id, start)).rename(columns={"valor": "nom"})
        ipc = _dg(deflactor_id, start).rename(columns={"valor": "ipc"})
        s = nom.merge(ipc, on="fecha", how="inner").sort_values("fecha")
        s = s[s["ipc"] > 0]
        s["real"] = s["nom"] / s["ipc"]
        s["valor"] = s["real"].pct_change() * 100
        ventana = ind.get("media_movil")
        if ventana:
            s["valor"] = s["valor"].rolling(ventana, min_periods=ventana).mean()
        return s[["fecha", "valor"]].dropna().reset_index(drop=True)
    if tipo == "combinado":
        # Promedio ponderado de varios índices de nivel (ej. sectores del EMAE agrupados en
        # "Urbano"/"Rural"), con rebase opcional a una fecha y media móvil opcional.
        # 'componentes': [{"id": "...", "peso": 0.58}, ...] — los pesos NO necesitan sumar 1
        # (se renormalizan acá), así se puede pasar el peso ya ponderado dentro del grupo.
        componentes = ind.get("componentes")
        if not componentes:
            raise ValueError(f"Cálculo 'combinado' requiere 'componentes' en {ind['nombre']}")
        suma_pesos = sum(c["peso"] for c in componentes)
        partes = [_dg(c["id"], start).rename(columns={"valor": "v"}) for c in componentes]
        s = partes[0][["fecha", "v"]].rename(columns={"v": "v0"})
        for k, d in enumerate(partes[1:], 1):
            s = s.merge(d.rename(columns={"v": f"v{k}"}), on="fecha", how="inner")
        s["valor"] = sum(s[f"v{k}"] * (componentes[k]["peso"] / suma_pesos) for k in range(len(componentes)))
        s = s[["fecha", "valor"]].sort_values("fecha")
        ventana = ind.get("media_movil")
        if ventana:
            s["valor"] = s["valor"].rolling(ventana, min_periods=ventana).mean()
            s = s.dropna(subset=["valor"])
        rebase_fecha = ind.get("rebase_fecha")
        if rebase_fecha:
            ref = s.loc[s["fecha"] == pd.to_datetime(rebase_fecha), "valor"]
            if len(ref):
                s["valor"] = s["valor"] / ref.iloc[0] * 100
        return s[["fecha", "valor"]].dropna().reset_index(drop=True)
    if tipo == "reservas_ajustadas":
        # Reservas brutas (diarias) - swap China (mensual, sección II.2 de la planilla SDDS del
        # BCRA) - organismos internacionales (Balance Semanal del BCRA). Se resamplea todo a fin
        # de mes (la cadencia más gruesa, el swap) y se hace join interno: la serie arranca sola
        # donde el swap tiene datos (dic-2022), sin rellenar hacia atrás con nada.
        brutas = fetch_bcra(1, start).sort_values("fecha")
        if brutas.empty:
            return brutas
        brutas_m = brutas.set_index("fecha")["valor"].resample("ME").last()
        swap = fetch_bcra_swap_china().set_index("fecha")["valor"]
        organismos = fetch_bcra_organismos_internacionales().set_index("fecha")["valor"].resample("ME").last()
        s = pd.DataFrame({"brutas": brutas_m}).join(swap.rename("swap"), how="inner") \
            .join(organismos.rename("organismos"), how="inner")
        s["valor"] = s["brutas"] - s["swap"] - s["organismos"]
        s = s.reset_index().rename(columns={"index": "fecha"})
        return s[["fecha", "valor"]].dropna().sort_values("fecha").reset_index(drop=True)
    if tipo == "spread_bono_ust":
        # Spread del bono contra el Treasury de igual duración (#8/#28, decisión de Pedro del 08/11/2026): TIR
        # del bono (cierres de data912 + condiciones oficiales, `bono_usd`) menos el rendimiento del Tesoro de EE.UU.
        # interpolado lineal en plazo a la duración modificada del bono, con los plazos `ust_plazos` del CSV del
        # Tesoro (respaldo H.15), en puntos básicos. NO es el EMBI+ (ver 'Riesgo país (EMBI)').
        ticker = ind["ticker_bono"]
        desde_bono = ind.get("desde_historia")
        tir = bonos_usd.serie(ticker, "tir", desde_bono)
        md = bonos_usd.serie(ticker, "md", desde_bono)
        if tir.empty:
            return pd.DataFrame(columns=["fecha", "valor"])
        inicio_ust = (tir["fecha"].min() - pd.Timedelta(days=15)).date().isoformat()
        ust = {p: fuentes_mercados.serie_ust(p, inicio_ust) for p in ind.get("ust_plazos", ["6 Mo", "1 Yr", "2 Yr", "3 Yr"])}
        if any(u.empty for u in ust.values()):
            return pd.DataFrame(columns=["fecha", "valor"])
        return fuentes_mercados.spread_duracion(tir, md, ust)
    if tipo == "tasa_real_expost":
        # Tasa de interés real EX-POST (Punto 2.3, opción A, PROMPT_ronda_canje_y_macro.md):
        # tasa nominal (ej. TAMAR, BCRA, diaria) menos inflación interanual (IPC, datos_gob,
        # mensual) -- mide "lo que ya pasó", no lo que el mercado espera (eso sería ex-ante,
        # con el REM, dejado para una ronda futura según el prompt). DECISIÓN PENDIENTE DE
        # PEDRO: esta es la opción por default (A); confirmar antes de dar la tarea por
        # cerrada, o pedir la variante ex-ante (REM) si se prefiere esa lectura.
        tasa = fetch_bcra(ind["tasa_id_variable"], start).sort_values("fecha")
        if tasa.empty:
            return pd.DataFrame(columns=["fecha", "valor"])
        ipc = _calcular({"calculo": "interanual", "base_id": ind["ipc_base_id"],
                          "nombre": f"{ind['nombre']} (IPC interanual, auxiliar)"}, start)
        if ipc.empty:
            return pd.DataFrame(columns=["fecha", "valor"])
        # La tasa es diaria y el IPC interanual es mensual: se resamplea la tasa a fin de mes
        # (último valor del mes) antes de restar, para comparar ambas en la misma frecuencia.
        tasa_m = tasa.set_index("fecha")["valor"].resample("ME").last()
        ipc_m = ipc.set_index("fecha")["valor"]
        ipc_m.index = ipc_m.index.to_period("M").to_timestamp("M")
        s = pd.DataFrame({"tasa": tasa_m}).join(ipc_m.rename("ipc"), how="inner")
        s["valor"] = s["tasa"] - s["ipc"]
        return s.reset_index().rename(columns={"index": "fecha"})[["fecha", "valor"]].dropna()
    if tipo == "tasa_real_fisher":
        # Bloque 2.7 de la ronda Twitter (decisión de Pedro del 04/12/2026): tasa real con la ecuación de Fisher,
        # (1 + TEA) / (1 + inflación) − 1, con la TEA de la tasa nominal capitalizada a su plazo
        # (TEA = (1 + TNA × plazo / 365)^(365 / plazo) − 1, TAMAR: 30 días). `inflacion: rem_12m` = ex ante (mediana
        # del REM para los próximos 12 meses, una por encuesta); `inflacion: interanual` = ex post (la interanual
        # observada del IPC). La tasa se toma al último dato de cada fin de mes (la encuesta del REM es de fin de mes).
        tasa = fetchers.fetch_bcra_historia(ind["tasa_id_variable"], ind.get("desde_historia")).sort_values("fecha")
        if tasa.empty:
            return pd.DataFrame(columns=["fecha", "valor"])
        plazo = ind.get("plazo_tasa", 30)
        tna = tasa.set_index("fecha")["valor"].resample("ME").last().dropna()
        tea = ((1 + tna / 100 * plazo / 365) ** (365 / plazo) - 1) * 100
        if ind["inflacion"] == "rem_12m":
            inf = fetchers.fetch_rem_12m().set_index("fecha")["valor"]
        else:
            ipc = _calcular({"calculo": "interanual", "base_id": ind["ipc_base_id"],
                             "nombre": f"{ind['nombre']} (IPC interanual, auxiliar)"}, start)
            inf = ipc.set_index("fecha")["valor"]
            inf.index = inf.index.to_period("M").to_timestamp("M")
        d = pd.DataFrame({"tea": tea}).join(inf.rename("inf"), how="inner").dropna()
        d["valor"] = ((1 + d["tea"] / 100) / (1 + d["inf"] / 100) - 1) * 100
        return d.reset_index().rename(columns={"index": "fecha"})[["fecha", "valor"]]
    raise ValueError(f"cálculo desconocido: {tipo}")


def _interanual_desde_indice(s):
    """(valor_t / valor_t-12m - 1) * 100 desde un índice de nivel (fecha | valor)."""
    return _calcular({"calculo": "__interanual_desde_indice__", "_serie": s.sort_values("fecha").copy(),
                      "nombre": "auxiliar"}, None)


def _mensual_desde_indice(s):
    """(valor_t / valor_t-1 - 1) * 100 desde un índice de nivel (fecha | valor)."""
    s = s.sort_values("fecha").copy()
    s = s[s["valor"] > 0]
    s["valor"] = s["valor"].pct_change() * 100
    return s[["fecha", "valor"]].dropna().reset_index(drop=True)


def _variacion_publicada(base_id, calculo, start):
    """Criterio de Pedro (Bloque A3): las variaciones del IPC son las PUBLICADAS por el INDEC (API),
    no recalculadas desde el índice. Fallback: el cálculo de siempre sobre el índice de datos.gob.ar.
    None si el id no declara esa variación en equivalencias_indec (se calcula como antes)."""
    if not _RESOLVER:
        return None
    desde_indice = _interanual_desde_indice if calculo == "interanual" else _mensual_desde_indice
    return _RESOLVER.variacion_publicada(base_id, calculo, lambda: desde_indice(_dg_directo(base_id, start)))


_TICKERS_MURO = ["AL30", "GD30", "GD35"]


def _muro_vencimientos(anios_adelante=10):
    """
    Amortización de capital de AL30/GD30/GD35 por año de pago (Punto 5, Ronda 2
    financiera), a partir del flujo de fondos del MAE (fetch_mae_flujofondos_ticker,
    campo 'detalle' de cada bono: fechaPago + amortizacion). 'amortizacion'
    viene en % del valor nominal ORIGINAL de cada bono -- bases distintas entre
    bonos, así que se arma como gráfico de barras AGRUPADAS (no apiladas), ver
    la nota en dashboard.py/muroOpts. Devuelve un dict {card, serie_js, nota}
    para 'extra_charts' de dashboard.generar(), o None si no hay datos.
    """
    # Flujo de fondos de cada bono (emisiones/flujofondos/{ticker}): no depende de que el bono cotice ese día
    # (antes salía de flujofondoscotiz/H, que viene vacío fines de semana y feriados y hacía desaparecer el muro, #20).
    bonos = [b for b in (fetch_mae_flujofondos_ticker(t) for t in _TICKERS_MURO) if b]
    hoy = hoy_ar()
    anio_max = hoy.year + anios_adelante
    por_anio = {}
    for b in bonos:
        ticker = b.get("especie")
        if ticker not in _TICKERS_MURO:
            continue
        for cupon in b.get("detalle", []):
            try:
                fecha = pd.to_datetime(cupon["fechaPago"])
                monto = float(cupon.get("amortizacion") or 0)
            except (KeyError, ValueError, TypeError):
                continue
            if monto <= 0 or fecha.year < hoy.year or fecha.year > anio_max:
                continue
            por_anio.setdefault(fecha.year, {})[ticker] = por_anio.setdefault(fecha.year, {}).get(ticker, 0) + monto
    if not por_anio:
        return None
    anios = sorted(por_anio.keys())
    datasets = []
    for ticker in _TICKERS_MURO:
        if not any(ticker in por_anio[a] for a in anios):
            continue
        datasets.append(dict(label=ticker,
            y=[round(por_anio[a].get(ticker, 0), 1) for a in anios]))
    if not datasets:
        return None
    card = dict(nombre="Muro de vencimientos (AL30/GD30/GD35)", bloque="mercados", grupo="Renta fija",
        unidad="% VN", valor="—", sin_valor=True, pct=None, marca_fecha=None,
        maxv="—", minv="—", sube_es_bueno=False, neutral=True, sin_filtros=True,
        subtitulo="Pagos de capital por año, en % del valor nominal original de cada bono")
    serie_js = dict(kind="muro", x=[str(a) for a in anios], datasets=datasets, unidad="% VN")
    nota = ("Amortización de capital de AL30, GD30 y GD35 por año de pago, en % del valor nominal "
            "ORIGINAL de cada bono (campo 'amortizacion' del flujo de fondos del MAE, endpoint "
            "emisiones/flujofondos/{bono}, no documentado oficialmente por el MAE). Barras agrupadas, "
            "NO apiladas: cada bono amortiza sobre SU PROPIO valor nominal -- apilar sumaría "
            "porcentajes de bases distintas en una altura sin significado. Universo acotado a estos "
            "3 bonos hard-dollar (alcance definido por Pedro para esta ronda, no incluye LECAPs/"
            "BONCAPs en pesos ni otros soberanos).")
    return {"card": card, "serie_js": serie_js, "nota": nota}


def _extras_con_respaldo(ctx):
    """Muro de vencimientos (#20; el dólar futuro del MAE se sacó el 07/12/2026, #37: queda el de A3 en /futuros/): si la fuente viene vacía, la card se arma con el último dato válido
    (data/extras_ultimo.json) + aviso, el sello marca la antigüedad del dato y sale la alerta a Pedro."""
    hoy = hoy_ar()
    salida = []
    for nombre, armar in (("Muro de vencimientos (AL30/GD30/GD35)", _muro_vencimientos),):
        try:
            ec = armar()
        except Exception as e:
            print(f"::warning title=Mercados::{nombre}: {type(e).__name__}: {e}")
            ec = None
        ec, fecha = fuentes_mercados.extra_con_respaldo(nombre, ec, hoy)
        if ec is None:
            continue
        if nombre.startswith("Muro de vencimientos"):   # opción A de Pedro: sin valor (también en el respaldo)
            ec["card"] = dict(ec["card"], sin_valor=True)
        if ctx is not None:
            f = frescura.calcular({"nombre": nombre, "frecuencia": "diaria"}, nombre, pd.Series([fecha]), ctx)
            ec["card"] = dict(ec["card"], frescura=frescura.html_linea(f), sello=frescura.html_sello(f))
        salida.append(ec)
    return salida


def _fmt_ultimo(v):
    return f"{v:,.0f}".replace(",", ".") if v is not None else "—"


def _ranking_data912(endpoint, sufijos_dedup="CD"):
    """
    Ranking de instrumentos de data912 por monto operado (volumen × último precio),
    de-dupe por símbolo base (ej. 'AALC'/'AALD' -> 'AAL', variantes de liquidación
    contado/48hs del mismo subyacente). Recalculado en cada corrida -- ranking
    data-driven, no una lista fija de símbolos "más líquidos" congelada en el yaml.
    """
    items = fetch_data912(endpoint)
    ranked = []
    for it in items:
        try:
            monto = float(it.get("v") or 0) * float(it.get("c") or 0)
            ranked.append({"simbolo": it["symbol"], "precio": float(it["c"]),
                            "pct_change": float(it.get("pct_change") or 0), "monto": monto})
        except (KeyError, ValueError, TypeError):
            continue
    ranked.sort(key=lambda x: x["monto"], reverse=True)
    vistos, top = set(), []
    for r in ranked:
        base = r["simbolo"][:-1] if r["simbolo"] and r["simbolo"][-1] in sufijos_dedup else r["simbolo"]
        if base in vistos:
            continue
        vistos.add(base)
        top.append(r)
    return top


def _avisar(nombre: str, motivo: str, titulo: str = "Indicador sin datos"):
    """Advertencia visible: imprime en el log Y emite una anotación de GitHub
    Actions (aparece en el resumen del run, sin tener que abrir el log)."""
    print(f"  [ADVERTENCIA]  {nombre}: {motivo}")
    print(f"::warning title={titulo}::{nombre} — {motivo}")


MULTIPLICADOR_REZAGO = 4  # tolerancia: n veces el intervalo típico entre observaciones
PISO_DIAS_REZAGO = 14     # nunca avisar antes de esto, ni para series diarias


def chequear_frescura(historico: pd.DataFrame, indicadores: list[dict]):
    """
    Compara la última fecha de cada serie contra su propia frecuencia habitual
    (mediana de intervalos entre observaciones en los últimos 2 años) y avisa
    si el rezago actual supera esa frecuencia por un margen amplio. Data-driven
    por indicador (no una frecuencia fija por nombre) para tolerar los rezagos
    normales de publicación de INDEC/BCRA (ej. EMAE suele publicarse con ~2-3
    meses de rezago) sin generar falsos positivos.

    Los indicadores marcados 'marca_fecha: true' en el yaml (discontinuaciones
    ya documentadas y con nota, ej. tasa de política monetaria) se excluyen:
    ya avisan de otra forma (nota + badge en el dashboard) y no deben generar
    ruido repetido en cada corrida.

    Sólo se chequean los indicadores TODAVÍA declarados en el yaml. El histórico
    (data/series_largo.csv) conserva datos de indicadores ya eliminados por completo
    del dashboard (merge idempotente, nunca se purga solo) -- si se los siguiera
    chequeando acá, un indicador descontinuado y sacado del yaml (no sólo marcado
    con 'marca_fecha') generaría una alerta de rezago todos los días para siempre,
    ya que nadie vuelve a actualizar esos datos ni hay forma de "resolverla".

    'sin_alerta_rezago: true' también lo excluye, sin badge (ej. una serie en revisión).

    Un indicador puede declarar 'rezago_normal_dias: N' si tiene un rezago de
    publicación estructural conocido y documentado en su 'nota' (ej. el TCR
    multilateral depende del IPC de varios países y llega ~5-6 meses tarde
    de forma sistemática, no por una falla puntual); ese valor pone un piso
    adicional al umbral para no repetir la misma alerta todos los días.
    """
    hoy = hoy_ar()
    nombres_activos = {ind["nombre"] for ind in indicadores}
    # `sin_alerta_rezago: true` (decisión de Pedro del 08/11/2026): series cuyo rezago no se quiere alertar
    # mientras se revisan (hoy, el spread GD30); a diferencia de `marca_fecha`, no muestra badge.
    nombres_excluidos = {ind["nombre"] for ind in indicadores
                         if ind.get("marca_fecha") or ind.get("sin_alerta_rezago")}
    rezago_normal = {ind["nombre"]: ind["rezago_normal_dias"] for ind in indicadores if ind.get("rezago_normal_dias")}
    rezagados = []

    for nombre, g in historico.groupby("indicador"):
        if nombre not in nombres_activos or nombre in nombres_excluidos:
            continue
        g = g.sort_values("fecha")
        ultima = g["fecha"].max()
        dias_atraso = (hoy - ultima).days

        reciente = g[g["fecha"] >= ultima - pd.DateOffset(years=2)]
        gaps = reciente["fecha"].diff().dt.days.dropna()
        gap_tipico = gaps.median() if len(gaps) >= 2 else None
        umbral = max(gap_tipico * MULTIPLICADOR_REZAGO, PISO_DIAS_REZAGO) if gap_tipico else 45
        umbral = max(umbral, rezago_normal.get(nombre, 0))

        if dias_atraso > umbral:
            motivo = (f"último dato del {ultima.date()}, {dias_atraso} días de rezago "
                      f"(umbral tolerado ~{round(umbral)} días para su frecuencia habitual)")
            _avisar(nombre, motivo, titulo="Serie con rezago anormal")
            rezagados.append((nombre, dias_atraso, round(umbral)))

    if rezagados:
        print(f"\n{len(rezagados)} indicador(es) con rezago mayor al esperado (chequeo de frescura):")
        for nombre, dias, umbral in rezagados:
            print(f"  - {nombre}: {dias} días de rezago (umbral ~{umbral})")
    return rezagados


UMBRAL_FRACCION_SIN_ESCALAR = 1.5  # si una serie en "%" nunca supera esto, probablemente es 0-1 sin *100
UMBRAL_CAMBIO_ESCALA = 50          # ratio (o su inverso) a partir del cual se avisa un salto de orden de magnitud


def chequear_plausibilidad(historico: pd.DataFrame, indicadores: list[dict]):
    """
    Detecta el mismo tipo de error que 'Tasa de desempleo' tenía (fuente publica una
    tasa como fracción 0-1 pese a declararla en '%'), para que no haga falta encontrarlo
    a mano de nuevo. Dos chequeos:

    1. Fracción sin escalar: si 'unidad' contiene '%' y el máximo histórico absoluto de
       la serie nunca supera ~1.5, es sospechoso — una serie realmente en puntos
       porcentuales casi siempre cruza el 1% alguna vez en su historia.
    2. Cambio abrupto de escala entre corridas: si la fuente cambia de convención (ej.
       empieza a publicar en otra unidad) el valor de una misma fecha ya existente puede
       aparecer multiplicado/dividido por ~100 respecto a lo que ya teníamos guardado.
    """
    sospechosos = []
    for ind in indicadores:
        unidad = (ind.get("unidad") or "")
        if "%" not in unidad:
            continue
        nombre = ind["nombre"]
        g = historico[historico["indicador"] == nombre]
        if g.empty:
            continue
        maximo = g["valor"].abs().max()
        if maximo < UMBRAL_FRACCION_SIN_ESCALAR:
            motivo = (f"unidad declarada '{unidad}' pero el máximo histórico es {maximo:.4g} "
                      f"(nunca superó {UMBRAL_FRACCION_SIN_ESCALAR}) — probable fracción sin escalar (¿falta 'factor: 100'?)")
            _avisar(nombre, motivo, titulo="Posible fracción sin escalar")
            sospechosos.append(nombre)
    return sospechosos


def chequear_cambio_escala(previo: pd.DataFrame, nuevos: pd.DataFrame):
    """
    Compara, para las fechas que YA estaban guardadas y volvieron a traerse esta
    corrida, el valor viejo contra el nuevo. Si difieren por un factor grande
    (~100x, ~0.01x, etc.) en vez de ser iguales o levemente distintos (una fuente
    puede corregir un dato), es señal de que la fuente cambió de escala/unidad de
    un día para el otro.
    """
    saltos = []
    comunes = previo.merge(nuevos, on=["fecha", "indicador"], suffixes=("_previo", "_nuevo"))
    comunes = comunes[(comunes["valor_previo"].abs() > 1e-9) & (comunes["valor_nuevo"].abs() > 1e-9)]
    if comunes.empty:
        return saltos
    comunes["ratio"] = comunes["valor_nuevo"] / comunes["valor_previo"]
    for nombre, g in comunes.groupby("indicador"):
        ratio_mediana = g["ratio"].median()
        if ratio_mediana > UMBRAL_CAMBIO_ESCALA or ratio_mediana < 1 / UMBRAL_CAMBIO_ESCALA:
            motivo = (f"el valor de fechas ya guardadas cambió ~{ratio_mediana:.3g}x respecto a lo que "
                      f"había ({len(g)} fecha(s) comparada(s)) — posible cambio de escala/unidad en la fuente")
            _avisar(nombre, motivo, titulo="Cambio abrupto de escala")
            saltos.append(nombre)
    return saltos


def main(modo: str = "completa"):
    """`modo` (Bloque 7 post-Twitter, corridas.py): "completa" (baja todo), "liviana" (sólo reintenta lo que falló
    y las diarias sin el cierre de la última rueda; regenera las páginas) o "auto" = lo decide corridas.decidir
    (coyuntura.yml). Sin `--modo`, completa: así corren las pruebas locales y el fallback del mail.
    Desde la línea de comandos: `python run.py [--modo completa|liviana|auto]`."""
    global _RESOLVER, _RESOLVER_DG
    # En Actions la salida va a un pipe: sin esto, el log queda en el buffer y una corrida cortada por
    # timeout no muestra en qué fuente se colgó (11/11/2026).
    sys.stdout.reconfigure(line_buffering=True)
    red.instalar()   # Bloque 0.1 post-Twitter: un servidor caído no agota el límite de tiempo de Actions
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    start = cfg.get("start_date")
    _RESOLVER_DG = fuentes_datos_gob.ResolverDatosGob(cfg.get("fallback_csv_excluir"))
    _RESOLVER = fuentes_indec.ResolverIndec(cfg.get("equivalencias_indec"), start, fetch_dg=_RESOLVER_DG.serie)
    indicadores = cfg["indicadores"]
    indicadores_financiera = cfg.get("indicadores_financiera", [])
    # Coherencia por card del fallback al CSV: nada de mezclar API y CSV de una misma distribución en un gráfico.
    _RESOLVER_DG.preparar(fuentes_datos_gob.grupos_por_card(
        [i for i in indicadores + indicadores_financiera if not i.get("solo_referencia")],
        cfg.get("equivalencias_indec")))
    try:
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
    except Exception as e:
        print(f"::warning title=Feriados::no se pudo leer calendario.yaml, sólo se descartan fines de semana: {e}")
        no_habiles = set()
    filas = []
    problemas = []  # (nombre, motivo) de indicadores que no trajeron datos
    por_fuente = {}  # fuente -> {"ok": n, "falla": n}, para data/ultima_corrida.json

    previa = corridas.leer_ultima()
    if modo == "auto":
        modo, motivo = corridas.decidir(datetime.now(ZONA_AR), no_habiles, previa)
        print(f"Modo de la corrida: {modo} ({motivo})")
    if modo == "nada":
        print("Nada que hacer en esta corrida.")
        return
    reintentar = None
    if modo == "liviana":
        previo_hist = storage.cargar_largo()

        def _es_diaria(ind):
            try:
                return frescura.frecuencia_de(ind, previo_hist.loc[previo_hist["indicador"] == ind["nombre"], "fecha"]) == "diaria"
            except Exception:   # noqa: BLE001
                return False
        reintentar = corridas.reintentar(indicadores + indicadores_financiera, previa, previo_hist, no_habiles,
                                         hoy_ar().date(), _es_diaria)
        print(f"Corrida liviana: se reintentan {len(reintentar)} serie(s): {', '.join(sorted(reintentar)) or '(ninguna)'}")

    for ind in indicadores + indicadores_financiera:
        nombre = ind["nombre"]
        if ind.get("solo_referencia"):
            continue  # sólo re-muestra en financiera.html un indicador ya fetcheado por la lista macro
        if reintentar is not None and nombre not in reintentar:
            continue  # corrida liviana: el resto queda como lo dejó la última completa
        if ind.get("vista") in ("overlay", "incidencia_stack", "sectores_bar", "balance_cambiario", "comercio_espejo", "combo_barras_linea", "combo_2lineas", "combo_barras_evento", "combo_rezago"):
            continue  # no trae datos propios: dashboard.py lo arma referenciando otros indicadores
        conteo = por_fuente.setdefault(_fuente_de(ind), {"ok": 0, "falla": 0})
        conteo["falla"] += 1  # se revierte abajo si la serie llega bien
        _RESOLVER.empezar(nombre)
        _RESOLVER_DG.empezar(nombre)
        print(f"  [..]     {nombre}  <- {_fuente_de(ind)}")
        t0 = time.time()
        try:
            if "calculo" in ind:
                serie = _calcular(ind, start)
            elif ind.get("fuente_primaria") == "indec_api":
                serie = _RESOLVER.serie_directa(ind, start)
            elif ind.get("fuente") == "datos_gob":   # `desde_historia`: más atrás que start_date (Bloque 8)
                serie = _RESOLVER_DG.serie(ind["id"], ind.get("desde_historia") or start)
            else:
                serie = traer(ind, start_date=start)
            if ind.get("fecha_fin_mes") and not serie.empty:
                # Normaliza la fecha al último día del mes, sea cual sea la fuente que respondió
                # (ej. Inflación mensual: su historia de ArgentinaDatos está a fin de mes y la API
                # del INDEC usa el 1.º del mes; sin esto el merge duplicaría cada mes).
                serie = serie.assign(fecha=serie["fecha"].dt.to_period("M").dt.to_timestamp("M"))
            if es_snapshot_diario(ind) and not serie.empty:
                serie, descartadas = solo_habiles(serie, no_habiles)
                if descartadas:
                    print(f"  [info]   {nombre}: se descartan {len(descartadas)} punto(s) de días no hábiles "
                          f"({', '.join(f'{d:%d/%m}' for d in descartadas[:5])})")
            if ind.get("hasta_hoy") and not serie.empty:
                # Fuente que publica por adelantado (ICL del BCRA: valores ya fijados para los días que vienen):
                # se guarda hasta hoy, para que la card y la frescura no muestren un "último dato" futuro.
                serie = serie[serie["fecha"] <= hoy_ar()].reset_index(drop=True)
            if serie.empty:
                _RESOLVER.terminar(ok=False)
                _RESOLVER_DG.terminar(ok=False)
                _avisar(nombre, "la fuente no devolvió datos (serie vacía)")
                problemas.append((nombre, "vacío"))
                continue
            if ind.get("factor"):
                serie = serie.assign(valor=serie["valor"] * ind["factor"])
            if ind.get("rebase_100"):
                # Rebasa a 100 en el primer valor disponible -- genérico, para overlays que
                # combinan series de magnitud muy distinta (ej. M1/M2/M3) donde mostrar
                # niveles absolutos aplastaría a la más chica contra el eje.
                serie = serie.sort_values("fecha").copy()
                primero = serie["valor"].iloc[0] if len(serie) else None
                if primero:
                    serie = serie.assign(valor=serie["valor"] / primero * 100)
            filas.append(_fila(serie, ind))
            _RESOLVER.terminar(ok=True)
            _RESOLVER_DG.terminar(ok=True)
            conteo["falla"] -= 1
            conteo["ok"] += 1
            print(f"  [ok]     {nombre}  ({len(serie)} obs, ult. {serie['fecha'].max().date()}, {time.time() - t0:.1f}s)")
        except Exception as e:
            _RESOLVER.terminar(ok=False)
            _RESOLVER_DG.terminar(ok=False)
            _avisar(nombre, f"error al traer/calcular la serie ({time.time() - t0:.1f}s): {e}")
            problemas.append((nombre, f"error: {e}"))

    if problemas:
        print(f"\n{len(problemas)} indicador(es) sin datos en esta corrida:")
        for nombre, motivo in problemas:
            print(f"  - {nombre}: {motivo}")
        print("(el histórico ya guardado de esos indicadores NO se toca; se reintentará en la próxima corrida)")

    # Estado entre corridas + alertas a Pedro (A5); devuelve la última fuente conocida de cada
    # indicador del INDEC, para que las notas del dashboard digan de dónde salió cada dato.
    fuentes_por_indicador = fuentes_indec.cerrar_corrida(_RESOLVER)
    # Series de datos.gob.ar que salieron del CSV de distribución: estado, racha y alerta a Pedro.
    datos_gob_csv, datos_gob_descartados = fuentes_datos_gob.cerrar_corrida(_RESOLVER_DG)
    fuentes_csv = _RESOLVER_DG.por_indicador
    # RIPTE de la Secretaría de Trabajo: estado, racha y alerta a Pedro si no salió del PDF.
    try:
        trabajo_ripte = fuentes_trabajo.cerrar_corrida()
    except Exception as e:
        print(f"::warning title=RIPTE (Secretaría de Trabajo)::no se pudo cerrar el estado: {type(e).__name__}: {e}")
        trabajo_ripte = None
    # Mercados (UST del Tesoro / H.15, extras vacíos): el cierre va al final, después de armar los extras.

    if not filas and modo != "liviana":
        print("No se trajo ningun dato.")
        escribir_ultima_corrida(por_fuente, problemas, "sin_datos", _RESOLVER.por_indicador,
                                datos_gob_csv=datos_gob_csv, datos_gob_descartados=datos_gob_descartados,
                                trabajo_ripte=trabajo_ripte, modo=modo, previa=previa, reintentados=reintentar)
        return

    if filas:
        nuevos = pd.concat(filas, ignore_index=True)
        previo = storage.cargar_largo()
        chequear_cambio_escala(previo, nuevos)
        historico = storage.actualizar(nuevos)
    else:   # corrida liviana sin nada que reintentar: sólo se regeneran las páginas
        historico = storage.cargar_largo()
    print(f"\nHistorico total: {len(historico)} filas, "
          f"{historico['indicador'].nunique()} indicadores.")
    financiera_propios = [i for i in indicadores_financiera if not i.get("solo_referencia")]
    chequear_frescura(historico, indicadores + financiera_propios)
    chequear_plausibilidad(historico, indicadores + financiera_propios)

    todos = indicadores + indicadores_financiera
    fuentes_itcrm.marcar(todos)   # tipo de cambio real: desde cuándo es estimación propia
    # Línea de frescura de cada card (Bloque B2; desde E2 también las de la ex pestaña financiera, D4). Usa
    # la caché del calendario que acaba de bajar verificar_calendario.py (corre antes en coyuntura.yml; en
    # el fallback del mail, la última commiteada); si algo falla, las páginas salen sin la línea.
    try:
        frescura_ctx = frescura.cargar_contexto()
    except Exception as e:
        print(f"::warning title=Frescura::sin línea de frescura en esta corrida: {type(e).__name__}: {e}")
        frescura_ctx = None

    # Datos de Mercados que no salen del yaml (dólar futuro, muro de vencimientos, tablas de acciones).
    fecha_hoy = hoy_ar().strftime("%d/%m/%Y")
    extra_charts = _extras_con_respaldo(frescura_ctx) if indicadores_financiera else []
    acciones = _ranking_data912("/live/arg_stocks")[:18] if indicadores_financiera else []
    cedears = _ranking_data912("/live/arg_cedears")[:15] if indicadores_financiera else []
    panel_bonos = _panel_bonos(cfg, historico) if indicadores_financiera else None
    panel_mercado = _panel_mercado(cfg, historico, indicadores + indicadores_financiera) if indicadores_financiera else None
    panel_pesos = _panel_pesos(cfg, historico) if indicadores_financiera else None
    panel_futuros = _panel_futuros(historico) if indicadores_financiera else None
    panel_lider = _panel_lider(historico) if indicadores_financiera else None
    panel_pagos = _panel_pagos(cfg) if indicadores_financiera else None
    panel_cruces = _panel_cruces(cfg, historico) if indicadores_financiera else None
    panel_deuda = _panel_deuda() if indicadores_financiera else None
    panel_comex = _panel_comex(cfg, historico)
    panel_sectores = _panel_sectores(cfg, historico)
    panel_venc = _panel_vencimientos()
    panel_monedas = _panel_monedas()
    tablas_acciones = (dashboard.tabla_acciones("Acciones más operadas (MERVAL)", acciones, fecha_hoy) +
                       dashboard.tabla_acciones("CEDEARs más operados", cedears, fecha_hoy)) if acciones or cedears else ""

    # Ronda dic-26, Bloque 5: informes publicados (el menú "Informes" de todas las páginas sale de acá).
    try:
        lista_informes = informes.cargar(hoy_ar().date())
    except Exception as e:
        print(f"::warning title=Informes::no se pudieron leer: {type(e).__name__}: {e}")
        lista_informes = []
    sitio.INFORMES_MENU[:] = informes.menu(lista_informes)
    # Ronda Twitter, Bloque 1: inglés (docs/i18n/en.js, sólo lo carga quien elige EN). Si el diccionario está
    # roto, el sitio sale igual en español y queda el aviso.
    try:
        i18n.generar()
    except Exception as e:
        print(f"::warning title=Inglés::no se pudo generar docs/i18n/en.js: {type(e).__name__}: {e}")
    # Bloque E2: una página por tema (docs/<tema>/index.html), con las cards de las dos listas del yaml.
    cards_sitio, temas_cfg = _generar_temas(cfg, historico, indicadores, financiera_propios, todos,
                                            fuentes_por_indicador, frescura_ctx, extra_charts, tablas_acciones,
                                            fuentes_csv, panel_bonos, panel_mercado, panel_pesos,
                                            panel_futuros, panel_lider, panel_pagos, panel_cruces, panel_deuda, panel_comex,
                                            panel_sectores, panel_venc, panel_monedas=panel_monedas)
    temas_nav = [(t["titulo"], t["slug"]) for t in temas_cfg]

    # Bloque B3: agenda del mail diario + aviso semanal a Pedro de publicaciones atrasadas. Usa las
    # líneas de frescura que acaban de registrar las páginas de tema, SÓLO las de las cards macro (así el
    # mail no cambia con la frescura nueva de las cards financieras, D4).
    ctx_mail = _ctx_solo(frescura_ctx, indicadores)
    if ctx_mail is not None:   # Bloque 3: los pagos de deuda de la corrida entran en la agenda (mail, home y página)
        ctx_mail = dataclasses.replace(ctx_mail, externos=sorted(
            list(ctx_mail.externos) + pagos.eventos_agenda(_PANELES.get("pagos"), sitio.URL_SITIO + "pagos/"),
            key=lambda e: (e["fecha_ar"], e["hora_ar"] or "99:99", e["organismo"])))
    agenda_mail = None
    if ctx_mail is not None:
        try:
            agenda_mail = agenda.armar(historico, indicadores, ctx_mail, calendario_indec.cargar_config())
            agenda.avisar_atrasados(agenda_mail["atrasados"], ctx_mail.hoy)
        except Exception as e:
            print(f"::warning title=Agenda del mail::no se pudo armar: {type(e).__name__}: {e}")
            agenda_mail = None
    # Bloque E1: página del calendario (docs/calendario/index.html), con la agenda que se acaba de armar.
    # Nunca corta el pipeline: si falla, queda la página de la corrida anterior y un warning.
    try:
        _generar_calendario(agenda_mail, ctx_mail)
    except Exception as e:
        print(f"::warning title=Calendario::no se pudo generar la página: {type(e).__name__}: {e}")
    # "El día en 5 datos" se eliminó del sitio y del mail (ronda post-Twitter, Bloque 10c, decisión de Pedro).
    # Bloque E2: home (docs/index.html) y Acerca. Si falla, queda la home de la corrida anterior.
    try:
        ahora_txt = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%d/%m/%Y %H:%M")
        datos = pagina_home.armar_datos_clave((cfg.get("home") or {}).get("datos_clave", []), cards_sitio,
                                              temas.tema_de_item(temas_cfg), historico,
                                              indicadores + financiera_propios, frescura_ctx)
        completa_txt = None   # pre-lanzamiento: en una liviana, la home dice de cuándo es la última completa
        uc_comp = corridas.ultima_completa(previa) if modo != "completa" else None
        if uc_comp and uc_comp.get("fecha") and uc_comp.get("hora"):
            completa_txt = f'{date.fromisoformat(uc_comp["fecha"]):%d/%m} {uc_comp["hora"][:5]}'
        pagina_home.generar(datos, pagina_home.resumen_temas(temas_cfg, cards_sitio), agenda_mail, ahora_txt, temas_nav,
                            completa_txt=completa_txt, no_habiles=no_habiles)
        pagina_home.generar_acerca(ahora_txt, temas_nav)
    except Exception as e:
        print(f"::warning title=Home::no se pudo generar: {type(e).__name__}: {e}")
    # Ronda Twitter, Bloque 1: un CSV por serie + catálogo + /descargas/. Nunca corta el pipeline.
    try:
        publicables = indicadores + financiera_propios
        paginas = descargas.pagina_de_serie(publicables, dashboard._series_de_card,
                                            lambda i: sitio.slug(i["nombre"], i))
        # Diccionario (Bloque 5): tema de cada serie = el de la card que la dibuja.
        tema_de = descargas.tema_de_series(publicables, dashboard._series_de_card, temas_cfg)
        filas = descargas.catalogo(
            historico, publicables,
            lambda i: dashboard.fuentes_de_pagina([i], fuentes_por_indicador, todos),
            frescura.frecuencia_de, paginas, tema_de, cfg.get("equivalencias_indec"))
        descargas.generar(historico, filas,
                          datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%d/%m/%Y %H:%M"),
                          temas_nav)
        print(f"Descargas: {len(filas)} series en docs/datos/")
    except Exception as e:
        print(f"::warning title=Descargas::no se pudieron generar: {type(e).__name__}: {e}")
    # Bloque 5: /coyuntura/, mapa de calor de indicadores tempranos (bloque `coyuntura:` del yaml). Nunca corta el pipeline.
    try:
        import coyuntura
        paginas_cy = descargas.pagina_de_serie(indicadores + financiera_propios, dashboard._series_de_card,
                                               lambda i: sitio.slug(i["nombre"], i))
        cfg_cy = [dict(f, card=paginas_cy.get(f["serie"])) for f in cfg.get("coyuntura") or []]
        filas_cy = coyuntura.generar(historico, cfg_cy,
                                     datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%d/%m/%Y %H:%M"),
                                     temas_nav, RAIZ / "docs")
        print(f"Coyuntura: {len(filas_cy)} filas en docs/coyuntura/")
    except Exception as e:
        print(f"::warning title=Coyuntura::no se pudo generar: {type(e).__name__}: {e}")

    # Bloque E3: financiera.html pasa a ser una redirección a /mercados/ (su contenido está repartido por
    # tema); se mantiene el archivo para los links viejos.
    pagina_home.generar_redireccion("financiera.html", "mercados/")
    # Temas renombrados o partidos (`slug_anterior:` en `temas:`, ej. dinero-y-credito -> tasas/dinero/credito):
    # la página vieja redirige, y cada ancla de card a la página donde quedó esa card.
    slug_de_item = {n: c.get("slug") for n, c in cards_sitio.items()}
    for viejo, (destino, anclas) in pagina_home.redirecciones_de_temas(
            temas_cfg, temas.tema_de_item(temas_cfg), slug_de_item).items():
        pagina_home.generar_redireccion(f"{viejo}/index.html", destino, anclas)
    # Cards renombradas (`slug_anterior:` en el yaml): la página de serie vieja redirige a la nueva.
    for ind in indicadores + financiera_propios:
        if ind.get("slug_anterior"):
            pagina_home.generar_redireccion(f"serie/{ind['slug_anterior']}/index.html",
                                            f"../{sitio.slug(ind['nombre'], ind)}/")
    # #37 (decisión de Pedro del 07/12/2026): la card "Dólar futuro (DDF)" del MAE se sacó; queda /futuros/ (A3).
    pagina_home.generar_redireccion("serie/dolar-futuro/index.html", "../../futuros/")
    # Ronda dic-26, Bloque 5: páginas de los informes (usan los gráficos de las páginas de serie de esta corrida) y
    # el sitemap de todo el sitio. Nunca cortan el pipeline.
    try:
        informes.generar(lista_informes, temas_nav, ahora_txt=ahora_txt)
    except Exception as e:
        print(f"::warning title=Informes::no se pudieron generar: {type(e).__name__}: {e}")
    try:
        informes.escribir_sitemap(informes=lista_informes)
    except Exception as e:
        print(f"::warning title=Sitemap::no se pudo generar: {type(e).__name__}: {e}")
    print("Listo -> data/series_largo.csv, data/series_ancho.csv, docs/ (home, temas, series, calendario)")

    # Mercados: UST (Tesoro / H.15) y extras vacíos -> como mucho un mail a Pedro.
    try:
        mercados = fuentes_mercados.cerrar_corrida()
    except Exception as e:
        print(f"::warning title=Mercados::no se pudo cerrar el estado: {type(e).__name__}: {e}")
        mercados = None
    escribir_ultima_corrida(por_fuente, problemas, "parcial" if problemas else "ok", _RESOLVER.por_indicador,
                            agenda_mail=agenda_mail, datos_gob_csv=datos_gob_csv,
                            datos_gob_descartados=datos_gob_descartados, trabajo_ripte=trabajo_ripte,
                            mercados=mercados, modo=modo, previa=previa,
                            reintentados=reintentar)


def _ctx_solo(ctx, indicadores):
    """Copia del contexto de frescura con el registro de líneas SÓLO de las cards de `indicadores`, en el
    orden del yaml (el mismo registro que dejaba la pestaña macro antes del Bloque E2)."""
    if ctx is None:
        return None
    reg = {i["nombre"]: ctx.registro[i["nombre"]] for i in indicadores if i["nombre"] in ctx.registro}
    return dataclasses.replace(ctx, registro=reg)


def _generar_temas(cfg, historico, indicadores, financiera_propios, todos, fuentes_por_indicador, frescura_ctx,
                   extra_charts, tablas_acciones, fuentes_csv=None, panel_bonos=None, panel_mercado=None,
                   panel_pesos=None, panel_futuros=None, panel_lider=None, panel_pagos=None, panel_cruces=None,
                   panel_deuda=None, panel_comex=None, panel_sectores=None, panel_venc=None, panel_monedas=None):
    """Bloque E2/E3: docs/<tema>/index.html por cada tema del bloque `temas:` del yaml (cards compactas con
    mini gráfico) y docs/serie/<slug>/index.html por cada card (la card completa). Devuelve ({nombre: card}
    de todas las páginas, temas)."""
    lista = indicadores + financiera_propios
    presentes = ([ec["card"]["nombre"] for ec in extra_charts] + ([temas.ACCIONES] if tablas_acciones else [])
                 + ([temas.BONOS] if panel_bonos else []) + ([temas.MERCADO_HOY] if panel_mercado else [])
                 + ([temas.BONOS_PESOS] if panel_pesos else []) + ([temas.FUTUROS] if panel_futuros else [])
                 + ([temas.PANEL_LIDER] if panel_lider else []) + ([temas.PAGOS] if panel_pagos else [])
                 + ([temas.CRUCES] if panel_cruces else []) + ([temas.DEUDA_PESOS] if panel_deuda else [])
                 + ([temas.COMEX] if panel_comex else []) + ([temas.SECTORES] if panel_sectores else [])
                 + ([temas.VENCIMIENTOS] if panel_venc else []) + ([temas.MONEDAS] if panel_monedas else []))
    temas_cfg, sin_tema, inexistentes = temas.completar(cfg.get("temas") or [], lista, presentes)
    for it in sin_tema:
        print(f"::warning title=Temas::'{it}' no está en ningún tema de indicadores.yaml: va a '{temas.SIN_TEMA}'")
    for it in inexistentes:
        print(f"::warning title=Temas::'{it}' figura en `temas:` pero no es una card de esta corrida")
    for it in temas.repetidos(temas_cfg):
        print(f"::warning title=Temas::'{it}' está en más de un tema")
    temas_nav = [(t["titulo"], t["slug"]) for t in temas_cfg]
    # Card mudada de tema (ej. los depósitos, de Crédito a Dinero, Bloque 8): `<tema viejo>/#<slug>` sigue andando
    # porque cada página de tema manda el ancla de una card de otro tema a la página donde está ahora.
    por_nombre = {i["nombre"]: i for i in lista}
    donde = {sitio.slug(it, por_nombre.get(it)): t["slug"] for t in temas_cfg for it in temas.items(t)}
    macro = {i["nombre"] for i in indicadores}   # titulares por reglas: sólo las cards macro (D1 del Bloque C)
    try:   # próxima publicación (bajada del tema, "Próximo dato" de la serie): de la caché, nunca estimada
        cal_cfg = calendario_indec.cargar_config()
        proximas = agenda.proximas(frescura_ctx, cal_cfg) if frescura_ctx else {}
    except Exception as e:
        print(f"::warning title=Temas::sin calendario para temas y series: {type(e).__name__}: {e}")
        cal_cfg, proximas = None, {}
    cards_sitio = {}
    for t in temas_cfg:
        its = set(temas.items(t))
        inds = temas.indicadores_de(t, lista)
        ecs = [ec for ec in extra_charts if ec["card"]["nombre"] in its]
        eh = {temas.ACCIONES: tablas_acciones} if tablas_acciones and temas.ACCIONES in its else {}
        if panel_bonos and temas.BONOS in its:
            eh[temas.BONOS] = panel_bonos + (_LINK_VENCIMIENTOS if panel_venc else "")
        if panel_mercado and temas.MERCADO_HOY in its:
            eh[temas.MERCADO_HOY] = panel_mercado
        if panel_pesos and temas.BONOS_PESOS in its:
            eh[temas.BONOS_PESOS] = panel_pesos
        if panel_futuros and temas.FUTUROS in its:
            eh[temas.FUTUROS] = panel_futuros
        if panel_lider and temas.PANEL_LIDER in its:
            eh[temas.PANEL_LIDER] = panel_lider
        if panel_pagos and temas.PAGOS in its:
            eh[temas.PAGOS] = panel_pagos
        if panel_cruces and temas.CRUCES in its:
            eh[temas.CRUCES] = panel_cruces
        if panel_deuda and temas.DEUDA_PESOS in its:
            eh[temas.DEUDA_PESOS] = panel_deuda
        if panel_comex and temas.COMEX in its:
            eh[temas.COMEX] = panel_comex
        if panel_sectores and temas.SECTORES in its:
            eh[temas.SECTORES] = panel_sectores
        if panel_venc and temas.VENCIMIENTOS in its:
            eh[temas.VENCIMIENTOS] = panel_venc
        if panel_monedas and temas.MONEDAS in its:
            eh[temas.MONEDAS] = panel_monedas
        try:
            cards = dashboard.generar(
                historico, inds, archivo_salida=f"{t['slug']}/index.html", extra_html=eh, extra_charts=ecs,
                fuentes_indec=fuentes_por_indicador, fuentes_csv=fuentes_csv,
                fuentes_pagina=dashboard.fuentes_de_pagina(
                    [i for i in inds if temas.item_de(i) in its], fuentes_por_indicador, todos,
                    extra=(["MAE"] if ecs or temas.BONOS in eh else [])
                          + [f for k in eh for f in FUENTES_PANEL.get(k, ["data912"])]),
                frescura_ctx=frescura_ctx, con_titulares=macro,
                tema=dict(t, miga=f'<a href="../">{sitio.NAV_HOME}</a> › ' + t["titulo"], proximas=proximas, cal_cfg=cal_cfg,
                          anclas_fuera={s: f"../{d}/#{s}" for s, d in donde.items() if d != t["slug"]}),
                temas_nav=temas_nav, raiz="../")
        except Exception as e:
            print(f"::warning title=Tema {t['slug']}::no se pudo generar la página: {type(e).__name__}: {e}")
            continue
        cards_sitio.update({c["nombre"]: c for c in cards})
    return cards_sitio, temas_cfg


def _panel_bonos(cfg, historico):
    """Bloque 2.2: HTML del panel de /bonos-en-dolares/ (bonos_usd.py). Nunca corta el pipeline: si falla, el
    tema sale sin panel y queda el warning.

    Fecha de los precios de data912 en vivo: en un día hábil desde las 11 h son los de hoy (cierre desde las 17 h;
    antes, "rueda en curso" con la hora); si no (la corrida de las 06:30), el cierre del día hábil anterior. El cruce contra BYMA sólo se hace cuando BYMA
    ya tiene el cierre de esa fecha."""
    try:
        universo = cfg.get("bonos_usd") or []
        if not universo:
            return None
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
        ahora = datetime.now(ZONA_AR)
        fecha, hora = ahora.date(), None
        if calendario_indec.es_habil(fecha, no_habiles) and 11 <= ahora.hour < 17:
            hora = f"{ahora:%H:%M}"
        if not (calendario_indec.es_habil(fecha, no_habiles) and ahora.hour >= 11):
            fecha -= timedelta(days=1)
            while not calendario_indec.es_habil(fecha, no_habiles):
                fecha -= timedelta(days=1)
        vivo = {}
        for ep in ("/live/arg_bonds", "/live/arg_notes", "/live/arg_corp"):
            for x in fetch_data912(ep) or []:
                vivo.setdefault(x.get("symbol"), x)
        byma = {}
        for b in universo:
            sim = b.get("simbolo", b["ticker"])
            try:
                c = fuentes_mercados.fetch_byma_cierres(sim, pd.Timestamp(fecha) - pd.Timedelta(days=10))
                c = c[c["fecha"] == pd.Timestamp(fecha)]
                if len(c):
                    byma[sim] = float(c["precio"].iloc[-1])
            except Exception as e:
                print(f"  [bonos] BYMA {sim}: {type(e).__name__}: {e}")
        g = historico[historico["indicador"] == "Dólar MEP"].sort_values("fecha")
        mep = float(g["valor"].iloc[-1]) if len(g) else None
        panel = bonos_usd.armar(universo, vivo, pd.Timestamp(fecha), no_habiles, mep,
                                fetchers.fetch_mae_flujofondos_ticker, bonos_usd.cargar_oficiales(), byma, hora)
        for f in panel["faltan"]:
            print(f"::warning title=Bonos en dólares::{f['ticker']}: {f['motivo']}")
        for c in panel["cruces"]:
            print(f"::warning title=Bonos en dólares::{c['ticker']}: data912 {c['data912']} vs. BYMA {c['byma']} (> 1%)")
        print(f"Bonos en dólares: {len(panel['filas'])} bonos, cierre del {fecha:%d/%m/%Y}")
        return bonos_usd.html(panel)
    except Exception as e:
        print(f"::warning title=Bonos en dólares::no se pudo armar el panel: {type(e).__name__}: {e}")
        return None


def _post_byma(url, cuerpo):
    """POST a la API libre de BYMA (mismo criterio de certificado que fetchers.fetch_byma_indice)."""
    r = requests.post(url, json=cuerpo, headers={**fetchers.HEADERS, "Content-Type": "application/json"},
                      timeout=20, verify=False)
    r.raise_for_status()
    return r.json()


# Fuentes del encabezado de cada panel inyectado (extra_html); sin entrada, data912 (tablas de acciones, Hoy en el mercado).
FUENTES_PANEL = {temas.BONOS: ["data912", "BYMA"], temas.BONOS_PESOS: ["data912", "BYMA", "BCRA", "Secretaría de Finanzas"],
                 temas.FUTUROS: ["A3 Mercados", "BCRA"], temas.PANEL_LIDER: ["BYMA", "data912", "ArgentinaDatos"],
                 temas.PAGOS: ["MAE", "Secretaría de Finanzas", "BYMA"],   # + VN y acreedores de Finanzas (Bloque 3 de Norberto)
                 temas.CRUCES: ["data912", "BYMA", "A3 Mercados", "BCRA"],
                 temas.DEUDA_PESOS: ["Secretaría de Finanzas"], temas.COMEX: ["INDEC"],
                 temas.SECTORES: ["apis.datos.gob.ar", "Secretaría de Trabajo", "BCRA"],
                 temas.VENCIMIENTOS: ["Secretaría de Finanzas"], temas.MONEDAS: ["BCRA", "OCDE", "FMI"]}
# Ronda dic-26, Bloque 2: desde Bonos en dólares, al perfil de vencimientos de toda la deuda (en Fiscal y deuda).
_LINK_VENCIMIENTOS = ('<p class="nota"><a href="../fiscal-y-deuda/#vencimientos-deuda">Perfil de vencimientos de toda '
                      'la deuda del Tesoro, por tenedor, moneda e instrumento</a> →</p>')
# Paneles ya armados en esta corrida que usa otro panel (el calendario de pagos usa los títulos del de bonos en pesos).
_PANELES: dict = {}


def _panel_cruces(cfg, historico):
    """Bloque 2.7: HTML de los cruces del día de /cruces/ (cruces.py), con las curvas de bonos en pesos y de futuros
    que ya armó esta corrida. Nunca corta el pipeline."""
    try:
        pesos, fut = _PANELES.get("pesos"), _PANELES.get("futuros")
        if not pesos and not fut:
            print("::warning title=Cruces::sin paneles de bonos en pesos ni de futuros en esta corrida")
            return None
        g = historico[historico["indicador"] == "Inflación mensual (IPC)"].dropna(subset=["valor"]).sort_values("fecha")
        ipc_real = {pd.Timestamp(f).to_period("M"): float(v) for f, v in zip(g["fecha"], g["valor"])}
        ipc_ult = (f"{pd.Timestamp(g['fecha'].iloc[-1]):%m/%Y}", float(g["valor"].iloc[-1])) if len(g) else None
        try:
            rem = fetchers.fetch_rem_ultima_encuesta()
        except Exception as e:
            print(f"::warning title=Cruces::REM no disponible: {type(e).__name__}: {e}")
            rem = None
        a = historico[historico["indicador"] == "Dólar mayorista (A3500)"].dropna(subset=["valor"])
        a3500 = a.set_index(pd.to_datetime(a["fecha"]))["valor"].sort_index()
        panel = cruces.armar(pesos, fut, curva_pesos.inflacion_rem(rem, ipc_real), futuros.tc_rem(rem),
                             futuros.promedios_a3500(a3500), ipc_ult, pd.Timestamp(hoy_ar().date()))
        if panel is None:
            return None
        ind = next((i for i in cfg.get("indicadores", []) if i["nombre"] == "¿El mercado premia la mejora fiscal?"), None)
        link = f"../serie/{sitio.slug(ind['nombre'], ind)}/" if ind else None
        print(f"Cruces: curvas {panel['n']}, {len(panel['carry'])} contratos para el carry")
        return cruces.html(panel, link)
    except Exception as e:
        print(f"::warning title=Cruces::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_comex(cfg, historico):
    """Bloque 10d.6 post-Twitter: resumen del comercio exterior del mes (comex_resumen.py), arriba de Comercio exterior.
    Sale del histórico (series del ICA ya guardadas). Nunca corta el pipeline."""
    try:
        panel = comex_resumen.armar(historico)
        if panel is None:
            print("::warning title=Comercio exterior::sin un mes común a totales, rubros y usos")
            return None
        links = {}
        for ind in cfg.get("indicadores", []):
            if ind["nombre"] in comex_resumen.TOTALES:
                links[ind["nombre"]] = f"../serie/{sitio.slug(ind['nombre'], ind)}/"
        print(f"Comercio exterior: resumen de {panel['periodo']}")
        return comex_resumen.html(panel, links)
    except Exception as e:
        print(f"::warning title=Comercio exterior::no se pudo armar el resumen: {type(e).__name__}: {e}")
        return None


def _panel_sectores(cfg, historico):
    """Mejoras de Norberto, Bloque 2: exportaciones por sector con el salario de cada rama (comex_sectores.py), en
    Comercio exterior. Sale del histórico. Nunca corta el pipeline."""
    try:
        panel = comex_sectores.armar(historico, cfg.get("comex_sectores"))
        if panel is None:
            print("::warning title=Exportaciones por sector::sin un mes común al total y a todos los sectores")
            return None
        sin_sal = [s["es"] for s in panel["sectores"] if not s["salario"]]
        if sin_sal:
            print(f"::warning title=Exportaciones por sector::sin salario de la rama: {', '.join(sin_sal)}")
        print(f"Exportaciones por sector: {panel['periodo']}, {len(panel['sectores'])} sectores")
        return comex_sectores.html(panel)
    except Exception as e:
        print(f"::warning title=Exportaciones por sector::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_vencimientos():
    """Ronda dic-26, Bloque 2: perfil de vencimientos de la deuda de la Administración Central (vencimientos_deuda.py),
    del Excel y el informe trimestral de Finanzas (sólo se bajan si cambió el trimestre). Nunca corta el pipeline."""
    try:
        panel = vencimientos_deuda.armar(vencimientos_deuda.actualizar(), hoy_ar().date())
        if panel:
            r = panel["resumen"]
            print(f"Vencimientos de la deuda: perfil al {panel['fecha']}, {r['anio']} USD "
                  f"{(r['capital'] + r['interes']) / 1000:.1f} mil M")
        return vencimientos_deuda.html(panel) if panel else None
    except Exception as e:
        print(f"::warning title=Vencimientos de la deuda::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_monedas():
    """Ronda dic-26, Bloque 4: monedas del mundo y mapa de calor del peso (monedas.py), en Mercado. Nunca corta el
    pipeline."""
    try:
        est = fuentes_itcrm.estado()
        p = monedas.armar(monedas.bajar(pd.Timestamp(hoy_ar())), est.get("real"))
        print(f"Monedas del mundo: {len(p['filas'])} monedas, cotizaciones del {p['fecha']:%d/%m/%Y}")
        return monedas.html(p, est, link_real="../serie/tipo-de-cambio-real-bilateral/")
    except Exception as e:
        print(f"::warning title=Monedas del mundo::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_deuda():
    """Bloque 10e post-Twitter: colocaciones del Tesoro en pesos (deuda_pesos.py) de los resultados oficiales de las
    licitaciones. Baja sólo los resultados nuevos (caché permanente); si el listado o un resultado falla, queda la
    caché con warning. Nunca corta el pipeline."""
    try:
        hoy = hoy_ar().date()
        cache = deuda_pesos.cargar_cache()
        try:
            cache, nuevos = deuda_pesos.actualizar(calendario_externo.bajar, cal_tesoro.listado, date(hoy.year, 1, 1), cache)
            if nuevos:
                deuda_pesos.guardar_cache(cache)
        except Exception as e:
            print(f"::warning title=Deuda en pesos::no se pudieron bajar los resultados nuevos, queda la caché: "
                  f"{type(e).__name__}: {e}")
        if not cache:
            return None
        anio = int(max(v["fecha"] for v in cache.values())[:4])
        panel = deuda_pesos.armar(cache, anio, hoy)
        if panel:
            print(f"Deuda en pesos: {panel['n']} licitaciones de {anio}, {panel['total']:.1f} billones colocados")
        return deuda_pesos.html(panel) if panel else None
    except Exception as e:
        print(f"::warning title=Deuda en pesos::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_pagos(cfg):
    """Bloque 2.6: HTML del calendario de pagos de /pagos/ (pagos.py). Nunca corta el pipeline."""
    try:
        cal = calendario_indec.cargar_config()
        nombres = calendario_indec.nombres_feriados(cal)
        provisorios = {int(a) for a, v in cal["feriados"].items() if not v.get("verificado")}
        hoy = hoy_ar().date()
        hasta = (pd.Timestamp(hoy) + pd.DateOffset(months=pagos.MESES)).date()
        ev_usd, faltan = pagos.eventos_usd(cfg.get("bonos_usd") or [], fetchers.fetch_mae_flujofondos_ticker,
                                           bonos_usd.cargar_oficiales(), hoy, hasta)
        pp = _PANELES.get("pesos")
        ev_ars = pagos.eventos_pesos(pp["filas"], curva_pesos.cargar_condiciones(curva_pesos.CUPONES_COND), hoy, hasta) if pp else []
        if not pp:
            print("::warning title=Calendario de pagos::sin el panel de bonos en pesos: sólo bonos en dólares")
        for f in faltan:
            print(f"::warning title=Calendario de pagos::{f['ticker']}: {f['motivo']}")
        panel = pagos.armar(ev_usd + ev_ars, nombres, provisorios, hoy, hasta)
        # Mejoras de Norberto, Bloque 3: monto total de cada pago en dólares (VN en circulación de Finanzas) y la
        # deuda por acreedor. Si Finanzas falla, queda la caché; sin caché, el calendario sale sin montos totales.
        resumen = None
        try:
            resumen = pagos.agregar_montos(panel["eventos"], deuda_tenedores.actualizar())
            if resumen:
                if resumen["sin_vn"]:
                    print(f"::warning title=Calendario de pagos::sin VN en circulación al {resumen['fecha']}: {', '.join(resumen['sin_vn'])}")
                print(f"Calendario de pagos: montos totales de {len(resumen['con_vn'])} títulos (VN al {resumen['fecha']})")
        except Exception as e:
            print(f"::warning title=Calendario de pagos::sin montos totales: {type(e).__name__}: {e}")
        _PANELES["pagos"] = panel
        print(f"Calendario de pagos: {len(ev_usd)} pagos en dólares, {len(ev_ars)} en pesos, {len(panel['sin_rueda'])} días sin rueda")
        return pagos.html(panel, faltan, resumen)
    except Exception as e:
        print(f"::warning title=Calendario de pagos::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _panel_lider(historico):
    """Bloque 2.5: HTML del panel líder de acciones (acciones.py) de /mercados/. Nunca corta el pipeline."""
    try:
        try:
            r = requests.post(acciones.URL_BYMA, json={"excludeZeroPxAndQty": False}, timeout=20, verify=False,
                              headers={**fetchers.HEADERS, "Content-Type": "application/json"})
            r.raise_for_status()
            datos_byma = r.json().get("data") or []
        except Exception as e:
            print(f"::warning title=Panel líder::BYMA no respondió ({type(e).__name__}: {e}); uso el último universo válido")
            datos_byma = []
        univ = acciones.universo(datos_byma, hoy_ar().strftime("%Y-%m-%d"))
        if univ is None:
            print("::warning title=Panel líder::sin universo (BYMA no respondió y no hay caché)")
            return None
        historias = {}
        for sim in univ["simbolos"]:
            try:
                h = requests.get(acciones.URL_HIST.format(sim), headers=fetchers.HEADERS, timeout=30)
                h.raise_for_status()
                historias[sim] = h.json()
            except Exception as e:
                print(f"::warning title=Panel líder::data912 {sim}: {type(e).__name__}: {e}")
        fx = {}
        for k, nombre in (("mep", "Dólar MEP"), ("ccl", "Dólar CCL")):
            g = historico[historico["indicador"] == nombre].dropna(subset=["valor"])
            fx[k] = g.set_index(pd.to_datetime(g["fecha"]))["valor"].sort_index()
        # #38: saltos sin ajustar en data912 -> factor verificado contra el histórico de BYMA (que ajusta hacia atrás).
        desde = pd.Timestamp(hoy_ar().year - 1, 11, 1)
        byma_hist = {}
        for sim in acciones.con_saltos(historias, desde):
            try:
                h = requests.get(acciones.URL_BYMA_HIST, params={"symbol": f"{sim} 24HS", "resolution": "D",
                                 "from": int(desde.timestamp()), "to": int(time.time())},
                                 headers=fetchers.HEADERS, timeout=30, verify=False)
                h.raise_for_status()
                byma_hist[sim] = acciones.serie_byma(h.json())
            except Exception as e:
                print(f"::warning title=Panel líder::histórico de BYMA {sim}: {type(e).__name__}: {e}")
        panel = acciones.armar(univ, historias, fx, byma_hist,
                               calendario_indec.feriados(calendario_indec.cargar_config()))
        for r in panel["filas"] if panel else []:
            for d, f in r.get("ajustes", []):
                print(f"Panel líder: {r['simbolo']} ajustado por un evento del {d} (factor {f}, verificado contra BYMA)")
            for d, v in r.get("saltos", []):
                print(f"::warning title=Panel líder::{r['simbolo']}: salto de {v:+.1f}% el {d} sin factor verificable en BYMA")
        if panel is None:
            print("::warning title=Panel líder::data912 no devolvió cierres")
            return None
        for sim in panel["fuera_tolerancia"]:
            print(f"::warning title=Panel líder::{sim}: el cierre de data912 difiere más de {acciones.TOLERANCIA_BYMA}% del de BYMA")
        print(f"Panel líder: {len(panel['filas'])} acciones ({univ['fuente']}), cierre del {panel['fecha']}")
        return acciones.html(panel)
    except Exception as e:
        print(f"::warning title=Panel líder::no se pudo armar el panel: {type(e).__name__}: {e}")
        return None


def _panel_futuros(historico):
    """Bloque 2.4: HTML del panel de /futuros/ (futuros.py, cierres de A3 Mercados). Nunca corta el pipeline."""
    try:
        def get(url, params):
            r = requests.get(url, params=params, headers={**fetchers.HEADERS, "Accept": "application/json"}, timeout=30)
            r.raise_for_status()
            return r.json()
        datos = futuros.bajar(get, hoy_ar().date())
        if not datos:
            print("::warning title=Futuros::A3 no devolvió cierres de dólar futuro")
            return None
        g = historico[historico["indicador"] == "Dólar mayorista (A3500)"].dropna(subset=["valor"])
        a3500 = g.set_index(pd.to_datetime(g["fecha"]))["valor"].sort_index()
        try:
            rem = fetchers.fetch_rem_ultima_encuesta()
        except Exception as e:
            print(f"::warning title=Futuros::REM no disponible: {type(e).__name__}: {e}")
            rem = None
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
        panel = futuros.armar(datos, no_habiles, a3500, rem)
        _PANELES["futuros"] = panel
        if panel["verif_max"] is not None and panel["verif_max"] > futuros.TOLERANCIA_A3:
            print(f"::warning title=Futuros::la tasa implícita no reproduce la de A3 (dif. {panel['verif_max']:.3f} pp): "
                  "revisar días al vencimiento o spot")
        print(f"Futuros A3: {len(panel['filas'])} contratos, cierre del {panel['fecha']}")
        return futuros.html(panel)
    except Exception as e:
        print(f"::warning title=Futuros::no se pudo armar el panel: {type(e).__name__}: {e}")
        return None


def _panel_pesos(cfg, historico):
    """Bloque 2.3: HTML del panel de /bonos-en-pesos/ (curva_pesos.py). Misma fecha de precios que el panel de bonos
    en dólares. Nunca corta el pipeline: si falla, el tema sale sin panel y queda el warning."""
    try:
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
        ahora = datetime.now(ZONA_AR)
        fecha, hora = ahora.date(), None
        if calendario_indec.es_habil(fecha, no_habiles) and 11 <= ahora.hour < 17:
            hora = f"{ahora:%H:%M}"
        if not (calendario_indec.es_habil(fecha, no_habiles) and ahora.hour >= 11):
            fecha -= timedelta(days=1)
            while not calendario_indec.es_habil(fecha, no_habiles):
                fecha -= timedelta(days=1)
        vivo = {}
        for ep in ("/live/arg_notes", "/live/arg_bonds"):
            for x in fetch_data912(ep) or []:
                vivo.setdefault(x.get("symbol"), x)
        if not vivo:
            print("::warning title=Bonos en pesos::data912 no devolvió precios")
            return None
        cache, sin_ficha = curva_pesos.fichas(sorted(vivo), curva_pesos.cargar_cache(), _post_byma)
        curva_pesos.guardar_cache(cache)
        cer = fetchers.fetch_bcra_historia(30, "2020-06-01")   # TX28 emitido el 04/09/2020
        cer = cer.set_index(pd.to_datetime(cer["fecha"]))["valor"] if len(cer) else pd.Series(dtype=float)
        g = historico[historico["indicador"] == "Dólar mayorista (A3500)"].dropna(subset=["valor"]).sort_values("fecha")
        a3500 = float(g["valor"].iloc[-1]) if len(g) else None
        # Etapa 2: TAMAR de bancos privados (pata TAMAR, constante en su último valor), IPC publicado y la última
        # encuesta del REM (pata CER de los duales). Sin REM, los duales salen igual, sin la comparación.
        g = historico[historico["indicador"] == "Tasa TAMAR bancos privados (bonos duales)"].dropna(subset=["valor"])
        tamar = g.set_index(pd.to_datetime(g["fecha"]))["valor"].sort_index()
        g = historico[historico["indicador"] == "Inflación mensual (IPC)"].dropna(subset=["valor"])
        ipc_real = {pd.Timestamp(f).to_period("M"): float(v) for f, v in zip(g["fecha"], g["valor"])}
        try:
            rem = fetchers.fetch_rem_ultima_encuesta()
        except Exception as e:
            print(f"::warning title=Bonos en pesos::REM no disponible, duales sin comparación: {type(e).__name__}: {e}")
            rem = None
        panel = curva_pesos.armar(vivo, cache, fecha, no_habiles, cer, a3500, curva_pesos.cargar_transcriptas(), hora,
                                  tamar=tamar, ipc_real=ipc_real, rem=rem,
                                  cond_tamar=curva_pesos.cargar_condiciones(curva_pesos.TAMAR_COND),
                                  cond_cupon=curva_pesos.cargar_condiciones(curva_pesos.CUPONES_COND))
        panel["tasas"] = curva_pesos.tasas_referencia(historico, (cfg.get("bonos_pesos") or {}).get("tasas") or [])
        for f in panel["faltan"]:
            print(f"::warning title=Bonos en pesos::{f['ticker']}: {f['motivo']}")
        if sin_ficha:
            print(f"  [bonos en pesos] sin ficha de BYMA (afuera): {', '.join(sin_ficha)}")
        _PANELES["pesos"] = panel
        print(f"Bonos en pesos: {len(panel['filas'])} títulos, cierre del {fecha:%d/%m/%Y}")
        return curva_pesos.html(panel)
    except Exception as e:
        print(f"::warning title=Bonos en pesos::no se pudo armar el panel: {type(e).__name__}: {e}")
        return None


def _panel_mercado(cfg, historico, indicadores):
    """Bloque 2.1: HTML de "Hoy en el mercado" (mercado_hoy.py), arriba de /mercados/. Nunca corta el pipeline."""
    try:
        conf = cfg.get("mercado_hoy") or {}
        if not conf.get("tiles"):
            return None
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
        bonos = bonos_usd.bonos_para_familias(cfg.get("bonos_usd") or [])
        ahora = pd.Timestamp.now(tz=fetchers.ZONA_AR).tz_localize(None)
        panel = mercado_hoy.armar(conf, historico, indicadores, pd.Timestamp(hoy_ar()), bonos, no_habiles, ahora=ahora)
        if panel is None:
            print("::warning title=Hoy en el mercado::sin datos para las tiles")
            return None
        print(f"Hoy en el mercado: {len(panel['tiles'])} tiles, {len(bonos)} bonos para las familias, "
              f"cierre del {panel['fecha']}")
        return mercado_hoy.html(panel)
    except Exception as e:
        print(f"::warning title=Hoy en el mercado::no se pudo armar: {type(e).__name__}: {e}")
        return None


def _generar_calendario(agenda_mail, frescura_ctx):
    """docs/calendario/index.html. Sin contexto de frescura o sin agenda, la página dice "no disponible"
    (nunca muestra fechas viejas como si fueran de hoy)."""
    cfg = calendario_indec.cargar_config()
    ctx = frescura_ctx or frescura.Contexto(ahora=datetime.now(calendario_indec.ZONA_AR).replace(tzinfo=None))
    if agenda_mail is None or frescura_ctx is None:
        pagina_calendario.generar(None, [], {}, [], ctx, cfg)
        return
    meses = agenda.armar_meses(calendario_indec.cargar_cache(), cfg, ctx, agenda_mail["publicaciones"],
                               pagina_calendario.meses_a_mostrar(ctx.hoy))
    pagina_calendario.generar(agenda_mail, meses, agenda.proximas(ctx, cfg), agenda.sin_calendario(ctx), ctx, cfg)


if __name__ == "__main__":
    _modo = "completa"
    if "--modo" in sys.argv[1:]:
        _modo = sys.argv[sys.argv.index("--modo") + 1]
        if _modo not in ("auto", "completa", "liviana"):
            sys.exit(f"--modo {_modo}: válidos auto, completa, liviana")
    main(_modo)
