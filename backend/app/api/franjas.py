"""Franjas horarias del centro."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.database import get_db
from app.core.deps import CurrentActiveUser, require_roles
from app.models.franja import Franja, FranjasPut
from app.models.usuario import UsuarioPublic
from app.services import auditoria_service, franja_service

router = APIRouter(prefix="/franjas", tags=["Franjas"])


@router.get("", response_model=list[Franja])
async def list_franjas(_current: CurrentActiveUser) -> list[Franja]:
    """Franjas del centro ordenadas por inicio (`[]` si no hay ninguna configurada)."""
    return await franja_service.listar(get_db())


@router.put("", response_model=list[Franja])
async def put_franjas(
    payload: FranjasPut,
    admin: Annotated[UsuarioPublic, Depends(require_roles("admin"))],
) -> list[Franja]:
    """Sustituye la lista completa de franjas."""
    db = get_db()
    antes, despues, propagadas = await franja_service.reemplazar(db, payload.franjas, admin)
    await auditoria_service.record_required(
        db,
        accion="franjas.put",
        usuario_id=admin.id,
        usuario_nombre=admin.name,
        recurso_tipo="franjas",
        recurso_id=franja_service.CONFIG_ID,
        detalle={
            "antes": [f.model_dump() for f in antes],
            "despues": [f.model_dump() for f in despues],
            "propagadas": propagadas,
        },
    )
    return despues
