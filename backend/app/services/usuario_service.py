"""Servicio de usuarios (persistencia Mongo + reglas simples)."""

import logging
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.models.google_calendar import GoogleCalendarExportacion
from app.services import franja_service
from app.models.usuario import (
    DIAS_SEMANA,
    Horario,
    HorarioPut,
    OrigenAlta,
    PaginatedUsuarios,
    Role,
    UsuarioCreate,
    UsuarioDatosPersonales,
    UsuarioDirectorio,
    UsuarioEstado,
    UsuarioMePatch,
    UsuarioPatch,
    UsuarioPublic,
    UsuarioRolesPut,
    doc_to_usuario,
    utcnow,
)

COLLECTION = "usuarios"

logger = logging.getLogger(__name__)


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """Índice único de email para evitar altas duplicadas."""
    await db[COLLECTION].create_index("email", unique=True)


def _oid(user_id: str) -> ObjectId:
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return ObjectId(user_id)


async def get_by_id(db: AsyncIOMotorDatabase, user_id: str) -> UsuarioPublic | None:
    """
    Busca por id. Devuelve None si el id es inválido o no existe
    (así auth puede mapear JWT.sub malo a 401, no a 404).
    """
    if not ObjectId.is_valid(user_id):
        return None
    doc = await db[COLLECTION].find_one({"_id": ObjectId(user_id)})
    return doc_to_usuario(doc) if doc else None


async def directorio(db: AsyncIOMotorDatabase) -> list[UsuarioDirectorio]:
    """F3-05 RF-3b: personal activo por nombre, con solo id, nombre y departamento (minimización)."""
    cursor = db[COLLECTION].find({"estado": UsuarioEstado.activo.value}, {"name": 1, "departamento": 1})
    entradas = [
        UsuarioDirectorio(id=str(doc["_id"]), name=doc["name"], departamento=doc.get("departamento") or "")
        async for doc in cursor
    ]
    return sorted(entradas, key=lambda u: (u.name.casefold(), u.id))


async def get_by_email(db: AsyncIOMotorDatabase, email: str) -> dict[str, Any] | None:
    return await db[COLLECTION].find_one({"email": email.lower()})


async def get_by_google_sub(db: AsyncIOMotorDatabase, google_sub: str) -> dict[str, Any] | None:
    return await db[COLLECTION].find_one({"google_sub": google_sub})


async def create_from_google(
    db: AsyncIOMotorDatabase,
    *,
    email: str,
    name: str,
    google_sub: str,
) -> UsuarioPublic:
    """Alta vía OAuth: estado pendiente hasta que un admin apruebe."""
    doc = {
        "email": email.lower(),
        "name": name,
        "departamento": "",
        "roles": ["docente"],
        "estado": UsuarioEstado.pendiente.value,
        "origen_alta": OrigenAlta.oauth.value,
        "google_sub": google_sub,
        "horario": {},
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    try:
        result = await db[COLLECTION].insert_one(doc)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El recurso ya existe") from exc
    doc["_id"] = result.inserted_id
    return doc_to_usuario(doc)


async def create_manual(db: AsyncIOMotorDatabase, payload: UsuarioCreate) -> UsuarioPublic:
    """Alta manual por administración (sin OAuth)."""
    role_values = [r.value for r in payload.roles] if payload.roles else ["docente"]
    doc = {
        "email": str(payload.email).lower(),
        "name": payload.name,
        "departamento": payload.departamento,
        "roles": role_values,
        "estado": payload.estado.value,
        "origen_alta": OrigenAlta.manual.value,
        "google_sub": None,
        "horario": {},
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    try:
        result = await db[COLLECTION].insert_one(doc)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El recurso ya existe") from exc
    doc["_id"] = result.inserted_id
    return doc_to_usuario(doc)


async def list_usuarios(
    db: AsyncIOMotorDatabase,
    *,
    departamento: str | None,
    estado: UsuarioEstado | None,
    rol: Role | None,
    page: int,
    limit: int,
) -> PaginatedUsuarios:
    query: dict[str, Any] = {}
    if departamento:
        query["departamento"] = departamento
    if estado is not None:
        query["estado"] = estado.value
    if rol is not None:
        query["roles"] = rol.value

    total = await db[COLLECTION].count_documents(query)
    skip = (page - 1) * limit
    cursor = db[COLLECTION].find(query).skip(skip).limit(limit).sort("name", 1)
    items = [doc_to_usuario(doc) async for doc in cursor]
    return PaginatedUsuarios(items=items, page=page, limit=limit, total=total)


async def _count_admins(db: AsyncIOMotorDatabase, *, exclude_id: str | None = None) -> int:
    query: dict[str, Any] = {"roles": Role.admin.value}
    if exclude_id is not None:
        query["_id"] = {"$ne": _oid(exclude_id)}
    return await db[COLLECTION].count_documents(query)


async def patch_usuario(db: AsyncIOMotorDatabase, user_id: str, payload: UsuarioPatch) -> UsuarioPublic:
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    if "estado" in updates and updates["estado"] is not None:
        updates["estado"] = updates["estado"].value if hasattr(updates["estado"], "value") else updates["estado"]
    if "roles" in updates and updates["roles"] is not None:
        role_values = [r.value if hasattr(r, "value") else r for r in updates["roles"]]
        current = await get_by_id(db, user_id)
        if current is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
        if Role.admin.value in current.roles and Role.admin.value not in role_values:
            if await _count_admins(db, exclude_id=user_id) == 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="No se puede eliminar el ultimo admin",
                )
        updates["roles"] = role_values
    if "competencias" in updates and updates["competencias"] is not None:
        # Sin duplicados y en orden estable.
        vistos: list[str] = []
        for c in updates["competencias"]:
            v = c.value if hasattr(c, "value") else c
            if v not in vistos:
                vistos.append(v)
        updates["competencias"] = vistos
    if not updates:
        user = await get_by_id(db, user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
        return user

    updates["updated_at"] = utcnow()
    result = await db[COLLECTION].find_one_and_update(
        {"_id": _oid(user_id)},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    if updates.get("estado") == UsuarioEstado.inactivo.value:
        await _desconectar_calendar(db, user_id)
    return doc_to_usuario(result)


async def _desconectar_calendar(db: AsyncIOMotorDatabase, user_id: str) -> None:
    """RF-5: al desactivar a un usuario se corta su Google Calendar (mejor esfuerzo)."""
    from app.services import google_calendar_service  # import local: evita ciclos

    try:
        await google_calendar_service.desconectar(db, user_id, origen="admin")
    except Exception:
        logger.warning("No se pudo desconectar Google Calendar de %s al desactivarlo", user_id, exc_info=True)


async def patch_me(
    db: AsyncIOMotorDatabase, user_id: str, payload: UsuarioMePatch
) -> UsuarioPublic:
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if not updates:
        user = await get_by_id(db, user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
        return user
    updates["updated_at"] = utcnow()
    result = await db[COLLECTION].find_one_and_update(
        {"_id": _oid(user_id)},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return doc_to_usuario(result)


async def export_me_datos(db: AsyncIOMotorDatabase, user: UsuarioPublic) -> UsuarioDatosPersonales:
    tickets = [
        {
            "id": str(doc["_id"]),
            "titulo": doc.get("titulo"),
            "estado": doc.get("estado"),
            "tipo": doc.get("tipo"),
        }
        async for doc in db["tickets"].find({"solicitante_id": user.id})
    ]
    # F3-06 RF-4 (G-7): el dueño de un expediente es `docente_id` (F3-05 §6). Nunca el justificante ni el PDF.
    ausencias = [
        {
            "id": str(doc["_id"]),
            "tipo": doc.get("tipo"),
            "estado": doc.get("estado"),
            "fecha_inicio": doc.get("fecha_inicio"),
            "fecha_fin": doc.get("fecha_fin"),
            "franjas": doc.get("franjas") or [],
        }
        async for doc in db["ausencias"].find({"docente_id": user.id})
    ]
    comisiones = [
        {
            "id": str(doc["_id"]),
            "estado": doc.get("estado"),
            "fecha_inicio": doc.get("fecha_inicio"),
            "fecha_fin": doc.get("fecha_fin"),
            "franjas": doc.get("franjas") or [],
            "organismo": doc.get("organismo"),
            "lugar": doc.get("lugar"),
        }
        async for doc in db["comisiones"].find({"docente_id": user.id})
    ]
    conexion = await db["google_conexiones"].find_one({"usuario_id": user.id}, {"conectado_en": 1})
    return UsuarioDatosPersonales(
        usuario=user,
        exportado_en=utcnow(),
        ausencias=ausencias,
        comisiones=comisiones,
        tickets=tickets,
        suscripciones_push=[],
        google_calendar=GoogleCalendarExportacion(
            conectado=conexion is not None,
            conectado_en=(conexion or {}).get("conectado_en"),
        ),
    )


async def put_roles(
    db: AsyncIOMotorDatabase, user_id: str, payload: UsuarioRolesPut
) -> UsuarioPublic:
    return await patch_usuario(
        db, user_id, UsuarioPatch(roles=payload.roles)
    )


async def get_horario(db: AsyncIOMotorDatabase, user_id: str) -> Horario:
    doc = await db[COLLECTION].find_one({"_id": _oid(user_id)})
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    # La cascada de franjas puede alterar el orden relativo de los bloques: se ordena al leer.
    dias = {
        dia: [_con_destino(b) for b in sorted(bloques, key=lambda b: b.get("inicio", ""))]
        for dia, bloques in (doc.get("horario") or {}).items()
    }
    return Horario(usuario_id=str(doc["_id"]), version=int(doc.get("horario_version") or 0), dias=dias)


def _con_destino(bloque: dict[str, Any]) -> dict[str, Any]:
    """Guardias antiguas sin `destino` se leen como ordinarias; el resto no lleva destino."""
    if bloque.get("tipo") == "guardia" and not bloque.get("destino"):
        return {**bloque, "destino": "ordinaria"}
    return bloque


async def put_horario(
    db: AsyncIOMotorDatabase, user_id: str, payload: HorarioPut
) -> tuple[Horario, Horario]:
    """
    Sustituye el horario semanal completo (antes, después). `inicio`/`fin` salen siempre de la
    franja del centro, nunca del cliente; se guardan las cinco claves de día.
    """
    antes = await get_horario(db, user_id)  # 404 si el usuario no existe
    franjas = await franja_service.por_id(db)
    if not franjas:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configura primero las franjas del centro",
        )
    # Una versión obsoleta se rechaza antes de validar los datos (el cliente debe recargar).
    if payload.version != antes.version:
        raise _conflicto_version()

    dias: dict[str, list[dict[str, Any]]] = {}
    for dia in DIAS_SEMANA:
        usadas: set[str] = set()
        bloques: list[dict[str, Any]] = []
        for b in payload.dias.get(dia, []):
            franja = franjas.get(b.franja)
            if franja is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"La franja '{b.franja}' no existe",
                )
            if b.franja in usadas:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"La franja '{b.franja}' está repetida el {dia}",
                )
            usadas.add(b.franja)
            if franja.tipo == "recreo" and (b.tipo != "guardia" or b.destino == "convivencia"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"La franja '{franja.id}' es un recreo: solo admite guardias ordinarias",
                )
            bloque = {"inicio": franja.inicio, "fin": franja.fin, "franja": franja.id, "tipo": b.tipo}
            if b.tipo == "guardia":
                bloque["destino"] = b.destino or "ordinaria"
            bloque.update({k: v for k, v in (("asignatura", b.asignatura), ("grupo", b.grupo), ("aula", b.aula)) if v})
            bloques.append(bloque)
        dias[dia] = sorted(bloques, key=lambda x: x["inicio"])

    # Unicidad: un solo docente por (día, franja) con guardia de convivencia (D-2).
    for dia, bloques in dias.items():
        for b in bloques:
            if b.get("destino") != "convivencia":
                continue
            otro = await db[COLLECTION].find_one(
                {
                    "_id": {"$ne": _oid(user_id)},
                    f"horario.{dia}": {
                        "$elemMatch": {"franja": b["franja"], "tipo": "guardia", "destino": "convivencia"}
                    },
                },
                {"name": 1},
            )
            if otro is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"La guardia del aula de convivencia del {dia} en la franja {b['franja']} "
                        f"ya la tiene {otro.get('name', 'otra persona')}"
                    ),
                )

    # Escritura condicional por versión; ausente equivale a 0.
    filtro_version: dict[str, Any] = (
        {"$in": [0, None]} if payload.version == 0 else payload.version
    )
    result = await db[COLLECTION].update_one(
        {"_id": _oid(user_id), "horario_version": filtro_version},
        {"$set": {"horario": dias, "updated_at": utcnow()}, "$inc": {"horario_version": 1}},
    )
    if result.matched_count == 0:
        # El usuario existía al leer: si ya no casa, otra persona cambió el horario entre medias.
        raise _conflicto_version()
    return antes, await get_horario(db, user_id)


def _conflicto_version() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Otra persona ha cambiado este horario; recarga",
    )
