"""Integraciones externas por usuario: Google Calendar (F4-02)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.database import get_db
from app.core.deps import CurrentActiveUser
from app.core.rate_limit import limitar_por_usuario
from app.models.google_calendar import (
    GoogleCalendarAutorizacionRequest,
    GoogleCalendarAutorizacionResponse,
    GoogleCalendarConexionRequest,
    GoogleCalendarEstado,
)
from app.services import google_calendar_service

router = APIRouter(prefix="/integraciones", tags=["Integraciones"])


@router.get("/google-calendar", response_model=GoogleCalendarEstado)
async def estado_google_calendar(current: CurrentActiveUser) -> GoogleCalendarEstado:
    """Estado de la integración del usuario autenticado (nunca devuelve tokens)."""
    return await google_calendar_service.estado(get_db(), current.id)


@router.post("/google-calendar/autorizacion", response_model=GoogleCalendarAutorizacionResponse)
async def iniciar_autorizacion(
    payload: GoogleCalendarAutorizacionRequest, current: CurrentActiveUser
) -> dict:
    """Devuelve `client_id`, ámbitos y un `state` de un solo uso para abrir la ventana de Google."""
    return await google_calendar_service.iniciar_autorizacion(
        current.id,
        informacion_aceptada=payload.informacion_aceptada,
        version_informacion=payload.version_informacion,
    )


@router.post("/google-calendar", response_model=GoogleCalendarEstado)
async def conectar_google_calendar(
    payload: GoogleCalendarConexionRequest,
    current: CurrentActiveUser,
    _limite: Annotated[
        None,
        Depends(
            limitar_por_usuario(
                "gcal",
                lambda s: s.rate_limit_gcal,
                lambda s: s.rate_limit_gcal_ventana_s,
            )
        ),
    ],
) -> GoogleCalendarEstado:
    """Intercambia el código de Google y conecta el calendario del usuario."""
    return await google_calendar_service.conectar(get_db(), current, code=payload.code, state=payload.state)


@router.delete("/google-calendar", status_code=status.HTTP_204_NO_CONTENT)
async def desconectar_google_calendar(current: CurrentActiveUser) -> Response:
    """Desconecta, revoca el permiso y borra las credenciales (idempotente)."""
    await google_calendar_service.desconectar(get_db(), current.id, origen="usuario")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
