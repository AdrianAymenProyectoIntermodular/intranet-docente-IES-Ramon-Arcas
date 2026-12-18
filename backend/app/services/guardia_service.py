"""Guardias: generación, asignación por rondas, sustitución y realización.

Hueco horario concreto = `(dia_semana, franja)`. Los contadores de guardias realizadas son por
docente y hueco (memoria §5.4.2). La selección vive en `guardia_algoritmo` (función pura).
"""

import logging
import random
import unicodedata
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.models.franja import Franja
from app.models.guardia import DocenteDisponible, Guardia, GuardiaEstado, GuardiaPatch
from app.models.usuario import UsuarioEstado, utcnow
from app.services import franja_service
from app.services.ausencias_consulta import ausentes_en
from app.services.guardia_algoritmo import elegir_docentes
from app.services.nombres import con_nombres, nombres_de

logger = logging.getLogger(__name__)

COLLECTION = "guardias"
CONTADORES = "contadores_guardia"
DIAS = ("lunes", "martes", "miercoles", "jueves", "viernes")
ZONA_CENTRO = ZoneInfo("Europe/Madrid")

# Generador del sorteo de empates; los tests lo sustituyen por uno sembrado.
rng = random.Random()

_NOMBRES = {
    "ausente_id": "ausente_nombre",
    "asignado_id": "asignado_nombre",
    "cubre_id": "cubre_nombre",
}


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[COLLECTION].create_index(
        [("fecha", 1), ("franja", 1), ("ausente_id", 1)], unique=True
    )
    await db[CONTADORES].create_index(
        [("docente_id", 1), ("dia_semana", 1), ("franja", 1)], unique=True
    )


def hoy() -> date:
    """«Hoy» según el calendario del centro, no el del servidor."""
    return datetime.now(ZONA_CENTRO).date()


def dia_semana(fecha: date) -> str:
    if fecha.weekday() > 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Las guardias solo existen de lunes a viernes",
        )
    return DIAS[fecha.weekday()]


def _a_guardia(doc: dict[str, Any]) -> Guardia:
    return Guardia(
        id=str(doc["_id"]),
        fecha=date.fromisoformat(doc["fecha"]),
        franja=doc["franja"],
        estado=GuardiaEstado(doc["estado"]),
        ausente_id=doc["ausente_id"],
        asignado_id=doc.get("asignado_id"),
        cubre_id=doc.get("cubre_id"),
        asignatura=doc.get("asignatura"),
        grupo=doc.get("grupo"),
        aula=doc.get("aula"),
    )


async def _franjas_objetivo(db: AsyncIOMotorDatabase, franja: str | None) -> list[Franja]:
    franjas = await franja_service.listar(db)
    if franja is None:
        return franjas
    elegida = [f for f in franjas if f.id == franja]
    if not elegida:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"La franja '{franja}' no existe",
        )
    return elegida


async def generar(db: AsyncIOMotorDatabase, fecha: date, franjas: list[Franja]) -> None:
    """
    Crea la guardia de cada ausente con clase en cada franja. Idempotente: `$setOnInsert`
    nunca modifica una guardia existente.
    """
    dia = dia_semana(fecha)
    for franja in franjas:
        ausentes = await ausentes_en(db, fecha, franja.id)
        oids = [ObjectId(a) for a in ausentes if ObjectId.is_valid(a)]
        if not oids:
            continue
        cursor = db["usuarios"].find(
            {"_id": {"$in": oids}, f"horario.{dia}": {"$elemMatch": {"tipo": "clase", "franja": franja.id}}},
            {"horario": 1},
        )
        async for usuario in cursor:
            clase = next(
                b for b in usuario["horario"][dia] if b.get("tipo") == "clase" and b.get("franja") == franja.id
            )
            ahora = utcnow()
            try:
                await db[COLLECTION].update_one(
                    {"fecha": fecha.isoformat(), "franja": franja.id, "ausente_id": str(usuario["_id"])},
                    {
                        "$setOnInsert": {
                            "dia_semana": dia,
                            "asignado_id": None,
                            "cubre_id": None,
                            "estado": GuardiaEstado.pendiente.value,
                            "asignatura": clase.get("asignatura"),
                            "grupo": clase.get("grupo"),
                            "aula": clase.get("aula"),
                            "creado_en": ahora,
                            "actualizado_en": ahora,
                        }
                    },
                    upsert=True,
                )
            except DuplicateKeyError:
                pass  # otra petición concurrente la creó primero: es lo que queríamos


async def disponibles(
    db: AsyncIOMotorDatabase,
    fecha: date,
    franja: str,
    *,
    excluir_guardia_id: ObjectId | None = None,
) -> list[str]:
    """
    Docentes activos con bloque de guardia ordinaria en el hueco (la guardia de convivencia
    no entra en el reparto), no ausentes y no ocupados (asignados o
    cubriendo) en otra guardia de la misma fecha y franja. `excluir_guardia_id` permite
    reasignar una guardia sin que su propio ocupante cuente como ocupado.
    """
    dia = dia_semana(fecha)
    candidatos = {
        str(u["_id"])
        async for u in db["usuarios"].find(
            {
                "estado": UsuarioEstado.activo.value,
                f"horario.{dia}": {"$elemMatch": {"tipo": "guardia", "franja": franja, "destino": {"$ne": "convivencia"}}},
            },
            {"_id": 1},
        )
    }
    candidatos -= await ausentes_en(db, fecha, franja)
    filtro: dict[str, Any] = {"fecha": fecha.isoformat(), "franja": franja}
    if excluir_guardia_id is not None:
        filtro["_id"] = {"$ne": excluir_guardia_id}
    async for g in db[COLLECTION].find(filtro, {"asignado_id": 1, "cubre_id": 1}):
        candidatos.discard(g.get("asignado_id"))
        candidatos.discard(g.get("cubre_id"))
    # Orden estable por id: el sorteo depende solo del rng, no del orden de la consulta.
    return sorted(candidatos)


async def _contadores(db: AsyncIOMotorDatabase, dia: str, franja: str, docentes: list[str]) -> dict[str, int]:
    cursor = db[CONTADORES].find({"dia_semana": dia, "franja": franja, "docente_id": {"$in": docentes}})
    return {c["docente_id"]: int(c["realizadas"]) async for c in cursor}


async def listar(db: AsyncIOMotorDatabase, fecha: date, franja: str | None) -> list[Guardia]:
    dia_semana(fecha)
    await _franjas_objetivo(db, franja)  # 422 si la franja pedida no existe
    orden = {f.id: f.inicio for f in await franja_service.listar(db)}
    filtro: dict[str, Any] = {"fecha": fecha.isoformat()}
    if franja is not None:
        filtro["franja"] = franja
    docs = [d async for d in db[COLLECTION].find(filtro)]
    docs.sort(key=lambda d: (orden.get(d["franja"], "99:99"), d["creado_en"], d["_id"]))
    return await con_nombres(db, [_a_guardia(d) for d in docs], _NOMBRES)


async def asignar(db: AsyncIOMotorDatabase, fecha: date, franja: str | None) -> list[Guardia]:
    """Genera las guardias que falten, asigna las pendientes y devuelve el cuadrante completo."""
    dia = dia_semana(fecha)
    franjas = await _franjas_objetivo(db, franja)
    await generar(db, fecha, franjas)
    for f in franjas:
        pendientes = [
            g
            async for g in db[COLLECTION]
            .find({"fecha": fecha.isoformat(), "franja": f.id, "estado": GuardiaEstado.pendiente.value})
            .sort([("creado_en", 1), ("_id", 1)])
        ]
        if not pendientes:
            continue
        libres = await disponibles(db, fecha, f.id)
        contadores = await _contadores(db, dia, f.id, libres)
        elegidos = elegir_docentes(libres, contadores, len(pendientes), rng)
        for guardia, docente in zip(pendientes, elegidos):
            resultado = await db[COLLECTION].update_one(
                {"_id": guardia["_id"], "estado": GuardiaEstado.pendiente.value},
                {
                    "$set": {
                        "asignado_id": docente,
                        "cubre_id": docente,
                        "estado": GuardiaEstado.asignada.value,
                        "actualizado_en": utcnow(),
                    }
                },
            )
            if resultado.modified_count == 1:
                await _encolar_calendar(db, str(guardia["_id"]))
    return await listar(db, fecha, franja)


async def _encolar_calendar(
    db: AsyncIOMotorDatabase, guardia_id: str, huerfanos: dict[str, str] | None = None
) -> None:
    """Deja la guardia pendiente de sincronizar con Google Calendar (RF-6). Nunca lanza."""
    try:
        from app.services import google_calendar_service  # import local: evita el ciclo

        await google_calendar_service.encolar_guardia(db, guardia_id, huerfanos=huerfanos)
    except Exception as exc:
        logger.warning("No se pudo encolar la guardia %s para Calendar: %s", guardia_id, type(exc).__name__)


def _oid_guardia(guardia_id: str) -> ObjectId:
    if not ObjectId.is_valid(guardia_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guardia no encontrada")
    return ObjectId(guardia_id)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _nombre_plegado(name: str) -> str:
    """Nombre sin tildes ni mayúsculas, para ordenar alfabéticamente."""
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()


async def disponibles_detalle(db: AsyncIOMotorDatabase, guardia_id: str) -> list[DocenteDisponible]:
    """
    Docentes que pueden cubrir una guardia, con su contador en el hueco, de menos a más
    guardias realizadas y después por nombre. Incluye a quien la cubre ahora (se excluye la
    propia guardia del cálculo de ocupados).
    """
    oid = _oid_guardia(guardia_id)
    doc = await db[COLLECTION].find_one({"_id": oid})
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guardia no encontrada")
    if doc["estado"] == GuardiaEstado.cubierta.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La guardia ya está cubierta")
    fecha = date.fromisoformat(doc["fecha"])
    libres = await disponibles(db, fecha, doc["franja"], excluir_guardia_id=oid)
    contadores = await _contadores(db, dia_semana(fecha), doc["franja"], libres)
    nombres = await nombres_de(db, libres)
    detalle = [
        DocenteDisponible(id=i, name=nombres.get(i, ""), realizadas=contadores.get(i, 0)) for i in libres
    ]
    detalle.sort(key=lambda d: (d.realizadas, _nombre_plegado(d.name), d.name))
    return detalle


async def patch(
    db: AsyncIOMotorDatabase, guardia_id: str, payload: GuardiaPatch
) -> tuple[Guardia, Guardia]:
    """
    Cambia quién cubre y/o marca la guardia como cubierta. Devuelve (antes, después).

    `asignado_id` nunca se toca. Marcar cubierta y sumar el contador es atómico respecto a la
    guardia: la actualización condicional `estado != cubierta` deja pasar a una sola petición.
    """
    if payload.estado is not None and payload.estado != GuardiaEstado.cubierta.value:
        raise _unprocessable("Solo se admite estado 'cubierta'")
    oid = _oid_guardia(guardia_id)
    doc = await db[COLLECTION].find_one({"_id": oid})
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guardia no encontrada")
    if doc["estado"] == GuardiaEstado.cubierta.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La guardia ya está cubierta")
    antes = _a_guardia(doc)

    cambios: dict[str, Any] = {"actualizado_en": utcnow()}
    if payload.cubre_id is not None:
        libres = await disponibles(
            db, date.fromisoformat(doc["fecha"]), doc["franja"], excluir_guardia_id=oid
        )
        if payload.cubre_id not in libres:
            raise _unprocessable("El docente no está disponible en ese hueco")
        cambios["cubre_id"] = payload.cubre_id
        cambios["estado"] = GuardiaEstado.asignada.value
    cubre_final = payload.cubre_id or doc.get("cubre_id")
    if payload.estado is not None:
        if not cubre_final:
            raise _unprocessable("Indica quién cubre la guardia antes de marcarla cubierta")
        cambios["estado"] = GuardiaEstado.cubierta.value

    actualizado = await db[COLLECTION].find_one_and_update(
        {"_id": oid, "estado": {"$ne": GuardiaEstado.cubierta.value}},
        {"$set": cambios},
        return_document=ReturnDocument.AFTER,
    )
    if actualizado is None:  # otra petición la marcó cubierta entre la lectura y la escritura
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La guardia ya está cubierta")
    if payload.estado is not None:
        await db[CONTADORES].update_one(
            {"docente_id": actualizado["cubre_id"], "dia_semana": actualizado["dia_semana"], "franja": actualizado["franja"]},
            {"$inc": {"realizadas": 1}},
            upsert=True,
        )
    if payload.cubre_id is not None and payload.cubre_id != doc.get("cubre_id"):
        await _encolar_calendar(db, guardia_id)
    despues = await con_nombres(db, [_a_guardia(actualizado)], _NOMBRES)
    return antes, despues[0]


async def retirar_guardias_de(
    db: AsyncIOMotorDatabase,
    ausente_id: str,
    fecha_inicio: date,
    fecha_fin: date,
    franjas: list[str],
    *,
    excluir_expediente_id: str | None = None,
) -> int:
    """
    G-2 (F3-06 RF-2): retira las guardias que generó una ausencia o comisión que se va a anular.

    Pensada para llamarse ANTES de marcar el expediente `anulada`, con su id en
    `excluir_expediente_id`. Conserva las guardias de huecos en los que el docente sigue fuera por
    otro expediente; si alguna de las que habría que retirar ya está `cubierta`, lanza 409 sin
    borrar nada. Devuelve cuántas guardias ha borrado.
    """
    filtro: dict[str, Any] = {
        "ausente_id": ausente_id,
        "fecha": {"$gte": fecha_inicio.isoformat(), "$lte": fecha_fin.isoformat()},
    }
    if franjas:
        filtro["franja"] = {"$in": list(franjas)}
    excluir = [excluir_expediente_id] if excluir_expediente_id else []
    retirables: list[dict[str, Any]] = []
    async for doc in db[COLLECTION].find(filtro):
        sigue_ausente = await ausentes_en(db, date.fromisoformat(doc["fecha"]), doc["franja"], excluir)
        if ausente_id not in sigue_ausente:
            retirables.append(doc)
    if any(d["estado"] == GuardiaEstado.cubierta.value for d in retirables):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya hay guardias realizadas para esta ausencia")
    borradas = 0
    for doc in retirables:
        eventos = doc.get("calendar_eventos") or {}
        if eventos:
            await _encolar_calendar(db, str(doc["_id"]), huerfanos=eventos)
        res = await db[COLLECTION].delete_one(
            {"_id": doc["_id"], "estado": {"$in": [GuardiaEstado.pendiente.value, GuardiaEstado.asignada.value]}}
        )
        borradas += res.deleted_count
    return borradas
