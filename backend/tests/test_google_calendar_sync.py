"""Sincronización con Google Calendar (F4-02, RF-6…RF-11, RF-13). Google simulado con MockTransport."""

import asyncio
import base64
import json
import os
import random
from collections.abc import AsyncIterator
from datetime import date, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
import pytest_asyncio

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB", "intranet_docente_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters!!")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("ENVIRONMENT", "development")

from app.core.config import get_settings

get_settings.cache_clear()

from app.core.cifrado import cifrar
from app.core.database import get_db
from app.main import app
from app.models.guardia import GuardiaPatch
from app.models.usuario import utcnow
from app.services import google_calendar_service, google_oauth, guardia_service

FRANJAS = [{"id": "3", "inicio": "10:05", "fin": "11:00"}]
LUNES = date(2026, 12, 14)
COLECCIONES = (
    "usuarios",
    "auditoria",
    "configuracion",
    "guardias",
    "contadores_guardia",
    "ausencias",
    "google_conexiones",
    "calendar_pendientes",
    "google_revocaciones_pendientes",
)
CAL_API = "https://www.googleapis.com/calendar/v3/calendars"


class GoogleFalso:
    """Token + Calendar con almacén de eventos y fallos inyectables."""

    def __init__(self) -> None:
        self.llamadas: list[tuple[str, str, dict]] = []
        self.calendarios: set[str] = set()
        self.eventos: dict[tuple[str, str], dict] = {}
        self.revocados: set[str] = set()  # refresh tokens que dan invalid_grant
        self.fallos: list[tuple[str, int]] = []  # (método, status) a devolver en las siguientes llamadas a eventos
        self.siguiente_calendario = 1

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
            cuerpo = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        else:
            cuerpo = json.loads(request.content) if request.content else {}
        self.llamadas.append((request.method, url, cuerpo))
        if url == google_oauth.TOKEN_URL:
            refresh = cuerpo["refresh_token"]
            if refresh in self.revocados:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"at-{refresh}", "expires_in": 3600})
        if url == CAL_API and request.method == "POST":
            nuevo = f"cal-nuevo-{self.siguiente_calendario}"
            self.siguiente_calendario += 1
            self.calendarios.add(nuevo)
            return httpx.Response(200, json={"id": nuevo})
        resto = url.removeprefix(CAL_API + "/")
        calendario, _, ruta = resto.partition("/events")
        evento = ruta.removeprefix("/")
        for i, (metodo, codigo) in enumerate(self.fallos):
            if metodo == request.method:
                del self.fallos[i]
                return httpx.Response(codigo, json={})
        if calendario not in self.calendarios:
            return httpx.Response(404, json={})
        if request.method == "PUT":
            if (calendario, evento) not in self.eventos:
                return httpx.Response(404, json={})
            self.eventos[(calendario, evento)] = cuerpo
            return httpx.Response(200, json={})
        if request.method == "POST":
            if (calendario, cuerpo["id"]) in self.eventos:
                return httpx.Response(409, json={})
            self.eventos[(calendario, cuerpo["id"])] = cuerpo
            return httpx.Response(200, json={})
        if request.method == "DELETE":
            if self.eventos.pop((calendario, evento), None) is None:
                return httpx.Response(404, json={})
            return httpx.Response(204)
        return httpx.Response(405)

    def metodos(self, metodo: str, sobre: str = "/events") -> list[str]:
        return [u for m, u, _ in self.llamadas if m == metodo and sobre in u]


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> GoogleFalso:
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "google_calendar_client_id", "cal-client")
    monkeypatch.setattr(ajustes, "google_calendar_client_secret", "cal-secret")
    monkeypatch.setattr(
        ajustes, "google_token_keys", json.dumps({"1": base64.b64encode(os.urandom(32)).decode()})
    )
    monkeypatch.setattr(ajustes, "google_token_key_version", "1")
    monkeypatch.setattr(ajustes, "frontend_url", "https://intranet.test")
    falso = GoogleFalso()
    monkeypatch.setattr(
        google_oauth, "_cliente_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(falso.handler))
    )
    google_oauth._cache_access.clear()
    monkeypatch.setattr(guardia_service, "rng", random.Random(0))
    return falso


@pytest_asyncio.fixture
async def db() -> AsyncIterator:
    async with app.router.lifespan_context(app):
        base = get_db()
        for col in COLECCIONES:
            await base[col].delete_many({})
        await base["configuracion"].insert_one({"_id": "franjas", "franjas": FRANJAS})
        yield base


def _bloque(tipo: str, **extra: str) -> dict:
    return {"inicio": "10:05", "fin": "11:00", "franja": "3", "tipo": tipo, **extra}


async def _usuario(nombre: str, horario: dict) -> str:
    res = await get_db()["usuarios"].insert_one(
        {
            "name": nombre,
            "email": f"{nombre.lower().replace(' ', '.')}@example.com",
            "departamento": "Test",
            "roles": ["docente"],
            "estado": "activo",
            "horario": horario,
        }
    )
    return str(res.inserted_id)


async def _docente_de_guardia(nombre: str) -> str:
    return await _usuario(nombre, {"lunes": [_bloque("guardia")]})


async def _conectar(google: GoogleFalso, usuario_id: str, *, estado: str = "conectado") -> None:
    cifrado, nonce, version = cifrar(f"rt-{usuario_id}", usuario_id)
    calendario = f"cal-{usuario_id}"
    google.calendarios.add(calendario)
    await get_db()["google_conexiones"].insert_one(
        {
            "usuario_id": usuario_id,
            "google_sub": f"sub-{usuario_id}",
            "email": "x@example.com",
            "refresh_token_cifrado": cifrado,
            "nonce": nonce,
            "key_version": version,
            "ambitos": [],
            "calendario_id": calendario,
            "estado": estado,
            "motivo": None,
            "conectado_en": utcnow(),
            "actualizado_en": utcnow(),
        }
    )


async def _guardia(cubre_id: str | None, **extra: object) -> str:
    doc = {
        "fecha": LUNES.isoformat(),
        "dia_semana": "lunes",
        "franja": "3",
        "estado": "asignada" if cubre_id else "pendiente",
        "ausente_id": "ausente",
        "asignado_id": cubre_id,
        "cubre_id": cubre_id,
        "asignatura": "Matemáticas",
        "grupo": "1ESO-A",
        "aula": "A1",
        "creado_en": utcnow(),
        **extra,
    }
    return str((await get_db()["guardias"].insert_one(doc)).inserted_id)


async def _encolar(guardia_id: str) -> None:
    await google_calendar_service.encolar_guardia(get_db(), guardia_id)


async def _vencer_pendientes() -> None:
    await get_db()["calendar_pendientes"].update_many({}, {"$set": {"proximo_intento": utcnow() - timedelta(seconds=1)}})


def _evento_de(google: GoogleFalso, guardia_id: str, usuario_id: str) -> dict | None:
    return google.eventos.get((f"cal-{usuario_id}", google_calendar_service.id_evento(guardia_id, usuario_id)))


# ------------------------------------------------------------------------------ disparadores


@pytest.mark.asyncio
async def test_asignar_encola_la_guardia(db, google: GoogleFalso) -> None:
    ausente = await _usuario("Ausente Uno", {"lunes": [_bloque("clase", asignatura="Mat", grupo="1A", aula="A1")]})
    await db["ausencias"].insert_one(
        {"docente_id": ausente, "fecha_inicio": LUNES.isoformat(), "fecha_fin": LUNES.isoformat()}
    )
    await _docente_de_guardia("Docente Uno")
    await guardia_service.asignar(db, LUNES, "3")
    guardia = await db["guardias"].find_one({})
    assert guardia["estado"] == "asignada"
    pendientes = [p async for p in db["calendar_pendientes"].find({})]
    assert [p["guardia_id"] for p in pendientes] == [str(guardia["_id"])]
    assert pendientes[0]["intentos"] == 0
    # Asignar otra vez no duplica ni vuelve a encolar lo que no cambió.
    await guardia_service.asignar(db, LUNES, "3")
    assert await db["calendar_pendientes"].count_documents({}) == 1


@pytest.mark.asyncio
async def test_encolar_dos_veces_no_duplica(db, google: GoogleFalso) -> None:
    gid = await _guardia(None)
    await _encolar(gid)
    await _encolar(gid)
    assert await db["calendar_pendientes"].count_documents({}) == 1


@pytest.mark.asyncio
async def test_patch_con_nuevo_cubre_encola_y_sin_cambio_no(db, google: GoogleFalso) -> None:
    a = await _docente_de_guardia("Docente A")
    b = await _docente_de_guardia("Docente B")
    gid = await _guardia(a)
    await guardia_service.patch(db, gid, GuardiaPatch(cubre_id=a))
    assert await db["calendar_pendientes"].count_documents({}) == 0
    await guardia_service.patch(db, gid, GuardiaPatch(cubre_id=b))
    assert await db["calendar_pendientes"].count_documents({"guardia_id": gid}) == 1


@pytest.mark.asyncio
async def test_fallo_al_encolar_no_rompe_asignar_ni_patch(db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch) -> None:
    async def roto(*_a: object, **_k: object) -> None:
        raise RuntimeError("mongo caído")

    monkeypatch.setattr(google_calendar_service, "_encolar", roto)
    ausente = await _usuario("Ausente Uno", {"lunes": [_bloque("clase", asignatura="Mat", grupo="1A", aula="A1")]})
    await db["ausencias"].insert_one(
        {"docente_id": ausente, "fecha_inicio": LUNES.isoformat(), "fecha_fin": LUNES.isoformat()}
    )
    a = await _docente_de_guardia("Docente A")
    cuadrante = await guardia_service.asignar(db, LUNES, "3")
    assert cuadrante[0].estado.value == "asignada"
    gid = cuadrante[0].id
    otro = await _docente_de_guardia("Docente B")
    nuevo = a if cuadrante[0].cubre_id == otro else otro
    _, despues = await guardia_service.patch(db, gid, GuardiaPatch(cubre_id=nuevo))
    assert despues.cubre_id == nuevo


# ------------------------------------------------------------------------------ contenido


@pytest.mark.asyncio
async def test_crea_evento_con_id_determinista_y_contenido_rf13(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Maria Docente")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await _encolar(gid)
    assert await google_calendar_service.procesar_pendientes(db) == 1

    evento_id = google_calendar_service.id_evento(gid, uid)
    assert len(evento_id) == 32 and evento_id[0] == "g"
    assert set(evento_id) <= set("g0123456789abcdef")
    assert evento_id == google_calendar_service.id_evento(gid, uid)
    assert evento_id != google_calendar_service.id_evento(gid, "otro")

    evento = _evento_de(google, gid, uid)
    assert evento is not None
    assert evento["visibility"] == "private" and evento["transparency"] == "opaque"
    assert evento["start"] == {"dateTime": "2026-12-14T10:05:00", "timeZone": "Europe/Madrid"}
    assert evento["end"] == {"dateTime": "2026-12-14T11:00:00", "timeZone": "Europe/Madrid"}
    assert evento["summary"].startswith("Guardia")
    assert evento["location"] == "A1"
    assert evento["description"] == "Guardia asignada en la intranet. Detalles: https://intranet.test/guardias"
    assert "attendees" not in evento
    texto = json.dumps(evento, ensure_ascii=False)
    assert "Maria" not in texto and "Docente" not in texto and "Matem" not in texto and "1ESO" not in texto

    assert await db["calendar_pendientes"].count_documents({}) == 0
    guardia = await db["guardias"].find_one({"_id": __import__("bson").ObjectId(gid)})
    assert guardia["calendar_eventos"] == {uid: evento_id}
    # Reconciliar de nuevo es idempotente: actualiza (PUT) sin duplicar.
    await google_calendar_service.reconciliar_guardia(db, gid)
    assert len(google.eventos) == 1


@pytest.mark.asyncio
async def test_sin_aula_no_hay_location(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid, aula=None)
    await google_calendar_service.reconciliar_guardia(db, gid)
    assert "location" not in _evento_de(google, gid, uid)


# ------------------------------------------------------------------------------ cambios de quien cubre


@pytest.mark.asyncio
async def test_cambio_de_cubre_borra_en_a_y_crea_en_b(db, google: GoogleFalso) -> None:
    a = await _docente_de_guardia("Docente A")
    b = await _docente_de_guardia("Docente B")
    await _conectar(google, a)
    await _conectar(google, b)
    gid = await _guardia(a)
    await _encolar(gid)
    await google_calendar_service.procesar_pendientes(db)
    assert _evento_de(google, gid, a) is not None

    await guardia_service.patch(db, gid, GuardiaPatch(cubre_id=b))
    assert await google_calendar_service.procesar_pendientes(db) == 1
    assert _evento_de(google, gid, a) is None
    assert _evento_de(google, gid, b) is not None
    guardia = await db["guardias"].find_one({"_id": __import__("bson").ObjectId(gid)})
    assert guardia["calendar_eventos"] == {b: google_calendar_service.id_evento(gid, b)}


@pytest.mark.asyncio
async def test_usuario_sin_conexion_no_genera_llamadas(db, google: GoogleFalso) -> None:
    a = await _docente_de_guardia("Docente A")
    gid = await _guardia(a)
    await _encolar(gid)
    assert await google_calendar_service.procesar_pendientes(db) == 1
    assert google.llamadas == []
    assert await db["calendar_pendientes"].count_documents({}) == 0


@pytest.mark.asyncio
async def test_conexion_desconectada_o_en_error_se_ignora(db, google: GoogleFalso) -> None:
    a = await _docente_de_guardia("Docente A")
    await _conectar(google, a, estado="error")
    gid = await _guardia(a)
    await google_calendar_service.reconciliar_guardia(db, gid)
    assert google.llamadas == []


# ------------------------------------------------------------------------------ errores y reintentos


@pytest.mark.asyncio
async def test_503_se_reintenta_sin_duplicar_y_409_hace_put(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await _encolar(gid)
    google.fallos.append(("PUT", 503))

    assert await google_calendar_service.procesar_pendientes(db) == 1
    pendiente = await db["calendar_pendientes"].find_one({})
    assert pendiente["intentos"] == 1 and pendiente["bloqueado_hasta"] is None
    assert pendiente["ultimo_error"]
    assert pendiente["proximo_intento"].replace(tzinfo=utcnow().tzinfo) > utcnow() + timedelta(seconds=30)
    assert google.eventos == {}
    # Aún no vence: no se procesa.
    assert await google_calendar_service.procesar_pendientes(db) == 0

    # El evento ya existía en Google (p. ej. el POST anterior llegó pero se perdió la respuesta):
    # PUT 404 -> POST 409 -> PUT.
    google.eventos[(f"cal-{uid}", google_calendar_service.id_evento(gid, uid))] = {"viejo": True}
    google.fallos.append(("PUT", 404))
    await _vencer_pendientes()
    assert await google_calendar_service.procesar_pendientes(db) == 1
    assert await db["calendar_pendientes"].count_documents({}) == 0
    assert len(google.eventos) == 1
    assert _evento_de(google, gid, uid)["summary"].startswith("Guardia")
    assert [m for m, u, _ in google.llamadas if "/events" in u][-3:] == ["PUT", "POST", "PUT"]


@pytest.mark.asyncio
async def test_evento_borrado_en_google_se_recrea(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await google_calendar_service.reconciliar_guardia(db, gid)
    google.eventos.clear()  # el docente borró el evento a mano
    await google_calendar_service.reconciliar_guardia(db, gid)
    assert _evento_de(google, gid, uid) is not None


@pytest.mark.asyncio
async def test_calendario_borrado_se_recrea_y_guarda_el_nuevo_id(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    google.calendarios.clear()  # el docente borró el calendario
    await google_calendar_service.reconciliar_guardia(db, gid)
    conexion = await db["google_conexiones"].find_one({"usuario_id": uid})
    assert conexion["calendario_id"] == "cal-nuevo-1"
    assert ("cal-nuevo-1", google_calendar_service.id_evento(gid, uid)) in google.eventos
    assert conexion["estado"] == "conectado"


@pytest.mark.asyncio
async def test_invalid_grant_deja_la_conexion_en_error_y_no_falla_el_pendiente(db, google: GoogleFalso) -> None:
    a = await _docente_de_guardia("Docente A")
    await _conectar(google, a)
    google.revocados.add(f"rt-{a}")
    gid = await _guardia(a)
    await _encolar(gid)
    assert await google_calendar_service.procesar_pendientes(db) == 1
    conexion = await db["google_conexiones"].find_one({"usuario_id": a})
    assert conexion["estado"] == "error" and conexion["motivo"] == "autorizacion-revocada"
    assert await db["calendar_pendientes"].count_documents({}) == 0
    assert google.eventos == {}


@pytest.mark.asyncio
async def test_401_del_calendar_renueva_el_token_una_vez(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    google.fallos.append(("PUT", 401))
    await google_calendar_service.reconciliar_guardia(db, gid)
    assert _evento_de(google, gid, uid) is not None
    assert len(google.metodos("POST", google_oauth.TOKEN_URL)) == 2  # token inicial + renovación forzada


@pytest.mark.asyncio
async def test_clave_retirada_deja_error_credenciales_no_disponibles(
    db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    await db["google_conexiones"].update_one({"usuario_id": uid}, {"$set": {"key_version": "9"}})
    gid = await _guardia(uid)
    await google_calendar_service.reconciliar_guardia(db, gid)
    conexion = await db["google_conexiones"].find_one({"usuario_id": uid})
    assert conexion["estado"] == "error" and conexion["motivo"] == "credenciales-no-disponibles"
    assert google.llamadas == []


@pytest.mark.asyncio
async def test_maximo_de_intentos_audita_y_borra_el_pendiente(
    db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "calendar_sync_max_intentos", 2)
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await _encolar(gid)

    google.fallos.append(("PUT", 503))
    await google_calendar_service.procesar_pendientes(db)
    assert (await db["calendar_pendientes"].find_one({}))["intentos"] == 1
    await _vencer_pendientes()
    google.fallos.append(("PUT", 503))
    await google_calendar_service.procesar_pendientes(db)

    assert await db["calendar_pendientes"].count_documents({}) == 0
    aud = await db["auditoria"].find_one({"accion": "google.calendar.sincronizacion_fallida"})
    assert aud is not None and aud["detalle"]["guardia_id"] == gid and "codigo" in aud["detalle"]


@pytest.mark.asyncio
async def test_excepcion_inesperada_no_detiene_el_bucle(
    db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    mala = await _guardia(uid)
    buena = await _guardia(uid, franja="3", fecha=(LUNES + timedelta(days=7)).isoformat())
    await _encolar(mala)
    await _encolar(buena)
    original = google_calendar_service.reconciliar_guardia

    async def a_veces(db_, guardia_id: str) -> None:
        if guardia_id == mala:
            raise ValueError("bug")
        await original(db_, guardia_id)

    monkeypatch.setattr(google_calendar_service, "reconciliar_guardia", a_veces)
    assert await google_calendar_service.procesar_pendientes(db) == 2
    restante = await db["calendar_pendientes"].find_one({})
    assert restante["guardia_id"] == mala and restante["intentos"] == 1 and restante["ultimo_error"] == "ValueError"
    assert _evento_de(google, buena, uid) is not None


@pytest.mark.asyncio
async def test_guardia_inexistente_borra_el_pendiente(db, google: GoogleFalso) -> None:
    await _encolar("65a000000000000000000000")
    assert await google_calendar_service.procesar_pendientes(db) == 1
    assert await db["calendar_pendientes"].count_documents({}) == 0


# ------------------------------------------------------------------------------ concurrencia


@pytest.mark.asyncio
async def test_dos_reclamaciones_concurrentes_procesan_cada_pendiente_una_vez(db, google: GoogleFalso) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    ids = []
    for i in range(6):
        gid = await _guardia(uid, fecha=(LUNES + timedelta(days=7 * i)).isoformat())
        ids.append(gid)
        await _encolar(gid)
    a, b = await asyncio.gather(
        google_calendar_service.procesar_pendientes(db), google_calendar_service.procesar_pendientes(db)
    )
    assert a + b == 6
    assert len(google.eventos) == 6
    assert len(google.metodos("PUT")) == 6  # un PUT por guardia: ninguna se procesó dos veces


@pytest.mark.asyncio
async def test_pendiente_bloqueado_no_se_reclama_hasta_que_vence_el_bloqueo(db, google: GoogleFalso) -> None:
    gid = await _guardia(None)
    await _encolar(gid)
    await db["calendar_pendientes"].update_one({}, {"$set": {"bloqueado_hasta": utcnow() + timedelta(seconds=60)}})
    assert await google_calendar_service.procesar_pendientes(db) == 0
    await db["calendar_pendientes"].update_one({}, {"$set": {"bloqueado_hasta": utcnow() - timedelta(seconds=1)}})
    assert await google_calendar_service.procesar_pendientes(db) == 1


@pytest.mark.asyncio
async def test_encolar_durante_el_procesado_no_se_pierde(
    db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await _encolar(gid)
    original = google_calendar_service.reconciliar_guardia

    async def encola_mientras(db_, guardia_id: str) -> None:
        await original(db_, guardia_id)
        await _encolar(guardia_id)  # otro cambio llega mientras se procesa

    monkeypatch.setattr(google_calendar_service, "reconciliar_guardia", encola_mientras)
    await google_calendar_service.procesar_pendientes(db, limite=1)
    pendiente = await db["calendar_pendientes"].find_one({})
    assert pendiente is not None and pendiente["bloqueado_hasta"] is None


# ------------------------------------------------------------------------------ trabajador


@pytest.mark.asyncio
async def test_trabajador_procesa_y_se_cancela(db, google: GoogleFalso, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "calendar_sync_intervalo_s", 0)
    uid = await _docente_de_guardia("Docente A")
    await _conectar(google, uid)
    gid = await _guardia(uid)
    await _encolar(gid)
    tarea = asyncio.create_task(google_calendar_service.trabajador(db))
    for _ in range(100):
        if _evento_de(google, gid, uid) is not None:
            break
        await asyncio.sleep(0.05)
    tarea.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tarea
    assert _evento_de(google, gid, uid) is not None


@pytest.mark.asyncio
async def test_retirar_guardia_borra_su_evento_huerfano(db, google: GoogleFalso) -> None:
    """F3-06 RF-3: una guardia retirada (G-2) no deja su evento en el Calendar de quien la cubría."""
    a = await _docente_de_guardia("Docente A")
    await _conectar(google, a)
    gid = await _guardia(a)
    await _encolar(gid)
    await google_calendar_service.procesar_pendientes(db)
    assert _evento_de(google, gid, a) is not None

    assert await guardia_service.retirar_guardias_de(db, "ausente", LUNES, LUNES, []) == 1
    assert await db["guardias"].count_documents({}) == 0
    pendiente = await db["calendar_pendientes"].find_one({"guardia_id": gid})
    assert pendiente["huerfanos"] == {a: google_calendar_service.id_evento(gid, a)}
    assert await google_calendar_service.procesar_pendientes(db) == 1
    assert _evento_de(google, gid, a) is None
    assert await db["calendar_pendientes"].count_documents({}) == 0
