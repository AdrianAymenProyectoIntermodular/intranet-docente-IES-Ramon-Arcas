"""Esquemas de guardias."""

from datetime import date
from enum import Enum

from pydantic import BaseModel, model_validator


class GuardiaEstado(str, Enum):
    pendiente = "pendiente"
    asignada = "asignada"
    cubierta = "cubierta"


class Guardia(BaseModel):
    id: str
    fecha: date
    franja: str
    estado: GuardiaEstado
    ausente_id: str
    ausente_nombre: str | None = None
    # A quien corresponde por ronda/contador; puede diferir de quien la cubre.
    asignado_id: str | None = None
    asignado_nombre: str | None = None
    cubre_id: str | None = None
    cubre_nombre: str | None = None
    # Copiados del bloque de clase del ausente (solo lectura).
    asignatura: str | None = None
    grupo: str | None = None
    aula: str | None = None


class DocenteDisponible(BaseModel):
    id: str
    name: str
    # Guardias realizadas por el docente en el hueco (dia_semana, franja) de la guardia.
    realizadas: int


class GuardiaAsignarRequest(BaseModel):
    fecha: date
    franja: str | None = None


class GuardiaPatch(BaseModel):
    cubre_id: str | None = None
    # Solo se admite "cubierta"; cualquier otro valor se rechaza en el servicio con 422.
    estado: str | None = None

    @model_validator(mode="after")
    def _al_menos_uno(self) -> "GuardiaPatch":
        if self.cubre_id is None and self.estado is None:
            raise ValueError("Indica cubre_id y/o estado")
        return self
