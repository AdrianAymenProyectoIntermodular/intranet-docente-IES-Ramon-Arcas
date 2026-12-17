"""Cliente de la API de Google Calendar v3 con errores tipados (F4-02).

Usa el mismo cliente HTTP sustituible que `google_oauth`.
"""

import logging
from typing import Any

import httpx

from app.services.google_oauth import ErrorAutorizacion, ErrorTemporal, cliente_http

logger = logging.getLogger(__name__)

BASE = "https://www.googleapis.com/calendar/v3"
NOMBRE_CALENDARIO = "Intranet IES Ramón Arcas"
ZONA = "Europe/Madrid"


class CalendarioNoEncontrado(Exception):
    """El calendario ya no existe en la cuenta del usuario (404)."""


async def _enviar(metodo: str, url: str, access_token: str, cuerpo: dict[str, Any] | None = None) -> httpx.Response:
    try:
        async with cliente_http() as cliente:
            resp = await cliente.request(
                metodo, url, json=cuerpo, headers={"Authorization": f"Bearer {access_token}"}
            )
    except httpx.HTTPError as exc:
        logger.warning("Google Calendar no responde (%s %s): %s", metodo, url, type(exc).__name__)
        raise ErrorTemporal("Google Calendar no responde") from exc
    if resp.status_code == 401:
        raise ErrorAutorizacion("401")
    if resp.status_code == 429 or resp.status_code >= 500:
        raise ErrorTemporal(f"Google Calendar respondió {resp.status_code}")
    return resp


def _inesperado(resp: httpx.Response) -> ErrorTemporal:
    # Otros 4xx no deberían ocurrir: se tratan como temporales (se reintentan y se audita al agotar).
    logger.warning("Respuesta inesperada de Google Calendar: %s", resp.status_code)
    return ErrorTemporal(f"Google Calendar respondió {resp.status_code}")


async def crear_calendario(access_token: str) -> str:
    resp = await _enviar(
        "POST",
        f"{BASE}/calendars",
        access_token,
        {"summary": NOMBRE_CALENDARIO, "timeZone": ZONA},
    )
    if resp.status_code != 200:
        raise _inesperado(resp)
    calendario_id = resp.json().get("id")
    if not calendario_id:
        raise ErrorTemporal("Google no devolvió el id del calendario")
    return str(calendario_id)


async def poner_evento(
    access_token: str, calendario_id: str, event_id: str, cuerpo: dict[str, Any]
) -> None:
    """Crea o actualiza el evento con id determinista: PUT; si 404, POST; si 409, PUT."""
    url_eventos = f"{BASE}/calendars/{calendario_id}/events"
    url_evento = f"{url_eventos}/{event_id}"
    resp = await _enviar("PUT", url_evento, access_token, cuerpo)
    if resp.status_code == 200:
        return
    if resp.status_code != 404:
        raise _inesperado(resp)
    resp = await _enviar("POST", url_eventos, access_token, {**cuerpo, "id": event_id})
    if resp.status_code == 200:
        return
    if resp.status_code == 404:
        raise CalendarioNoEncontrado(calendario_id)
    if resp.status_code == 409:
        resp = await _enviar("PUT", url_evento, access_token, cuerpo)
        if resp.status_code == 200:
            return
    raise _inesperado(resp)


async def borrar_evento(access_token: str, calendario_id: str, event_id: str) -> None:
    """Borra el evento; 404 y 410 (ya no existe) se dan por buenos."""
    resp = await _enviar("DELETE", f"{BASE}/calendars/{calendario_id}/events/{event_id}", access_token)
    if resp.status_code in (200, 204, 404, 410):
        return
    raise _inesperado(resp)
