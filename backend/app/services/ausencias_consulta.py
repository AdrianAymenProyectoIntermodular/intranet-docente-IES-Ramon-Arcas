"""Adaptador de solo lectura sobre la colección `ausencias`.

El módulo de ausencias (I3-03) pertenece a otro responsable; las guardias solo necesitan saber
quién está ausente en un hueco. Contrato (docs/specs/F3-02-guardias.md §4.3): cada documento
tiene `docente_id` (str), `fecha_inicio`/`fecha_fin` (str ISO, rango inclusivo) y `franjas`
(lista de ids; vacía o ausente = día completo). Si el módulo de ausencias mueve esta función,
debe conservar la firma.
"""

from datetime import date

from motor.motor_asyncio import AsyncIOMotorDatabase


async def ausentes_en(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> set[str]:
    """Ids de docente ausentes en `(fecha, franja)`. El estado de la ausencia no se considera."""
    iso = fecha.isoformat()
    cursor = db["ausencias"].find(
        {
            "fecha_inicio": {"$lte": iso},
            "fecha_fin": {"$gte": iso},
            # Un array que contiene `franja`, o vacío, o inexistente (día completo).
            "$or": [
                {"franjas": franja},
                {"franjas": {"$size": 0}},
                {"franjas": {"$exists": False}},
                {"franjas": None},
            ],
        },
        {"docente_id": 1},
    )
    return {doc["docente_id"] async for doc in cursor if doc.get("docente_id")}
