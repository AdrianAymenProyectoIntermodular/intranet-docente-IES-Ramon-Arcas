"""Tests de franjas del centro y horario editable (F3-01). Requieren Mongo + Redis."""

import os
from collections.abc import AsyncIterator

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
from app.models.usuario import Role, UsuarioCreate, UsuarioEstado, UsuarioPatch
from app.services import auth_service, usuario_service

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10"},
    {"id": "2", "inicio": "09:10", "fin": "10:05"},
    {"id": "3", "inicio": "10:05", "fin": "11:00"},
]


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            db = get_db()
            for col in ("usuarios", "auditoria", "configuracion"):
                await db[col].delete_many({})
            redis = get_redis()
            async for key in redis.scan_iter("refresh:*"):
                await redis.delete(key)
            yield ac


async def _activate_as(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    email: str,
    sub: str,
    roles: list[Role],
) -> dict[str, str]:
    claims = {"email": email, "sub": sub, "name": email.split("@")[0], "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    access = login.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    await usuario_service.patch_usuario(
        get_db(), me.json()["id"], UsuarioPatch(roles=roles, estado=UsuarioEstado.activo)
    )
    login2 = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}


async def _admin(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    return await _activate_as(client, monkeypatch, email="admin@example.com", sub="g-admin", roles=[Role.admin])


async def _docente(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    return await _activate_as(client, monkeypatch, email="doc@example.com", sub="g-doc", roles=[Role.docente])


async def _usuario_id(client: AsyncClient, headers: dict[str, str]) -> str:
    return (await client.get("/api/v1/usuarios/me", headers=headers)).json()["id"]


async def _franjas(client: AsyncClient, headers: dict[str, str], franjas: list[dict] = FRANJAS) -> None:
    res = await client.put("/api/v1/franjas", json={"franjas": franjas}, headers=headers)
    assert res.status_code == 200, res.text


async def _usuario_destino(client: AsyncClient, admin: dict[str, str]) -> str:
    res = await client.post(
        "/api/v1/usuarios",
        json={"name": "Docente Destino", "email": "destino@example.com", "departamento": "Informática"},
        headers=admin,
    )
    return res.json()["id"]


# ---------------------------------------------------------------- Franjas


@pytest.mark.asyncio
async def test_franjas_vacias_devuelve_lista_vacia(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = await _docente(client, monkeypatch)
    res = await client.get("/api/v1/franjas", headers=doc)
    assert res.status_code == 200
    assert res.json() == []


@pytest.mark.asyncio
async def test_put_franjas_admin_ordena_y_audita(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    desordenadas = [FRANJAS[2], FRANJAS[0], FRANJAS[1]]
    res = await client.put("/api/v1/franjas", json={"franjas": desordenadas}, headers=admin)
    assert res.status_code == 200
    assert res.json() == FRANJAS
    assert (await client.get("/api/v1/franjas", headers=admin)).json() == FRANJAS

    nuevas = [FRANJAS[0], FRANJAS[1]]
    assert (await client.put("/api/v1/franjas", json={"franjas": nuevas}, headers=admin)).status_code == 200
    registros = [r async for r in get_db()["auditoria"].find({"accion": "franjas.put"}).sort("fecha", 1)]
    assert len(registros) == 2
    assert registros[0]["detalle"]["antes"] == []
    assert registros[0]["detalle"]["despues"] == FRANJAS
    assert registros[1]["detalle"]["antes"] == FRANJAS
    assert registros[1]["detalle"]["despues"] == nuevas
    doc = await get_db()["configuracion"].find_one({"_id": "franjas"})
    assert doc["actualizado_por_id"]


@pytest.mark.asyncio
async def test_put_franjas_docente_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = await _docente(client, monkeypatch)
    res = await client.put("/api/v1/franjas", json={"franjas": FRANJAS}, headers=doc)
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_put_franjas_sin_token_401(client: AsyncClient) -> None:
    res = await client.put("/api/v1/franjas", json={"franjas": FRANJAS})
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_put_franjas_lista_vacia_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    res = await client.put("/api/v1/franjas", json={"franjas": []}, headers=admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_franjas_ids_duplicados_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    duplicadas = [FRANJAS[0], {"id": "1", "inicio": "09:10", "fin": "10:05"}]
    res = await client.put("/api/v1/franjas", json={"franjas": duplicadas}, headers=admin)
    assert res.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("hora", ["8:15", "24:00", "08:60"])
async def test_put_franjas_hora_invalida_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, hora: str
) -> None:
    admin = await _admin(client, monkeypatch)
    franjas = [{"id": "1", "inicio": hora, "fin": "23:59"}]
    res = await client.put("/api/v1/franjas", json={"franjas": franjas}, headers=admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_franjas_inicio_no_menor_que_fin_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    for inicio, fin in (("09:00", "09:00"), ("10:00", "09:00")):
        franjas = [{"id": "1", "inicio": inicio, "fin": fin}]
        res = await client.put("/api/v1/franjas", json={"franjas": franjas}, headers=admin)
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_franjas_solapadas_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    solapadas = [
        {"id": "1", "inicio": "08:00", "fin": "09:00"},
        {"id": "2", "inicio": "08:59", "fin": "10:00"},
    ]
    res = await client.put("/api/v1/franjas", json={"franjas": solapadas}, headers=admin)
    assert res.status_code == 422
    # Consecutivas (fin == inicio siguiente) no se solapan.
    consecutivas = [
        {"id": "1", "inicio": "08:00", "fin": "09:00"},
        {"id": "2", "inicio": "09:00", "fin": "10:00"},
    ]
    assert (await client.put("/api/v1/franjas", json={"franjas": consecutivas}, headers=admin)).status_code == 200


@pytest.mark.asyncio
async def test_put_franjas_conflicto_con_horario_existente_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {"dias": {"lunes": [{"franja": "2", "tipo": "guardia"}]}}
    assert (await client.put(f"/api/v1/usuarios/{destino}/horario", json=horario, headers=admin)).status_code == 200

    # Cambia la hora de la franja 2 en uso.
    cambiada = [FRANJAS[0], {"id": "2", "inicio": "09:15", "fin": "10:05"}, FRANJAS[2]]
    res = await client.put("/api/v1/franjas", json={"franjas": cambiada}, headers=admin)
    assert res.status_code == 409
    assert "2" in res.json()["detail"]
    # Elimina la franja 2 en uso.
    res = await client.put("/api/v1/franjas", json={"franjas": [FRANJAS[0], FRANJAS[2]]}, headers=admin)
    assert res.status_code == 409
    # Cambiar una franja sin uso sí es válido.
    libre = [FRANJAS[0], FRANJAS[1], {"id": "3", "inicio": "10:10", "fin": "11:00"}]
    assert (await client.put("/api/v1/franjas", json={"franjas": libre}, headers=admin)).status_code == 200
    # La lista rechazada no se ha aplicado.
    assert (await client.get("/api/v1/franjas", headers=admin)).json() == libre


# ---------------------------------------------------------------- Horario


@pytest.mark.asyncio
async def test_usuario_nuevo_tiene_horario_vacio(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    # Alta manual.
    manual = await usuario_service.create_manual(
        get_db(), UsuarioCreate(name="Manual", email="manual@example.com", departamento="X")
    )
    res = await client.get(f"/api/v1/usuarios/{manual.id}/horario", headers=admin)
    assert res.status_code == 200
    assert res.json()["dias"] == {}
    # Alta OAuth (usuario pendiente que consulta tras ser activado).
    doc = await _docente(client, monkeypatch)
    res = await client.get("/api/v1/usuarios/me/horario", headers=doc)
    assert res.status_code == 200
    assert res.json()["dias"] == {}


@pytest.mark.asyncio
async def test_put_horario_rellena_horas_y_normaliza_dias(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    cuerpo = {
        "dias": {
            "lunes": [
                {"franja": "3", "tipo": "guardia"},
                {"franja": "1", "tipo": "clase", "asignatura": "  DWES ", "grupo": "2DAW", "aula": "A1"},
            ]
        }
    }
    res = await client.put(f"/api/v1/usuarios/{destino}/horario", json=cuerpo, headers=admin)
    assert res.status_code == 200
    dias = res.json()["dias"]
    assert set(dias) == {"lunes", "martes", "miercoles", "jueves", "viernes"}
    assert dias["martes"] == []
    lunes = dias["lunes"]
    assert [b["franja"] for b in lunes] == ["1", "3"]  # ordenados por inicio
    assert (lunes[0]["inicio"], lunes[0]["fin"]) == ("08:15", "09:10")
    assert lunes[0]["asignatura"] == "DWES"
    assert (lunes[1]["inicio"], lunes[1]["fin"]) == ("10:05", "11:00")

    # Se guarda en Mongo y lo lee el propio docente por GET.
    guardado = await get_db()["usuarios"].find_one({"email": "destino@example.com"})
    assert set(guardado["horario"]) == {"lunes", "martes", "miercoles", "jueves", "viernes"}
    leido = await client.get(f"/api/v1/usuarios/{destino}/horario", headers=admin)
    assert leido.json()["dias"] == dias

    # El cliente no puede fijar inicio/fin.
    manipulado = {"dias": {"lunes": [{"franja": "1", "tipo": "guardia", "inicio": "01:00", "fin": "02:00"}]}}
    res = await client.put(f"/api/v1/usuarios/{destino}/horario", json=manipulado, headers=admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_audita_antes_despues(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    await client.put(
        f"/api/v1/usuarios/{destino}/horario",
        json={"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}},
        headers=admin,
    )
    await client.put(
        f"/api/v1/usuarios/{destino}/horario",
        json={"dias": {"martes": [{"franja": "2", "tipo": "reduccion"}]}},
        headers=admin,
    )
    registros = [
        r async for r in get_db()["auditoria"].find({"accion": "usuarios.put_horario"}).sort("fecha", 1)
    ]
    assert len(registros) == 2
    assert registros[0]["recurso_id"] == destino
    assert registros[0]["detalle"]["antes"] == {}
    assert registros[0]["detalle"]["despues"]["lunes"][0]["franja"] == "1"
    assert registros[1]["detalle"]["antes"]["lunes"][0]["franja"] == "1"
    assert registros[1]["detalle"]["despues"]["lunes"] == []
    assert registros[1]["detalle"]["despues"]["martes"][0]["tipo"] == "reduccion"


@pytest.mark.asyncio
async def test_put_horario_sin_franjas_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    destino = await _usuario_destino(client, admin)
    res = await client.put(
        f"/api/v1/usuarios/{destino}/horario",
        json={"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}},
        headers=admin,
    )
    assert res.status_code == 409
    assert "franjas" in res.json()["detail"]


@pytest.mark.asyncio
async def test_put_horario_franja_inexistente_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    res = await client.put(
        f"/api/v1/usuarios/{destino}/horario",
        json={"dias": {"lunes": [{"franja": "9", "tipo": "guardia"}]}},
        headers=admin,
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_dia_invalido_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    for dia in ("sabado", "miércoles", "Lunes"):
        res = await client.put(
            f"/api/v1/usuarios/{destino}/horario",
            json={"dias": {dia: [{"franja": "1", "tipo": "guardia"}]}},
            headers=admin,
        )
        assert res.status_code == 422, dia


@pytest.mark.asyncio
async def test_put_horario_franja_repetida_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    res = await client.put(
        f"/api/v1/usuarios/{destino}/horario",
        json={"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}, {"franja": "1", "tipo": "reduccion"}]}},
        headers=admin,
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_clase_sin_grupo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    url = f"/api/v1/usuarios/{destino}/horario"
    sin_grupo = {"dias": {"lunes": [{"franja": "1", "tipo": "clase", "asignatura": "DWES"}]}}
    assert (await client.put(url, json=sin_grupo, headers=admin)).status_code == 422
    grupo_en_blanco = {"dias": {"lunes": [{"franja": "1", "tipo": "clase", "asignatura": "DWES", "grupo": "   "}]}}
    assert (await client.put(url, json=grupo_en_blanco, headers=admin)).status_code == 422
    largo = {"dias": {"lunes": [{"franja": "1", "tipo": "guardia", "aula": "x" * 61}]}}
    assert (await client.put(url, json=largo, headers=admin)).status_code == 422


@pytest.mark.asyncio
async def test_put_horario_docente_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = await _docente(client, monkeypatch)
    propio = await _usuario_id(client, doc)
    res = await client.put(f"/api/v1/usuarios/{propio}/horario", json={"dias": {}}, headers=doc)
    assert res.status_code == 403
    sin_token = await client.put(f"/api/v1/usuarios/{propio}/horario", json={"dias": {}})
    assert sin_token.status_code == 401


@pytest.mark.asyncio
async def test_put_horario_usuario_inexistente_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    for uid in ("64b7f0f0f0f0f0f0f0f0f0f0", "no-es-un-id"):
        res = await client.put(f"/api/v1/usuarios/{uid}/horario", json={"dias": {}}, headers=admin)
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_put_horario_vacio_valido(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    url = f"/api/v1/usuarios/{destino}/horario"
    await client.put(url, json={"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}, headers=admin)
    res = await client.put(url, json={"dias": {}}, headers=admin)
    assert res.status_code == 200
    assert all(v == [] for v in res.json()["dias"].values())
