"""Endpoints de ausencias del profesorado (F3-05 §5.1). Router fino: la lógica está en `ausencia_service`."""

from datetime import date
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Form, Query, Response, UploadFile, status

from app.core.database import get_db
from app.core.deps import CurrentActiveUser
from app.core.rate_limit import limitar_por_usuario
from app.models.ausencia import (
    AnulacionRequest,
    Ausencia,
    AusenciaCreate,
    AusenciaEstado,
    AusenciaPaginated,
    AusenciaTipo,
    FirmaRequest,
)
from app.services import ausencia_service

router = APIRouter(prefix="/ausencias", tags=["Ausencias"])


@router.post("", response_model=Ausencia, status_code=status.HTTP_201_CREATED)
async def create_ausencia(payload: AusenciaCreate, response: Response, current: CurrentActiveUser) -> Ausencia:
    """Registra una ausencia (la del titular en extraescolares)."""
    ausencia = await ausencia_service.crear(get_db(), payload, current)
    response.headers["Location"] = f"/api/v1/ausencias/{ausencia.id}"
    return ausencia


@router.get("", response_model=AusenciaPaginated)
async def list_ausencias(
    current: CurrentActiveUser,
    alcance: Literal["propias", "todas"] = "propias",
    docente_id: Annotated[str | None, Query(max_length=40)] = None,
    tipo: AusenciaTipo | None = None,
    estado: AusenciaEstado | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    actividad_id: Annotated[str | None, Query(max_length=40)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> AusenciaPaginated:
    return await ausencia_service.listar(
        get_db(),
        current,
        alcance=alcance,
        docente_id=docente_id,
        tipo=tipo.value if tipo else None,
        estado=estado.value if estado else None,
        desde=desde,
        hasta=hasta,
        actividad_id=actividad_id,
        page=page,
        limit=limit,
    )


@router.get("/{id}", response_model=Ausencia)
async def get_ausencia(id: str, current: CurrentActiveUser) -> Ausencia:
    return await ausencia_service.obtener(get_db(), current, id)


@router.post("/{id}/anulacion", response_model=Ausencia)
async def anular_ausencia(
    id: str,
    current: CurrentActiveUser,
    payload: Annotated[AnulacionRequest | None, Body()] = None,
    actividad: bool = False,
) -> Ausencia:
    """Anula la ausencia (o, `actividad=true`, la extraescolar entera) y retira sus guardias pendientes."""
    return await ausencia_service.anular(
        get_db(), current, id, motivo=payload.motivo if payload else None, actividad=actividad
    )


# M-3: mismo contador que las subidas de adjuntos de tickets.
_LimiteSubidas = Annotated[
    None,
    Depends(
        limitar_por_usuario(
            "adjuntos",
            lambda s: s.rate_limit_adjuntos,
            lambda s: s.rate_limit_adjuntos_ventana_s,
        )
    ),
]


@router.post("/{id}/justificante", response_model=Ausencia)
async def subir_justificante(
    id: str,
    current: CurrentActiveUser,
    _limite: _LimiteSubidas,
    archivo: UploadFile = File(...),
    motivo: Annotated[str | None, Form()] = None,
) -> Ausencia:
    """Sube el justificante (PDF, JPG o PNG, máx. 5 MB); la ausencia pasa a `pendiente_firma`."""
    return await ausencia_service.subir_justificante(get_db(), current, id, archivo, motivo)


@router.get("/{id}/justificante", response_class=Response)
async def descargar_justificante(id: str, current: CurrentActiveUser) -> Response:
    """Descarga el justificante (dueño, jefatura o admin); la de terceros queda auditada."""
    contenido, nombre, mime = await ausencia_service.leer_justificante(get_db(), current, id)
    return Response(
        content=contenido,
        media_type=mime,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


def respuesta_pdf(contenido: bytes, nombre: str) -> Response:
    """Cabeceras comunes del PDF de ausencias y comisiones (F3-05 RF-12)."""
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/{id}/pdf", response_class=Response)
async def descargar_pdf(id: str, current: CurrentActiveUser) -> Response:
    """PDF de la ausencia: al vuelo si no está firmada; el firmado guardado si lo está."""
    return respuesta_pdf(await ausencia_service.pdf(get_db(), current, id), f"ausencia-{id}.pdf")


@router.post("/{id}/firma", response_model=Ausencia)
async def firmar_ausencia(id: str, payload: FirmaRequest, current: CurrentActiveUser) -> Ausencia:
    """Firma manuscrita: genera y guarda el PDF definitivo; la ausencia pasa a `firmada`."""
    return await ausencia_service.firmar(get_db(), current, id, payload)
