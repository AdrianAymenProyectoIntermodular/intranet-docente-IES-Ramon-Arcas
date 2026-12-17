"""Esquemas de la integración con Google Calendar (F4-02, §7.1)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GoogleCalendarEstado(BaseModel):
    estado: Literal["no-configurado", "desconectado", "conectado", "error"]
    motivo: Literal["autorizacion-revocada", "credenciales-no-disponibles"] | None = None
    email: str | None = None
    conectado_en: datetime | None = None
    calendario_nombre: str | None = None


class GoogleCalendarAutorizacionRequest(BaseModel):
    informacion_aceptada: bool
    version_informacion: str = Field(min_length=1, max_length=40)


class GoogleCalendarAutorizacionResponse(BaseModel):
    client_id: str
    ambitos: list[str]
    state: str


class GoogleCalendarConexionRequest(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=256)


class GoogleCalendarExportacion(BaseModel):
    """Lo único que se exporta de la conexión (RGPD): nunca el token."""

    conectado: bool = False
    conectado_en: datetime | None = None
