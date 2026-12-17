"""Aula de convivencia: derivaciones (F3-04 RF-1..RF-5).

Las vigencias se calculan con `guardia_service.hoy()` (calendario de Europe/Madrid). Los solapes
de un mismo alumno se serializan sin transacciones con `alumnos.convivencia_version` (spec §5).
"""

import logging
from datetime import date, timedelta
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.models.convivencia import (
    AlumnoAula,
    AsistenciaPut,
    AsistenciaRegistro,
    AulaActual,
    Derivacion,
    DerivacionAnulacion,
    DerivacionCreate,
    DerivacionDetalle,
    DerivacionPatch,
    FranjaConvivencia,
    MiFranjaConvivencia,
    Sustitucion,
    SustitucionPut,
    doc_to_derivacion,
)
from app.models.usuario import UsuarioEstado, UsuarioPublic, utcnow
from app.services import auditoria_service, convivencia_acceso, franja_service, guardia_service
from app.services.ausencias_consulta import ausentes_en
from app.services.nombres import nombres_de

logger = logging.getLogger(__name__)

COLLECTION_DERIVACIONES = "convivencia_derivaciones"
COLLECTION_ASISTENCIAS = "convivencia_asistencias"
COLLECTION_SUSTITUCIONES = "convivencia_sustituciones"
COLLECTION_ALUMNOS = "alumnos"

_CONFLICTO_EN_CURSO = "Otra operación sobre este alumno está en curso; reintenta"


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[COLLECTION_DERIVACIONES].create_index([("alumno_id", 1), ("estado", 1)])
    await db[COLLECTION_DERIVACIONES].create_index([("estado", 1), ("fecha_inicio", 1), ("fecha_fin", 1)])
    await db[COLLECTION_SUSTITUCIONES].create_index([("fecha", 1), ("franja", 1)], unique=True)
    await db[COLLECTION_ASISTENCIAS].create_index(
        [("derivacion_id", 1), ("fecha", 1), ("franja", 1)], unique=True
    )


def _error(codigo: int, detalle: str) -> HTTPException:
    return HTTPException(status_code=codigo, detail=detalle)


def _oid_o_none(valor: str) -> ObjectId | None:
    return ObjectId(valor) if ObjectId.is_valid(valor) else None


# --------------------------------------------------------------------------- validación


def _tiene_dia_lectivo(inicio: date, fin: date) -> bool:
    dia = inicio
    for _ in range(7):
        if dia > fin:
            return False
        if dia.weekday() <= 4:
            return True
        dia += timedelta(days=1)
    return True


async def _validar_franjas(db: AsyncIOMotorDatabase, franjas: list[str]) -> None:
    if len(set(franjas)) != len(franjas):
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "Hay franjas repetidas")
    lectivas = {f.id for f in await franja_service.lectivas(db)}
    for franja in franjas:
        if franja not in lectivas:
            raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, f"La franja «{franja}» no existe o no es lectiva")


def _validar_rango(inicio: date, fin: date) -> None:
    if fin < inicio:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "fecha_fin no puede ser anterior a fecha_inicio")
    if not _tiene_dia_lectivo(inicio, fin):
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "El rango no contiene ningún día lectivo (lunes a viernes)")


def _franjas_se_cruzan(a: list[str], b: list[str]) -> bool:
    return not a or not b or bool(set(a) & set(b))


async def _comprobar_solapes(
    db: AsyncIOMotorDatabase,
    alumno_id: str,
    inicio: date,
    fin: date,
    franjas: list[str],
    *,
    excluir: ObjectId | None = None,
) -> None:
    filtro: dict[str, Any] = {
        "alumno_id": alumno_id,
        "estado": "activa",
        "fecha_inicio": {"$lte": fin.isoformat()},
        "fecha_fin": {"$gte": inicio.isoformat()},
    }
    if excluir is not None:
        filtro["_id"] = {"$ne": excluir}
    async for otra in db[COLLECTION_DERIVACIONES].find(filtro):
        desde = max(inicio, date.fromisoformat(otra["fecha_inicio"]))
        hasta = min(fin, date.fromisoformat(otra["fecha_fin"]))
        if _tiene_dia_lectivo(desde, hasta) and _franjas_se_cruzan(franjas, list(otra.get("franjas", []))):
            raise _error(
                status.HTTP_409_CONFLICT,
                f"El alumno ya tiene la derivación {otra['_id']} en esas fechas y franjas",
            )


async def _alumno_o_422(db: AsyncIOMotorDatabase, alumno_id: str) -> dict[str, Any]:
    oid = _oid_o_none(alumno_id)
    doc = await db[COLLECTION_ALUMNOS].find_one({"_id": oid}) if oid else None
    if doc is None:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "El alumno no existe")
    return doc


async def _cerrar_version(db: AsyncIOMotorDatabase, alumno: dict[str, Any]) -> bool:
    """Incrementa `convivencia_version` solo si nadie más la tocó desde que se leyó."""
    if "convivencia_version" in alumno:
        filtro: dict[str, Any] = {"_id": alumno["_id"], "convivencia_version": alumno["convivencia_version"]}
    else:
        filtro = {"_id": alumno["_id"], "convivencia_version": {"$exists": False}}
    res = await db[COLLECTION_ALUMNOS].update_one(filtro, {"$inc": {"convivencia_version": 1}})
    return res.matched_count == 1


# --------------------------------------------------------------------------- serialización


async def _a_modelos(db: AsyncIOMotorDatabase, docs: list[dict[str, Any]]) -> list[Derivacion]:
    """Alumnos y creadores resueltos en lote (una consulta cada uno)."""
    hoy = guardia_service.hoy()
    oids = [o for o in {_oid_o_none(d["alumno_id"]) for d in docs} if o is not None]
    alumnos: dict[str, dict[str, Any]] = {}
    if oids:
        alumnos = {str(a["_id"]): a async for a in db[COLLECTION_ALUMNOS].find({"_id": {"$in": oids}})}
    creadores = await nombres_de(db, [d["creado_por_id"] for d in docs])
    resultado = []
    for d in docs:
        alumno = alumnos.get(d["alumno_id"], {})
        resultado.append(
            doc_to_derivacion(
                d,
                hoy=hoy,
                alumno_nombre=alumno.get("nombre", ""),
                grupo=alumno.get("grupo", ""),
                creado_por_nombre=creadores.get(d["creado_por_id"]),
            )
        )
    return resultado


async def _obtener_doc(db: AsyncIOMotorDatabase, derivacion_id: str) -> dict[str, Any]:
    oid = _oid_o_none(derivacion_id)
    doc = await db[COLLECTION_DERIVACIONES].find_one({"_id": oid}) if oid else None
    if doc is None:
        raise _error(status.HTTP_404_NOT_FOUND, "Derivación no encontrada")
    return doc


def _exigir_editable(doc: dict[str, Any], hoy: date) -> None:
    if doc["estado"] != "activa":
        raise _error(status.HTTP_409_CONFLICT, "La derivación está anulada")
    if date.fromisoformat(doc["fecha_fin"]) < hoy:
        raise _error(status.HTTP_409_CONFLICT, "La derivación ya ha finalizado")


# --------------------------------------------------------------------------- operaciones


async def crear(db: AsyncIOMotorDatabase, payload: DerivacionCreate, actor: UsuarioPublic) -> Derivacion:
    hoy = guardia_service.hoy()
    if payload.fecha_inicio < hoy:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "fecha_inicio no puede ser anterior a hoy")
    _validar_rango(payload.fecha_inicio, payload.fecha_fin)
    await _validar_franjas(db, payload.franjas)
    alumno = await _alumno_o_422(db, payload.alumno_id)
    await _comprobar_solapes(db, payload.alumno_id, payload.fecha_inicio, payload.fecha_fin, payload.franjas)

    ahora = utcnow()
    doc = {
        "alumno_id": payload.alumno_id,
        "fecha_inicio": payload.fecha_inicio.isoformat(),
        "fecha_fin": payload.fecha_fin.isoformat(),
        "franjas": list(payload.franjas),
        "motivo": payload.motivo,
        "trabajo": payload.trabajo,
        "estado": "activa",
        "motivo_anulacion": None,
        "creado_por_id": actor.id,
        "creado_en": ahora,
        "actualizado_en": ahora,
        "anulado_por_id": None,
        "anulado_en": None,
        "rev": 0,
    }
    res = await db[COLLECTION_DERIVACIONES].insert_one(doc)
    if not await _cerrar_version(db, alumno):
        async def borrar() -> None:
            await db[COLLECTION_DERIVACIONES].delete_one({"_id": res.inserted_id})

        raise await _deshacer(borrar, res.inserted_id)
    return (await _a_modelos(db, [doc]))[0]


async def _deshacer(operacion: Any, derivacion_id: Any) -> HTTPException:
    """Ejecuta el deshacer; si falla, 503 explícito (no un 500 anónimo)."""
    try:
        await operacion()
    except Exception as exc:
        logger.exception("No se pudo deshacer la operación sobre la derivación %s", derivacion_id)
        return _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"No se pudo deshacer la operación; revisa la derivación {derivacion_id}",
        )
    return _error(status.HTTP_409_CONFLICT, _CONFLICTO_EN_CURSO)


async def editar(
    db: AsyncIOMotorDatabase, derivacion_id: str, payload: DerivacionPatch
) -> tuple[Derivacion, Derivacion, list[str]]:
    """Devuelve (antes, después, campos cambiados).

    Control optimista: la escritura exige `rev` igual al leído (cada escritura lo incrementa, así
    se distinguen escrituras en el mismo milisegundo) y solo toca los campos cambiados. El deshacer
    exige el `rev` nuevo y nunca toca `estado`, de modo que no resucita una anulada ni borra una
    edición posterior.
    """
    hoy = guardia_service.hoy()
    previo = await _obtener_doc(db, derivacion_id)
    # La versión del alumno se lee ANTES de cargar la derivación que se va a comparar.
    alumno = await _alumno_o_422(db, previo["alumno_id"])
    antes_doc = await _obtener_doc(db, derivacion_id)
    _exigir_editable(antes_doc, hoy)

    cambios: dict[str, Any] = {}
    for campo in payload.model_fields_set:
        valor = getattr(payload, campo)
        cambios[campo] = valor.isoformat() if isinstance(valor, date) else valor

    inicio_actual = date.fromisoformat(antes_doc["fecha_inicio"])
    inicio = payload.fecha_inicio or inicio_actual
    fin = payload.fecha_fin or date.fromisoformat(antes_doc["fecha_fin"])
    franjas = payload.franjas if payload.franjas is not None else list(antes_doc.get("franjas", []))

    if payload.fecha_inicio is not None and payload.fecha_inicio != inicio_actual and inicio < hoy:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "fecha_inicio no puede ser anterior a hoy")
    if fin < hoy:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "fecha_fin no puede ser anterior a hoy")
    _validar_rango(inicio, fin)
    if payload.franjas is not None:
        await _validar_franjas(db, franjas)
    await _comprobar_solapes(db, antes_doc["alumno_id"], inicio, fin, franjas, excluir=antes_doc["_id"])

    cambiados = sorted(c for c, v in cambios.items() if antes_doc.get(c) != v)
    rev = antes_doc.get("rev", 0)
    nuevo = {**cambios, "actualizado_en": utcnow(), "rev": rev + 1}
    previos = {c: antes_doc[c] for c in nuevo if c in antes_doc}
    col = db[COLLECTION_DERIVACIONES]
    res = await col.update_one(
        {"_id": antes_doc["_id"], "estado": "activa", "rev": rev} if "rev" in antes_doc
        else {"_id": antes_doc["_id"], "estado": "activa", "rev": {"$exists": False}},
        {"$set": nuevo},
    )
    if res.matched_count != 1:
        raise _error(status.HTTP_409_CONFLICT, "La derivación ha cambiado; recarga")
    if not await _cerrar_version(db, alumno):

        async def restaurar() -> None:
            # `rev` nuevo: si alguien volvió a escribir (o anuló), no se toca nada.
            r = await col.update_one(
                {"_id": antes_doc["_id"], "rev": rev + 1},
                {"$set": {**previos, "rev": rev}},
            )
            if r.matched_count != 1:
                logger.warning("Deshacer omitido: la derivación %s cambió de nuevo", antes_doc["_id"])

        raise await _deshacer(restaurar, antes_doc["_id"])
    despues_doc = {**antes_doc, **nuevo}
    antes, despues = await _a_modelos(db, [antes_doc, despues_doc])
    return antes, despues, cambiados


async def anular(
    db: AsyncIOMotorDatabase, derivacion_id: str, payload: DerivacionAnulacion, actor: UsuarioPublic
) -> Derivacion:
    hoy = guardia_service.hoy()
    doc = await _obtener_doc(db, derivacion_id)
    _exigir_editable(doc, hoy)
    ahora = utcnow()
    cambios = {
        "estado": "anulada",
        "motivo_anulacion": payload.motivo_anulacion,
        "anulado_por_id": actor.id,
        "anulado_en": ahora,
        "actualizado_en": ahora,
    }
    res = await db[COLLECTION_DERIVACIONES].update_one(
        {"_id": doc["_id"], "estado": "activa"}, {"$set": cambios, "$inc": {"rev": 1}}
    )
    if res.matched_count != 1:
        raise _error(status.HTTP_409_CONFLICT, "La derivación está anulada")
    return (await _a_modelos(db, [{**doc, **cambios}]))[0]


async def listar(db: AsyncIOMotorDatabase, vigencia: str, alumno_id: str | None) -> list[Derivacion]:
    hoy = guardia_service.hoy().isoformat()
    filtro: dict[str, Any] = {}
    if vigencia == "hoy":
        filtro = {"estado": "activa", "fecha_inicio": {"$lte": hoy}, "fecha_fin": {"$gte": hoy}}
    elif vigencia == "proximas":
        filtro = {"estado": "activa", "fecha_inicio": {"$gt": hoy}}
    if alumno_id is not None:
        if _oid_o_none(alumno_id) is None:
            raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "alumno_id no válido")
        filtro["alumno_id"] = alumno_id
    cursor = db[COLLECTION_DERIVACIONES].find(filtro).sort([("fecha_inicio", 1), ("creado_en", 1)])
    return await _a_modelos(db, [d async for d in cursor])


async def detalle(db: AsyncIOMotorDatabase, derivacion_id: str) -> DerivacionDetalle:
    doc = await _obtener_doc(db, derivacion_id)
    base = (await _a_modelos(db, [doc]))[0]
    marcas = [
        m
        async for m in db[COLLECTION_ASISTENCIAS]
        .find({"derivacion_id": str(doc["_id"])})
        .sort([("fecha", 1), ("franja", 1)])
    ]
    nombres = await nombres_de(db, [m.get("marcado_por_id") for m in marcas])
    asistencias = [
        AsistenciaRegistro(
            fecha=date.fromisoformat(m["fecha"]) if isinstance(m["fecha"], str) else m["fecha"],
            franja=m["franja"],
            asistio=m["asistio"],
            marcado_por_nombre=nombres.get(m.get("marcado_por_id") or ""),
        )
        for m in marcas
    ]
    return DerivacionDetalle(**base.model_dump(), asistencias=asistencias)


async def vigentes(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> list[dict[str, Any]]:
    """Documentos crudos de las derivaciones vigentes en `(fecha, franja)`, con `alumno_nombre` y `grupo`."""
    dia = fecha.isoformat()
    cursor = db[COLLECTION_DERIVACIONES].find(
        {
            "estado": "activa",
            "fecha_inicio": {"$lte": dia},
            "fecha_fin": {"$gte": dia},
            "$or": [{"franjas": {"$size": 0}}, {"franjas": franja}],
        }
    ).sort([("fecha_inicio", 1), ("creado_en", 1)])
    docs = [d async for d in cursor]
    oids = [o for o in {_oid_o_none(d["alumno_id"]) for d in docs} if o is not None]
    alumnos: dict[str, dict[str, Any]] = {}
    if oids:
        alumnos = {str(a["_id"]): a async for a in db[COLLECTION_ALUMNOS].find({"_id": {"$in": oids}})}
    for d in docs:
        alumno = alumnos.get(d["alumno_id"], {})
        d["alumno_nombre"] = alumno.get("nombre", "")
        d["grupo"] = alumno.get("grupo", "")
    return docs


# --------------------------------------------------------------------------- sustituciones (RF-6)


def _a_sustitucion(doc: dict[str, Any], nombre: str | None) -> Sustitucion:
    return Sustitucion(
        fecha=date.fromisoformat(doc["fecha"]),
        franja=doc["franja"],
        usuario_id=doc["usuario_id"],
        usuario_nombre=nombre,
        creado_por_id=doc["creado_por_id"],
    )


async def listar_sustituciones(db: AsyncIOMotorDatabase, fecha: date | None) -> list[Sustitucion]:
    dia = (fecha or convivencia_acceso.hoy()).isoformat()
    docs = [d async for d in db[COLLECTION_SUSTITUCIONES].find({"fecha": dia})]
    orden = {f.id: i for i, f in enumerate(await franja_service.listar(db))}
    docs.sort(key=lambda d: orden.get(d["franja"], len(orden)))
    nombres = await nombres_de(db, [d["usuario_id"] for d in docs])
    return [_a_sustitucion(d, nombres.get(d["usuario_id"])) for d in docs]


async def poner_sustitucion(
    db: AsyncIOMotorDatabase, fecha: date, franja: str, payload: SustitucionPut, actor: UsuarioPublic
) -> tuple[Sustitucion, str | None]:
    """Devuelve (sustitución vigente, usuario_id anterior o None)."""
    if fecha < convivencia_acceso.hoy():
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "La fecha no puede ser anterior a hoy")
    guardia_service.dia_semana(fecha)  # 422 en fin de semana
    await _validar_franjas(db, [franja])
    oid = _oid_o_none(payload.usuario_id)
    usuario = (
        await db["usuarios"].find_one({"_id": oid, "estado": UsuarioEstado.activo.value}) if oid else None
    )
    if usuario is None:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, "El usuario no existe o no está activo")

    filtro = {"fecha": fecha.isoformat(), "franja": franja}
    cambios = {"usuario_id": payload.usuario_id, "creado_por_id": actor.id, "creado_en": utcnow()}
    previo: dict[str, Any] | None = None
    for intento in range(2):
        try:
            previo = await db[COLLECTION_SUSTITUCIONES].find_one_and_update(
                filtro, {"$set": cambios}, upsert=True, return_document=ReturnDocument.BEFORE
            )
            break
        except DuplicateKeyError:
            # Otra petición creó la sustitución entre el filtro y el insert: se reintenta como update.
            if intento == 1:
                raise
    doc = {**filtro, **cambios}
    return _a_sustitucion(doc, usuario.get("name")), (previo["usuario_id"] if previo else None)


async def quitar_sustitucion(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> str:
    """Devuelve el `usuario_id` que había; 404 si no había sustitución."""
    previo = await db[COLLECTION_SUSTITUCIONES].find_one_and_delete(
        {"fecha": fecha.isoformat(), "franja": franja}
    )
    if previo is None:
        raise _error(status.HTTP_404_NOT_FOUND, "No hay sustitución para esa fecha y franja")
    return previo["usuario_id"]


# --------------------------------------------------------------------------- aula (RF-7, RF-8)

_SIN_ACCESO = "No tienes guardia en el aula de convivencia en este momento"


def _a_alumno_aula(doc: dict[str, Any], asistio: bool | None) -> AlumnoAula:
    return AlumnoAula(
        derivacion_id=str(doc["_id"]),
        alumno_nombre=doc["alumno_nombre"],
        grupo=doc["grupo"],
        trabajo=doc["trabajo"],
        asistio=asistio,
    )


async def _marcas(db: AsyncIOMotorDatabase, fecha: date, franjas: list[str] | None = None) -> dict[tuple[str, str], bool]:
    """`(derivacion_id, franja) -> asistio` de las marcas de una fecha (una consulta)."""
    filtro: dict[str, Any] = {"fecha": fecha.isoformat()}
    if franjas is not None:
        filtro["franja"] = {"$in": franjas}
    return {
        (m["derivacion_id"], m["franja"]): m["asistio"]
        async for m in db[COLLECTION_ASISTENCIAS].find(filtro)
    }


async def _auditar(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic, accion: str, detalle: dict[str, Any], *, required: bool = True
) -> None:
    registrar = auditoria_service.record_required if required else auditoria_service.record
    await registrar(
        db,
        accion=accion,
        usuario_id=actor.id,
        usuario_nombre=actor.name,
        recurso_tipo="convivencia",
        recurso_id=None,
        detalle=detalle,
    )


async def _exigir_acceso(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic
) -> convivencia_acceso.AccesoAula:
    """Recalcula el acceso con el JWT (actor) y el reloj; sin acceso: auditoría `aula_denegado` y 403."""
    ev = await convivencia_acceso.evaluar(db, actor.id)
    acceso = ev.acceso
    if acceso is None:
        await _auditar(
            db,
            actor,
            "convivencia.aula_denegado",
            {
                "fecha": ev.fecha.isoformat(),
                "franja": ev.franja.id if ev.franja else None,
                "motivo": "fuera_de_franja" if ev.franja is None else "sin_acceso",
            },
            required=False,
        )
        raise _error(status.HTTP_403_FORBIDDEN, _SIN_ACCESO)
    return acceso


async def aula_actual(db: AsyncIOMotorDatabase, actor: UsuarioPublic) -> AulaActual:
    acceso = await _exigir_acceso(db, actor)
    docs = await vigentes(db, acceso.fecha, acceso.franja.id)
    marcas = await _marcas(db, acceso.fecha, [acceso.franja.id])
    alumnos = [_a_alumno_aula(d, marcas.get((str(d["_id"]), acceso.franja.id))) for d in docs]
    # La consulta se audita ANTES de devolver datos: si falla, 503 y no sale nada.
    await _auditar(
        db,
        actor,
        "convivencia.aula_consultar",
        {
            "fecha": acceso.fecha.isoformat(),
            "franja": acceso.franja.id,
            "via": acceso.via,
            "derivacion_ids": [a.derivacion_id for a in alumnos],
        },
    )
    return AulaActual(fecha=acceso.fecha, franja=acceso.franja, via=acceso.via, alumnos=alumnos)


async def marcar_asistencia(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic, derivacion_id: str, payload: AsistenciaPut
) -> AlumnoAula:
    acceso = await _exigir_acceso(db, actor)
    franja = acceso.franja.id
    vigente = next(
        (d for d in await vigentes(db, acceso.fecha, franja) if str(d["_id"]) == derivacion_id), None
    )
    if vigente is None:
        raise _error(status.HTTP_404_NOT_FOUND, "Derivación no encontrada en tu franja")
    filtro = {"derivacion_id": derivacion_id, "fecha": acceso.fecha.isoformat(), "franja": franja}
    cambios = {
        "alumno_id": vigente["alumno_id"],
        "asistio": payload.asistio,
        "marcado_por_id": actor.id,
        "marcado_en": utcnow(),
    }
    for intento in range(2):
        try:
            await db[COLLECTION_ASISTENCIAS].update_one(filtro, {"$set": cambios}, upsert=True)
            break
        except DuplicateKeyError:
            if intento == 1:
                raise
    await _auditar(
        db,
        actor,
        "convivencia.asistencia",
        {**filtro, "asistio": payload.asistio},
    )
    return _a_alumno_aula(vigente, payload.asistio)


# --------------------------------------------------------------------------- cuadrante (RF-10) y mis franjas (RF-9)


def _franjas_convivencia(usuario: dict[str, Any], dia: str) -> list[str]:
    return [
        b["franja"]
        for b in usuario.get("horario", {}).get(dia, [])
        if b.get("tipo") == "guardia" and b.get("destino") == "convivencia" and b.get("franja")
    ]


async def cuadrante(db: AsyncIOMotorDatabase, fecha: date | None) -> list[FranjaConvivencia]:
    fecha = fecha or convivencia_acceso.hoy()
    dia = guardia_service.dia_semana(fecha)  # 422 en fin de semana
    lectivas = await franja_service.lectivas(db)

    # Una consulta de titulares del día y una de sustituciones de la fecha.
    titulares: dict[str, list[str]] = {}
    filtro_titulares = {
        "estado": UsuarioEstado.activo.value,
        f"horario.{dia}": {"$elemMatch": {"tipo": "guardia", "destino": "convivencia"}},
    }
    async for u in db["usuarios"].find(filtro_titulares, {f"horario.{dia}": 1}):
        for franja in _franjas_convivencia(u, dia):
            titulares.setdefault(franja, []).append(str(u["_id"]))
    sustitutos = {
        s["franja"]: s["usuario_id"]
        async for s in db[COLLECTION_SUSTITUCIONES].find({"fecha": fecha.isoformat()})
    }
    oids = [o for o in {_oid_o_none(u) for u in sustitutos.values()} if o is not None]
    activos = (
        {str(u["_id"]) async for u in db["usuarios"].find({"_id": {"$in": oids}, "estado": UsuarioEstado.activo.value}, {"_id": 1})}
        if oids
        else set()
    )
    marcas = await _marcas(db, fecha)

    filas: list[tuple[Any, str | None, str | None, bool, list[AlumnoAula]]] = []
    for franja in lectivas:
        propuestos = titulares.get(franja.id, [])
        sustituto = sustitutos.get(franja.id)
        ausentes = await ausentes_en(db, fecha, franja.id) if sustituto is None else set()
        decision = convivencia_acceso.decidir_responsable(
            propuestos, sustituto, sustituto in activos, ausentes
        )
        responsable, via = decision if decision else (None, None)
        titular_ausente = sustituto is None and bool(propuestos) and decision is None
        docs = await vigentes(db, fecha, franja.id)
        alumnos = [_a_alumno_aula(d, marcas.get((str(d["_id"]), franja.id))) for d in docs]
        filas.append((franja, responsable, via, titular_ausente, alumnos))
    nombres = await nombres_de(db, [f[1] for f in filas])
    return [
        FranjaConvivencia(
            franja=franja,
            responsable_id=responsable,
            responsable_nombre=nombres.get(responsable) if responsable else None,
            via=via,
            titular_ausente=titular_ausente,
            alumnos=alumnos,
        )
        for franja, responsable, via, titular_ausente, alumnos in filas
    ]


async def mis_franjas(db: AsyncIOMotorDatabase, usuario_id: str) -> list[MiFranjaConvivencia]:
    local = convivencia_acceso.ahora().astimezone(guardia_service.ZONA_CENTRO)  # un solo instante
    fecha = local.date()
    if fecha.weekday() > 4:
        return []
    dia = guardia_service.dia_semana(fecha)
    hora = local.strftime("%H:%M")
    oid = _oid_o_none(usuario_id)
    usuario = (
        await db["usuarios"].find_one(
            {"_id": oid, "estado": UsuarioEstado.activo.value}, {f"horario.{dia}": 1}
        )
        if oid
        else None
    )
    if usuario is None:
        return []
    propias = set(_franjas_convivencia(usuario, dia))
    sustitutos = {
        s["franja"]: s["usuario_id"]
        async for s in db[COLLECTION_SUSTITUCIONES].find({"fecha": fecha.isoformat()})
    }
    resultado = []
    for franja in await franja_service.lectivas(db):
        if franja.fin <= hora:  # ya terminada (fin exclusivo): no «es ni será» responsable
            continue
        sustituto = sustitutos.get(franja.id)
        ausentes = await ausentes_en(db, fecha, franja.id) if sustituto is None and franja.id in propias else set()
        via = convivencia_acceso.decidir_via(
            usuario_id, [usuario_id] if franja.id in propias else [], sustituto, True, ausentes
        )
        if via:
            resultado.append(MiFranjaConvivencia(franja=franja, via=via))
    return resultado
