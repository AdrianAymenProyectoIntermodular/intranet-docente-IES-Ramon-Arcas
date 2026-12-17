"""Rate limit (M-3): ventana fija en Redis para el login y las subidas de adjuntos."""

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB", "intranet_docente_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters!!")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-client-id")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("ENVIRONMENT", "development")

from app.core import rate_limit
from app.core.config import get_settings

get_settings.cache_clear()

from app.core.database import get_db, get_redis
from app.main import app
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import adjunto_service, auth_service, usuario_service

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def _borrar_claves() -> None:
    redis = get_redis()
    async for key in redis.scan_iter("rl:*"):
        await redis.delete(key)


@pytest_asyncio.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(get_settings(), "rate_limit_activo", True)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            db = get_db()
            for col in ("usuarios", "auditoria", "tickets", "adjuntos.files", "adjuntos.chunks"):
                await db[col].delete_many({})
            await _borrar_claves()
            yield ac
        await _borrar_claves()


async def _login_invalido(client: AsyncClient):
    return await client.post("/api/v1/auth/google", json={"id_token": "invalido"})


async def _activar(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, email: str) -> dict:
    claims = {"email": email, "sub": f"g-{email}", "name": email.split("@")[0], "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": "x"})
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    await usuario_service.patch_usuario(
        get_db(), me.json()["id"], UsuarioPatch(roles=[Role.docente], estado=UsuarioEstado.activo)
    )
    login2 = await client.post("/api/v1/auth/google", json={"id_token": "x"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}


async def _subir(client: AsyncClient, headers: dict, ticket_id: str):
    return await client.post(
        f"/api/v1/tickets/{ticket_id}/adjuntos",
        headers=headers,
        files={"archivo": ("foto.png", PNG, "image/png")},
    )


async def _crear_ticket(client: AsyncClient, headers: dict) -> str:
    res = await client.post(
        "/api/v1/tickets",
        headers=headers,
        json={"tipo": "rrss", "titulo": "T", "datos": {"departamento": "Informática"}},
    )
    return res.json()["id"]


@pytest.mark.asyncio
async def test_login_peticion_siguiente_al_limite_misma_ip_da_429_con_retry_after(client: AsyncClient) -> None:
    limite = get_settings().rate_limit_login
    assert limite >= 60
    for _ in range(limite):
        assert (await _login_invalido(client)).status_code != 429
    res = await _login_invalido(client)
    assert res.status_code == 429
    assert 1 <= int(res.headers["Retry-After"]) <= 300
    assert "Demasiadas peticiones" in res.json()["detail"]


@pytest.mark.asyncio
async def test_login_otra_ip_no_comparte_contador(client: AsyncClient) -> None:
    for _ in range(get_settings().rate_limit_login + 1):
        await _login_invalido(client)
    transport = ASGITransport(app=app, client=("203.0.113.9", 1234))
    async with AsyncClient(transport=transport, base_url="http://test") as otro:
        assert (await _login_invalido(otro)).status_code != 429


@pytest.mark.asyncio
async def test_adjuntos_21_subidas_da_429_y_no_crea_adjunto(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = await _activar(client, monkeypatch, "d@x.com")
    por_ticket = adjunto_service.MAX_POR_TICKET
    tickets = [await _crear_ticket(client, doc) for _ in range(-(-20 // por_ticket) + 1)]
    for i in range(20):
        res = await _subir(client, doc, tickets[i // por_ticket])
        assert res.status_code == 201, res.text
    res = await _subir(client, doc, tickets[-1])
    assert res.status_code == 429
    total = sum(len(t["adjuntos"]) for t in (await client.get("/api/v1/tickets", headers=doc)).json())
    assert total == 20


@pytest.mark.asyncio
async def test_adjuntos_contador_por_usuario(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_adjuntos", 1)
    uno = await _activar(client, monkeypatch, "uno@x.com")
    dos = await _activar(client, monkeypatch, "dos@x.com")
    t1 = await _crear_ticket(client, uno)
    t2 = await _crear_ticket(client, dos)
    assert (await _subir(client, uno, t1)).status_code == 201
    assert (await _subir(client, uno, t1)).status_code == 429
    assert (await _subir(client, dos, t2)).status_code == 201


@pytest.mark.asyncio
async def test_redis_caido_no_bloquea(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def _falla(*_a, **_k):
        raise RedisConnectionError("caído")

    monkeypatch.setattr(rate_limit, "consumir", _falla)
    for _ in range(get_settings().rate_limit_login + 2):
        assert (await _login_invalido(client)).status_code != 429


@pytest.mark.asyncio
async def test_desactivado_no_cuenta(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_activo", False)
    for _ in range(get_settings().rate_limit_login + 2):
        assert (await _login_invalido(client)).status_code != 429
    claves = [k async for k in get_redis().scan_iter("rl:auth_google:*")]
    assert claves == []
