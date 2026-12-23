"""Balance cambiario del BCRA (ronda dic-26, Bloque 4, tanda 4): API pública indicadorescambiarios/v1.

`fuente: bcra_cambiario` + `cuadro: balance|mercado` + `codigos: [...]` = suma de los montos de esos códigos, en millones
de USD por mes, desde ene-2003. `balance` es el balance cambiario (la variación de reservas por cuenta); `mercado`, el
resultado del mercado de cambios con más detalle. En `balance` los "Egresos" vienen en positivo; en `mercado`, en negativo.

- Un mes sin publicar NO da error: viene con todos los montos en 0. Se descarta (nunca se guarda un 0 como dato). Un mes
  en 0 seguido de meses con datos es un problema de la fuente: CambiarioFormatoError.
- Control por mes: cuenta corriente + de capital + financiera + no informado = variación de reservas por transacciones.
- Caché `data/_cache_cambiario.csv`: se rebaja entera una vez por semana (el BCRA revisa meses viejos) y, entre medio, los
  últimos MESES_RECIENTES. Si la API falla queda la caché, con un warning. Sólo la pisa una descarga que pasó los controles.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

URL = "https://api.bcra.gob.ar/indicadorescambiarios/v1/"
CUADROS = ("balance", "mercado")
DESDE = "2003-01"
MESES_RECIENTES = 6
DIAS_CACHE = 7
TOLERANCIA = 1.0   # millones de USD (redondeos de la fuente)
CACHE = Path(__file__).resolve().parent / "data" / "_cache_cambiario.csv"
# Código -> nombre en la fuente (verificados el 23/12/2026): si el BCRA renumera, falla en vez de graficar otra cosa.
NOMBRES = {
    "balance": {1013: "Cuenta Corriente cambiaria", 1014: "Bienes", 1017: "Servicios", 1020: "Ingreso primario",
                1027: "Ingreso secundario", 2003: "Cuenta de capital cambiaria", 3014: "Cuenta financiera cambiaria",
                3015: "Inversión directa de no residentes", 3018: "Inversión de portafolio de no residentes",
                3021: "Préstamos financieros y líneas de crédito",
                3024: "Operaciones con el Fondo Monetario Internacional",
                3027: "Préstamos de otros Organismos Internacionales y otros bilaterales",
                3030: "Compra-venta de billetes y divisas sin fines específicos del sector privado no financiero",
                3031: "Ingresos", 3032: "Egresos",
                3033: "Operaciones de canje por transferencias con el exterior",
                3034: "Formación de activos externos del sector financiero (PGC)",
                3035: "Formación de activos externos del sector público", 3036: "Compra-venta de títulos valores",
                3037: "Otras operaciones del sector público nacional (neto)", 3038: "Otros movimientos netos",
                4001: "Concepto no informado por el cliente (neto)",
                4002: "Variación de Reservas Internacionales por transacciones"},
    "mercado": {9: "Consumos de bienes y servicios pagados con tarjetas y viajes",
                25: "Consumos de bienes y servicios pagados con tarjetas y viajes"},
}
_memo: pd.DataFrame | None = None


class CambiarioFormatoError(RuntimeError):
    """La API respondió algo que no se puede leer con seguridad."""


def leer(cuadro: str, periodo: str, j: dict) -> dict[int, float] | None:
    """{código: monto} de un mes ("AAAAMM"), o None si el mes no está publicado (todos los montos en 0)."""
    donde = f"{cuadro} {periodo}"
    if str(j.get("periodo")) != periodo or not j.get("rubros"):
        raise CambiarioFormatoError(f"{donde}: respuesta sin rubros o de otro período")
    montos, nombres, pila = {}, {}, list(j["rubros"])
    while pila:
        n = pila.pop()
        montos[n["codigo"]] = float(n["monto"])
        nombres[n["codigo"]] = " ".join(n["descripción"].split())
        pila.extend(n.get("hijos") or [])
    for cod, nombre in NOMBRES[cuadro].items():
        if nombres.get(cod) != nombre:
            raise CambiarioFormatoError(f"{donde}: el código {cod} es {nombres.get(cod)!r}, se esperaba {nombre!r}")
    if not any(montos.values()):
        return None
    if cuadro == "balance":
        dif = sum(montos[c] for c in (1013, 2003, 3014, 4001)) - montos[4002]
        if abs(dif) > TOLERANCIA:
            raise CambiarioFormatoError(f"{donde}: las cuentas no suman la variación de reservas (diferencia {dif:.1f})")
    return montos


def armar(respuestas: dict[tuple[str, str], dict]) -> pd.DataFrame:
    """DataFrame cuadro | periodo | codigo | monto. Sólo se admiten meses sin publicar al final."""
    filas = []
    for cuadro in CUADROS:
        vacio = None
        for periodo in sorted(p for c, p in respuestas if c == cuadro):
            m = leer(cuadro, periodo, respuestas[(cuadro, periodo)])
            if m is None:
                vacio = vacio or periodo
                continue
            if vacio:
                raise CambiarioFormatoError(f"{cuadro}: {vacio} viene en cero y {periodo} trae datos")
            filas += [(cuadro, periodo, c, v) for c, v in m.items()]
    return pd.DataFrame(filas, columns=["cuadro", "periodo", "codigo", "monto"])


def _bajar(periodos: list[str]) -> pd.DataFrame:
    from fetchers import _get
    pedidos = [(c, p) for c in CUADROS for p in periodos]
    with ThreadPoolExecutor(4) as ex:
        resp = list(ex.map(lambda cp: _get(URL + cp[0], params={"periodo": cp[1]}).json(), pedidos))
    return armar(dict(zip(pedidos, resp)))


def _leer_cache() -> pd.DataFrame | None:
    return pd.read_csv(CACHE, dtype={"periodo": str}) if CACHE.exists() else None


def tabla() -> pd.DataFrame:
    """Los dos cuadros completos (una sola descarga por corrida)."""
    global _memo
    if _memo is not None:
        return _memo
    from fetchers import hoy_ar
    hoy = hoy_ar()
    meses = [p.strftime("%Y%m") for p in pd.period_range(DESDE, (hoy.to_period("M") - 1), freq="M")]
    cache = _leer_cache()
    completa = cache is None or "bajada" not in cache or \
        (hoy - pd.Timestamp(cache["bajada"].iloc[0])).days >= DIAS_CACHE
    try:
        if completa:
            t = _bajar(meses).assign(bajada=f"{hoy:%Y-%m-%d}")
        else:
            nuevos = _bajar([m for m in meses if m > cache["periodo"].max() or m in meses[-MESES_RECIENTES:]])
            t = pd.concat([cache[~cache["periodo"].isin(set(nuevos["periodo"]))], nuevos])
            t["bajada"] = cache["bajada"].iloc[0]
        if t.empty or (cache is not None and t["periodo"].max() < cache["periodo"].max()):
            raise CambiarioFormatoError("la API devolvió menos meses que los ya guardados")
        t = t.sort_values(["cuadro", "periodo", "codigo"]).reset_index(drop=True)
        CACHE.parent.mkdir(exist_ok=True)
        t.to_csv(CACHE, index=False)
    except Exception as e:   # noqa: BLE001
        if cache is None:
            raise
        print(f"::warning title=Balance cambiario (BCRA)::se usa la caché ({cache['periodo'].max()}): {type(e).__name__}: {e}")
        t = cache
    _memo = t
    return t


def serie(cuadro: str, codigos: list[int]) -> pd.DataFrame:
    if cuadro not in CUADROS or not codigos or set(codigos) - set(NOMBRES[cuadro]):
        raise ValueError(f"bcra_cambiario: cuadro {cuadro!r} o códigos {codigos} sin verificar (NOMBRES)")
    t = tabla()
    t = t[(t["cuadro"] == cuadro) & t["codigo"].isin(codigos)]
    s = t.groupby("periodo")["monto"].sum()
    return pd.DataFrame({"fecha": pd.to_datetime(s.index, format="%Y%m"), "valor": s.to_numpy()})
