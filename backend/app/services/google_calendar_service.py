"""Integración con Google Calendar por usuario (F4-02): conexión, desconexión, cola y sincronización.

Las guardias asignadas se encolan (*outbox*, RF-6/RF-7); el trabajador las reconcilia contra el
Calendar de cada docente de forma idempotente (RF-8 a RF-11).
"""

import asyncio
import hashlib
import logging
import secrets
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument

from app.core.cifrado import CredencialesNoDisponibles, cifrar, descifrar
from app.core.config import get_settings
from app.core.database import get_redis
from app.models.google_calendar import GoogleCalendarEstado
from app.models.usuario import UsuarioPublic, utcnow
from app.models.franja import Franja
from app.services import auditoria_service, franja_service, google_calendar_api, google_oauth, guardia_service
from app.services.google_calendar_api import CalendarioNoEncontrado
from app.services.google_oauth import ErrorAutorizacion, ErrorTemporal

logger = logging.getLogger(__name__)

CONEXIONES = "google_conexiones"
PENDIENTES = "calendar_pendientes"
REVOCACIONES = "google_revocaciones_pendientes"
STATE_PREFIJO = "gcal:state:"
STATE_TTL_S = 600
_ESPERA_MAX_S = 6 * 3600

MSG_NO_CONFIGURADO = "La sincronización con Google Calendar no está configurada en este servidor"
MSG_INFO = "Debes leer y aceptar la información sobre el tratamiento de tus datos"
MSG_STATE = "La autorización ha caducado; vuelve a intentarlo"
MSG_CUENTA = "Conecta la misma cuenta de Google con la que entras en la intranet"
MSG_AMBITO = "Hace falta el permiso de calendario para sincronizar"
MSG_REFRESH = "Vuelve a conectar y acepta los permisos"
MSG_YA_CONECTADO = "Google Calendar ya está conectado"
MSG_GOOGLE = "Google no responde ahora mismo; inténtalo de nuevo más tarde"
MSG_ID_TOKEN = "No se ha podido verificar la cuenta de Google"


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[CONEXIONES].create_index("usuario_id", unique=True)
    await db[PENDIENTES].create_index("guardia_id", unique=True)
    await db[PENDIENTES].create_index("proximo_intento")
    await db[REVOCACIONES].create_index("proximo_intento")


def _http(codigo: int, detalle: str) -> HTTPException:
    return HTTPException(status_code=codigo, detail=detalle)


# --- Estado ---------------------------------------------------------------------------------------


def _a_estado(doc: dict[str, Any]) -> GoogleCalendarEstado:
    if doc.get("estado") == "error":
        return GoogleCalendarEstado(
            estado="error", motivo=doc.get("motivo"), email=doc.get("email"), conectado_en=doc.get("conectado_en")
        )
    return GoogleCalendarEstado(
        estado="conectado",
        email=doc.get("email"),
        conectado_en=doc.get("conectado_en"),
        calendario_nombre=google_calendar_api.NOMBRE_CALENDARIO,
    )


async def marcar_error(db: AsyncIOMotorDatabase, usuario_id: str, motivo: str) -> None:
    """Deja la conexión en `error` (RF-11); el usuario debe volver a conectar."""
    await db[CONEXIONES].update_one(
        {"usuario_id": usuario_id},
        {"$set": {"estado": "error", "motivo": motivo, "actualizado_en": utcnow()}},
    )
    google_oauth.olvidar_access_token(usuario_id)


async def estado(db: AsyncIOMotorDatabase, usuario_id: str) -> GoogleCalendarEstado:
    """RF-1. Nunca incluye tokens."""
    if not get_settings().calendar_configurado:
        return GoogleCalendarEstado(estado="no-configurado")
    doc = await db[CONEXIONES].find_one({"usuario_id": usuario_id})
    if doc is None:
        return GoogleCalendarEstado(estado="desconectado")
    if doc.get("estado") == "conectado":
        try:
            descifrar(doc["refresh_token_cifrado"], doc["nonce"], doc["key_version"], usuario_id)
        except CredencialesNoDisponibles:
            await marcar_error(db, usuario_id, "credenciales-no-disponibles")
            doc = {**doc, "estado": "error", "motivo": "credenciales-no-disponibles"}
    return _a_estado(doc)


# --- Autorización ---------------------------------------------------------------------------------


async def iniciar_autorizacion(
    usuario_id: str, *, informacion_aceptada: bool, version_informacion: str
) -> dict[str, Any]:
    """RF-2. El valor guardado en Redis es `<usuario_id>:<version_informacion>`."""
    ajustes = get_settings()
    if not ajustes.calendar_configurado:
        raise _http(status.HTTP_409_CONFLICT, MSG_NO_CONFIGURADO)
    if not informacion_aceptada:
        raise _http(status.HTTP_422_UNPROCESSABLE_CONTENT, MSG_INFO)
    state = secrets.token_urlsafe(32)
    await get_redis().set(f"{STATE_PREFIJO}{state}", f"{usuario_id}:{version_informacion}", ex=STATE_TTL_S)
    return {
        "client_id": ajustes.google_calendar_client_id,
        "ambitos": list(google_oauth.AMBITOS),
        "state": state,
    }


async def _revocar_mejor_esfuerzo(*tokens: str | None) -> None:
    for token in tokens:
        if not token:
            continue
        try:
            await google_oauth.revocar(token)
        except ErrorTemporal:
            logger.warning("No se pudo revocar un token recién obtenido (Google no responde)")
        else:
            return


async def conectar(
    db: AsyncIOMotorDatabase, usuario: UsuarioPublic, *, code: str, state: str
) -> GoogleCalendarEstado:
    """RF-3, pasos 1 a 7."""
    ajustes = get_settings()
    if not ajustes.calendar_configurado:
        raise _http(status.HTTP_409_CONFLICT, MSG_NO_CONFIGURADO)
    previa = await db[CONEXIONES].find_one({"usuario_id": usuario.id})
    if previa is not None and previa.get("estado") == "conectado":
        raise _http(status.HTTP_409_CONFLICT, MSG_YA_CONECTADO)

    # 1. state de un solo uso y ligado al usuario.
    guardado = await get_redis().getdel(f"{STATE_PREFIJO}{state}")
    propietario, _, version_informacion = (guardado or "").partition(":")
    if not guardado or propietario != usuario.id:
        raise _http(status.HTTP_400_BAD_REQUEST, MSG_STATE)

    # 2. Intercambio del código.
    try:
        tokens = await google_oauth.intercambiar_codigo(code)
    except ErrorTemporal as exc:
        raise _http(status.HTTP_502_BAD_GATEWAY, MSG_GOOGLE) from exc
    except ErrorAutorizacion as exc:
        raise _http(status.HTTP_400_BAD_REQUEST, MSG_STATE) from exc
    access = tokens.get("access_token")
    refresh_nuevo = tokens.get("refresh_token")

    try:
        # 3. La cuenta de Google debe ser la del login.
        try:
            claims = await asyncio.to_thread(google_oauth.verificar_id_token, tokens.get("id_token") or "")
        except ValueError as exc:
            logger.warning("id_token de Calendar rechazado: %s", exc)
            raise _http(status.HTTP_422_UNPROCESSABLE_CONTENT, MSG_ID_TOKEN) from exc
        doc_usuario = await db["usuarios"].find_one({"_id": ObjectId(usuario.id)}, {"google_sub": 1})
        sub_login = (doc_usuario or {}).get("google_sub")
        if not sub_login or claims.get("sub") != sub_login:
            raise _http(status.HTTP_422_UNPROCESSABLE_CONTENT, MSG_CUENTA)

        # 4. Ámbito de calendario concedido.
        concedidos = str(tokens.get("scope") or "").split()
        if google_oauth.AMBITO_CALENDAR not in concedidos:
            raise _http(status.HTTP_422_UNPROCESSABLE_CONTENT, MSG_AMBITO)

        # 5. refresh_token: sin uno nuevo no hay nada que guardar. Una conexión previa `conectado`
        # (cuyo token sí serviría) ya se rechazó arriba con 409; una previa en `error` tiene un
        # token inservible, así que no se reutiliza: se pide volver a conectar con consentimiento.
        if not refresh_nuevo:
            raise _http(status.HTTP_422_UNPROCESSABLE_CONTENT, MSG_REFRESH)
        cifrado, nonce, version = cifrar(refresh_nuevo, usuario.id)
        if not access:
            raise _http(status.HTTP_502_BAD_GATEWAY, MSG_GOOGLE)

        # 6. Calendario propio (si ya había uno guardado se conserva; la sincronización lo recrea si falta).
        calendario_id = (previa or {}).get("calendario_id")
        if not calendario_id:
            try:
                calendario_id = await google_calendar_api.crear_calendario(access)
            except (ErrorTemporal, ErrorAutorizacion) as exc:
                logger.warning("No se pudo crear el calendario: %s", type(exc).__name__)
                raise _http(status.HTTP_502_BAD_GATEWAY, MSG_GOOGLE) from exc
    except HTTPException:
        # Lo que se obtuvo en esta autorización no se guarda: se revoca para no dejarlo huérfano.
        await _revocar_mejor_esfuerzo(refresh_nuevo, access)
        raise

    # 7. Guardar la conexión cifrada, auditar y encolar las guardias futuras.
    ahora = utcnow()
    ambitos = concedidos
    await db[CONEXIONES].update_one(
        {"usuario_id": usuario.id},
        {
            "$set": {
                "google_sub": claims.get("sub"),
                "email": claims.get("email"),
                "refresh_token_cifrado": cifrado,
                "nonce": nonce,
                "key_version": version,
                "ambitos": ambitos,
                "calendario_id": calendario_id,
                "estado": "conectado",
                "motivo": None,
                "conectado_en": ahora,
                "actualizado_en": ahora,
            }
        },
        upsert=True,
    )
    google_oauth.olvidar_access_token(usuario.id)
    google_oauth.guardar_access_token(usuario.id, access, int(tokens.get("expires_in") or 3600))
    await auditoria_service.record(
        db,
        accion="google.calendar.conectar",
        usuario_id=usuario.id,
        usuario_nombre=usuario.name,
        recurso_tipo="integracion",
        recurso_id="google-calendar",
        detalle={"version_informacion": version_informacion, "ambitos": ambitos},
    )
    try:
        await encolar_guardias_futuras(db, usuario.id)
    except Exception:
        logger.warning("No se pudieron encolar las guardias futuras de %s", usuario.id, exc_info=True)
    return await estado(db, usuario.id)


# --- Desconexión ----------------------------------------------------------------------------------


def _espera(intentos: int, base_s: int) -> timedelta:
    return timedelta(seconds=min(2**intentos * base_s, _ESPERA_MAX_S))


async def desconectar(db: AsyncIOMotorDatabase, usuario_id: str, origen: str = "usuario") -> None:
    """RF-4: idempotente. Conserva el calendario y los eventos ya creados."""
    doc = await db[CONEXIONES].find_one_and_delete({"usuario_id": usuario_id})
    google_oauth.olvidar_access_token(usuario_id)
    if doc is None:
        return
    # Los pendientes no se tocan: son por guardia y pueden incluir cambios de otros usuarios;
    # la reconciliación ignora a quien ya no tiene conexión.
    revocacion = "ok"
    try:
        refresh = descifrar(doc["refresh_token_cifrado"], doc["nonce"], doc["key_version"], usuario_id)
    except CredencialesNoDisponibles:
        refresh = None
        revocacion = "omitida"  # sin clave no hay nada que revocar
    if refresh is not None:
        try:
            await google_oauth.revocar(refresh)
        except ErrorTemporal:
            revocacion = "pendiente"
            ahora = utcnow()
            await db[REVOCACIONES].insert_one(
                {
                    "refresh_token_cifrado": doc["refresh_token_cifrado"],
                    "nonce": doc["nonce"],
                    "key_version": doc["key_version"],
                    "aad": usuario_id,
                    "intentos": 0,
                    "proximo_intento": ahora + _espera(0, 60),
                    "creado_en": ahora,
                }
            )
    await auditoria_service.record(
        db,
        accion="google.calendar.desconectar",
        usuario_id=usuario_id,
        recurso_tipo="integracion",
        recurso_id="google-calendar",
        detalle={"origen": origen, "revocacion": revocacion},
    )


async def reintentar_revocaciones(db: AsyncIOMotorDatabase) -> int:
    """Procesa las revocaciones vencidas (backoff). Devuelve cuántas se completaron."""
    ajustes = get_settings()
    hechas = 0
    async for doc in db[REVOCACIONES].find({"proximo_intento": {"$lte": utcnow()}}):
        try:
            refresh = descifrar(doc["refresh_token_cifrado"], doc["nonce"], doc["key_version"], doc["aad"])
        except CredencialesNoDisponibles:
            await db[REVOCACIONES].delete_one({"_id": doc["_id"]})
            continue
        try:
            await google_oauth.revocar(refresh)
        except ErrorTemporal:
            intentos = int(doc.get("intentos", 0)) + 1
            if intentos >= ajustes.calendar_sync_max_intentos:
                logger.warning("Revocación abandonada tras %s intentos (usuario %s)", intentos, doc["aad"])
                await db[REVOCACIONES].delete_one({"_id": doc["_id"]})
            else:
                await db[REVOCACIONES].update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"intentos": intentos, "proximo_intento": utcnow() + _espera(intentos, 60)}},
                )
            continue
        await db[REVOCACIONES].delete_one({"_id": doc["_id"]})
        hechas += 1
    return hechas


# --- Cola de pendientes ---------------------------------------------------------------------------


async def _encolar(db: AsyncIOMotorDatabase, guardia_id: str, huerfanos: dict[str, str] | None = None) -> None:
    ahora = utcnow()
    cambios: dict[str, Any] = {
        "$setOnInsert": {
            "intentos": 0,
            "bloqueado_hasta": None,
            "ultimo_error": None,
            "creado_en": ahora,
        },
        "$min": {"proximo_intento": ahora},
        # Cambia con cada encolado: así el trabajador no borra un cambio llegado mientras procesaba.
        "$inc": {"cambios": 1},
    }
    if huerfanos:
        # Eventos que quedan sin guardia (F3-06 RF-3): se borran aunque la guardia ya no exista.
        cambios["$set"] = {f"huerfanos.{usuario_id}": evento for usuario_id, evento in huerfanos.items()}
    await db[PENDIENTES].update_one({"guardia_id": guardia_id}, cambios, upsert=True)


async def encolar_guardia(
    db: AsyncIOMotorDatabase, guardia_id: str, huerfanos: dict[str, str] | None = None
) -> None:
    """Encola una guardia (sin duplicar, adelantando `proximo_intento`). Nunca lanza.

    `huerfanos` ({usuario_id: id_evento}) se pasa cuando la guardia se va a borrar (G-2).
    """
    try:
        await _encolar(db, str(guardia_id), huerfanos)
    except Exception as exc:  # encolar jamás debe romper la operación
        logger.warning("No se pudo encolar la guardia %s para Calendar: %s", guardia_id, type(exc).__name__)


async def encolar_guardias_futuras(db: AsyncIOMotorDatabase, usuario_id: str) -> None:
    """Encola las guardias desde hoy (Europe/Madrid) cuyo `cubre_id` es el usuario."""
    desde = guardia_service.hoy().isoformat()
    async for g in db[guardia_service.COLLECTION].find(
        {"cubre_id": usuario_id, "fecha": {"$gte": desde}}, {"_id": 1}
    ):
        await _encolar(db, str(g["_id"]))


# --- Sincronización (RF-8, RF-13) -----------------------------------------------------------------

_BLOQUEO_S = 120


def id_evento(guardia_id: str, usuario_id: str) -> str:
    """Id determinista (32 caracteres, válido en base32hex): un reintento nunca duplica el evento."""
    return "g" + hashlib.sha256(f"{guardia_id}:{usuario_id}".encode()).hexdigest()[:31]


def cuerpo_evento(guardia: dict[str, Any], franja: Franja) -> dict[str, Any]:
    """RF-13. Sin nombres de personas ni datos del alumnado."""
    fecha = guardia["fecha"] if isinstance(guardia["fecha"], str) else date.isoformat(guardia["fecha"])
    cuerpo: dict[str, Any] = {
        "status": "confirmed",
        "summary": f"Guardia · {franja.id}",
        "description": f"Guardia asignada en la intranet. Detalles: {get_settings().frontend_url}/guardias",
        "start": {"dateTime": f"{fecha}T{franja.inicio}:00", "timeZone": google_calendar_api.ZONA},
        "end": {"dateTime": f"{fecha}T{franja.fin}:00", "timeZone": google_calendar_api.ZONA},
        "visibility": "private",
        "transparency": "opaque",
    }
    if guardia.get("aula"):
        cuerpo["location"] = guardia["aula"]
    return cuerpo


Operacion = Callable[[str, str], Awaitable[None]]


async def _ejecutar(db: AsyncIOMotorDatabase, conexion: dict[str, Any], operacion: Operacion) -> bool:
    """Ejecuta `operacion(access_token, calendario_id)` con la conexión del usuario.

    Devuelve False si la conexión ha quedado en `error` (se omite a ese usuario). Los errores
    temporales se propagan. Un 401 se reintenta una vez con un access_token nuevo (RF-11); un
    calendario borrado se recrea y se repite una vez (RF-8).
    """
    usuario_id = conexion["usuario_id"]
    try:
        refresh = descifrar(conexion["refresh_token_cifrado"], conexion["nonce"], conexion["key_version"], usuario_id)
    except CredencialesNoDisponibles:
        await marcar_error(db, usuario_id, "credenciales-no-disponibles")
        return False
    calendario_id = conexion.get("calendario_id") or ""
    try:
        token = await google_oauth.access_token(usuario_id, refresh)
        try:
            await _con_calendario(db, usuario_id, token, calendario_id, operacion)
        except ErrorAutorizacion:
            token = await google_oauth.access_token(usuario_id, refresh, forzar=True)
            await _con_calendario(db, usuario_id, token, calendario_id, operacion)
    except ErrorAutorizacion:
        await marcar_error(db, usuario_id, "autorizacion-revocada")
        return False
    return True


async def _con_calendario(
    db: AsyncIOMotorDatabase, usuario_id: str, token: str, calendario_id: str, operacion: Operacion
) -> None:
    if not calendario_id:
        calendario_id = await _recrear_calendario(db, usuario_id, token)
    try:
        await operacion(token, calendario_id)
    except CalendarioNoEncontrado:
        nuevo = await _recrear_calendario(db, usuario_id, token)
        await operacion(token, nuevo)


async def _recrear_calendario(db: AsyncIOMotorDatabase, usuario_id: str, token: str) -> str:
    nuevo = await google_calendar_api.crear_calendario(token)
    await db[CONEXIONES].update_one({"usuario_id": usuario_id}, {"$set": {"calendario_id": nuevo}})
    return nuevo


async def _borrar_huerfanos(db: AsyncIOMotorDatabase, huerfanos: dict[str, str]) -> None:
    """F3-06 RF-3: borra los eventos de una guardia que ya no existe."""
    for usuario_id, evento in sorted(huerfanos.items()):
        conexion = await db[CONEXIONES].find_one({"usuario_id": usuario_id})
        if conexion is None or conexion.get("estado") != "conectado":
            continue

        async def borrar(token: str, calendario_id: str, _e: str = evento) -> None:
            await google_calendar_api.borrar_evento(token, calendario_id, _e)

        await _ejecutar(db, conexion, borrar)


async def reconciliar_guardia(
    db: AsyncIOMotorDatabase, guardia_id: str, huerfanos: dict[str, str] | None = None
) -> None:
    """RF-8: lleva el Calendar de los usuarios implicados al estado deseado. Idempotente."""
    if not ObjectId.is_valid(guardia_id):
        return
    guardia = await db[guardia_service.COLLECTION].find_one({"_id": ObjectId(guardia_id)})
    if guardia is None:
        if huerfanos:
            await _borrar_huerfanos(db, huerfanos)
        return
    deseado: str | None = guardia.get("cubre_id")
    implicados = set((guardia.get("calendar_eventos") or {}).keys())
    if deseado:
        implicados.add(deseado)
    franja: Franja | None = None
    for usuario_id in sorted(implicados):
        conexion = await db[CONEXIONES].find_one({"usuario_id": usuario_id})
        if conexion is None or conexion.get("estado") != "conectado":
            continue  # sin credenciales no se puede tocar su Calendar
        evento = id_evento(guardia_id, usuario_id)
        campo = f"calendar_eventos.{usuario_id}"
        if usuario_id == deseado:
            if franja is None:
                franja = (await franja_service.por_id(db)).get(guardia["franja"])
            if franja is None:
                logger.warning("La franja %s de la guardia %s ya no existe", guardia["franja"], guardia_id)
                continue
            cuerpo = cuerpo_evento(guardia, franja)

            async def poner(token: str, calendario_id: str, _e: str = evento, _c: dict[str, Any] = cuerpo) -> None:
                await google_calendar_api.poner_evento(token, calendario_id, _e, _c)

            if await _ejecutar(db, conexion, poner):
                await db[guardia_service.COLLECTION].update_one(
                    {"_id": guardia["_id"]}, {"$set": {campo: evento}}
                )
        else:

            async def borrar(token: str, calendario_id: str, _e: str = evento) -> None:
                await google_calendar_api.borrar_evento(token, calendario_id, _e)

            if await _ejecutar(db, conexion, borrar):
                await db[guardia_service.COLLECTION].update_one({"_id": guardia["_id"]}, {"$unset": {campo: ""}})


# --- Procesado de la cola (RF-9, RF-10) -------------------------------------------------------------


async def _reclamar(db: AsyncIOMotorDatabase) -> dict[str, Any] | None:
    ahora = utcnow()
    return await db[PENDIENTES].find_one_and_update(
        {
            "proximo_intento": {"$lte": ahora},
            "$or": [{"bloqueado_hasta": None}, {"bloqueado_hasta": {"$lte": ahora}}],
        },
        {"$set": {"bloqueado_hasta": ahora + timedelta(seconds=_BLOQUEO_S)}},
        sort=[("proximo_intento", 1)],
        return_document=ReturnDocument.AFTER,
    )


async def _fallo(db: AsyncIOMotorDatabase, pendiente: dict[str, Any], motivo: str) -> None:
    intentos = int(pendiente.get("intentos", 0)) + 1
    if intentos >= get_settings().calendar_sync_max_intentos:
        logger.warning("Sincronización con Calendar abandonada tras %s intentos (guardia %s)", intentos, pendiente["guardia_id"])
        await db[PENDIENTES].delete_one({"_id": pendiente["_id"]})
        await auditoria_service.record(
            db,
            accion="google.calendar.sincronizacion_fallida",
            usuario_id="sistema",
            recurso_tipo="integracion",
            recurso_id="google-calendar",
            detalle={"guardia_id": pendiente["guardia_id"], "codigo": motivo},
        )
        return
    await db[PENDIENTES].update_one(
        {"_id": pendiente["_id"]},
        {
            "$set": {
                "intentos": intentos,
                "proximo_intento": utcnow() + _espera(intentos, 30),
                "bloqueado_hasta": None,
                "ultimo_error": motivo,
            }
        },
    )


async def _procesar(db: AsyncIOMotorDatabase, pendiente: dict[str, Any]) -> None:
    try:
        huerfanos = pendiente.get("huerfanos")
        if huerfanos:
            await reconciliar_guardia(db, pendiente["guardia_id"], huerfanos)
        else:
            await reconciliar_guardia(db, pendiente["guardia_id"])
    except ErrorTemporal as exc:
        await _fallo(db, pendiente, str(exc)[:200])
        return
    except Exception as exc:  # un pendiente defectuoso no detiene a los demás
        logger.warning("Fallo inesperado sincronizando la guardia %s", pendiente["guardia_id"], exc_info=True)
        await _fallo(db, pendiente, type(exc).__name__)
        return
    borrado = await db[PENDIENTES].delete_one({"_id": pendiente["_id"], "cambios": pendiente.get("cambios")})
    if borrado.deleted_count == 0 and await db[PENDIENTES].count_documents({"_id": pendiente["_id"]}):
        # Se volvió a encolar mientras se procesaba: se libera para procesarlo de nuevo enseguida.
        await db[PENDIENTES].update_one(
            {"_id": pendiente["_id"]}, {"$set": {"bloqueado_hasta": None, "intentos": 0, "proximo_intento": utcnow()}}
        )


async def procesar_pendientes(db: AsyncIOMotorDatabase, *, limite: int = 50) -> int:
    """Reclama y procesa pendientes vencidos. Devuelve cuántos ha procesado."""
    procesados = 0
    while procesados < limite:
        pendiente = await _reclamar(db)
        if pendiente is None:
            break
        procesados += 1
        await _procesar(db, pendiente)
    return procesados


async def trabajador(db: AsyncIOMotorDatabase) -> None:
    """Bucle del trabajador (RF-9). Termina al cancelarse la tarea."""
    while True:
        try:
            await procesar_pendientes(db)
            await reintentar_revocaciones(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Fallo en el trabajador de Google Calendar", exc_info=True)
        await asyncio.sleep(get_settings().calendar_sync_intervalo_s)
