"""Punto de entrada de la API FastAPI."""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    alumnos,
    anuncios,
    auditoria,
    ausencias,
    auth,
    comisiones,
    convivencia,
    dashboard,
    emplazamientos,
    fem,
    franjas,
    guardias,
    health,
    integraciones,
    retrasos,
    tickets,
    usuarios,
)
from app.core.config import get_settings, settings
from app.core.database import close_mongo, close_redis, connect_mongo, connect_redis, get_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Abre conexiones al arrancar y las cierra al parar el proceso."""
    await connect_mongo()
    await connect_redis()
    # Índices al arrancar.
    from app.services import (
        alumno_service,
        anuncio_service,
        auditoria_service,
        convivencia_service,
        emplazamiento_service,
        fem_empresa_service,
        fem_service,
        google_calendar_service,
        guardia_service,
        retraso_service,
        ticket_service,
    )
    from app.services.usuario_service import ensure_indexes

    db = get_db()
    await ensure_indexes(db)
    await anuncio_service.ensure_indexes(db)
    await ticket_service.ensure_indexes(db)
    await fem_service.ensure_indexes(db)
    await auditoria_service.ensure_indexes(db)
    await alumno_service.ensure_indexes(db)
    await retraso_service.ensure_indexes(db)
    await emplazamiento_service.ensure_indexes(db)
    await fem_empresa_service.ensure_indexes(db)
    await guardia_service.ensure_indexes(db)
    await convivencia_service.ensure_indexes(db)
    await google_calendar_service.ensure_indexes(db)
    # Fase 3 (Aymen): ausencias y comisiones de servicio.
    from app.services import ausencia_service, comision_service

    await ausencia_service.ensure_indexes(db)
    await comision_service.ensure_indexes(db)
    tarea = None
    ajustes = get_settings()
    if ajustes.calendar_sync_activo and ajustes.calendar_configurado:
        tarea = asyncio.create_task(google_calendar_service.trabajador(db))
    yield
    if tarea is not None:
        tarea.cancel()
        with suppress(asyncio.CancelledError):
            await tarea
    await close_redis()
    await close_mongo()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

# La cookie de refresh exige credentials; el origen debe coincidir con el frontend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Health fuera de /api/v1 (chequeos operativos, no negocio).
app.include_router(health.router)

# Routers de negocio versionados.
app.include_router(auth.router, prefix="/api/v1")
app.include_router(usuarios.router, prefix="/api/v1")
app.include_router(anuncios.router, prefix="/api/v1")
app.include_router(tickets.router, prefix="/api/v1")
app.include_router(fem.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(auditoria.router, prefix="/api/v1")
app.include_router(alumnos.router, prefix="/api/v1")
app.include_router(retrasos.router, prefix="/api/v1")
app.include_router(emplazamientos.router, prefix="/api/v1")
app.include_router(franjas.router, prefix="/api/v1")
app.include_router(guardias.router, prefix="/api/v1")
app.include_router(convivencia.router, prefix="/api/v1")
app.include_router(integraciones.router, prefix="/api/v1")
# Fase 3 (Aymen): ausencias y comisiones de servicio.
app.include_router(ausencias.router, prefix="/api/v1")
app.include_router(comisiones.router, prefix="/api/v1")
