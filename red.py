"""Corte por servidor caído (ronda post-Twitter, Bloque 0.1, 08/12/2026).

Las corridas del 05/12, 06/12 y 07/12/2026 se cancelaron por el límite de tiempo de GitHub Actions sin publicar
nada: con una fuente caída (BYMA, apis.datos.gob.ar), cada pedido esperaba su timeout y sus reintentos con backoff
(~13 a ~100 s por serie) y la suma pasaba los 30 minutos.

`instalar()` envuelve `requests.adapters.HTTPAdapter.send` (por ahí pasan TODOS los pedidos de requests, también
`requests.get`), así que vale para cualquier fetcher sin tocarlo: si un servidor falla `UMBRAL` veces SEGUIDAS en la
corrida (error de conexión, timeout o un estado de `ESTADOS_CAIDA`), el circuito de ese servidor se abre y los
pedidos siguientes fallan al instante con `CircuitoAbierto` (subclase de `requests.ConnectionError`: los fetchers
lo tratan como cualquier falla de red y siguen con su respaldo de siempre: CSV, caché o histórico intacto). Una
respuesta buena antes de llegar al umbral pone el contador en cero. Un 404 o un 400 no cuentan: el servidor anda.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter

UMBRAL = 3
ESTADOS_CAIDA = {500, 502, 503, 504, 520, 521, 522, 523, 524}

_fallas: dict[str, int] = {}
_abiertos: dict[str, str] = {}     # host -> motivo de la última falla
_send_original = None


class CircuitoAbierto(requests.ConnectionError):
    """El servidor ya falló UMBRAL veces seguidas en esta corrida: no se le vuelve a pedir."""


def abierto(error: BaseException) -> bool:
    """True si el error es de un circuito abierto: los bucles de reintento lo usan para no esperar en vano."""
    return isinstance(error, CircuitoAbierto)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _falla(host: str, motivo: str) -> None:
    _fallas[host] = _fallas.get(host, 0) + 1
    if _fallas[host] >= UMBRAL and host not in _abiertos:
        _abiertos[host] = motivo
        print(f"::warning title=Servidor caído::{host}: {UMBRAL} fallas seguidas ({motivo}); el resto de la corrida "
              "no le vuelve a pedir y cada fuente usa su respaldo")


def _send(self, request, *args, **kwargs):
    host = _host(request.url)
    if host in _abiertos:
        raise CircuitoAbierto(f"{host}: servidor caído en esta corrida ({_abiertos[host]}), no se reintenta",
                              request=request)
    try:
        r = _send_original(self, request, *args, **kwargs)
    except (requests.ConnectionError, requests.Timeout) as e:
        _falla(host, type(e).__name__)
        raise
    if r.status_code in ESTADOS_CAIDA:
        _falla(host, f"HTTP {r.status_code}")
    else:
        _fallas[host] = 0
    return r


def instalar() -> None:
    """Activa el corte para el resto del proceso. Idempotente."""
    global _send_original
    if _send_original is None:
        _send_original = HTTPAdapter.send
        HTTPAdapter.send = _send


def desinstalar() -> None:
    """Vuelve al send original y borra el estado (tests)."""
    global _send_original
    if _send_original is not None:
        HTTPAdapter.send = _send_original
        _send_original = None
    reiniciar()


def reiniciar() -> None:
    _fallas.clear()
    _abiertos.clear()


def caidos() -> dict[str, str]:
    """Servidores con el circuito abierto en esta corrida (host -> motivo), para ultima_corrida.json."""
    return dict(_abiertos)
