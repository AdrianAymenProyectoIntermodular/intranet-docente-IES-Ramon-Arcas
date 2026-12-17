"""Reloj y regla de acceso al aula de convivencia (F3-04 §2, RNF-2). Solo lecturas.

Toda decisión horaria parte de `ahora()` (UTC, sustituible en tests) y se convierte con
`astimezone(ZONA_CENTRO)`; no se suman ni restan horas a mano. La identidad del usuario la pone
quien llama (JWT); aquí nunca se lee de la petición.
"""

from datetime import UTC, date, datetime
from typing import Any, Literal, NamedTuple

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.models.franja import Franja
from app.models.usuario import UsuarioEstado
from app.services import franja_service
from app.services.ausencias_consulta import ausentes_en
from app.services.guardia_service import ZONA_CENTRO, dia_semana

COLLECTION_SUSTITUCIONES = "convivencia_sustituciones"

Via = Literal["titular", "sustituto"]


class AccesoAula(NamedTuple):
    fecha: date
    franja: Franja
    via: Via


class Evaluacion(NamedTuple):
    """Resultado de evaluar el acceso: `fecha` siempre; `franja` None fuera de franja lectiva."""

    fecha: date
    franja: Franja | None
    via: Via | None

    @property
    def acceso(self) -> AccesoAula | None:
        if self.franja is None or self.via is None:
            return None
        return AccesoAula(self.fecha, self.franja, self.via)


def ahora() -> datetime:
    """Instante actual, aware en UTC. Los tests lo sustituyen con `monkeypatch`."""
    return datetime.now(UTC)


def hoy() -> date:
    """«Hoy» en el calendario de Europe/Madrid, según el mismo reloj que el acceso."""
    return ahora().astimezone(ZONA_CENTRO).date()


async def franja_actual(db: AsyncIOMotorDatabase, momento: datetime) -> tuple[date, Franja] | None:
    """Franja lectiva con `inicio <= HH:MM < fin` en día de lunes a viernes (hora de Madrid)."""
    local = momento.astimezone(ZONA_CENTRO)
    if local.weekday() > 4:
        return None
    hora = local.strftime("%H:%M")
    for franja in await franja_service.lectivas(db):
        if franja.inicio <= hora < franja.fin:
            return local.date(), franja
    return None


def _filtro_titular(fecha: date, franja: str) -> dict[str, Any]:
    return {
        "estado": UsuarioEstado.activo.value,
        f"horario.{dia_semana(fecha)}": {
            "$elemMatch": {"tipo": "guardia", "destino": "convivencia", "franja": franja}
        },
    }


async def titulares(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> list[str]:
    """Ids (ordenados) de los usuarios activos con guardia de convivencia en `(fecha, franja)`."""
    return sorted(
        [str(u["_id"]) async for u in db["usuarios"].find(_filtro_titular(fecha, franja), {"_id": 1})]
    )


async def _sustituto(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> str | None:
    doc = await db[COLLECTION_SUSTITUCIONES].find_one({"fecha": fecha.isoformat(), "franja": franja})
    return doc["usuario_id"] if doc else None


async def _es_activo(db: AsyncIOMotorDatabase, usuario_id: str) -> bool:
    if not ObjectId.is_valid(usuario_id):
        return False
    doc = await db["usuarios"].find_one(
        {"_id": ObjectId(usuario_id), "estado": UsuarioEstado.activo.value}, {"_id": 1}
    )
    return doc is not None


def decidir_responsable(
    titulares_ids: list[str], sustituto: str | None, sustituto_activo: bool, ausentes: set[str]
) -> tuple[str, Via] | None:
    """Regla única del responsable sobre datos ya leídos (la usan acceso, cuadrante y mis-franjas).

    Con sustitución, el titular nunca es responsable, aunque el sustituto ya no esté activo.
    Sin ella, el titular no ausente de menor id.
    """
    if sustituto is not None:
        return (sustituto, "sustituto") if sustituto_activo else None
    for titular in sorted(titulares_ids):
        if titular not in ausentes:
            return titular, "titular"
    return None


def decidir_via(
    usuario_id: str, titulares_ids: list[str], sustituto: str | None, sustituto_activo: bool, ausentes: set[str]
) -> Via | None:
    """Vía por la que `usuario_id` tiene acceso, o None. Con varios titulares (carrera rara
    aceptada), cada titular no ausente tiene acceso."""
    if sustituto is not None:
        return "sustituto" if sustituto == usuario_id and sustituto_activo else None
    if usuario_id in titulares_ids and usuario_id not in ausentes:
        return "titular"
    return None


async def responsable(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> tuple[str, Via] | None:
    sustituto = await _sustituto(db, fecha, franja)
    activo = sustituto is not None and await _es_activo(db, sustituto)
    ausentes = await ausentes_en(db, fecha, franja) if sustituto is None else set()
    titulares_ids = await titulares(db, fecha, franja) if sustituto is None else []
    return decidir_responsable(titulares_ids, sustituto, activo, ausentes)


async def _via_de(db: AsyncIOMotorDatabase, usuario_id: str, fecha: date, franja: str) -> Via | None:
    sustituto = await _sustituto(db, fecha, franja)
    activo = sustituto == usuario_id and await _es_activo(db, usuario_id)
    ausentes = await ausentes_en(db, fecha, franja) if sustituto is None else set()
    titulares_ids = await titulares(db, fecha, franja) if sustituto is None else []
    return decidir_via(usuario_id, titulares_ids, sustituto, activo, ausentes)


async def evaluar(db: AsyncIOMotorDatabase, usuario_id: str, momento: datetime | None = None) -> Evaluacion:
    """Evalúa el acceso de `usuario_id` en `momento` (por defecto, `ahora()`)."""
    momento = momento if momento is not None else ahora()
    actual = await franja_actual(db, momento)
    if actual is None:
        return Evaluacion(momento.astimezone(ZONA_CENTRO).date(), None, None)
    fecha, franja = actual
    return Evaluacion(fecha, franja, await _via_de(db, usuario_id, fecha, franja.id))


async def acceso_actual(db: AsyncIOMotorDatabase, usuario_id: str) -> AccesoAula | None:
    return (await evaluar(db, usuario_id)).acceso
