"""Esquemas de las franjas horarias del centro (configuración, no constantes de código)."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

_HORA_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,10}$")


class Franja(BaseModel):
    id: str = Field(description="Identificador estable (1-10 caracteres [A-Za-z0-9_-])")
    inicio: str = Field(description="HH:MM", examples=["08:15"])
    fin: str = Field(description="HH:MM", examples=["09:10"])
    tipo: Literal["lectiva", "recreo"] = Field(
        default="lectiva",
        description="lectiva | recreo (los documentos antiguos sin tipo se leen como lectiva)",
    )

    @field_validator("id")
    @classmethod
    def _id_valido(cls, v: str) -> str:
        if not _ID_RE.match(v):
            raise ValueError("id debe tener 1-10 caracteres [A-Za-z0-9_-]")
        return v

    @field_validator("inicio", "fin")
    @classmethod
    def _hora_valida(cls, v: str) -> str:
        # Formato estricto con cero a la izquierda: así la comparación de cadenas
        # coincide con la comparación horaria en todo el código.
        if not _HORA_RE.match(v):
            raise ValueError("La hora debe tener formato HH:MM (00:00-23:59)")
        return v

    @model_validator(mode="after")
    def _inicio_menor_que_fin(self) -> "Franja":
        if self.inicio >= self.fin:
            raise ValueError("inicio debe ser anterior a fin")
        return self


class FranjasPut(BaseModel):
    franjas: list[Franja] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _ids_unicos(self) -> "FranjasPut":
        ids = [f.id for f in self.franjas]
        if len(set(ids)) != len(ids):
            raise ValueError("Hay ids de franja repetidos")
        return self
