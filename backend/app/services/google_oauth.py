"""Cliente OAuth de Google para Calendar (F4-02): intercambio de código, renovación y revocación.

El `httpx.AsyncClient` sale de `_cliente_http`, que los tests sustituyen (httpx.MockTransport).
Los tokens nunca se registran en logs.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.core.config import get_settings

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
AMBITO_CALENDAR = "https://www.googleapis.com/auth/calendar.app.created"
AMBITOS = ["openid", "email", AMBITO_CALENDAR]
GOOGLE_CLOCK_SKEW_SECONDS = 30
_MARGEN_CADUCIDAD_S = 60


class ErrorTemporal(Exception):
    """Red, 429 o 5xx de Google: se puede reintentar más tarde."""


class ErrorAutorizacion(Exception):
    """Google rechaza la credencial de forma permanente (`invalid_grant`, 401)."""


def _nuevo_cliente() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10.0)


# Fábrica de clientes HTTP; los tests la sustituyen por una con `httpx.MockTransport`.
_cliente_http: Callable[[], httpx.AsyncClient] = _nuevo_cliente

# access_token por usuario: (token, instante monotónico en que deja de valer). Solo en memoria.
_cache_access: dict[str, tuple[str, float]] = {}


def cliente_http() -> httpx.AsyncClient:
    return _cliente_http()


def _json(resp: httpx.Response) -> dict[str, Any]:
    try:
        datos = resp.json()
    except ValueError:
        return {}
    return datos if isinstance(datos, dict) else {}


async def _post(url: str, datos: dict[str, str]) -> httpx.Response:
    try:
        async with cliente_http() as cliente:
            return await cliente.post(url, data=datos)
    except httpx.HTTPError as exc:
        logger.warning("Google no responde (%s): %s", url, type(exc).__name__)
        raise ErrorTemporal("Google no responde") from exc


def _comprobar_token(resp: httpx.Response) -> dict[str, Any]:
    if resp.status_code == 200:
        return _json(resp)
    cuerpo = _json(resp)
    if resp.status_code == 429 or resp.status_code >= 500:
        raise ErrorTemporal(f"Google respondió {resp.status_code}")
    codigo = cuerpo.get("error")
    logger.warning("Google rechazó la petición de token: %s %s", resp.status_code, codigo)
    raise ErrorAutorizacion(str(codigo or resp.status_code))


def guardar_access_token(usuario_id: str, token: str, expira_en_s: int) -> None:
    _cache_access[usuario_id] = (token, time.monotonic() + expira_en_s - _MARGEN_CADUCIDAD_S)


def olvidar_access_token(usuario_id: str) -> None:
    _cache_access.pop(usuario_id, None)


async def intercambiar_codigo(code: str) -> dict[str, Any]:
    """Cambia el código del flujo de GIS por tokens (`redirect_uri=postmessage`)."""
    ajustes = get_settings()
    resp = await _post(
        TOKEN_URL,
        {
            "code": code,
            "client_id": ajustes.google_calendar_client_id,
            "client_secret": ajustes.google_calendar_client_secret,
            "redirect_uri": "postmessage",
            "grant_type": "authorization_code",
        },
    )
    return _comprobar_token(resp)


def verificar_id_token(token: str) -> dict[str, Any]:
    """Verifica el `id_token` con el client_id de Calendar. Lanza ValueError si no es válido."""
    return google_id_token.verify_oauth2_token(
        token,
        google_requests.Request(),
        get_settings().google_calendar_client_id,
        clock_skew_in_seconds=GOOGLE_CLOCK_SKEW_SECONDS,
    )


async def access_token(usuario_id: str, refresh_token: str, *, forzar: bool = False) -> str:
    """access_token vigente del usuario (caché en memoria hasta 60 s antes de caducar)."""
    if not forzar:
        en_cache = _cache_access.get(usuario_id)
        if en_cache is not None and en_cache[1] > time.monotonic():
            return en_cache[0]
    ajustes = get_settings()
    resp = await _post(
        TOKEN_URL,
        {
            "refresh_token": refresh_token,
            "client_id": ajustes.google_calendar_client_id,
            "client_secret": ajustes.google_calendar_client_secret,
            "grant_type": "refresh_token",
        },
    )
    datos = _comprobar_token(resp)
    token = datos.get("access_token")
    if not token:
        raise ErrorTemporal("Google no devolvió access_token")
    guardar_access_token(usuario_id, token, int(datos.get("expires_in") or 3600))
    return token


async def revocar(token: str) -> bool:
    """Revoca un token. True si Google lo revocó o ya no era válido; False si lo rechaza sin más."""
    resp = await _post(REVOKE_URL, {"token": token})
    if resp.status_code == 200:
        return True
    if resp.status_code == 429 or resp.status_code >= 500:
        raise ErrorTemporal(f"Google respondió {resp.status_code} al revocar")
    return resp.status_code == 400 and _json(resp).get("error") == "invalid_token"
