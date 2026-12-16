"""Endpoints de guardias."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.database import get_db
from app.core.deps import CurrentActiveUser, require_roles
from app.models.guardia import DocenteDisponible, Guardia, GuardiaAsignarRequest, GuardiaPatch
from app.models.usuario import UsuarioPublic
from app.services import auditoria_service, guardia_service

router = APIRouter(prefix="/guardias", tags=["Guardias"])

_GestorGuardias = Annotated[UsuarioPublic, Depends(require_roles("jefatura", "admin"))]


def _resumen(guardias: list[Guardia]) -> list[dict]:
    return [
        {"id": g.id, "franja": g.franja, "estado": g.estado.value, "asignado_id": g.asignado_id, "cubre_id": g.cubre_id}
        for g in guardias
    ]


@router.get("", response_model=list[Guardia])
async def list_guardias(
    _current: CurrentActiveUser,
    fecha: date | None = None,
    franja: str | None = None,
) -> list[Guardia]:
    """Cuadrante de una fecha (por defecto hoy en Europe/Madrid), opcionalmente de una franja."""
    return await guardia_service.listar(get_db(), fecha or guardia_service.hoy(), franja)


@router.post("/asignar", response_model=list[Guardia])
async def asignar_guardias(payload: GuardiaAsignarRequest, actor: _GestorGuardias) -> list[Guardia]:
    """Genera y asigna por rondas; devuelve el cuadrante completo de la fecha."""
    db = get_db()
    antes = await guardia_service.listar(db, payload.fecha, payload.franja)
    despues = await guardia_service.asignar(db, payload.fecha, payload.franja)
    await auditoria_service.record_required(
        db,
        accion="guardias.asignar",
        usuario_id=actor.id,
        usuario_nombre=actor.name,
        recurso_tipo="guardia",
        detalle={
            "fecha": payload.fecha.isoformat(),
            "franja": payload.franja,
            "antes": _resumen(antes),
            "despues": _resumen(despues),
        },
    )
    return despues


@router.get("/{id}/disponibles", response_model=list[DocenteDisponible])
async def list_disponibles(id: Annotated[str, Path()], _actor: _GestorGuardias) -> list[DocenteDisponible]:
    """Docentes que pueden cubrir la guardia, con su contador en el hueco (lectura, sin auditoría)."""
    return await guardia_service.disponibles_detalle(get_db(), id)


@router.patch("/{id}", response_model=Guardia)
async def patch_guardia(
    payload: GuardiaPatch,
    id: Annotated[str, Path()],
    actor: _GestorGuardias,
) -> Guardia:
    """Sustituir a quien cubre y/o marcar la guardia como cubierta."""
    db = get_db()
    antes, despues = await guardia_service.patch(db, id, payload)
    await auditoria_service.record_required(
        db,
        accion="guardias.patch",
        usuario_id=actor.id,
        usuario_nombre=actor.name,
        recurso_tipo="guardia",
        recurso_id=despues.id,
        detalle={
            "antes": _resumen([antes])[0],
            "despues": _resumen([despues])[0],
            "cambios": payload.model_dump(exclude_unset=True, mode="json"),
        },
    )
    return despues
