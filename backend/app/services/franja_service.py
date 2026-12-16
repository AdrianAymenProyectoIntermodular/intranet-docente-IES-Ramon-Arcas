"""Franjas horarias del centro: configuración editable por administración.

Se guardan en el documento `{_id: "franjas"}` de la colección `configuracion` (mismo patrón
que el umbral del dashboard). Los bloques de horario referencian la franja por `id` y guardan
una copia de `inicio`/`fin`; por eso cambiar una franja en uso exige antes cambiar esos horarios.
"""

from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.models.franja import Franja
from app.models.usuario import UsuarioPublic, utcnow

CONFIGURACION = "configuracion"
CONFIG_ID = "franjas"


def _ordenadas(franjas: list[Franja]) -> list[Franja]:
    return sorted(franjas, key=lambda f: f.inicio)


async def listar(db: AsyncIOMotorDatabase) -> list[Franja]:
    doc = await db[CONFIGURACION].find_one({"_id": CONFIG_ID}) or {}
    return _ordenadas([Franja(**f) for f in doc.get("franjas", [])])


async def por_id(db: AsyncIOMotorDatabase) -> dict[str, Franja]:
    return {f.id: f for f in await listar(db)}


def _validar_sin_solapes(ordenadas: list[Franja]) -> None:
    for actual, siguiente in zip(ordenadas, ordenadas[1:]):
        if actual.fin > siguiente.inicio:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Las franjas '{actual.id}' y '{siguiente.id}' se solapan",
            )


async def _ids_en_conflicto(db: AsyncIOMotorDatabase, nuevas: dict[str, Franja]) -> list[str]:
    """Ids de franja usados en algún horario que desaparecen o cambian de hora."""
    afectados: set[str] = set()
    cursor = db["usuarios"].find({"horario": {"$exists": True}}, {"horario": 1})
    async for doc in cursor:
        for bloques in (doc.get("horario") or {}).values():
            for b in bloques:
                fid = b.get("franja")
                if not fid:
                    continue  # datos antiguos sin referencia: no hay nada que proteger
                nueva = nuevas.get(fid)
                if nueva is None or (nueva.inicio, nueva.fin) != (b.get("inicio"), b.get("fin")):
                    afectados.add(fid)
    return sorted(afectados)


async def reemplazar(
    db: AsyncIOMotorDatabase, franjas: list[Franja], actor: UsuarioPublic
) -> tuple[list[Franja], list[Franja]]:
    """Sustituye la lista completa. Devuelve (antes, después), ambas ordenadas por inicio."""
    despues = _ordenadas(franjas)
    _validar_sin_solapes(despues)
    conflictos = await _ids_en_conflicto(db, {f.id: f for f in despues})
    if conflictos:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hay horarios que usan franjas que cambian o desaparecen: "
            + ", ".join(conflictos)
            + ". Cambia primero esos horarios.",
        )
    antes = await listar(db)
    await db[CONFIGURACION].update_one(
        {"_id": CONFIG_ID},
        {
            "$set": {
                "franjas": [f.model_dump() for f in despues],
                "actualizado_en": utcnow(),
                "actualizado_por_id": actor.id,
            }
        },
        upsert=True,
    )
    return antes, despues
