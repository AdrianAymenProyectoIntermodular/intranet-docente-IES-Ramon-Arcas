"""Endpoints del aula de convivencia: derivaciones (jefatura, admin)."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.core.database import get_db
from app.core.deps import CurrentActiveUser, require_roles
from app.models.convivencia import (
    AlumnoAula,
    AsistenciaPut,
    AulaActual,
    Derivacion,
    DerivacionAnulacion,
    DerivacionCreate,
    DerivacionDetalle,
    DerivacionPatch,
    FranjaConvivencia,
    MiFranjaConvivencia,
    Sustitucion,
    SustitucionPut,
)
from app.models.usuario import UsuarioPublic
from app.services import auditoria_service, convivencia_acceso, convivencia_service

router = APIRouter(prefix="/convivencia", tags=["Convivencia"])

_Gestor = Annotated[UsuarioPublic, Depends(require_roles("jefatura", "admin"))]


async def _auditar(actor: UsuarioPublic, accion: str, recurso_id: str | None, detalle: dict) -> None:
    await auditoria_service.record_required(
        get_db(),
        accion=accion,
        usuario_id=actor.id,
        usuario_nombre=actor.name,
        recurso_tipo="convivencia",
        recurso_id=recurso_id,
        detalle=detalle,
    )


@router.get("/derivaciones", response_model=list[Derivacion])
async def list_derivaciones(
    actor: _Gestor,
    vigencia: Annotated[Literal["hoy", "proximas", "historico"], Query()] = "hoy",
    alumno_id: str | None = None,
) -> list[Derivacion]:
    derivaciones = await convivencia_service.listar(get_db(), vigencia, alumno_id)
    await _auditar(
        actor,
        "convivencia.listar",
        None,
        {"vigencia": vigencia, "alumno_id": alumno_id, "derivacion_ids": [d.id for d in derivaciones]},
    )
    return derivaciones


@router.post("/derivaciones", response_model=Derivacion, status_code=status.HTTP_201_CREATED)
async def create_derivacion(payload: DerivacionCreate, actor: _Gestor, response: Response) -> Derivacion:
    derivacion = await convivencia_service.crear(get_db(), payload, actor)
    await _auditar(
        actor,
        "convivencia.crear",
        derivacion.id,
        {
            "alumno_id": derivacion.alumno_id,
            "campos": sorted(payload.model_fields_set | {"franjas"}),
            "fecha_inicio": derivacion.fecha_inicio.isoformat(),
            "fecha_fin": derivacion.fecha_fin.isoformat(),
            "franjas": derivacion.franjas,
        },
    )
    response.headers["Location"] = f"/api/v1/convivencia/derivaciones/{derivacion.id}"
    return derivacion


@router.get("/derivaciones/{id}", response_model=DerivacionDetalle)
async def get_derivacion(id: Annotated[str, Path()], actor: _Gestor) -> DerivacionDetalle:
    detalle = await convivencia_service.detalle(get_db(), id)
    await _auditar(actor, "convivencia.detalle", detalle.id, {"derivacion_ids": [detalle.id]})
    return detalle


@router.patch("/derivaciones/{id}", response_model=Derivacion)
async def patch_derivacion(id: Annotated[str, Path()], payload: DerivacionPatch, actor: _Gestor) -> Derivacion:
    _antes, despues, campos = await convivencia_service.editar(get_db(), id, payload)
    await _auditar(
        actor,
        "convivencia.editar",
        despues.id,
        {
            "alumno_id": despues.alumno_id,
            "campos": campos,
            "fecha_inicio": despues.fecha_inicio.isoformat(),
            "fecha_fin": despues.fecha_fin.isoformat(),
            "franjas": despues.franjas,
        },
    )
    return despues


@router.post("/derivaciones/{id}/anulacion", response_model=Derivacion)
async def anular_derivacion(
    id: Annotated[str, Path()], payload: DerivacionAnulacion, actor: _Gestor
) -> Derivacion:
    derivacion = await convivencia_service.anular(get_db(), id, payload, actor)
    await _auditar(
        actor,
        "convivencia.anular",
        derivacion.id,
        {
            "alumno_id": derivacion.alumno_id,
            "campos": ["estado", "motivo_anulacion"],
            "fecha_inicio": derivacion.fecha_inicio.isoformat(),
            "fecha_fin": derivacion.fecha_fin.isoformat(),
            "franjas": derivacion.franjas,
        },
    )
    return derivacion


# --------------------------------------------------------------------------- sustituciones y cuadrante


@router.get("/sustituciones", response_model=list[Sustitucion])
async def list_sustituciones(actor: _Gestor, fecha: date | None = None) -> list[Sustitucion]:
    return await convivencia_service.listar_sustituciones(get_db(), fecha)


@router.put("/sustituciones/{fecha}/{franja}", response_model=Sustitucion)
async def put_sustitucion(
    fecha: Annotated[date, Path()], franja: Annotated[str, Path()], payload: SustitucionPut, actor: _Gestor
) -> Sustitucion:
    sustitucion, antes = await convivencia_service.poner_sustitucion(get_db(), fecha, franja, payload, actor)
    await _auditar(
        actor,
        "convivencia.sustitucion_put",
        None,
        {
            "fecha": fecha.isoformat(),
            "franja": franja,
            "usuario_id_antes": antes,
            "usuario_id_despues": sustitucion.usuario_id,
        },
    )
    return sustitucion


@router.delete("/sustituciones/{fecha}/{franja}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sustitucion(
    fecha: Annotated[date, Path()], franja: Annotated[str, Path()], actor: _Gestor
) -> Response:
    antes = await convivencia_service.quitar_sustitucion(get_db(), fecha, franja)
    await _auditar(
        actor,
        "convivencia.sustitucion_delete",
        None,
        {"fecha": fecha.isoformat(), "franja": franja, "usuario_id_antes": antes},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/cuadrante", response_model=list[FranjaConvivencia])
async def get_cuadrante(actor: _Gestor, fecha: date | None = None) -> list[FranjaConvivencia]:
    dia = fecha or convivencia_acceso.hoy()
    franjas = await convivencia_service.cuadrante(get_db(), dia)
    ids = sorted({a.derivacion_id for f in franjas for a in f.alumnos})
    await _auditar(actor, "convivencia.cuadrante", None, {"fecha": dia.isoformat(), "derivacion_ids": ids})
    return franjas


# --------------------------------------------------------------------------- aula (responsable de la franja actual)
# Estas rutas NO declaran usuario, fecha ni franja: salen del JWT (`actor`) y del reloj del servidor.


@router.get("/aula", response_model=AulaActual)
async def get_aula(actor: CurrentActiveUser) -> AulaActual:
    return await convivencia_service.aula_actual(get_db(), actor)


@router.get("/aula/mis-franjas", response_model=list[MiFranjaConvivencia])
async def list_mis_franjas(actor: CurrentActiveUser) -> list[MiFranjaConvivencia]:
    return await convivencia_service.mis_franjas(get_db(), actor.id)


@router.put("/aula/asistencias/{derivacion_id}", response_model=AlumnoAula)
async def put_asistencia(
    derivacion_id: Annotated[str, Path()], payload: AsistenciaPut, actor: CurrentActiveUser
) -> AlumnoAula:
    return await convivencia_service.marcar_asistencia(get_db(), actor, derivacion_id, payload)
