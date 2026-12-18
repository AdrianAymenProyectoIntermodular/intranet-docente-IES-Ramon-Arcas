"""Ausencias del profesorado (F3-05 §5.1): alta (incluida extraescolar), listado, detalle, anulación, justificante, PDF y firma.

La máquina de estados vive en `flujo_firma`. Las validaciones de fechas, el docente titular y el
solape se escriben parametrizados para que `comision_service` los reutilice (F3-05 RF-10).
Reloj inyectable: `ahora()` (los tests lo sustituyen con `monkeypatch`).
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, UploadFile, status
from motor.motor_asyncio import AsyncIOMotorDatabase, AsyncIOMotorGridFSBucket
from pymongo import ASCENDING, DESCENDING

from app.models.ausencia import (
    Ausencia,
    AusenciaCreate,
    AusenciaPaginated,
    AusenciaTipo,
    FirmaProveedor,
    FirmaRequest,
    doc_to_ausencia,
)
from app.models.franja import Franja
from app.models.usuario import UsuarioEstado, UsuarioPublic
from app.services import (
    adjunto_service,
    auditoria_service,
    firma_service,
    flujo_firma,
    franja_service,
    guardia_service,
    pdf_service,
    usuario_service,
)
from app.services.ausencias_consulta import COLECCIONES as COLECCIONES_EXPEDIENTE
from app.services.ausencias_consulta import filtro_vigentes
from app.services.nombres import nombres_de

COLLECTION = "ausencias"
GESTORES = frozenset({"jefatura", "admin"})
MAX_DIAS_RANGO = 31  # D-6
MAX_DIAS_ATRAS = 30  # D-6
EVENTOS = frozenset({"creada", "anulada", "pendiente_justificante", "firmada"})

_422 = status.HTTP_422_UNPROCESSABLE_CONTENT


def ahora() -> datetime:
    """Instante actual, aware en UTC. Los tests lo sustituyen con `monkeypatch`."""
    return datetime.now(UTC)


def es_gestor(usuario: UsuarioPublic) -> bool:
    return bool(GESTORES.intersection(usuario.roles))


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[COLLECTION].create_index([("docente_id", ASCENDING), ("fecha_inicio", ASCENDING)])
    await db[COLLECTION].create_index([("estado", ASCENDING)])
    await db[COLLECTION].create_index([("actividad_id", ASCENDING)])
    await db[COLLECTION].create_index([("fecha_inicio", ASCENDING), ("fecha_fin", ASCENDING)])


async def _tras_cambio(db: AsyncIOMotorDatabase, doc: dict[str, Any], evento: str) -> None:
    """
    G-3: punto único de integraciones tras un cambio de un expediente (ausencia o comisión).

    `evento` ∈ {creada, anulada, pendiente_justificante, firmada}. De momento no hace nada: aquí se
    enganchan Google Calendar (G-4, Adrián) y las notificaciones (G-5, I4-01). Se llama siempre
    después de guardar el cambio y de auditarlo.
    """
    if evento not in EVENTOS:
        raise ValueError(f"Evento de expediente desconocido: {evento}")


# --- Validaciones comunes con comisiones ----------------------------------------------------


def validar_fechas_y_franjas(
    fecha_inicio: date,
    fecha_fin: date,
    franjas: Sequence[str],
    *,
    hoy: date,
    franjas_centro: dict[str, Franja],
) -> None:
    """RF-1: rango, día lectivo, antigüedad máxima y franjas (422 con mensaje claro)."""
    if fecha_inicio > fecha_fin:
        raise HTTPException(status_code=_422, detail="La fecha de inicio no puede ser posterior a la de fin")
    dias = (fecha_fin - fecha_inicio).days + 1
    if dias > MAX_DIAS_RANGO:
        raise HTTPException(status_code=_422, detail=f"El rango no puede superar {MAX_DIAS_RANGO} días naturales")
    if not any((fecha_inicio + timedelta(days=i)).weekday() < 5 for i in range(dias)):
        raise HTTPException(status_code=_422, detail="El rango no incluye ningún día de lunes a viernes")
    if fecha_inicio < hoy - timedelta(days=MAX_DIAS_ATRAS):
        raise HTTPException(
            status_code=_422, detail=f"Solo se pueden registrar fechas de hasta {MAX_DIAS_ATRAS} días atrás"
        )
    if franjas:
        if fecha_inicio != fecha_fin:
            raise HTTPException(status_code=_422, detail="Una ausencia por horas tiene que ser de un solo día")
        desconocidas = [f for f in franjas if f not in franjas_centro]
        if desconocidas:
            raise HTTPException(status_code=_422, detail=f"Franjas que no existen: {', '.join(desconocidas)}")


async def docente_titular(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic, docente_id: str | None
) -> UsuarioPublic:
    """RF-2: el propio actor o, solo para gestores, otro docente activo."""
    if docente_id is None or docente_id == actor.id:
        return actor
    if not es_gestor(actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo jefatura o administración pueden registrar en nombre de otro docente",
        )
    titular = await usuario_service.get_by_id(db, docente_id) if ObjectId.is_valid(docente_id) else None
    if titular is None or titular.estado != UsuarioEstado.activo:
        raise HTTPException(status_code=_422, detail="El docente indicado no existe o no está activo")
    return titular


async def con_solape(
    db: AsyncIOMotorDatabase,
    docente_ids: Sequence[str],
    fecha_inicio: date,
    fecha_fin: date,
    franjas: Sequence[str],
) -> list[str]:
    """Ids de los docentes que ya tienen una ausencia o comisión no anulada que coincide (RF-1)."""
    nuevo = {"fecha_inicio": fecha_inicio.isoformat(), "fecha_fin": fecha_fin.isoformat(), "franjas": list(franjas)}
    filtro = {**filtro_vigentes(nuevo["fecha_inicio"], nuevo["fecha_fin"]), "docente_id": {"$in": list(docente_ids)}}
    afectados: list[str] = []
    for coleccion in COLECCIONES_EXPEDIENTE:
        async for doc in db[coleccion].find(filtro, {"docente_id": 1, "fecha_inicio": 1, "fecha_fin": 1, "franjas": 1}):
            if flujo_firma.solapa(nuevo, doc) and doc["docente_id"] not in afectados:
                afectados.append(doc["docente_id"])
    return afectados


async def error_solape(db: AsyncIOMotorDatabase, actor: UsuarioPublic, afectados: Sequence[str]) -> HTTPException:
    if list(afectados) == [actor.id]:
        detail = "Ya tienes una ausencia o comisión que coincide con esas fechas y horas"
    else:
        nombres = await nombres_de(db, afectados)
        quienes = ", ".join(nombres.get(i, i) for i in afectados)
        detail = f"Ya hay una ausencia o comisión que coincide con esas fechas y horas: {quienes}"
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


async def auditar_altas(
    db: AsyncIOMotorDatabase,
    coleccion: str,
    docs: Sequence[dict[str, Any]],
    *,
    accion: str,
    recurso_tipo: str,
    actor: UsuarioPublic,
) -> None:
    """Una entrada por expediente; si la auditoría falla se borran las altas (CA-10) y se propaga el 503."""
    try:
        for doc in docs:
            await auditoria_service.record_required(
                db,
                accion=accion,
                usuario_id=actor.id,
                usuario_nombre=actor.name,
                recurso_tipo=recurso_tipo,
                recurso_id=str(doc["_id"]),
                detalle=detalle_auditoria(doc),
            )
    except HTTPException:
        await db[coleccion].delete_many({"_id": {"$in": [d["_id"] for d in docs]}})
        raise


def detalle_auditoria(doc: dict[str, Any]) -> dict[str, Any]:
    """Sin el motivo: puede contener datos de salud (F3-05 §8)."""
    detalle = {
        "docente_id": doc["docente_id"],
        "estado": doc["estado"],
        "fecha_inicio": doc["fecha_inicio"],
        "fecha_fin": doc["fecha_fin"],
        "franjas": doc.get("franjas") or [],
    }
    for campo in ("tipo", "actividad_id"):
        if doc.get(campo):
            detalle[campo] = doc[campo]
    return detalle


# --- Lectura -------------------------------------------------------------------------------


async def cargar(db: AsyncIOMotorDatabase, coleccion: str, expediente_id: str, no_encontrado: str) -> dict[str, Any]:
    doc = await db[coleccion].find_one({"_id": ObjectId(expediente_id)}) if ObjectId.is_valid(expediente_id) else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=no_encontrado)
    return doc


def exigir_dueno_o_gestor(doc: dict[str, Any], actor: UsuarioPublic, prohibido: str) -> None:
    if doc["docente_id"] != actor.id and not es_gestor(actor):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=prohibido)


async def promover(
    db: AsyncIOMotorDatabase, coleccion: str, doc: dict[str, Any], momento: datetime, franjas: Sequence[Franja]
) -> dict[str, Any]:
    """
    Promoción perezosa (D-1) antes de devolver o modificar: guarda el nuevo estado con una
    actualización condicional para que dos peticiones simultáneas no lo apliquen dos veces.
    """
    nuevo = flujo_firma.avanzar(doc, momento, franjas)
    if nuevo is None:
        return doc
    res = await db[coleccion].update_one(
        {"_id": doc["_id"], "estado": doc["estado"]},
        {"$set": {"estado": nuevo, "actualizado_en": momento}},
    )
    if res.modified_count:
        doc = {**doc, "estado": nuevo, "actualizado_en": momento}
        await _tras_cambio(db, doc, nuevo)
        return doc
    return await db[coleccion].find_one({"_id": doc["_id"]}) or doc


async def promover_pendientes(
    db: AsyncIOMotorDatabase, coleccion: str, filtro: dict[str, Any], momento: datetime, franjas: Sequence[Franja]
) -> None:
    """Aplica la promoción a las genéricas `registrada` que ya pueden haber terminado (para listar y filtrar)."""
    hoy = momento.astimezone(flujo_firma.ZONA_CENTRO).date().isoformat()
    candidatas = {
        **filtro,
        "tipo": flujo_firma.GENERICA,
        "estado": flujo_firma.REGISTRADA,
        "fecha_fin": {"$lte": hoy},
    }
    async for doc in db[coleccion].find(candidatas):
        await promover(db, coleccion, doc, momento, franjas)


async def _a_modelos(db: AsyncIOMotorDatabase, docs: Sequence[dict[str, Any]], franjas: Sequence[Franja]) -> list[Ausencia]:
    ids = {d.get(c) for d in docs for c in ("docente_id", "registrada_por_id", "anulada_por_id")}
    nombres = await nombres_de(db, ids)
    modelos = []
    for doc in docs:
        inicio_en, fin_en = flujo_firma.inicio_y_fin(doc, franjas)
        modelos.append(doc_to_ausencia(doc, inicio_en=inicio_en, fin_en=fin_en, nombres=nombres))
    return modelos


# --- Casos de uso --------------------------------------------------------------------------


async def _participantes(db: AsyncIOMotorDatabase, titular: UsuarioPublic, ids: Sequence[str]) -> list[str]:
    """RF-3: el titular siempre primero; el resto, usuarios activos (si alguno no lo es → 422 con nombres)."""
    otros = [i for i in ids if i != titular.id]
    validos = {i: await usuario_service.get_by_id(db, i) if ObjectId.is_valid(i) else None for i in otros}
    malos = [i for i, u in validos.items() if u is None or u.estado != UsuarioEstado.activo]
    if malos:
        nombres = await nombres_de(db, malos)
        quienes = ", ".join(nombres.get(i, i) for i in malos)
        raise HTTPException(status_code=_422, detail=f"Participantes que no existen o no están activos: {quienes}")
    return [titular.id, *otros]


async def crear(db: AsyncIOMotorDatabase, payload: AusenciaCreate, actor: UsuarioPublic) -> Ausencia:
    """
    RF-1…RF-3: alta de una ausencia del actor o, si es gestor, de otro docente. En una extraescolar se
    crea una ausencia por participante con el mismo `actividad_id`, todo o nada (D-5); se devuelve la
    del titular.
    """
    momento = ahora()
    franjas = await franja_service.listar(db)
    titular = await docente_titular(db, actor, payload.docente_id)
    validar_fechas_y_franjas(
        payload.fecha_inicio,
        payload.fecha_fin,
        payload.franjas,
        hoy=momento.astimezone(flujo_firma.ZONA_CENTRO).date(),
        franjas_centro={f.id: f for f in franjas},
    )
    extraescolar = payload.tipo == AusenciaTipo.extraescolar
    if extraescolar:
        if payload.actividad is None or payload.participantes is None:
            raise HTTPException(
                status_code=_422, detail="En una extraescolar son obligatorios la actividad y los participantes"
            )
        docentes = await _participantes(db, titular, payload.participantes)
    elif payload.actividad is not None or payload.participantes is not None:
        raise HTTPException(status_code=_422, detail="actividad y participantes solo se admiten en extraescolar")
    else:
        docentes = [titular.id]

    afectados = await con_solape(db, docentes, payload.fecha_inicio, payload.fecha_fin, payload.franjas)
    if afectados:
        raise await error_solape(db, actor, afectados)

    comun: dict[str, Any] = {
        "tipo": payload.tipo.value,
        "fecha_inicio": payload.fecha_inicio.isoformat(),
        "fecha_fin": payload.fecha_fin.isoformat(),
        "franjas": list(payload.franjas),
        "motivo": payload.motivo,
        "actividad": payload.actividad if extraescolar else None,
        "actividad_id": str(ObjectId()) if extraescolar else None,
        "registrada_por_id": actor.id,
        "justificante": None,
        "firmada": False,
        "firma_proveedor": None,
        "firmada_en": None,
        "documento_id": None,
        "documento_sha256": None,
        "creado_en": momento,
        "actualizado_en": momento,
    }
    _, fin = flujo_firma.inicio_y_fin(comun, franjas)
    comun["estado"] = flujo_firma.estado_inicial(comun["tipo"], fin, momento)
    docs = [{**comun, "docente_id": docente_id} for docente_id in docentes]

    res = await db[COLLECTION].insert_many(docs)
    for doc, _id in zip(docs, res.inserted_ids):
        doc["_id"] = _id
    await auditar_altas(db, COLLECTION, docs, accion="ausencias.crear", recurso_tipo="ausencia", actor=actor)
    for doc in docs:
        await _tras_cambio(db, doc, "creada")
    return (await _a_modelos(db, docs[:1], franjas))[0]


async def listar(
    db: AsyncIOMotorDatabase,
    actor: UsuarioPublic,
    *,
    alcance: str = "propias",
    docente_id: str | None = None,
    tipo: str | None = None,
    estado: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    actividad_id: str | None = None,
    page: int = 1,
    limit: int = 10,
) -> AusenciaPaginated:
    """RF-6: listado paginado por `fecha_inicio` descendente, con los estados ya promovidos."""
    filtro = filtro_listado(
        actor, alcance=alcance, docente_id=docente_id, estado=None, desde=desde, hasta=hasta
    )
    if tipo:
        filtro["tipo"] = tipo
    if actividad_id:
        filtro["actividad_id"] = actividad_id

    momento = ahora()
    franjas = await franja_service.listar(db)
    await promover_pendientes(db, COLLECTION, filtro, momento, franjas)
    if estado:
        filtro["estado"] = estado

    total = await db[COLLECTION].count_documents(filtro)
    cursor = (
        db[COLLECTION]
        .find(filtro)
        .sort([("fecha_inicio", DESCENDING), ("_id", DESCENDING)])
        .skip((page - 1) * limit)
        .limit(limit)
    )
    docs = [doc async for doc in cursor]
    return AusenciaPaginated(items=await _a_modelos(db, docs, franjas), page=page, limit=limit, total=total)


def filtro_listado(
    actor: UsuarioPublic,
    *,
    alcance: str,
    docente_id: str | None,
    estado: str | None,
    desde: date | None,
    hasta: date | None,
) -> dict[str, Any]:
    """Filtro común de `GET /ausencias` y `GET /comisiones` (alcance, docente y rango)."""
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=_422, detail="desde no puede ser posterior a hasta")
    filtro: dict[str, Any] = {}
    if alcance == "todas":
        if not es_gestor(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo jefatura o administración pueden ver los expedientes de todo el profesorado",
            )
        if docente_id:
            filtro["docente_id"] = docente_id
    else:
        if docente_id and docente_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Para ver los expedientes de otro docente usa alcance=todas",
            )
        filtro["docente_id"] = actor.id
    if desde:
        filtro["fecha_fin"] = {"$gte": desde.isoformat()}
    if hasta:
        filtro["fecha_inicio"] = {"$lte": hasta.isoformat()}
    if estado:
        filtro["estado"] = estado
    return filtro


async def obtener(db: AsyncIOMotorDatabase, actor: UsuarioPublic, ausencia_id: str) -> Ausencia:
    """RF-8: detalle para el dueño y los gestores."""
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    exigir_dueno_o_gestor(doc, actor, "No puedes ver la ausencia de otro docente")
    franjas = await franja_service.listar(db)
    doc = await promover(db, COLLECTION, doc, ahora(), franjas)
    return (await _a_modelos(db, [doc], franjas))[0]


# --- Anulación (RF-7) ----------------------------------------------------------------------


async def _hay_guardias_cubiertas(db: AsyncIOMotorDatabase, docs: Sequence[dict[str, Any]]) -> bool:
    """
    Comprobación previa para anular varias a la vez (actividad entera, todo o nada): `retirar_guardias_de`
    ya da 409 con guardias cubiertas, pero lo haría a mitad de la lista. Como un docente no puede tener
    dos expedientes no anulados que se solapen (RF-1), toda guardia cubierta en su rango es de este.
    """
    for doc in docs:
        filtro: dict[str, Any] = {
            "ausente_id": doc["docente_id"],
            "fecha": {"$gte": doc["fecha_inicio"], "$lte": doc["fecha_fin"]},
            "estado": "cubierta",
        }
        if doc.get("franjas"):
            filtro["franja"] = {"$in": doc["franjas"]}
        if await db[guardia_service.COLLECTION].find_one(filtro, {"_id": 1}):
            return True
    return False


async def anular_expedientes(
    db: AsyncIOMotorDatabase,
    coleccion: str,
    docs: Sequence[dict[str, Any]],
    actor: UsuarioPublic,
    *,
    momento: datetime,
    franjas: Sequence[Franja],
    motivo: str | None,
    accion: str,
    recurso_tipo: str,
    sujeto: str,
) -> list[dict[str, Any]]:
    """
    Anula uno o varios expedientes (ausencias o comisiones), todo o nada:
    1. transición válida para todos (409) y, si no es gestor, antes del inicio (403);
    2. retira sus guardias (G-2) ANTES de marcarlos `anulada` (409 si alguna ya está cubierta);
    3. guarda con actualización condicional sobre el estado leído y audita; si algo falla, los
       anulados vuelven a su estado anterior. Las guardias retiradas no se recrean: jefatura las
       vuelve a generar al asignar el día si la ausencia sigue vigente.
    """
    for doc in docs:
        flujo_firma.exigir_transicion(doc, flujo_firma.ANULACION, sujeto=sujeto)
    if not es_gestor(actor):
        for doc in docs:
            inicio, _ = flujo_firma.inicio_y_fin(doc, franjas)
            if momento >= inicio:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"{sujeto} ya ha empezado: solo jefatura o administración pueden anularla",
                )
    if len(docs) > 1 and await _hay_guardias_cubiertas(db, docs):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya hay guardias realizadas para esta ausencia")

    for doc in docs:
        await guardia_service.retirar_guardias_de(
            db,
            doc["docente_id"],
            date.fromisoformat(doc["fecha_inicio"]),
            date.fromisoformat(doc["fecha_fin"]),
            doc.get("franjas") or [],
            excluir_expediente_id=str(doc["_id"]),
        )

    cambios = {
        "estado": flujo_firma.ANULADA,
        "anulada_en": momento,
        "anulada_por_id": actor.id,
        "motivo_anulacion": motivo,
        "actualizado_en": momento,
    }
    anulados: list[dict[str, Any]] = []
    try:
        for doc in docs:
            res = await db[coleccion].update_one({"_id": doc["_id"], "estado": doc["estado"]}, {"$set": cambios})
            if not res.modified_count:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"{sujeto} ha cambiado mientras se anulaba; vuelve a intentarlo",
                )
            anulados.append(doc)
        for doc in docs:
            await auditoria_service.record_required(
                db,
                accion=accion,
                usuario_id=actor.id,
                usuario_nombre=actor.name,
                recurso_tipo=recurso_tipo,
                recurso_id=str(doc["_id"]),
                detalle={**detalle_auditoria(doc), "estado_anterior": doc["estado"]},
            )
    except HTTPException:
        for doc in anulados:
            await db[coleccion].update_one(
                {"_id": doc["_id"], "estado": flujo_firma.ANULADA},
                {
                    "$set": {"estado": doc["estado"], "actualizado_en": doc.get("actualizado_en")},
                    "$unset": {"anulada_en": "", "anulada_por_id": "", "motivo_anulacion": ""},
                },
            )
        raise

    resultado = [{**doc, **cambios} for doc in docs]
    for doc in resultado:
        await _tras_cambio(db, doc, "anulada")
    return resultado


async def anular(
    db: AsyncIOMotorDatabase,
    actor: UsuarioPublic,
    ausencia_id: str,
    *,
    motivo: str | None = None,
    actividad: bool = False,
) -> Ausencia:
    """RF-7: el dueño antes del inicio; los gestores siempre que no sea final. `actividad=True`: la extraescolar entera."""
    momento = ahora()
    franjas = await franja_service.listar(db)
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    exigir_dueno_o_gestor(doc, actor, "No puedes anular la ausencia de otro docente")
    doc = await promover(db, COLLECTION, doc, momento, franjas)

    docs = [doc]
    if actividad:
        if not es_gestor(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo jefatura o administración pueden anular la actividad entera",
            )
        if not doc.get("actividad_id"):
            raise HTTPException(status_code=_422, detail="Solo se puede anular la actividad entera en una extraescolar")
        # Las ya anuladas por separado no impiden anular el resto de la actividad.
        docs = [
            await promover(db, COLLECTION, d, momento, franjas)
            async for d in db[COLLECTION].find({"actividad_id": doc["actividad_id"], "estado": {"$ne": flujo_firma.ANULADA}})
        ]
        if not docs:
            flujo_firma.exigir_transicion(doc, flujo_firma.ANULACION)

    anulados = await anular_expedientes(
        db,
        COLLECTION,
        docs,
        actor,
        momento=momento,
        franjas=franjas,
        motivo=motivo,
        accion="ausencias.anular",
        recurso_tipo="ausencia",
        sujeto="La ausencia",
    )
    pedido = next((d for d in anulados if d["_id"] == doc["_id"]), anulados[0])
    return (await _a_modelos(db, [pedido], franjas))[0]


# --- Consulta para guardias (RF-9) ---------------------------------------------------------


async def ausencias_en_franja(db: AsyncIOMotorDatabase, fecha: date, franja: str) -> list[dict[str, Any]]:
    """
    Ausencias y comisiones no anuladas que cubren `(fecha, franja)` (lista de franjas vacía = día
    completo). Cada documento lleva `coleccion` (`ausencias` | `comisiones`). Las guardias no dependen
    de esta función: leen con `ausencias_consulta.ausentes_en` (G-1), que aplica el mismo criterio.
    """
    filtro = {
        **filtro_vigentes(fecha.isoformat()),
        "$or": [{"franjas": franja}, {"franjas": {"$size": 0}}, {"franjas": {"$exists": False}}, {"franjas": None}],
    }
    encontrados: list[dict[str, Any]] = []
    for coleccion in COLECCIONES_EXPEDIENTE:
        async for doc in db[coleccion].find(filtro).sort([("fecha_inicio", ASCENDING), ("_id", ASCENDING)]):
            encontrados.append({**doc, "coleccion": coleccion})
    return encontrados


# --- Justificante (RF-4) -------------------------------------------------------------------

BUCKET_JUSTIFICANTES = "justificantes"
FORMATOS_JUSTIFICANTE = ("pdf", "jpg", "png")
MAX_MOTIVO = 500


def _bucket_justificantes(db: AsyncIOMotorDatabase) -> AsyncIOMotorGridFSBucket:
    return AsyncIOMotorGridFSBucket(db, bucket_name=BUCKET_JUSTIFICANTES)


def _fecha_hora(momento: datetime) -> str:
    local = momento.astimezone(flujo_firma.ZONA_CENTRO)
    return f"{local:%d/%m/%Y} a las {local:%H:%M}"


async def subir_justificante(
    db: AsyncIOMotorDatabase,
    actor: UsuarioPublic,
    ausencia_id: str,
    archivo: UploadFile,
    motivo: str | None,
) -> Ausencia:
    """
    RF-4: solo el dueño (también 403 a gestores), solo genérica en `pendiente_justificante`. Valida el
    archivo como los adjuntos de tickets, lo guarda en GridFS y la ausencia pasa a `pendiente_firma`.
    Un solo justificante: después la acción deja de ser válida (409).
    """
    momento = ahora()
    franjas = await franja_service.listar(db)
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    if doc["docente_id"] != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Solo la persona titular puede subir el justificante"
        )
    doc = await promover(db, COLLECTION, doc, momento, franjas)
    if doc["tipo"] != flujo_firma.GENERICA:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Solo las ausencias genéricas llevan justificante")
    if doc["estado"] == flujo_firma.REGISTRADA:
        _, fin = flujo_firma.inicio_y_fin(doc, franjas)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Podrás subir el justificante a partir del {_fecha_hora(fin)}",
        )
    flujo_firma.exigir_transicion(doc, flujo_firma.JUSTIFICANTE)

    motivo = (motivo or "").strip() or None
    if motivo and len(motivo) > MAX_MOTIVO:
        raise HTTPException(status_code=_422, detail=f"El motivo no puede superar {MAX_MOTIVO} caracteres")
    if motivo is None and not doc.get("motivo"):
        raise HTTPException(status_code=_422, detail="Indica el motivo de la ausencia junto con el justificante")

    datos, nombre, formato = await adjunto_service.leer_validado(
        archivo,
        FORMATOS_JUSTIFICANTE,
        no_permitido="Formato no permitido: el justificante tiene que ser PDF, JPG o PNG",
    )
    mime = adjunto_service.FORMATOS[formato].mime
    archivo_id = await _bucket_justificantes(db).upload_from_stream(
        nombre,
        datos,
        metadata={"ausencia_id": str(doc["_id"]), "docente_id": doc["docente_id"], "nombre": nombre, "mime": mime},
    )
    justificante = {"archivo_id": str(archivo_id), "nombre": nombre, "mime": mime, "tamano": len(datos), "subido_en": momento}
    cambios = {
        "justificante": justificante,
        "estado": flujo_firma.PENDIENTE_FIRMA,
        "motivo": motivo or doc.get("motivo"),
        "actualizado_en": momento,
    }
    res = await db[COLLECTION].update_one(
        {"_id": doc["_id"], "estado": flujo_firma.PENDIENTE_JUSTIFICANTE, "justificante": None}, {"$set": cambios}
    )
    if not res.modified_count:
        await _bucket_justificantes(db).delete(archivo_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="La ausencia ha cambiado mientras se subía el justificante"
        )
    try:
        await auditoria_service.record_required(
            db,
            accion="ausencias.justificante",
            usuario_id=actor.id,
            usuario_nombre=actor.name,
            recurso_tipo="ausencia",
            recurso_id=str(doc["_id"]),
            detalle={"nombre": nombre, "mime": mime, "tamano": len(datos)},
        )
    except HTTPException:
        await db[COLLECTION].update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "justificante": None,
                    "estado": doc["estado"],
                    "motivo": doc.get("motivo"),
                    "actualizado_en": doc.get("actualizado_en"),
                }
            },
        )
        await _bucket_justificantes(db).delete(archivo_id)
        raise
    return (await _a_modelos(db, [{**doc, **cambios}], franjas))[0]


async def leer_justificante(
    db: AsyncIOMotorDatabase, actor: UsuarioPublic, ausencia_id: str
) -> tuple[bytes, str, str]:
    """
    RF-5: (contenido, nombre, mime) para el dueño y los gestores. Puede contener datos de salud
    (RGPD art. 9): cada descarga por alguien que no es el dueño se audita antes de entregarla.
    """
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    exigir_dueno_o_gestor(doc, actor, "No puedes ver el justificante de otro docente")
    justificante = doc.get("justificante")
    if not justificante:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="La ausencia no tiene justificante")
    if doc["docente_id"] != actor.id:
        await auditoria_service.record_required(
            db,
            accion="ausencias.justificante.leer",
            usuario_id=actor.id,
            usuario_nombre=actor.name,
            recurso_tipo="ausencia",
            recurso_id=str(doc["_id"]),
            detalle={"docente_id": doc["docente_id"], "nombre": justificante["nombre"]},
        )
    stream = await _bucket_justificantes(db).open_download_stream(ObjectId(justificante["archivo_id"]))
    return await stream.read(), justificante["nombre"], justificante["mime"]


# --- PDF (RF-12) ---------------------------------------------------------------------------


async def documento_pdf(
    db: AsyncIOMotorDatabase,
    doc: dict[str, Any],
    franjas: Sequence[Franja],
    momento: datetime,
    *,
    sujeto: str,
    firma: bytes | None = None,
) -> bytes:
    """
    PDF del expediente (ausencia o comisión). Firmado: el PDF guardado, byte a byte (su SHA-256 es
    `documento_sha256`). Sin firmar: se genera al vuelo, sin guardarlo, con los datos actuales del
    perfil del docente; con `firma` se genera el definitivo para firmar. Anulado → 409.
    """
    if doc["estado"] == flujo_firma.ANULADA:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"{sujeto} está anulada: no tiene un documento válido"
        )
    if doc["estado"] == flujo_firma.FIRMADA and doc.get("documento_id"):
        return await firma_service.leer_documento(db, doc["documento_id"])
    docente = await usuario_service.get_by_id(db, doc["docente_id"])
    if docente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No se encuentra el docente del expediente")
    participantes = (
        await db[COLLECTION].count_documents({"actividad_id": doc["actividad_id"], "estado": {"$ne": flujo_firma.ANULADA}})
        if doc.get("actividad_id")
        else None
    )
    return pdf_service.generar_pdf(doc, docente, franjas, ahora=momento, firma=firma, participantes=participantes)


async def pdf(db: AsyncIOMotorDatabase, actor: UsuarioPublic, ausencia_id: str) -> bytes:
    """RF-12: PDF de la ausencia para el dueño y los gestores."""
    momento = ahora()
    franjas = await franja_service.listar(db)
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    exigir_dueno_o_gestor(doc, actor, "No puedes ver el PDF de la ausencia de otro docente")
    doc = await promover(db, COLLECTION, doc, momento, franjas)
    return await documento_pdf(db, doc, franjas, momento, sujeto="La ausencia")


# --- Firma manuscrita (RF-13) --------------------------------------------------------------


async def firmar_expediente(
    db: AsyncIOMotorDatabase,
    coleccion: str,
    doc: dict[str, Any],
    actor: UsuarioPublic,
    payload: FirmaRequest,
    *,
    momento: datetime,
    franjas: Sequence[Franja],
    accion: str,
    recurso_tipo: str,
    sujeto: str,
) -> dict[str, Any]:
    """
    Firma de una ausencia o comisión: solo el dueño (403 también a gestores: nadie firma por otro),
    en `pendiente_firma` (409), AutoFirma → 501, sin DNI en el perfil → 409, imagen inválida → 422.
    Se genera el PDF definitivo con la firma, se guarda en GridFS con su SHA-256 y el expediente pasa
    a `firmada`. Si algo falla después de guardar, se borra el PDF y el expediente no cambia.
    """
    if doc["docente_id"] != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Solo la persona titular puede firmar: nadie firma por otra"
        )
    flujo_firma.exigir_transicion(doc, flujo_firma.FIRMA, sujeto=sujeto)
    if payload.proveedor == FirmaProveedor.autofirma:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="La firma con AutoFirma no está disponible; usa la firma manuscrita",
        )
    if not (actor.dni or "").strip():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Completa tu DNI en Mi perfil antes de firmar")
    png = firma_service.validar_firma(payload.firma_base64)

    contenido = await documento_pdf(db, doc, franjas, momento, sujeto=sujeto, firma=png)
    documento_id = await firma_service.guardar_documento(
        db,
        contenido,
        nombre=f"{recurso_tipo}-{doc['_id']}.pdf",
        metadata={"tipo_expediente": recurso_tipo, "expediente_id": str(doc["_id"]), "docente_id": doc["docente_id"]},
    )
    cambios = {
        "estado": flujo_firma.FIRMADA,
        "firmada": True,
        "firma_proveedor": FirmaProveedor.manuscrita.value,
        "firmada_en": momento,
        "documento_id": documento_id,
        "documento_sha256": firma_service.sha256(contenido),
        "actualizado_en": momento,
    }
    res = await db[coleccion].update_one({"_id": doc["_id"], "estado": flujo_firma.PENDIENTE_FIRMA}, {"$set": cambios})
    if not res.modified_count:
        await firma_service.borrar_documento(db, documento_id)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{sujeto} ha cambiado mientras se firmaba")
    try:
        await auditoria_service.record_required(
            db,
            accion=accion,
            usuario_id=actor.id,
            usuario_nombre=actor.name,
            recurso_tipo=recurso_tipo,
            recurso_id=str(doc["_id"]),
            detalle={"proveedor": FirmaProveedor.manuscrita.value, "documento_sha256": cambios["documento_sha256"]},
        )
    except HTTPException:
        await db[coleccion].update_one(
            {"_id": doc["_id"], "estado": flujo_firma.FIRMADA},
            {
                "$set": {
                    "estado": doc["estado"],
                    "firmada": False,
                    "firma_proveedor": None,
                    "firmada_en": None,
                    "documento_id": None,
                    "documento_sha256": None,
                    "actualizado_en": doc.get("actualizado_en"),
                }
            },
        )
        await firma_service.borrar_documento(db, documento_id)
        raise
    firmado = {**doc, **cambios}
    await _tras_cambio(db, firmado, "firmada")
    return firmado


async def firmar(db: AsyncIOMotorDatabase, actor: UsuarioPublic, ausencia_id: str, payload: FirmaRequest) -> Ausencia:
    """RF-13 para ausencias."""
    momento = ahora()
    franjas = await franja_service.listar(db)
    doc = await cargar(db, COLLECTION, ausencia_id, "Ausencia no encontrada")
    if doc["docente_id"] == actor.id:
        doc = await promover(db, COLLECTION, doc, momento, franjas)
    firmado = await firmar_expediente(
        db,
        COLLECTION,
        doc,
        actor,
        payload,
        momento=momento,
        franjas=franjas,
        accion="ausencias.firmar",
        recurso_tipo="ausencia",
        sujeto="La ausencia",
    )
    return (await _a_modelos(db, [firmado], franjas))[0]
