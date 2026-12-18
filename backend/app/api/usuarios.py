"""Endpoints de usuarios del claustro."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from app.core.database import get_db
from app.core.deps import CurrentActiveUser, require_roles
from app.models.usuario import (
    Horario,
    HorarioPut,
    PaginatedUsuarios,
    Role,
    UsuarioCreate,
    UsuarioDatosPersonales,
    UsuarioDirectorio,
    UsuarioEstado,
    UsuarioMePatch,
    UsuarioPatch,
    UsuarioPublic,
    UsuarioRolesPut,
)
from app.services import auditoria_service, usuario_service

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])


@router.get("", response_model=PaginatedUsuarios)
async def list_usuarios(
    actor: Annotated[UsuarioPublic, Depends(require_roles("admin", "jefatura"))],
    departamento: str | None = None,
    estado: UsuarioEstado | None = None,
    rol: Role | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> PaginatedUsuarios:
    """Listado paginado; admin o jefatura (solo lectura, sin datos personales)."""
    resultado = await usuario_service.list_usuarios(
        get_db(),
        departamento=departamento,
        estado=estado,
        rol=rol,
        page=page,
        limit=limit,
    )
    if "admin" not in actor.roles:
        # Minimización de datos (D-27): jefatura no recibe DNI ni teléfono.
        resultado.items = [u.model_copy(update={"dni": None, "telefono": None}) for u in resultado.items]
    return resultado


@router.post("", response_model=UsuarioPublic, status_code=status.HTTP_201_CREATED)
async def create_usuario(
    payload: UsuarioCreate,
    response: Response,
    admin: Annotated[UsuarioPublic, Depends(require_roles("admin"))],
) -> UsuarioPublic:
    """Alta manual; el id lo asigna Mongo. Location apunta al GET por id."""
    db = get_db()
    user = await usuario_service.create_manual(db, payload)
    response.headers["Location"] = f"/api/v1/usuarios/{user.id}"
    await auditoria_service.record_required(
        db,
        accion="usuarios.create",
        usuario_id=admin.id,
        usuario_nombre=admin.name,
        recurso_tipo="usuario",
        recurso_id=user.id,
        detalle={
            "despues": {
                "email": user.email,
                "roles": user.roles,
                "estado": user.estado.value,
                "departamento": user.departamento,
            }
        },
    )
    return user


@router.get("/me", response_model=UsuarioPublic)
async def get_me(current: CurrentActiveUser) -> UsuarioPublic:
    """Perfil del usuario autenticado (cuenta activa)."""
    return current


@router.patch("/me", response_model=UsuarioPublic)
async def patch_me(payload: UsuarioMePatch, current: CurrentActiveUser) -> UsuarioPublic:
    """Rectificar datos propios (RGPD)."""
    return await usuario_service.patch_me(get_db(), current.id, payload)


@router.get("/me/datos", response_model=UsuarioDatosPersonales)
async def get_me_datos(current: CurrentActiveUser) -> UsuarioDatosPersonales:
    """Exportar datos personales propios (RGPD)."""
    return await usuario_service.export_me_datos(get_db(), current)


@router.get("/me/horario", response_model=Horario)
async def get_me_horario(current: CurrentActiveUser) -> Horario:
    """Horario semanal propio (arranque PWA); requiere cuenta activa."""
    return await usuario_service.get_horario(get_db(), current.id)


# Fase 3 (Aymen, F3-05 RF-3b): antes de "/{id}" para que "directorio" no se lea como un id.
@router.get("/directorio", response_model=list[UsuarioDirectorio])
async def get_directorio(_current: CurrentActiveUser) -> list[UsuarioDirectorio]:
    """Personal activo con solo id, nombre y departamento (p. ej. participantes de una extraescolar)."""
    return await usuario_service.directorio(get_db())


@router.get("/{id}", response_model=UsuarioPublic)
async def get_usuario(
    current: CurrentActiveUser,
    id: Annotated[str, Path(description="Identificador del usuario")],
) -> UsuarioPublic:
    """Detalle: admin o el propio usuario."""
    if "admin" not in current.roles and current.id != id:
        raise HTTPException(status_code=403, detail="Se requiere uno de estos roles: admin")
    user = await usuario_service.get_by_id(get_db(), id)
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return user


@router.get("/{id}/horario", response_model=Horario)
async def get_usuario_horario(
    current: CurrentActiveUser,
    id: Annotated[str, Path()],
) -> Horario:
    """Horario de un docente: admin, jefatura o el propio usuario."""
    if not ({"admin", "jefatura"} & set(current.roles)) and current.id != id:
        raise HTTPException(status_code=403, detail="Se requiere uno de estos roles: admin, jefatura")
    return await usuario_service.get_horario(get_db(), id)


@router.put("/{id}/horario", response_model=Horario)
async def put_usuario_horario(
    payload: HorarioPut,
    id: Annotated[str, Path()],
    actor: Annotated[UsuarioPublic, Depends(require_roles("admin", "jefatura"))],
) -> Horario:
    """Sustituye el horario semanal completo (admin o jefatura); exige la `version` vigente."""
    db = get_db()
    antes, despues = await usuario_service.put_horario(db, id, payload)
    await auditoria_service.record_required(
        db,
        accion="usuarios.put_horario",
        usuario_id=actor.id,
        usuario_nombre=actor.name,
        recurso_tipo="usuario",
        recurso_id=id,
        detalle={
            "antes": antes.model_dump(mode="json", exclude_none=True)["dias"],
            "despues": despues.model_dump(mode="json", exclude_none=True)["dias"],
        },
    )
    return despues


@router.patch("/{id}", response_model=UsuarioPublic)
async def patch_usuario(
    payload: UsuarioPatch,
    id: Annotated[str, Path()],
    admin: Annotated[UsuarioPublic, Depends(require_roles("admin"))],
) -> UsuarioPublic:
    """Actualización parcial (aprobar alta, roles, departamento…)."""
    db = get_db()
    previo = await usuario_service.get_by_id(db, id)
    if previo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    user = await usuario_service.patch_usuario(db, id, payload)
    await auditoria_service.record_required(
        db,
        accion="usuarios.patch",
        usuario_id=admin.id,
        usuario_nombre=admin.name,
        recurso_tipo="usuario",
        recurso_id=user.id,
        detalle={
            "antes": {
                "roles": previo.roles,
                "estado": previo.estado.value,
                "departamento": previo.departamento,
                "name": previo.name,
                "competencias": [c.value for c in previo.competencias],
            },
            "despues": {
                "roles": user.roles,
                "estado": user.estado.value,
                "departamento": user.departamento,
                "name": user.name,
                "competencias": [c.value for c in user.competencias],
            },
            "cambios": payload.model_dump(exclude_unset=True, mode="json"),
        },
    )
    return user


@router.put("/{id}/roles", response_model=UsuarioPublic)
async def put_usuario_roles(
    payload: UsuarioRolesPut,
    id: Annotated[str, Path()],
    admin: Annotated[UsuarioPublic, Depends(require_roles("admin"))],
) -> UsuarioPublic:
    """Sustituye la lista completa de roles."""
    db = get_db()
    previo = await usuario_service.get_by_id(db, id)
    if previo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    user = await usuario_service.put_roles(db, id, payload)
    await auditoria_service.record_required(
        db,
        accion="usuarios.put_roles",
        usuario_id=admin.id,
        usuario_nombre=admin.name,
        recurso_tipo="usuario",
        recurso_id=user.id,
        detalle={
            "antes": {"roles": previo.roles},
            "despues": {"roles": user.roles},
        },
    )
    return user
