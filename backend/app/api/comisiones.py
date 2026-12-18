"""Endpoints de comisiones de servicio (F3-05 §5.2). Router fino: la lógica está en `comision_service`."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.core.database import get_db
from app.core.deps import CurrentActiveUser
from app.models.ausencia import AusenciaEstado
from app.models.comision import Comision, ComisionCreate, ComisionPaginated
from app.services import comision_service

router = APIRouter(prefix="/comisiones", tags=["Comisiones"])


@router.post("", response_model=Comision, status_code=status.HTTP_201_CREATED)
async def create_comision(payload: ComisionCreate, response: Response, current: CurrentActiveUser) -> Comision:
    """Solicita una comisión de servicio; nace en `pendiente_firma`."""
    comision = await comision_service.crear(get_db(), payload, current)
    response.headers["Location"] = f"/api/v1/comisiones/{comision.id}"
    return comision


@router.get("", response_model=ComisionPaginated)
async def list_comisiones(
    current: CurrentActiveUser,
    alcance: Literal["propias", "todas"] = "propias",
    docente_id: Annotated[str | None, Query(max_length=40)] = None,
    estado: AusenciaEstado | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> ComisionPaginated:
    return await comision_service.listar(
        get_db(),
        current,
        alcance=alcance,
        docente_id=docente_id,
        estado=estado.value if estado else None,
        desde=desde,
        hasta=hasta,
        page=page,
        limit=limit,
    )


@router.get("/{id}", response_model=Comision)
async def get_comision(id: str, current: CurrentActiveUser) -> Comision:
    return await comision_service.obtener(get_db(), current, id)
