"""Esquemas de usuario y horario."""

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.google_calendar import GoogleCalendarExportacion
from app.models.ticket import TicketTipo


class Role(str, Enum):
    admin = "admin"
    directiva = "directiva"
    jefatura = "jefatura"
    docente = "docente"
    tutor = "tutor"
    responsable_ticket = "responsable_ticket"


class UsuarioEstado(str, Enum):
    pendiente = "pendiente"
    activo = "activo"
    inactivo = "inactivo"


class OrigenAlta(str, Enum):
    manual = "manual"
    oauth = "oauth"


class BloqueHorario(BaseModel):
    inicio: str
    fin: str
    tipo: str = Field(description="clase | guardia | reduccion")
    asignatura: str | None = None
    grupo: str | None = None
    aula: str | None = None
    # Id de la franja del centro (GET /franjas); None en bloques antiguos sin referencia.
    franja: str | None = None
    # Solo en bloques de guardia: "ordinaria" (por defecto) o "convivencia"; None en el resto.
    destino: Literal["ordinaria", "convivencia"] | None = None


class BloqueHorarioIn(BaseModel):
    """Bloque de entrada: referencia una franja; inicio/fin los pone el servidor."""

    model_config = ConfigDict(extra="forbid")

    franja: str
    tipo: Literal["clase", "guardia", "reduccion"]
    asignatura: str | None = Field(default=None, max_length=60)
    grupo: str | None = Field(default=None, max_length=60)
    aula: str | None = Field(default=None, max_length=60)
    destino: Literal["ordinaria", "convivencia"] | None = None

    @field_validator("asignatura", "grupo", "aula", mode="before")
    @classmethod
    def _recortar(cls, v: Any) -> Any:
        # Vacío tras recortar equivale a ausente; el máximo se valida ya recortado.
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @model_validator(mode="after")
    def _clase_completa(self) -> "BloqueHorarioIn":
        if self.tipo == "clase" and not (self.asignatura and self.grupo):
            raise ValueError("Una clase exige asignatura y grupo")
        if self.destino is not None and self.tipo != "guardia":
            raise ValueError("destino solo se admite en bloques de guardia")
        return self


class UsuarioPublic(BaseModel):
    """Representación pública del usuario (sin secretos internos)."""

    id: str
    name: str
    email: EmailStr
    departamento: str
    roles: list[str]
    estado: UsuarioEstado
    origen_alta: OrigenAlta | None = None
    dni: str | None = None
    telefono: str | None = None
    # Tipos de solicitud que gestiona (solo tiene efecto con el rol responsable_ticket).
    competencias: list[TicketTipo] = Field(default_factory=list)


class UsuarioMe(UsuarioPublic):
    permisos: list[str] = Field(default_factory=list)


class UsuarioDirectorio(BaseModel):
    """Entrada del directorio del personal activo (F3-05 RF-3b): sin email, DNI ni teléfono."""

    id: str
    name: str
    departamento: str


class UsuarioCreate(BaseModel):
    name: str
    email: EmailStr
    departamento: str
    roles: list[Role] = Field(default_factory=lambda: [Role.docente])
    estado: UsuarioEstado = UsuarioEstado.activo


class UsuarioPatch(BaseModel):
    name: str | None = None
    departamento: str | None = None
    roles: list[Role] | None = None
    estado: UsuarioEstado | None = None
    competencias: list[TicketTipo] | None = None


class UsuarioMePatch(BaseModel):
    """Campos que el propio usuario puede rectificar (RGPD / autocompletado PDF)."""

    name: str | None = None
    dni: str | None = None
    telefono: str | None = None


class UsuarioRolesPut(BaseModel):
    roles: list[Role] = Field(min_length=1)


class UsuarioDatosPersonales(BaseModel):
    usuario: UsuarioPublic
    exportado_en: datetime
    ausencias: list[dict[str, Any]] = Field(default_factory=list)
    comisiones: list[dict[str, Any]] = Field(default_factory=list)
    tickets: list[dict[str, Any]] = Field(default_factory=list)
    suscripciones_push: list[dict[str, Any]] = Field(default_factory=list)
    google_calendar: GoogleCalendarExportacion = Field(default_factory=GoogleCalendarExportacion)


class PaginatedUsuarios(BaseModel):
    items: list[UsuarioPublic]
    page: int
    limit: int
    total: int


class Horario(BaseModel):
    usuario_id: str
    # Contador de control de concurrencia optimista (HorarioPut.version debe coincidir).
    version: int = 0
    dias: dict[str, list[BloqueHorario]] = Field(default_factory=dict)


DIAS_SEMANA = ("lunes", "martes", "miercoles", "jueves", "viernes")


class HorarioPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, description="Versión del horario cargada (Horario.version)")
    dias: dict[str, list[BloqueHorarioIn]]

    @field_validator("dias")
    @classmethod
    def _dias_validos(cls, v: dict[str, list[BloqueHorarioIn]]) -> dict[str, list[BloqueHorarioIn]]:
        invalidos = [d for d in v if d not in DIAS_SEMANA]
        if invalidos:
            raise ValueError(f"Días no válidos: {', '.join(invalidos)}")
        return v


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class GoogleAuthRequest(BaseModel):
    id_token: str


def doc_to_usuario(doc: dict[str, Any]) -> UsuarioPublic:
    """Convierte un documento Mongo a UsuarioPublic."""
    origen = doc.get("origen_alta")
    return UsuarioPublic(
        id=str(doc["_id"]),
        name=doc["name"],
        email=doc["email"],
        departamento=doc.get("departamento", ""),
        roles=list(doc.get("roles", [])),
        estado=UsuarioEstado(doc.get("estado", UsuarioEstado.pendiente.value)),
        origen_alta=OrigenAlta(origen) if origen else None,
        dni=doc.get("dni"),
        telefono=doc.get("telefono"),
        competencias=[TicketTipo(c) for c in doc.get("competencias", []) if c in TicketTipo._value2member_map_],
    )


def utcnow() -> datetime:
    return datetime.now(UTC)
