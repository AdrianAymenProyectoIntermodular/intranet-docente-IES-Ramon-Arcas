"""Franjas horarias del centro: configuración editable por administración.

Se guardan en el documento `{_id: "franjas"}` de la colección `configuracion` (mismo patrón
que el umbral del dashboard). Los bloques de horario referencian la franja por `id` y guardan
una copia de `inicio`/`fin`: al cambiar la hora de una franja en uso, el cambio se propaga a esos
bloques (mismo `id`). Solo se bloquea (409) eliminar una franja en uso o pasarla a `recreo`
mientras algún bloque que no sea de guardia la use.
"""

from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.models.franja import Franja
from app.models.usuario import DIAS_SEMANA, UsuarioPublic, utcnow

CONFIGURACION = "configuracion"
CONFIG_ID = "franjas"


def _ordenadas(franjas: list[Franja]) -> list[Franja]:
    return sorted(franjas, key=lambda f: f.inicio)


async def listar(db: AsyncIOMotorDatabase) -> list[Franja]:
    doc = await db[CONFIGURACION].find_one({"_id": CONFIG_ID}) or {}
    return _ordenadas([Franja(**f) for f in doc.get("franjas", [])])


async def lectivas(db: AsyncIOMotorDatabase) -> list[Franja]:
    """Franjas de tipo `lectiva` ordenadas por inicio (excluye los recreos)."""
    return [f for f in await listar(db) if f.tipo == "lectiva"]


async def por_id(db: AsyncIOMotorDatabase) -> dict[str, Franja]:
    return {f.id: f for f in await listar(db)}


def _validar_sin_solapes(ordenadas: list[Franja]) -> None:
    for actual, siguiente in zip(ordenadas, ordenadas[1:]):
        if actual.fin > siguiente.inicio:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Las franjas '{actual.id}' y '{siguiente.id}' se solapan",
            )


async def _usos(
    db: AsyncIOMotorDatabase,
) -> tuple[dict[str, set[tuple[str, str]]], set[str]]:
    """({id: horas (inicio, fin) guardadas en sus bloques}, ids usados por bloques no guardia).

    Los bloques antiguos sin `franja` no cuentan: no hay referencia que proteger ni propagar.
    """
    usadas: dict[str, set[tuple[str, str]]] = {}
    no_guardia: set[str] = set()
    cursor = db["usuarios"].find({"horario": {"$exists": True}}, {"horario": 1})
    async for doc in cursor:
        for bloques in (doc.get("horario") or {}).values():
            for b in bloques:
                fid = b.get("franja")
                if not fid:
                    continue
                usadas.setdefault(fid, set()).add((b.get("inicio"), b.get("fin")))
                if b.get("tipo") != "guardia":
                    no_guardia.add(fid)
    return usadas, no_guardia


def _ids_en_conflicto(
    nuevas: dict[str, Franja], usadas: dict[str, set[tuple[str, str]]], no_guardia: set[str]
) -> list[str]:
    """Ids en uso que desaparecen, o que pasan a `recreo` con algún bloque que no es guardia."""
    afectados = {fid for fid in usadas if fid not in nuevas}
    afectados |= {fid for fid in no_guardia if fid in nuevas and nuevas[fid].tipo == "recreo"}
    return sorted(afectados)


async def _propagar(db: AsyncIOMotorDatabase, franja: Franja) -> None:
    """Copia `inicio`/`fin` de la franja a todos los bloques que la referencian (mismo id)."""
    for dia in DIAS_SEMANA:
        await db["usuarios"].update_many(
            {f"horario.{dia}.franja": franja.id},
            {
                "$set": {
                    f"horario.{dia}.$[b].inicio": franja.inicio,
                    f"horario.{dia}.$[b].fin": franja.fin,
                }
            },
            array_filters=[{"b.franja": franja.id}],
        )


async def reemplazar(
    db: AsyncIOMotorDatabase, franjas: list[Franja], actor: UsuarioPublic
) -> tuple[list[Franja], list[Franja], list[str]]:
    """Sustituye la lista completa y propaga los cambios de hora a los horarios.

    Devuelve (antes, después, propagadas): las dos listas ordenadas por inicio y los ids,
    ordenados, cuyos bloques guardados tenían una hora distinta de la de la franja nueva.
    """
    despues = _ordenadas(franjas)
    _validar_sin_solapes(despues)
    nuevas = {f.id: f for f in despues}
    usadas, no_guardia = await _usos(db)
    conflictos = _ids_en_conflicto(nuevas, usadas, no_guardia)
    if conflictos:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hay horarios que usan estas franjas y no pueden eliminarse ni pasar a recreo: "
            + ", ".join(conflictos)
            + ". Cambia primero esos horarios.",
        )
    antes = await listar(db)
    # Idempotente frente a los bloques guardados (no frente a la config): un reintento tras un
    # fallo parcial de la cascada repara los bloques que quedaron con la hora antigua.
    cambiadas = sorted(
        fid
        for fid, horas in usadas.items()
        if fid in nuevas and horas != {(nuevas[fid].inicio, nuevas[fid].fin)}
    )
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
    for fid in cambiadas:
        await _propagar(db, nuevas[fid])
    return antes, despues, cambiadas
