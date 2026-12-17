"""Conexión con Google Calendar (F4-02, RF-1…RF-5, RF-11, RF-15). Google simulado con MockTransport."""

import base64
import json
import os
from collections.abc import AsyncIterator
from datetime import timedelta
from urllib.parse import parse_qs

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB", "intranet_docente_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters!!")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("ENVIRONMENT", "development")

from app.core.config import get_settings

get_settings.cache_clear()

from app.core.database import get_db, get_redis
from app.main import app
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch, utcnow
from app.services import auth_service, google_calendar_service, google_oauth, guardia_service, usuario_service

AMBITO = google_oauth.AMBITO_CALENDAR
SCOPE_OK = f"openid email {AMBITO}"
BASE = "/api/v1/integraciones/google-calendar"
COLECCIONES = (
    "usuarios",
    "auditoria",
    "guardias",
    "google_conexiones",
    "calendar_pendientes",
    "google_revocaciones_pendientes",
)


class GoogleFalso:
    """Simula token, revoke y Calendar; registra las llamadas."""

    def __init__(self) -> None:
        self.llamadas: list[tuple[str, str, dict]] = []
        self.token_status = 200
        self.token_body: dict = {
            "access_token": "at-1",
            "expires_in": 3600,
            "refresh_token": "rt-secreto",
            "scope": SCOPE_OK,
            "id_token": "idt",
        }
        self.revoke_status = 200
        self.calendario_status = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
            cuerpo = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        else:
            cuerpo = json.loads(request.content) if request.content else {}
        self.llamadas.append((request.method, url, cuerpo))
        if url == google_oauth.TOKEN_URL:
            return httpx.Response(self.token_status, json=self.token_body)
        if url == google_oauth.REVOKE_URL:
            return httpx.Response(self.revoke_status, json={})
        if url.endswith("/calendar/v3/calendars"):
            return httpx.Response(self.calendario_status, json={"id": "cal-1"})
        return httpx.Response(404, json={})

    def a(self, url: str) -> list[dict]:
        return [c[2] for c in self.llamadas if c[1] == url]


def _anillo() -> str:
    return json.dumps({"1": base64.b64encode(os.urandom(32)).decode()})


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> GoogleFalso:
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "google_calendar_client_id", "cal-client")
    monkeypatch.setattr(ajustes, "google_calendar_client_secret", "cal-secret")
    monkeypatch.setattr(ajustes, "google_token_keys", _anillo())
    monkeypatch.setattr(ajustes, "google_token_key_version", "1")
    falso = GoogleFalso()
    monkeypatch.setattr(
        google_oauth, "_cliente_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(falso.handler))
    )
    google_oauth._cache_access.clear()
    return falso


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            db = get_db()
            for col in COLECCIONES:
                await db[col].delete_many({})
            redis = get_redis()
            for patron in ("refresh:*", "gcal:*", "rl:*"):
                async for key in redis.scan_iter(patron):
                    await redis.delete(key)
            yield ac


async def _usuario(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, email: str, roles: list[Role] | None = None
) -> tuple[dict[str, str], str, str]:
    """Activa un usuario por el login real; devuelve (cabeceras, id, sub de Google)."""
    sub = f"g-{email}"
    claims = {"email": email, "sub": sub, "name": email.split("@")[0], "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": "x"})
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    uid = me.json()["id"]
    await usuario_service.patch_usuario(
        get_db(), uid, UsuarioPatch(roles=roles or [Role.docente], estado=UsuarioEstado.activo)
    )
    login2 = await client.post("/api/v1/auth/google", json={"id_token": "x"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}, uid, sub


def _id_token(monkeypatch: pytest.MonkeyPatch, sub: str, email: str = "d@x.com") -> None:
    monkeypatch.setattr(google_oauth, "verificar_id_token", lambda _t: {"sub": sub, "email": email})


async def _autorizar(client: AsyncClient, headers: dict) -> str:
    res = await client.post(
        f"{BASE}/autorizacion", headers=headers, json={"informacion_aceptada": True, "version_informacion": "2026-12-17"}
    )
    assert res.status_code == 200, res.text
    return res.json()["state"]


async def _conectar(client: AsyncClient, headers: dict, state: str | None = None, code: str = "codigo"):
    state = state or await _autorizar(client, headers)
    return await client.post(BASE, headers=headers, json={"code": code, "state": state})


# --- RF-1 estado -----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_estado_no_configurado_sin_credenciales(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "google_calendar_client_id", "")
    headers, _, _ = await _usuario(client, monkeypatch, "d@x.com")
    res = await client.get(BASE, headers=headers)
    assert res.status_code == 200 and res.json()["estado"] == "no-configurado"
    aut = await client.post(
        f"{BASE}/autorizacion", headers=headers, json={"informacion_aceptada": True, "version_informacion": "v"}
    )
    assert aut.status_code == 409


@pytest.mark.asyncio
async def test_estado_requiere_autenticacion(client: AsyncClient) -> None:
    assert (await client.get(BASE)).status_code == 401


@pytest.mark.asyncio
async def test_estado_desconectado_y_conectado(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    assert (await client.get(BASE, headers=headers)).json() == {
        "estado": "desconectado",
        "motivo": None,
        "email": None,
        "conectado_en": None,
        "calendario_nombre": None,
    }
    _id_token(monkeypatch, sub)
    res = await _conectar(client, headers)
    assert res.status_code == 200, res.text
    cuerpo = (await client.get(BASE, headers=headers)).json()
    assert cuerpo["estado"] == "conectado"
    assert cuerpo["email"] == "d@x.com"
    assert cuerpo["calendario_nombre"] == "Intranet IES Ramón Arcas"
    assert cuerpo["conectado_en"]


# --- RF-2 autorización -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_autorizacion_exige_aceptar_la_informacion(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, _ = await _usuario(client, monkeypatch, "d@x.com")
    res = await client.post(
        f"{BASE}/autorizacion", headers=headers, json={"informacion_aceptada": False, "version_informacion": "v"}
    )
    assert res.status_code == 422
    assert [k async for k in get_redis().scan_iter("gcal:state:*")] == []


@pytest.mark.asyncio
async def test_autorizacion_devuelve_state_con_ttl(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, _ = await _usuario(client, monkeypatch, "d@x.com")
    res = await client.post(
        f"{BASE}/autorizacion", headers=headers, json={"informacion_aceptada": True, "version_informacion": "v1"}
    )
    cuerpo = res.json()
    assert cuerpo["client_id"] == "cal-client"
    assert AMBITO in cuerpo["ambitos"] and "openid" in cuerpo["ambitos"]
    assert len(base64.urlsafe_b64decode(cuerpo["state"] + "==")) == 32
    clave = f"gcal:state:{cuerpo['state']}"
    assert (await get_redis().get(clave)).startswith(uid)
    assert 0 < await get_redis().ttl(clave) <= 600


# --- RF-3 conexión ---------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_conexion_correcta_crea_calendario_cifra_audita_y_encola(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    db = get_db()
    futura = (guardia_service.hoy() + timedelta(days=3)).isoformat()
    pasada = (guardia_service.hoy() - timedelta(days=3)).isoformat()
    ids = []
    for fecha, cubre in ((futura, uid), (pasada, uid), (futura, "otro")):
        r = await db["guardias"].insert_one(
            {"fecha": fecha, "franja": "1", "ausente_id": f"a{len(ids)}", "cubre_id": cubre, "estado": "asignada"}
        )
        ids.append(str(r.inserted_id))

    res = await _conectar(client, headers)
    assert res.status_code == 200, res.text
    assert res.json()["estado"] == "conectado"
    assert "rt-secreto" not in res.text and "at-1" not in res.text

    cal = [c for c in google.llamadas if c[1].endswith("/calendars")]
    assert cal[0][2] == {"summary": "Intranet IES Ramón Arcas", "timeZone": "Europe/Madrid"}
    intercambio = google.a(google_oauth.TOKEN_URL)[0]
    assert intercambio["redirect_uri"] == "postmessage" and intercambio["client_secret"] == "cal-secret"

    doc = await db["google_conexiones"].find_one({"usuario_id": uid})
    assert doc["calendario_id"] == "cal-1" and doc["estado"] == "conectado" and doc["google_sub"] == sub
    assert "rt-secreto" not in json.dumps(doc, default=str)
    assert doc["key_version"] == "1" and doc["nonce"] and doc["refresh_token_cifrado"]

    aud = await db["auditoria"].find_one({"accion": "google.calendar.conectar"})
    assert aud["detalle"]["version_informacion"] == "2026-12-17"
    assert "rt-secreto" not in json.dumps(aud, default=str)

    pendientes = [p["guardia_id"] async for p in db["calendar_pendientes"].find()]
    assert pendientes == [ids[0]]
    p = await db["calendar_pendientes"].find_one()
    assert p["intentos"] == 0 and p["bloqueado_hasta"] is None and p["ultimo_error"] is None


@pytest.mark.asyncio
async def test_state_de_un_solo_uso_caducado_y_de_otro_usuario(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    otro, _, _ = await _usuario(client, monkeypatch, "e@x.com")
    _id_token(monkeypatch, sub)
    # de otro usuario
    state = await _autorizar(client, headers)
    assert (await _conectar(client, otro, state)).status_code == 400
    # el intento anterior ya lo consumió
    assert (await _conectar(client, headers, state)).status_code == 400
    # caducado
    state = await _autorizar(client, headers)
    await get_redis().delete(f"gcal:state:{state}")
    assert (await _conectar(client, headers, state)).status_code == 400
    # desconocido
    assert (await _conectar(client, headers, "inventado")).status_code == 400
    assert google.llamadas == []


@pytest.mark.asyncio
async def test_cuenta_distinta_422_no_guarda_y_revoca(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, _ = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, "sub-de-otra-cuenta")
    res = await _conectar(client, headers)
    assert res.status_code == 422
    assert "misma cuenta" in res.json()["detail"]
    assert await get_db()["google_conexiones"].count_documents({}) == 0
    assert google.a(google_oauth.REVOKE_URL) == [{"token": "rt-secreto"}]
    assert not [c for c in google.llamadas if c[1].endswith("/calendars")]


@pytest.mark.asyncio
async def test_sin_ambito_de_calendario_422_y_revoca(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    google.token_body["scope"] = "openid email"
    res = await _conectar(client, headers)
    assert res.status_code == 422
    assert "permiso de calendario" in res.json()["detail"]
    assert await get_db()["google_conexiones"].count_documents({}) == 0
    assert len(google.a(google_oauth.REVOKE_URL)) == 1


@pytest.mark.asyncio
async def test_sin_refresh_token_y_sin_guardado_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    del google.token_body["refresh_token"]
    res = await _conectar(client, headers)
    assert res.status_code == 422
    assert "acepta los permisos" in res.json()["detail"]
    assert await get_db()["google_conexiones"].count_documents({}) == 0


@pytest.mark.asyncio
async def test_sin_refresh_token_con_previa_en_error_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    db = get_db()
    antes = await db["google_conexiones"].find_one({"usuario_id": uid})
    await google_calendar_service.marcar_error(db, uid, "autorizacion-revocada")

    del google.token_body["refresh_token"]
    res = await _conectar(client, headers)  # reconectar desde `error` exige un refresh_token nuevo
    assert res.status_code == 422
    assert "acepta los permisos" in res.json()["detail"]
    despues = await db["google_conexiones"].find_one({"usuario_id": uid})
    assert despues["estado"] == "error" and despues["refresh_token_cifrado"] == antes["refresh_token_cifrado"]

    google.token_body["refresh_token"] = "rt-nuevo"  # con refresh_token nuevo sí se reconecta
    res = await _conectar(client, headers)
    assert res.status_code == 200, res.text
    despues = await db["google_conexiones"].find_one({"usuario_id": uid})
    assert despues["estado"] == "conectado" and despues["motivo"] is None


@pytest.mark.asyncio
async def test_ya_conectado_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    assert (await _conectar(client, headers)).status_code == 409


@pytest.mark.asyncio
async def test_google_caido_en_el_intercambio_502(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    google.token_status = 503
    res = await _conectar(client, headers)
    assert res.status_code == 502
    assert "Google" in res.json()["detail"]
    assert await get_db()["google_conexiones"].count_documents({}) == 0


@pytest.mark.asyncio
async def test_codigo_invalido_400(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    google.token_status = 400
    google.token_body = {"error": "invalid_grant"}
    assert (await _conectar(client, headers)).status_code == 400


# --- RF-4 desconexión ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_desconexion_con_revocacion_ok(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    db = get_db()
    r = await db["guardias"].insert_one(
        {
            "fecha": (guardia_service.hoy() + timedelta(days=2)).isoformat(),
            "franja": "1",
            "ausente_id": "a",
            "cubre_id": uid,
            "estado": "asignada",
        }
    )
    assert (await _conectar(client, headers)).status_code == 200
    assert await db["calendar_pendientes"].count_documents({"guardia_id": str(r.inserted_id)}) == 1

    res = await client.delete(BASE, headers=headers)
    assert res.status_code == 204
    assert google.a(google_oauth.REVOKE_URL) == [{"token": "rt-secreto"}]
    assert await db["google_conexiones"].count_documents({}) == 0
    # los pendientes se conservan: son por guardia y la reconciliación ignora a quien no tiene conexión
    assert await db["calendar_pendientes"].count_documents({"guardia_id": str(r.inserted_id)}) == 1
    assert await db["google_revocaciones_pendientes"].count_documents({}) == 0
    aud = await db["auditoria"].find_one({"accion": "google.calendar.desconectar"})
    assert aud["detalle"] == {"origen": "usuario", "revocacion": "ok"}
    assert (await client.get(BASE, headers=headers)).json()["estado"] == "desconectado"
    # idempotente
    assert (await client.delete(BASE, headers=headers)).status_code == 204


@pytest.mark.asyncio
async def test_desconexion_con_revocacion_fallida_queda_pendiente_y_se_reintenta(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    db = get_db()
    google.revoke_status = 503

    assert (await client.delete(BASE, headers=headers)).status_code == 204
    assert await db["google_conexiones"].count_documents({}) == 0
    pend = await db["google_revocaciones_pendientes"].find_one()
    assert pend["aad"] == uid and pend["intentos"] == 0
    assert "rt-secreto" not in json.dumps(pend, default=str)
    aud = await db["auditoria"].find_one({"accion": "google.calendar.desconectar"})
    assert aud["detalle"]["revocacion"] == "pendiente"

    # Aún no vence: no se toca.
    assert await google_calendar_service.reintentar_revocaciones(db) == 0
    # Vence pero Google sigue caído: más espera.
    await db["google_revocaciones_pendientes"].update_one({}, {"$set": {"proximo_intento": utcnow() - timedelta(seconds=1)}})
    assert await google_calendar_service.reintentar_revocaciones(db) == 0
    pend = await db["google_revocaciones_pendientes"].find_one()
    assert pend["intentos"] == 1
    # Google vuelve: se revoca y se borra.
    google.revoke_status = 200
    await db["google_revocaciones_pendientes"].update_one({}, {"$set": {"proximo_intento": utcnow() - timedelta(seconds=1)}})
    assert await google_calendar_service.reintentar_revocaciones(db) == 1
    assert await db["google_revocaciones_pendientes"].count_documents({}) == 0
    assert google.a(google_oauth.REVOKE_URL)[-1] == {"token": "rt-secreto"}


@pytest.mark.asyncio
async def test_clave_retirada_deja_la_conexion_en_error(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "google_token_keys", json.dumps({"2": json.loads(_anillo())["1"]}))
    monkeypatch.setattr(ajustes, "google_token_key_version", "2")
    cuerpo = (await client.get(BASE, headers=headers)).json()
    assert cuerpo["estado"] == "error" and cuerpo["motivo"] == "credenciales-no-disponibles"
    # Desconectar sigue funcionando sin poder revocar.
    assert (await client.delete(BASE, headers=headers)).status_code == 204


# --- RF-5 desactivación por admin ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_desactivar_usuario_desconecta_su_calendar(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, sub = await _usuario(client, monkeypatch, "d@x.com")
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    admin, _, _ = await _usuario(client, monkeypatch, "admin@x.com", [Role.admin])

    res = await client.patch(f"/api/v1/usuarios/{uid}", headers=admin, json={"estado": "inactivo"})
    assert res.status_code == 200, res.text
    db = get_db()
    assert await db["google_conexiones"].count_documents({}) == 0
    assert google.a(google_oauth.REVOKE_URL) == [{"token": "rt-secreto"}]
    aud = await db["auditoria"].find_one({"accion": "google.calendar.desconectar"})
    assert aud["detalle"]["origen"] == "admin"


@pytest.mark.asyncio
async def test_desactivar_usuario_no_falla_si_calendar_falla(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, uid, _ = await _usuario(client, monkeypatch, "d@x.com")
    admin, _, _ = await _usuario(client, monkeypatch, "admin@x.com", [Role.admin])

    async def roto(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(google_calendar_service, "desconectar", roto)
    res = await client.patch(f"/api/v1/usuarios/{uid}", headers=admin, json={"estado": "inactivo"})
    assert res.status_code == 200 and res.json()["estado"] == "inactivo"


# --- RF-15 exportación -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_exportacion_rgpd_sin_token(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    headers, _, sub = await _usuario(client, monkeypatch, "d@x.com")
    antes = (await client.get("/api/v1/usuarios/me/datos", headers=headers)).json()
    assert antes["google_calendar"] == {"conectado": False, "conectado_en": None}
    _id_token(monkeypatch, sub)
    assert (await _conectar(client, headers)).status_code == 200
    res = await client.get("/api/v1/usuarios/me/datos", headers=headers)
    cuerpo = res.json()
    assert cuerpo["google_calendar"]["conectado"] is True and cuerpo["google_calendar"]["conectado_en"]
    assert set(cuerpo["google_calendar"]) == {"conectado", "conectado_en"}
    for secreto in ("rt-secreto", "at-1", "refresh_token", "nonce"):
        assert secreto not in res.text


# --- Rate limit ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_del_post_de_conexion(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, google: GoogleFalso
) -> None:
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "rate_limit_activo", True)
    monkeypatch.setattr(ajustes, "rate_limit_gcal", 2)
    headers, _, _ = await _usuario(client, monkeypatch, "d@x.com")
    for _ in range(2):
        assert (await _conectar(client, headers, "x")).status_code == 400
    res = await _conectar(client, headers, "x")
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) >= 1


# --- Cliente OAuth ---------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_access_token_se_cachea_y_invalid_grant_es_error_de_autorizacion(google: GoogleFalso) -> None:
    google.token_body = {"access_token": "at-9", "expires_in": 3600}
    assert await google_oauth.access_token("u1", "rt") == "at-9"
    assert await google_oauth.access_token("u1", "rt") == "at-9"
    assert len(google.a(google_oauth.TOKEN_URL)) == 1  # la segunda salió de la caché
    assert google.a(google_oauth.TOKEN_URL)[0]["grant_type"] == "refresh_token"

    google.token_status, google.token_body = 400, {"error": "invalid_grant"}
    with pytest.raises(google_oauth.ErrorAutorizacion):
        await google_oauth.access_token("u2", "rt")
    google.token_status = 503
    with pytest.raises(google_oauth.ErrorTemporal):
        await google_oauth.access_token("u3", "rt")


@pytest.mark.asyncio
async def test_revocar_acepta_invalid_token_y_falla_en_5xx(google: GoogleFalso) -> None:
    assert await google_oauth.revocar("t") is True
    google.revoke_status = 400  # el cuerpo simulado no es invalid_token
    assert await google_oauth.revocar("t") is False
    google.revoke_status = 502
    with pytest.raises(google_oauth.ErrorTemporal):
        await google_oauth.revocar("t")
