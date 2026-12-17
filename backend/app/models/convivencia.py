"""Esquemas del aula de convivencia: derivaciones (F3-04)."""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from app.models.franja import Franja

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Trabajo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
MotivoAnulacion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class DerivacionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alumno_id: str
    fecha_inicio: date
    fecha_fin: date
    franjas: list[str] = Field(default_factory=list, description="Ids de franjas lectivas; vacía = día completo")
    motivo: Motivo
    trabajo: Trabajo


class DerivacionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    franjas: list[str] | None = None
    motivo: Motivo | None = None
    trabajo: Trabajo | None = None

    @model_validator(mode="after")
    def _al_menos_un_campo(self) -> "DerivacionPatch":
        if not self.model_fields_set:
            raise ValueError("Indica al menos un campo a modificar")
        if any(getattr(self, campo) is None for campo in self.model_fields_set):
            raise ValueError("Los campos indicados no pueden ser nulos")
        return self


class DerivacionAnulacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo_anulacion: MotivoAnulacion


class Derivacion(BaseModel):
    id: str
    alumno_id: str
    alumno_nombre: str
    grupo: str
    fecha_inicio: date
    fecha_fin: date
    franjas: list[str]
    motivo: str
    trabajo: str
    estado: Literal["activa", "anulada"]
    finalizada: bool
    motivo_anulacion: str | None = None
    creado_por_id: str
    creado_por_nombre: str | None = None
    creado_en: datetime
    actualizado_en: datetime


class AsistenciaRegistro(BaseModel):
    fecha: date
    franja: str
    asistio: bool
    marcado_por_nombre: str | None = None


class DerivacionDetalle(Derivacion):
    asistencias: list[AsistenciaRegistro] = Field(default_factory=list)


def doc_to_derivacion(
    doc: dict[str, Any],
    *,
    hoy: date,
    alumno_nombre: str,
    grupo: str,
    creado_por_nombre: str | None,
) -> Derivacion:
    fecha_fin = date.fromisoformat(doc["fecha_fin"])
    return Derivacion(
        id=str(doc["_id"]),
        alumno_id=doc["alumno_id"],
        alumno_nombre=alumno_nombre,
        grupo=grupo,
        fecha_inicio=date.fromisoformat(doc["fecha_inicio"]),
        fecha_fin=fecha_fin,
        franjas=list(doc.get("franjas", [])),
        motivo=doc["motivo"],
        trabajo=doc["trabajo"],
        estado=doc["estado"],
        finalizada=fecha_fin < hoy,
        motivo_anulacion=doc.get("motivo_anulacion"),
        creado_por_id=doc["creado_por_id"],
        creado_por_nombre=creado_por_nombre,
        creado_en=doc["creado_en"],
        actualizado_en=doc["actualizado_en"],
    )


# --------------------------------------------------------------------------- aula, sustituciones, cuadrante


class SustitucionPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usuario_id: str


class Sustitucion(BaseModel):
    fecha: date
    franja: str
    usuario_id: str
    usuario_nombre: str | None = None
    creado_por_id: str


class AsistenciaPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asistio: StrictBool


class AlumnoAula(BaseModel):
    """Vista mínima para el docente del aula: sin `motivo` ni `alumno_id` (F3-04 RNF-4)."""

    derivacion_id: str
    alumno_nombre: str
    grupo: str
    trabajo: str
    asistio: bool | None = None


class AulaActual(BaseModel):
    fecha: date
    franja: Franja
    via: Literal["titular", "sustituto"]
    alumnos: list[AlumnoAula]


class FranjaConvivencia(BaseModel):
    franja: Franja
    responsable_id: str | None = None
    responsable_nombre: str | None = None
    via: Literal["titular", "sustituto"] | None = None
    titular_ausente: bool
    alumnos: list[AlumnoAula]


class MiFranjaConvivencia(BaseModel):
    franja: Franja
    via: Literal["titular", "sustituto"]
