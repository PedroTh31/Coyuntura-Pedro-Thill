"""Horarios de actualización (ronda post-Twitter, Bloque 7, plan aprobado por Pedro el 08/12/2026; infra de lanzamiento,
Bloque 3: corridas completas también a las 11:30 y 14:30, decisión de Pedro del 12/12/2026).

Un solo disparo (cron-job.org a las 11:30, 14:30 y 17:30 de lunes a viernes y a las 06:30 todos los días; el cron de
GitHub de respaldo) y este módulo decide qué hace cada corrida:

- Día hábil, en cada franja (desde las 11:00, desde las 14:00 y desde las 17:00, `FRANJAS_COMPLETAS`): corrida
  COMPLETA (a la mañana entra lo que publican el BCRA, Hacienda o datos.gob.ar; a las 17:30, el INDEC de las 16 h y el
  cierre de mercado). Si ya hubo una completa exitosa en esa franja, NADA (disparo repetido o respaldo demorado).
- Día hábil, antes de las 11:00: si hubo una completa exitosa desde las 17:00 del día hábil anterior, LIVIANA (sólo
  reintenta las series que fallaron y las diarias que quedaron sin el cierre, y regenera las páginas para que "Hoy"
  diga el día correcto); si no, COMPLETA. Si ya corrió algo exitoso hoy desde las 05:00, NADA.
- Fin de semana y feriado: una sola corrida COMPLETA (la de las 06:30); un disparo posterior el mismo día, NADA.

`python corridas.py` imprime el modo y lo deja en $GITHUB_OUTPUT (`modo=`), para coyuntura.yml. Funciones puras salvo
`main`; tests con fechas fijas en tests/test_corridas.py.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONA_AR = ZoneInfo("America/Argentina/Buenos_Aires")
RAIZ = Path(__file__).resolve().parent
ULTIMA_CORRIDA = RAIZ / "data" / "ultima_corrida.json"
HORA_PRINCIPAL = time(17, 0)      # desde acá, la corrida del día hábil es la principal (cron-job.org: 17:30)
HORA_MANANA = time(5, 0)          # una corrida exitosa desde esta hora cuenta como "la de la mañana"
FRANJAS_COMPLETAS = (time(11, 0), time(14, 0), HORA_PRINCIPAL)   # cron-job.org: 11:30, 14:30 y 17:30
DISPAROS_HABILES = ("11:30", "14:30", "17:30")   # los horarios de cron-job.org (externo); los muestra el header del sitio
MODOS = ("completa", "liviana", "nada")
EXITOSOS = ("ok", "parcial")


def habil(d: date, no_habiles) -> bool:
    return d.weekday() < 5 and d not in no_habiles


def habil_anterior(d: date, no_habiles) -> date:
    d -= timedelta(days=1)
    while not habil(d, no_habiles):
        d -= timedelta(days=1)
    return d


def _momento(r: dict | None) -> datetime | None:
    if not r or not r.get("fecha") or not r.get("hora"):
        return None
    try:
        return datetime.fromisoformat(f"{r['fecha']}T{r['hora']}")
    except ValueError:
        return None


def ultima_completa(uc: dict | None) -> dict | None:
    """{fecha, hora, estado} de la última corrida completa. Un ultima_corrida.json de antes del Bloque 7 (sin `modo`)
    era siempre completo."""
    if not uc:
        return None
    if uc.get("ultima_completa"):
        return uc["ultima_completa"]
    if uc.get("modo") in (None, "completa"):
        return {k: uc.get(k) for k in ("fecha", "hora", "estado")}
    return None


def _exitosa(r: dict | None) -> bool:
    return bool(r) and r.get("estado") in EXITOSOS and _momento(r) is not None


def decidir(ahora: datetime, no_habiles, uc: dict | None) -> tuple[str, str]:
    """(modo, motivo). `ahora` en hora argentina, sin zona o con ella."""
    ahora = ahora.replace(tzinfo=None)
    hoy, hora = ahora.date(), ahora.time()
    comp, ult = ultima_completa(uc), uc
    t_comp = _momento(comp) if _exitosa(comp) else None
    t_ult = _momento(ult) if _exitosa(ult) else None
    if not habil(hoy, no_habiles):
        if t_comp and t_comp.date() == hoy:
            return "nada", f"día no hábil: ya hubo una corrida completa hoy ({comp['hora']})"
        return "completa", "día no hábil: única corrida completa del día"
    franja = max((f for f in FRANJAS_COMPLETAS if hora >= f), default=None)
    if franja is not None:
        if t_comp and t_comp >= datetime.combine(hoy, franja):
            return "nada", f"ya hubo una corrida completa desde las {franja:%H:%M} ({comp['hora']})"
        if franja == HORA_PRINCIPAL:
            return "completa", "corrida principal del día hábil"
        return "completa", f"corrida del día hábil (franja de las {franja:%H:%M})"
    if t_ult and t_ult >= datetime.combine(hoy, HORA_MANANA):
        return "nada", f"ya hubo una corrida exitosa esta mañana ({ult['hora']}, {ult.get('modo') or 'completa'})"
    limite = datetime.combine(habil_anterior(hoy, no_habiles), HORA_PRINCIPAL)
    if t_comp and t_comp >= limite:
        return "liviana", f"respaldo: la completa del {comp['fecha']} {comp['hora']} salió bien"
    return "completa", f"respaldo: no hubo una completa exitosa desde el {limite:%d/%m %H:%M}"


def datos_frescos(ahora: datetime, no_habiles, uc: dict | None) -> tuple[bool, str]:
    """Para el mail de las 07:00: los datos sirven si la última corrida exitosa (completa o liviana) es posterior a
    las 17:00 del día hábil anterior a hoy."""
    ahora = ahora.replace(tzinfo=None)
    if not uc:
        return False, "no hay data/ultima_corrida.json"
    if not _exitosa(uc):
        return False, f"la última corrida ({uc.get('fecha')} {uc.get('hora')}) no trajo datos"
    limite = datetime.combine(habil_anterior(ahora.date(), no_habiles), HORA_PRINCIPAL)
    if _momento(uc) < limite:
        return False, f"última corrida del {uc['fecha']} {uc['hora']}, anterior a la principal del {limite:%d/%m %H:%M}"
    return True, f"corrida del {uc['fecha']} {uc['hora']} ({uc.get('modo') or 'completa'}, estado: {uc['estado']})"


def reintentar(indicadores, uc: dict | None, historico, no_habiles, hoy: date, es_diaria) -> set[str]:
    """Nombres que la corrida LIVIANA vuelve a bajar: los que fallaron en la última corrida y las series diarias
    (`es_diaria(ind)`) sin dato de la última rueda anterior a hoy (el cierre no estaba publicado a las 17:30). También
    las series NUEVAS (con `fuente:` o `calculo:` y ninguna fila en el histórico), de cualquier frecuencia: una serie
    agregada después de la corrida principal no espera a la próxima completa (pasó con la UTDT el 09/12/2026)."""
    nombres = {p["indicador"] for p in (uc or {}).get("problemas") or [] if isinstance(p, dict)}
    ultima_rueda = habil_anterior(hoy, no_habiles)
    if historico is not None and len(historico):
        ult = historico.dropna(subset=["valor"]).groupby("indicador")["fecha"].max()
    else:
        ult = {}
    for ind in indicadores:
        if ind.get("solo_referencia"):
            continue
        f = ult.get(ind["nombre"]) if hasattr(ult, "get") else None
        if f is None and ("fuente" in ind or "calculo" in ind):
            nombres.add(ind["nombre"])
            continue
        if not es_diaria(ind):
            continue
        if f is None or f.date() < ultima_rueda:
            nombres.add(ind["nombre"])
    return nombres


def leer_ultima() -> dict | None:
    try:
        return json.loads(ULTIMA_CORRIDA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main():
    forzado = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("MODO_FORZADO", "")).strip() or "auto"
    if forzado in MODOS:
        modo, motivo = forzado, "elegido a mano"
    else:
        import calendario_indec
        try:
            no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
        except Exception as e:   # noqa: BLE001 -- sin feriados, sólo fines de semana
            print(f"::warning title=Horarios::no se pudo leer calendario.yaml: {e}")
            no_habiles = set()
        modo, motivo = decidir(datetime.now(ZONA_AR), no_habiles, leer_ultima())
    print(f"Modo de la corrida: {modo} ({motivo})")
    salida = os.environ.get("GITHUB_OUTPUT")
    if salida:
        with open(salida, "a", encoding="utf-8") as f:
            f.write(f"modo={modo}\n")


if __name__ == "__main__":
    main()
