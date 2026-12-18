"""Esquemas de ausencias del profesorado (F3-05 §6.1 y `openapi.yaml`: Ausencia*, FirmaRequest…).

`ExpedienteBase` reúne los campos comunes con las comisiones de servicio (F3-05 §6.2).
"""

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AusenciaTipo(str, Enum):
    generica = "generica"
    administrativa = "administrativa"
    extraescolar = "extraescolar"


class AusenciaEstado(str, Enum):
    """Máquina de estados única de ausencias y comisiones (ver `services/flujo_firma.py`)."""

    registrada = "registrada"
    pendiente_justificante = "pendiente_justificante"
    pendiente_firma = "pendiente_firma"
    firmada = "firmada"
    anulada = "anulada"


class FirmaProveedor(str, Enum):
    manuscrita = "manuscrita"
    autofirma = "autofirma"


class JustificanteMeta(BaseModel):
    nombre: str
    mime: str
    tamano: int
    subido_en: datetime


def _recortar(v: Any) -> Any:
    """Texto vacío tras recortar equivale a no enviarlo; el máximo se valida ya recortado."""
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _sin_repetidos(v: list[str] | None, que: str) -> list[str] | None:
    if v is not None and len(set(v)) != len(v):
        raise ValueError(f"Hay {que} repetidos")
    return v


class ExpedienteCreateBase(BaseModel):
    """Campos de alta comunes con las comisiones."""

    model_config = ConfigDict(extra="forbid")

    docente_id: str | None = Field(
        default=None, description="Solo jefatura / admin, para registrar en nombre de otro docente activo"
    )
    fecha_inicio: date
    fecha_fin: date
    franjas: list[str] = Field(
        default_factory=list, max_length=12, description="Vacía = día completo; con franjas, un solo día"
    )

    @field_validator("franjas", mode="before")
    @classmethod
    def _franjas_nulas(cls, v: Any) -> Any:
        return [] if v is None else v

    @field_validator("franjas")
    @classmethod
    def _franjas_unicas(cls, v: list[str]) -> list[str]:
        return _sin_repetidos(v, "ids de franja") or []


class AusenciaCreate(ExpedienteCreateBase):
    tipo: AusenciaTipo
    motivo: str | None = Field(default=None, max_length=500)
    actividad: str | None = Field(default=None, max_length=120, description="Obligatorio en extraescolar")
    participantes: list[str] | None = Field(
        default=None, max_length=40, description="Obligatorio en extraescolar; ids de usuarios activos"
    )

    @field_validator("motivo", "actividad", mode="before")
    @classmethod
    def _recortar_textos(cls, v: Any) -> Any:
        return _recortar(v)

    @field_validator("participantes")
    @classmethod
    def _participantes_unicos(cls, v: list[str] | None) -> list[str] | None:
        return _sin_repetidos(v, "participantes")


class AnulacionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: str | None = Field(default=None, max_length=300)

    @field_validator("motivo", mode="before")
    @classmethod
    def _recortar_motivo(cls, v: Any) -> Any:
        return _recortar(v)


class FirmaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proveedor: FirmaProveedor
    firma_base64: str = Field(max_length=700_000)


class ExpedienteBase(BaseModel):
    """Respuesta común (F3-05 §7): los `*_nombre`, `inicio_en` y `fin_en` son de solo lectura."""

    id: str
    docente_id: str
    docente_nombre: str
    estado: AusenciaEstado
    fecha_inicio: date
    fecha_fin: date
    franjas: list[str]
    inicio_en: datetime
    fin_en: datetime
    motivo: str | None = None
    registrada_por_id: str
    registrada_por_nombre: str | None = None
    firmada: bool
    firma_proveedor: FirmaProveedor | None = None
    firmada_en: datetime | None = None
    documento_sha256: str | None = None
    anulada_en: datetime | None = None
    anulada_por_id: str | None = None
    anulada_por_nombre: str | None = None
    motivo_anulacion: str | None = None
    creado_en: datetime
    actualizado_en: datetime | None = None


class Ausencia(ExpedienteBase):
    tipo: AusenciaTipo
    actividad: str | None = None
    actividad_id: str | None = None
    justificante: JustificanteMeta | None = None


class AusenciaPaginated(BaseModel):
    items: list[Ausencia]
    page: int
    limit: int
    total: int


def campos_expediente(
    doc: dict[str, Any], *, inicio_en: datetime, fin_en: datetime, nombres: dict[str, str]
) -> dict[str, Any]:
    """Campos de `ExpedienteBase` a partir del documento de Mongo (§6)."""
    return {
        "id": str(doc["_id"]),
        "docente_id": doc["docente_id"],
        "docente_nombre": nombres.get(doc["docente_id"], ""),
        "estado": doc["estado"],
        "fecha_inicio": date.fromisoformat(doc["fecha_inicio"]),
        "fecha_fin": date.fromisoformat(doc["fecha_fin"]),
        "franjas": doc.get("franjas") or [],
        "inicio_en": inicio_en,
        "fin_en": fin_en,
        "motivo": doc.get("motivo"),
        "registrada_por_id": doc["registrada_por_id"],
        "registrada_por_nombre": nombres.get(doc["registrada_por_id"]),
        "firmada": doc.get("estado") == AusenciaEstado.firmada.value,
        "firma_proveedor": doc.get("firma_proveedor"),
        "firmada_en": doc.get("firmada_en"),
        "documento_sha256": doc.get("documento_sha256"),
        "anulada_en": doc.get("anulada_en"),
        "anulada_por_id": doc.get("anulada_por_id"),
        "anulada_por_nombre": nombres.get(doc.get("anulada_por_id") or ""),
        "motivo_anulacion": doc.get("motivo_anulacion"),
        "creado_en": doc["creado_en"],
        "actualizado_en": doc.get("actualizado_en"),
    }


def doc_to_ausencia(
    doc: dict[str, Any], *, inicio_en: datetime, fin_en: datetime, nombres: dict[str, str]
) -> Ausencia:
    justificante = doc.get("justificante")
    return Ausencia(
        **campos_expediente(doc, inicio_en=inicio_en, fin_en=fin_en, nombres=nombres),
        tipo=doc["tipo"],
        actividad=doc.get("actividad"),
        actividad_id=doc.get("actividad_id"),
        justificante=(
            JustificanteMeta(
                nombre=justificante["nombre"],
                mime=justificante["mime"],
                tamano=justificante["tamano"],
                subido_en=justificante["subido_en"],
            )
            if justificante
            else None
        ),
    )
