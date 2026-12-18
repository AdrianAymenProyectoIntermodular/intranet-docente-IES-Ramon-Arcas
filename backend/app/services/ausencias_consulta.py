"""Adaptador de solo lectura sobre las colecciones `ausencias` y `comisiones`.

Los módulos de ausencias (I3-03) y comisiones (I3-12) pertenecen a otro responsable; las guardias
solo necesitan saber quién está fuera del centro en un hueco. Contrato (docs/specs/F3-05 §6 y
F3-02 §4.3): cada documento tiene `docente_id` (str), `estado`, `fecha_inicio`/`fecha_fin` (str ISO,
rango inclusivo) y `franjas` (lista de ids; vacía o ausente = día completo). Un expediente
`anulada` no cuenta (F3-06 RF-1). Si el módulo de ausencias mueve esta función, debe conservar la firma.
"""

from collections.abc import Iterable
from datetime import date

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

COLECCIONES = ("ausencias", "comisiones")
ANULADA = "anulada"


def filtro_vigentes(desde: str, hasta: str | None = None) -> dict:
    """Expedientes no anulados que tocan el día `desde` (o el rango `desde..hasta`)."""
    return {
        "fecha_inicio": {"$lte": hasta or desde},
        "fecha_fin": {"$gte": desde},
        "estado": {"$ne": ANULADA},
    }


async def ausentes_en(
    db: AsyncIOMotorDatabase,
    fecha: date,
    franja: str,
    excluir_ids: Iterable[str] = (),
) -> set[str]:
    """Ids de docente ausentes (ausencia o comisión no anulada) en `(fecha, franja)`."""
    iso = fecha.isoformat()
    filtro: dict = {
        **filtro_vigentes(iso),
        # Un array que contiene `franja`, o vacío, o inexistente (día completo).
        "$or": [
            {"franjas": franja},
            {"franjas": {"$size": 0}},
            {"franjas": {"$exists": False}},
            {"franjas": None},
        ],
    }
    excluidos = [ObjectId(i) for i in excluir_ids if ObjectId.is_valid(i)]
    if excluidos:
        filtro["_id"] = {"$nin": excluidos}
    ausentes: set[str] = set()
    for coleccion in COLECCIONES:
        async for doc in db[coleccion].find(filtro, {"docente_id": 1}):
            if doc.get("docente_id"):
                ausentes.add(doc["docente_id"])
    return ausentes
