"""Comisiones de servicio (F3-05 §5.2): alta, listado, detalle, anulación, PDF y firma.

Casi todo es reutilización de `ausencia_service` (validaciones de fechas y franjas, docente titular,
solape cruzado con ausencias, auditoría con compensación) y de `flujo_firma`. Mismo reloj
(`ausencia_service.ahora`) y mismo punto de integraciones (`ausencia_service._tras_cambio`, G-3).
Una comisión no anulada deja al docente fuera del centro: genera guardias igual que una ausencia
(D-7), sin hacer nada aquí, porque `ausencias_consulta.ausentes_en` ya lee esta colección (G-1).
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.models.ausencia import FirmaRequest
from app.models.comision import Comision, ComisionCreate, ComisionPaginated, doc_to_comision
from app.models.franja import Franja
from app.models.usuario import UsuarioPublic
from app.services import ausencia_service, flujo_firma, franja_service
from app.services.nombres import nombres_de

COLLECTION = "comisiones"
SUJETO = "La comisión"


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[COLLECTION].create_index([("docente_id", ASCENDING), ("fecha_inicio", ASCENDING)])
    await db[COLLECTION].create_index([("estado", ASCENDING)])
    await db[COLLECTION].create_index([("fecha_inicio", ASCENDING), ("fecha_fin", ASCENDING)])


async def _a_modelos(db: AsyncIOMotorDatabase, docs: Sequence[dict[str, Any]], franjas: Sequence[Franja]) -> list[Comision]:
    ids = {d.get(c) for d in docs for c in ("docente_id", "registrada_por_id", "anulada_por_id")}
    nombres = await nombres_de(db, ids)
    modelos = []
    for doc in docs:
        inicio_en, fin_en = flujo_firma.inicio_y_fin(doc, franjas)
        modelos.append(doc_to_comision(doc, inicio_en=inicio_en, fin_en=fin_en, nombres=nombres))
    return modelos


async def crear(db: AsyncIOMotorDatabase, payload: ComisionCreate, actor: UsuarioPublic) -> Comision:
    """RF-10: mismas reglas que el alta de ausencias; nace `registrada` y pasa a `pendiente_firma` (D-2)."""
    momento = ausencia_service.ahora()
    franjas = await franja_service.listar(db)
    titular = await ausencia_service.docente_titular(db, actor, payload.docente_id)
    ausencia_service.validar_fechas_y_franjas(
        payload.fecha_inicio,
        payload.fecha_fin,
        payload.franjas,
        hoy=momento.astimezone(flujo_firma.ZONA_CENTRO).date(),
        franjas_centro={f.id: f for f in franjas},
    )
    afectados = await ausencia_service.con_solape(db, [titular.id], payload.fecha_inicio, payload.fecha_fin, payload.franjas)
    if afectados:
        raise await ausencia_service.error_solape(db, actor, afectados)

    doc: dict[str, Any] = {
        "docente_id": titular.id,
        "fecha_inicio": payload.fecha_inicio.isoformat(),
        "fecha_fin": payload.fecha_fin.isoformat(),
        "franjas": list(payload.franjas),
        "motivo": payload.motivo,
        "organismo": payload.organismo,
        "lugar": payload.lugar,
        "observaciones": payload.observaciones,
        "registrada_por_id": actor.id,
        "firmada": False,
        "firma_proveedor": None,
        "firmada_en": None,
        "documento_id": None,
        "documento_sha256": None,
        "creado_en": momento,
        "actualizado_en": momento,
    }
    _, fin = flujo_firma.inicio_y_fin(doc, franjas)
    doc["estado"] = flujo_firma.estado_inicial(None, fin, momento)

    res = await db[COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    await ausencia_service.auditar_altas(db, COLLECTION, [doc], accion="comisiones.crear", recurso_tipo="comision", actor=actor)
    await ausencia_service._tras_cambio(db, doc, "creada")
    return (await _a_modelos(db, [doc], franjas))[0]


async def listar(
    db: AsyncIOMotorDatabase,
    actor: UsuarioPublic,
    *,
    alcance: str = "propias",
    docente_id: str | None = None,
    estado: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    page: int = 1,
    limit: int = 10,
) -> ComisionPaginated:
    """RF-11: mismo alcance y filtros que `GET /ausencias` (sin `tipo` ni `actividad_id`)."""
    filtro = ausencia_service.filtro_listado(
        actor, alcance=alcance, docente_id=docente_id, estado=estado, desde=desde, hasta=hasta
    )
    franjas = await franja_service.listar(db)
    total = await db[COLLECTION].count_documents(filtro)
    cursor = (
        db[COLLECTION]
        .find(filtro)
        .sort([("fecha_inicio", DESCENDING), ("_id", DESCENDING)])
        .skip((page - 1) * limit)
        .limit(limit)
    )
    docs = [doc async for doc in cursor]
    return ComisionPaginated(items=await _a_modelos(db, docs, franjas), page=page, limit=limit, total=total)


async def obtener(db: AsyncIOMotorDatabase, actor: UsuarioPublic, comision_id: str) -> Comision:
    doc = await ausencia_service.cargar(db, COLLECTION, comision_id, "Comisión no encontrada")
    ausencia_service.exigir_dueno_o_gestor(doc, actor, "No puedes ver la comisión de otro docente")
    return (await _a_modelos(db, [doc], await franja_service.listar(db)))[0]


async def anular(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic, comision_id: str, *, motivo: str | None = None
) -> Comision:
    """RF-7 aplicado a comisiones: mismas reglas y retirada de guardias que las ausencias."""
    momento = ausencia_service.ahora()
    franjas = await franja_service.listar(db)
    doc = await ausencia_service.cargar(db, COLLECTION, comision_id, "Comisión no encontrada")
    ausencia_service.exigir_dueno_o_gestor(doc, actor, "No puedes anular la comisión de otro docente")
    anulada = await ausencia_service.anular_expedientes(
        db,
        COLLECTION,
        [doc],
        actor,
        momento=momento,
        franjas=franjas,
        motivo=motivo,
        accion="comisiones.anular",
        recurso_tipo="comision",
        sujeto=SUJETO,
    )
    return (await _a_modelos(db, anulada, franjas))[0]


async def pdf(db: AsyncIOMotorDatabase, actor: UsuarioPublic, comision_id: str) -> bytes:
    """RF-12: «Solicitud de comisión de servicio» al vuelo, o la firmada guardada."""
    doc = await ausencia_service.cargar(db, COLLECTION, comision_id, "Comisión no encontrada")
    ausencia_service.exigir_dueno_o_gestor(doc, actor, "No puedes ver el PDF de la comisión de otro docente")
    franjas = await franja_service.listar(db)
    return await ausencia_service.documento_pdf(db, doc, franjas, ausencia_service.ahora(), sujeto=SUJETO)


async def firmar(db: AsyncIOMotorDatabase, actor: UsuarioPublic, comision_id: str, payload: FirmaRequest) -> Comision:
    """RF-13 aplicado a comisiones."""
    momento = ausencia_service.ahora()
    franjas = await franja_service.listar(db)
    doc = await ausencia_service.cargar(db, COLLECTION, comision_id, "Comisión no encontrada")
    firmada = await ausencia_service.firmar_expediente(
        db,
        COLLECTION,
        doc,
        actor,
        payload,
        momento=momento,
        franjas=franjas,
        accion="comisiones.firmar",
        recurso_tipo="comision",
        sujeto=SUJETO,
    )
    return (await _a_modelos(db, [firmada], franjas))[0]
