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
LECTIVAS = [{**f, "tipo": "lectiva"} for f in FRANJAS]  # respuesta de la API: `tipo` por defecto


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


async def _put_horario(
    client: AsyncClient, url: str, cuerpo: dict, headers: dict[str, str], *, version: int | None = None
):
    """PUT del horario con la versión vigente (la lee por GET salvo que se fuerce una)."""
    if "version" not in cuerpo:
        if version is None:
            actual = await client.get(url, headers=headers)
            version = actual.json().get("version", 0) if actual.status_code == 200 else 0
        cuerpo = {**cuerpo, "version": version}
    return await client.put(url, json=cuerpo, headers=headers)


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
    assert res.json() == LECTIVAS
    assert (await client.get("/api/v1/franjas", headers=admin)).json() == LECTIVAS

    nuevas = [FRANJAS[0], FRANJAS[1]]
    assert (await client.put("/api/v1/franjas", json={"franjas": nuevas}, headers=admin)).status_code == 200
    registros = [r async for r in get_db()["auditoria"].find({"accion": "franjas.put"}).sort("fecha", 1)]
    assert len(registros) == 2
    assert registros[0]["detalle"]["antes"] == []
    assert registros[0]["detalle"]["despues"] == LECTIVAS
    assert registros[1]["detalle"]["antes"] == LECTIVAS
    assert registros[1]["detalle"]["despues"] == [{**f, "tipo": "lectiva"} for f in nuevas]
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
async def test_put_franjas_cambio_hora_propaga_a_horarios(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {
        "dias": {
            "lunes": [{"franja": "2", "tipo": "guardia"}, {"franja": "3", "tipo": "guardia"}],
            "martes": [{"franja": "2", "tipo": "guardia"}],
        }
    }
    assert (await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", horario, admin)).status_code == 200
    # Bloque antiguo sin `franja`: la cascada no debe tocarlo.
    await get_db()["usuarios"].update_one(
        {"email": "destino@example.com"},
        {"$push": {"horario.miercoles": {"inicio": "09:10", "fin": "10:05", "tipo": "guardia"}}},
    )

    cambiada = [FRANJAS[0], {"id": "2", "inicio": "09:15", "fin": "10:05"}, FRANJAS[2]]
    res = await client.put("/api/v1/franjas", json={"franjas": cambiada}, headers=admin)
    assert res.status_code == 200, res.text

    dias = (await client.get(f"/api/v1/usuarios/{destino}/horario", headers=admin)).json()["dias"]
    for dia in ("lunes", "martes"):
        bloque = next(b for b in dias[dia] if b["franja"] == "2")
        assert (bloque["inicio"], bloque["fin"]) == ("09:15", "10:05")
    sin_cambio = next(b for b in dias["lunes"] if b["franja"] == "3")
    assert (sin_cambio["inicio"], sin_cambio["fin"]) == ("10:05", "11:00")
    antiguo = dias["miercoles"][0]
    assert antiguo["franja"] is None
    assert (antiguo["inicio"], antiguo["fin"]) == ("09:10", "10:05")

    registro = await get_db()["auditoria"].find_one({"accion": "franjas.put"}, sort=[("fecha", -1)])
    assert registro["detalle"]["propagadas"] == ["2"]


@pytest.mark.asyncio
async def test_put_franjas_reintento_repara_cascada_parcial(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {"dias": {"lunes": [{"franja": "2", "tipo": "guardia"}]}}
    assert (await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", horario, admin)).status_code == 200

    # Simula config guardada con la hora nueva pero cascada sin ejecutar.
    cambiada = [FRANJAS[0], {"id": "2", "inicio": "09:15", "fin": "10:05"}, FRANJAS[2]]
    await get_db()["configuracion"].update_one(
        {"_id": "franjas"}, {"$set": {"franjas": [{**f, "tipo": "lectiva"} for f in cambiada]}}
    )

    res = await client.put("/api/v1/franjas", json={"franjas": cambiada}, headers=admin)
    assert res.status_code == 200, res.text
    lunes = (await client.get(f"/api/v1/usuarios/{destino}/horario", headers=admin)).json()["dias"]["lunes"]
    assert (lunes[0]["inicio"], lunes[0]["fin"]) == ("09:15", "10:05")
    registro = await get_db()["auditoria"].find_one({"accion": "franjas.put"}, sort=[("fecha", -1)])
    assert registro["detalle"]["propagadas"] == ["2"]


@pytest.mark.asyncio
async def test_put_franjas_cambio_hora_reordena_bloques_por_inicio(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}, {"franja": "2", "tipo": "guardia"}]}}
    await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", horario, admin)
    # La franja 1 pasa a ser posterior a la 2 (sin solape).
    cambiadas = [
        {"id": "1", "inicio": "10:05", "fin": "11:00"},
        {"id": "2", "inicio": "09:10", "fin": "10:05"},
        {"id": "3", "inicio": "11:00", "fin": "11:30"},
    ]
    assert (await client.put("/api/v1/franjas", json={"franjas": cambiadas}, headers=admin)).status_code == 200
    lunes = (await client.get(f"/api/v1/usuarios/{destino}/horario", headers=admin)).json()["dias"]["lunes"]
    assert [b["franja"] for b in lunes] == ["2", "1"]


@pytest.mark.asyncio
async def test_put_franjas_eliminar_en_uso_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {"dias": {"lunes": [{"franja": "2", "tipo": "guardia"}]}}
    assert (await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", horario, admin)).status_code == 200

    res = await client.put("/api/v1/franjas", json={"franjas": [FRANJAS[0], FRANJAS[2]]}, headers=admin)
    assert res.status_code == 409
    assert "2" in res.json()["detail"]
    # Eliminar una franja sin uso sí es válido.
    assert (
        await client.put("/api/v1/franjas", json={"franjas": [FRANJAS[0], FRANJAS[1]]}, headers=admin)
    ).status_code == 200


@pytest.mark.asyncio
async def test_put_franjas_pasar_a_recreo_con_clase_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    horario = {
        "dias": {
            "lunes": [
                {"franja": "2", "tipo": "clase", "asignatura": "DWES", "grupo": "2DAW"},
                {"franja": "3", "tipo": "guardia"},
            ]
        }
    }
    assert (await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", horario, admin)).status_code == 200

    con_clase = [FRANJAS[0], {**FRANJAS[1], "tipo": "recreo"}, FRANJAS[2]]
    res = await client.put("/api/v1/franjas", json={"franjas": con_clase}, headers=admin)
    assert res.status_code == 409
    assert "2" in res.json()["detail"]
    # Una franja que solo tiene guardias sí puede pasar a recreo.
    con_guardia = [FRANJAS[0], FRANJAS[1], {**FRANJAS[2], "tipo": "recreo"}]
    res = await client.put("/api/v1/franjas", json={"franjas": con_guardia}, headers=admin)
    assert res.status_code == 200
    assert res.json()[2]["tipo"] == "recreo"


@pytest.mark.asyncio
async def test_franja_sin_tipo_se_lee_lectiva(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await get_db()["configuracion"].insert_one({"_id": "franjas", "franjas": FRANJAS})
    res = await client.get("/api/v1/franjas", headers=admin)
    assert res.status_code == 200
    assert [f["tipo"] for f in res.json()] == ["lectiva"] * 3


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
    res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", cuerpo, admin)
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
    res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", manipulado, admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_audita_antes_despues(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}, admin)
    await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {"martes": [{"franja": "2", "tipo": "reduccion"}]}}, admin)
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
    res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}, admin)
    assert res.status_code == 409
    assert "franjas" in res.json()["detail"]


@pytest.mark.asyncio
async def test_put_horario_franja_inexistente_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {"lunes": [{"franja": "9", "tipo": "guardia"}]}}, admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_dia_invalido_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    for dia in ("sabado", "miércoles", "Lunes"):
        res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {dia: [{"franja": "1", "tipo": "guardia"}]}}, admin)
        assert res.status_code == 422, dia


@pytest.mark.asyncio
async def test_put_horario_franja_repetida_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    res = await _put_horario(client, f"/api/v1/usuarios/{destino}/horario", {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}, {"franja": "1", "tipo": "reduccion"}]}}, admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_clase_sin_grupo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    url = f"/api/v1/usuarios/{destino}/horario"
    sin_grupo = {"dias": {"lunes": [{"franja": "1", "tipo": "clase", "asignatura": "DWES"}]}}
    assert (await _put_horario(client, url, sin_grupo, admin)).status_code == 422
    grupo_en_blanco = {"dias": {"lunes": [{"franja": "1", "tipo": "clase", "asignatura": "DWES", "grupo": "   "}]}}
    assert (await _put_horario(client, url, grupo_en_blanco, admin)).status_code == 422
    largo = {"dias": {"lunes": [{"franja": "1", "tipo": "guardia", "aula": "x" * 61}]}}
    assert (await _put_horario(client, url, largo, admin)).status_code == 422


@pytest.mark.asyncio
async def test_put_horario_docente_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = await _docente(client, monkeypatch)
    propio = await _usuario_id(client, doc)
    res = await _put_horario(client, f"/api/v1/usuarios/{propio}/horario", {"dias": {}}, doc)
    assert res.status_code == 403
    sin_token = await client.put(f"/api/v1/usuarios/{propio}/horario", json={"version": 0, "dias": {}})
    assert sin_token.status_code == 401


@pytest.mark.asyncio
async def test_put_horario_usuario_inexistente_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    for uid in ("64b7f0f0f0f0f0f0f0f0f0f0", "no-es-un-id"):
        res = await _put_horario(client, f"/api/v1/usuarios/{uid}/horario", {"dias": {}}, admin)
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_put_horario_vacio_valido(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    url = f"/api/v1/usuarios/{destino}/horario"
    await _put_horario(client, url, {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}, admin)
    res = await _put_horario(client, url, {"dias": {}}, admin)
    assert res.status_code == 200
    assert all(v == [] for v in res.json()["dias"].values())


# ---------------------------------------------------------------- Etapa 2: destino, recreo, versión, permisos

RECREO = {"id": "R1", "inicio": "11:00", "fin": "11:30", "tipo": "recreo"}
FRANJAS_RECREO = [*FRANJAS, RECREO]


async def _otro_usuario(client: AsyncClient, admin: dict[str, str], nombre: str = "Ana Pérez") -> str:
    res = await client.post(
        "/api/v1/usuarios",
        json={"name": nombre, "email": "ana@example.com", "departamento": "Informática"},
        headers=admin,
    )
    return res.json()["id"]


def _url(uid: str) -> str:
    return f"/api/v1/usuarios/{uid}/horario"


@pytest.mark.asyncio
async def test_put_horario_destino_sin_guardia_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    for bloque in (
        {"franja": "1", "tipo": "reduccion", "destino": "ordinaria"},
        {"franja": "1", "tipo": "clase", "asignatura": "DWES", "grupo": "2DAW", "destino": "convivencia"},
    ):
        res = await _put_horario(client, _url(destino), {"dias": {"lunes": [bloque]}}, admin)
        assert res.status_code == 422, bloque
    res = await _put_horario(
        client, _url(destino), {"dias": {"lunes": [{"franja": "1", "tipo": "guardia", "destino": "otro"}]}}, admin
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_clase_en_recreo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin, FRANJAS_RECREO)
    destino = await _usuario_destino(client, admin)
    for bloque in (
        {"franja": "R1", "tipo": "clase", "asignatura": "DWES", "grupo": "2DAW"},
        {"franja": "R1", "tipo": "reduccion"},
    ):
        res = await _put_horario(client, _url(destino), {"dias": {"lunes": [bloque]}}, admin)
        assert res.status_code == 422, bloque


@pytest.mark.asyncio
async def test_put_horario_convivencia_en_recreo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin, FRANJAS_RECREO)
    destino = await _usuario_destino(client, admin)
    bloque = {"franja": "R1", "tipo": "guardia", "destino": "convivencia"}
    res = await _put_horario(client, _url(destino), {"dias": {"lunes": [bloque]}}, admin)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_put_horario_guardia_recreo_valida(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin, FRANJAS_RECREO)
    destino = await _usuario_destino(client, admin)
    bloque = {"franja": "R1", "tipo": "guardia", "aula": "Planta baja"}
    res = await _put_horario(client, _url(destino), {"dias": {"lunes": [bloque]}}, admin)
    assert res.status_code == 200, res.text
    guardado = res.json()["dias"]["lunes"][0]
    assert (guardado["franja"], guardado["aula"], guardado["destino"]) == ("R1", "Planta baja", "ordinaria")


@pytest.mark.asyncio
async def test_put_horario_convivencia_ocupada_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    ana = await _otro_usuario(client, admin)
    luis = await _usuario_destino(client, admin)
    conv = {"dias": {"lunes": [{"franja": "3", "tipo": "guardia", "destino": "convivencia"}]}}
    assert (await _put_horario(client, _url(ana), conv, admin)).status_code == 200
    res = await _put_horario(client, _url(luis), conv, admin)
    assert res.status_code == 409
    assert "Ana Pérez" in res.json()["detail"]
    assert "lunes" in res.json()["detail"] and "3" in res.json()["detail"]
    # Otro día u otra franja sí es posible.
    otro = {"dias": {"martes": [{"franja": "3", "tipo": "guardia", "destino": "convivencia"}]}}
    assert (await _put_horario(client, _url(luis), otro, admin)).status_code == 200


@pytest.mark.asyncio
async def test_put_horario_convivencia_mismo_usuario_se_puede_reguardar(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    ana = await _otro_usuario(client, admin)
    conv = {"dias": {"lunes": [{"franja": "3", "tipo": "guardia", "destino": "convivencia"}]}}
    assert (await _put_horario(client, _url(ana), conv, admin)).status_code == 200
    assert (await _put_horario(client, _url(ana), conv, admin)).status_code == 200


@pytest.mark.asyncio
async def test_put_horario_version_obsoleta_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    assert (await client.get(_url(destino), headers=admin)).json()["version"] == 0
    primero = {"version": 0, "dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}
    segundo = {"version": 0, "dias": {"martes": [{"franja": "2", "tipo": "guardia"}]}}
    res1 = await client.put(_url(destino), json=primero, headers=admin)
    assert res1.status_code == 200
    assert res1.json()["version"] == 1
    res2 = await client.put(_url(destino), json=segundo, headers=admin)
    assert res2.status_code == 409
    assert "recarga" in res2.json()["detail"]
    leido = (await client.get(_url(destino), headers=admin)).json()
    assert leido["version"] == 1
    assert leido["dias"]["lunes"][0]["franja"] == "1"
    assert leido["dias"]["martes"] == []
    # La versión obsoleta gana a cualquier otra comprobación de datos.
    invalido = {"version": 0, "dias": {"lunes": [{"franja": "9", "tipo": "guardia"}]}}
    assert (await client.put(_url(destino), json=invalido, headers=admin)).status_code == 409


@pytest.mark.asyncio
async def test_put_horario_version_cero_acepta_documento_con_version_a_cero(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    await get_db()["usuarios"].update_one({"email": "destino@example.com"}, {"$set": {"horario_version": 0}})
    res = await client.put(_url(destino), json={"version": 0, "dias": {}}, headers=admin)
    assert res.status_code == 200
    assert res.json()["version"] == 1


@pytest.mark.asyncio
async def test_put_horario_sin_version_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    assert (await client.put(_url(destino), json={"dias": {}}, headers=admin)).status_code == 422
    assert (await client.put(_url(destino), json={"version": -1, "dias": {}}, headers=admin)).status_code == 422


@pytest.mark.asyncio
async def test_bloque_guardia_sin_destino_se_lee_ordinaria(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    destino = await _usuario_destino(client, admin)
    await get_db()["usuarios"].update_one(
        {"email": "destino@example.com"},
        {
            "$set": {
                "horario.lunes": [
                    {"inicio": "08:15", "fin": "09:10", "franja": "1", "tipo": "guardia"},
                    {"inicio": "09:10", "fin": "10:05", "franja": "2", "tipo": "reduccion"},
                ]
            }
        },
    )
    lunes = (await client.get(_url(destino), headers=admin)).json()["dias"]["lunes"]
    assert lunes[0]["destino"] == "ordinaria"
    assert lunes[1].get("destino") is None


@pytest.mark.asyncio
async def test_permisos_jefatura_horarios_y_usuarios(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    jefa = await _activate_as(client, monkeypatch, email="jefa@example.com", sub="g-jef", roles=[Role.jefatura])
    doc = await _docente(client, monkeypatch)

    assert (await client.get("/api/v1/usuarios", headers=jefa)).status_code == 200
    assert (await client.get("/api/v1/usuarios", headers=doc)).status_code == 403
    assert (await client.get(_url(destino), headers=jefa)).status_code == 200
    cuerpo = {"dias": {"lunes": [{"franja": "1", "tipo": "guardia"}]}}
    res = await _put_horario(client, _url(destino), cuerpo, jefa)
    assert res.status_code == 200, res.text
    # La auditoría registra a la jefatura como actor.
    jefa_id = await _usuario_id(client, jefa)
    registro = await get_db()["auditoria"].find_one({"accion": "usuarios.put_horario"}, sort=[("fecha", -1)])
    assert registro["usuario_id"] == jefa_id

    # Escrituras que siguen siendo solo admin.
    assert (await client.put("/api/v1/franjas", json={"franjas": FRANJAS}, headers=jefa)).status_code == 403
    nuevo = {"name": "X", "email": "x@example.com", "departamento": "Y"}
    assert (await client.post("/api/v1/usuarios", json=nuevo, headers=jefa)).status_code == 403
    assert (await client.patch(f"/api/v1/usuarios/{destino}", json={"name": "Z"}, headers=jefa)).status_code == 403
    assert (await client.put(f"/api/v1/usuarios/{destino}/roles", json={"roles": ["admin"]}, headers=jefa)).status_code == 403

    # Un docente no ve ni edita el horario ajeno, sí el propio.
    assert (await client.get(_url(destino), headers=doc)).status_code == 403
    assert (await client.put(_url(destino), json={"version": 0, "dias": {}}, headers=doc)).status_code == 403
    propio = await _usuario_id(client, doc)
    assert (await client.get(_url(propio), headers=doc)).status_code == 200


@pytest.mark.asyncio
async def test_listado_usuarios_jefatura_sin_datos_personales(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await _admin(client, monkeypatch)
    jefa = await _activate_as(client, monkeypatch, email="jefa@example.com", sub="g-jef", roles=[Role.jefatura])
    await get_db()["usuarios"].update_many({}, {"$set": {"dni": "12345678Z", "telefono": "600000000"}})

    items_jefa = (await client.get("/api/v1/usuarios", headers=jefa)).json()["items"]
    assert len(items_jefa) >= 2
    assert all(u["dni"] is None and u["telefono"] is None for u in items_jefa)
    items_admin = (await client.get("/api/v1/usuarios", headers=admin)).json()["items"]
    assert all(u["dni"] == "12345678Z" and u["telefono"] == "600000000" for u in items_admin)


@pytest.mark.asyncio
async def test_put_horario_campo_desconocido_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await _admin(client, monkeypatch)
    await _franjas(client, admin)
    destino = await _usuario_destino(client, admin)
    res = await client.put(_url(destino), json={"version": 0, "dias": {}, "extra": 1}, headers=admin)
    assert res.status_code == 422
