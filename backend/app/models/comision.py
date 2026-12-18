"""Esquemas de comisiones de servicio (F3-05 §6.2 y `openapi.yaml`: Comision*).

Mismo esquema base que las ausencias (`ExpedienteBase`), sin `tipo`, `actividad*` ni `justificante`,
y con `organismo`, `lugar` y `observaciones`.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.ausencia import ExpedienteBase, ExpedienteCreateBase, campos_expediente


class ComisionCreate(ExpedienteCreateBase):
    motivo: str = Field(max_length=500, description="Formación o reunión a la que se asiste")
    organismo: str = Field(max_length=200, description="Organismo convocante")
    lugar: str = Field(max_length=200)
    observaciones: str | None = Field(default=None, max_length=500)

    @field_validator("motivo", "organismo", "lugar", mode="before")
    @classmethod
    def _obligatorio(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                raise ValueError("No puede estar vacío")
        return v

    @field_validator("observaciones", mode="before")
    @classmethod
    def _recortar(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip() or None
        return v


class Comision(ExpedienteBase):
    organismo: str
    lugar: str
    observaciones: str | None = None


class ComisionPaginated(BaseModel):
    items: list[Comision]
    page: int
    limit: int
    total: int


def doc_to_comision(
    doc: dict[str, Any], *, inicio_en: datetime, fin_en: datetime, nombres: dict[str, str]
) -> Comision:
    return Comision(
        **campos_expediente(doc, inicio_en=inicio_en, fin_en=fin_en, nombres=nombres),
        organismo=doc["organismo"],
        lugar=doc["lugar"],
        observaciones=doc.get("observaciones"),
    )
