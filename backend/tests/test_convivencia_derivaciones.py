"""Tests de derivaciones al aula de convivencia (F3-04 RF-1..RF-5). Requieren Mongo + Redis (BD _test)."""

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta

import pytest
import pytest_asyncio
from bson import ObjectId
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
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import auth_service, guardia_service, usuario_service

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10", "tipo": "lectiva"},
    {"id": "2", "inicio": "09:10", "fin": "10:05", "tipo": "lectiva"},
    {"id": "3", "inicio": "10:05", "fin": "11:00", "tipo": "lectiva"},
    {"id": "R", "inicio": "11:00", "fin": "11:30", "tipo": "recreo"},
]
HOY = date(2026, 12, 14)  # lunes
COLECCIONES = (
    "usuarios",
    "auditoria",
    "configuracion",
    "alumnos",
    "convivencia_derivaciones",
    "convivencia_sustituciones",
    "convivencia_asistencias",
)
BASE = "/api/v1/convivencia/derivaciones"
TEXTO_MOTIVO = "motivo-secreto-xyz"
TEXTO_TRABAJO = "trabajo-secreto-xyz"
TEXTO_ANULACION = "anulacion-secreta-xyz"


@pytest.fixture(autouse=True)
def hoy_fijo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guardia_service, "hoy", lambda: HOY)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            db = get_db()
            for col in COLECCIONES:
                await db[col].delete_many({})
            await db["configuracion"].insert_one({"_id": "franjas", "franjas": FRANJAS})
            redis = get_redis()
            async for key in redis.scan_iter("refresh:*"):
                await redis.delete(key)
            yield ac


async def _activate_as(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, *, email: str, sub: str, roles: list[Role]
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


async def _jefatura(client: AsyncClient, mp: pytest.MonkeyPatch) -> dict[str, str]:
    return await _activate_as(client, mp, email="jefa@example.com", sub="g-jef", roles=[Role.jefatura])


async def _alumno(nombre: str = "Lucía Pérez", grupo: str = "1ESO-A") -> str:
    res = await get_db()["alumnos"].insert_one({"nombre": nombre, "grupo": grupo, "curso": "1º ESO"})
    return str(res.inserted_id)


def _cuerpo(alumno_id: str, **extra) -> dict:
    cuerpo = {
        "alumno_id": alumno_id,
        "fecha_inicio": HOY.isoformat(),
        "fecha_fin": (HOY + timedelta(days=2)).isoformat(),
        "franjas": [],
        "motivo": TEXTO_MOTIVO,
        "trabajo": TEXTO_TRABAJO,
    }
    cuerpo.update(extra)
    return cuerpo


async def _crear(client: AsyncClient, jef: dict, alumno_id: str, **extra) -> dict:
    res = await client.post(BASE, json=_cuerpo(alumno_id, **extra), headers=jef)
    assert res.status_code == 201, res.text
    return res.json()


async def test_crear_derivacion_jefatura(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    res = await client.post(BASE, json=_cuerpo(alumno_id, franjas=["1", "2"]), headers=jef)
    assert res.status_code == 201
    body = res.json()
    assert res.headers["location"] == f"{BASE}/{body['id']}"
    assert body["alumno_nombre"] == "Lucía Pérez"
    assert body["grupo"] == "1ESO-A"
    assert body["franjas"] == ["1", "2"]
    assert body["estado"] == "activa"
    assert body["finalizada"] is False
    assert body["motivo_anulacion"] is None
    assert body["creado_por_nombre"] == "jefa"
    assert body["motivo"] == TEXTO_MOTIVO
    detalle = await client.get(f"{BASE}/{body['id']}", headers=jef)
    assert detalle.status_code == 200
    assert detalle.json()["asistencias"] == []


async def test_crear_fecha_pasada_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    ayer = (HOY - timedelta(days=1)).isoformat()
    res = await client.post(BASE, json=_cuerpo(alumno_id, fecha_inicio=ayer), headers=jef)
    assert res.status_code == 422


async def test_crear_rango_invertido_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    res = await client.post(
        BASE, json=_cuerpo(alumno_id, fecha_fin=(HOY - timedelta(days=1)).isoformat()), headers=jef
    )
    assert res.status_code == 422


async def test_crear_rango_fin_de_semana_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    sabado = HOY + timedelta(days=5)
    res = await client.post(
        BASE,
        json=_cuerpo(alumno_id, fecha_inicio=sabado.isoformat(), fecha_fin=(sabado + timedelta(days=1)).isoformat()),
        headers=jef,
    )
    assert res.status_code == 422
    # Un rango que empieza en sábado pero contiene el lunes sí se admite.
    ok = await client.post(
        BASE,
        json=_cuerpo(alumno_id, fecha_inicio=sabado.isoformat(), fecha_fin=(sabado + timedelta(days=2)).isoformat()),
        headers=jef,
    )
    assert ok.status_code == 201


@pytest.mark.parametrize("franjas", [["R"], ["9"], ["1", "1"]])
async def test_crear_franja_recreo_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, franjas: list[str]
) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    res = await client.post(BASE, json=_cuerpo(alumno_id, franjas=franjas), headers=jef)
    assert res.status_code == 422


@pytest.mark.parametrize("alumno_id", ["no-es-un-id", str(ObjectId())])
async def test_crear_alumno_inexistente_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, alumno_id: str
) -> None:
    jef = await _jefatura(client, monkeypatch)
    res = await client.post(BASE, json=_cuerpo(alumno_id), headers=jef)
    assert res.status_code == 422


@pytest.mark.parametrize(
    "extra", [{"estado": "anulada"}, {"creado_por_id": "x"}, {"id": "x"}, {"finalizada": True}]
)
async def test_crear_campos_extra_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, extra: dict
) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    res = await client.post(BASE, json=_cuerpo(alumno_id, **extra), headers=jef)
    assert res.status_code == 422
    assert await get_db()["convivencia_derivaciones"].count_documents({}) == 0


async def test_solape_mismo_alumno_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    primera = await _crear(client, jef, alumno_id, franjas=["1", "2"])
    # Franja en común (2) y rango que intersecta.
    res = await client.post(
        BASE, json=_cuerpo(alumno_id, franjas=["2", "3"], fecha_inicio=(HOY + timedelta(days=1)).isoformat()), headers=jef
    )
    assert res.status_code == 409
    assert primera["id"] in res.json()["detail"]
    # Día completo choca con cualquier franja.
    res = await client.post(BASE, json=_cuerpo(alumno_id, franjas=[]), headers=jef)
    assert res.status_code == 409


async def test_sin_solape_franjas_distintas_201(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    await _crear(client, jef, alumno_id, franjas=["1"])
    await _crear(client, jef, alumno_id, franjas=["2"])
    # Mismo alumno, fechas posteriores sin intersección.
    await _crear(
        client,
        jef,
        alumno_id,
        franjas=["1"],
        fecha_inicio=(HOY + timedelta(days=7)).isoformat(),
        fecha_fin=(HOY + timedelta(days=8)).isoformat(),
    )
    # Otro alumno, mismas fechas y franjas.
    otro = await _alumno("Mario Gil", "2ESO-B")
    await _crear(client, jef, otro, franjas=["1"])


async def test_altas_concurrentes_solapadas_una_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    r1, r2 = await asyncio.gather(
        client.post(BASE, json=_cuerpo(alumno_id, franjas=["1"]), headers=jef),
        client.post(BASE, json=_cuerpo(alumno_id, franjas=["1"]), headers=jef),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]
    assert await get_db()["convivencia_derivaciones"].count_documents({"alumno_id": alumno_id}) == 1


async def test_editar_reaplica_solapes(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    await _crear(client, jef, alumno_id, franjas=["1"])
    segunda = await _crear(client, jef, alumno_id, franjas=["2"])
    res = await client.patch(f"{BASE}/{segunda['id']}", json={"franjas": ["1", "2"]}, headers=jef)
    assert res.status_code == 409
    guardada = await get_db()["convivencia_derivaciones"].find_one({"_id": ObjectId(segunda["id"])})
    assert guardada["franjas"] == ["2"]
    ok = await client.patch(
        f"{BASE}/{segunda['id']}", json={"trabajo": "  Otro trabajo  ", "franjas": ["3"]}, headers=jef
    )
    assert ok.status_code == 200
    assert ok.json()["trabajo"] == "Otro trabajo"
    assert ok.json()["franjas"] == ["3"]


async def test_editar_validaciones_y_campos_extra(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    url = f"{BASE}/{der['id']}"
    assert (await client.patch(url, json={}, headers=jef)).status_code == 422
    assert (await client.patch(url, json={"estado": "anulada"}, headers=jef)).status_code == 422
    assert (await client.patch(url, json={"motivo": None}, headers=jef)).status_code == 422
    ayer = (HOY - timedelta(days=1)).isoformat()
    assert (await client.patch(url, json={"fecha_inicio": ayer}, headers=jef)).status_code == 422
    assert (await client.patch(url, json={"fecha_fin": ayer}, headers=jef)).status_code == 422
    assert (await client.patch(f"{BASE}/no-valido", json={"motivo": "x"}, headers=jef)).status_code == 404
    assert (await client.patch(f"{BASE}/{ObjectId()}", json={"motivo": "x"}, headers=jef)).status_code == 404


async def test_editar_finalizada_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    manana_fin = HOY + timedelta(days=10)
    monkeypatch.setattr(guardia_service, "hoy", lambda: manana_fin)
    res = await client.patch(f"{BASE}/{der['id']}", json={"motivo": "nuevo"}, headers=jef)
    assert res.status_code == 409
    res = await client.post(
        f"{BASE}/{der['id']}/anulacion", json={"motivo_anulacion": "tarde"}, headers=jef
    )
    assert res.status_code == 409
    detalle = await client.get(f"{BASE}/{der['id']}", headers=jef)
    assert detalle.json()["finalizada"] is True


async def test_anular_requiere_motivo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    url = f"{BASE}/{der['id']}/anulacion"
    assert (await client.post(url, json={}, headers=jef)).status_code == 422
    assert (await client.post(url, json={"motivo_anulacion": "   "}, headers=jef)).status_code == 422
    assert (await client.post(url, json={"motivo_anulacion": "x", "estado": "activa"}, headers=jef)).status_code == 422
    assert (await client.post(f"{BASE}/{ObjectId()}/anulacion", json={"motivo_anulacion": "x"}, headers=jef)).status_code == 404


async def test_anulada_no_cuenta_en_solapes(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    der = await _crear(client, jef, alumno_id, franjas=["1"])
    res = await client.post(f"{BASE}/{der['id']}/anulacion", json={"motivo_anulacion": TEXTO_ANULACION}, headers=jef)
    assert res.status_code == 200
    assert res.json()["estado"] == "anulada"
    assert res.json()["motivo_anulacion"] == TEXTO_ANULACION
    await _crear(client, jef, alumno_id, franjas=["1"])


async def test_anular_dos_veces_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    url = f"{BASE}/{der['id']}/anulacion"
    assert (await client.post(url, json={"motivo_anulacion": "a"}, headers=jef)).status_code == 200
    assert (await client.post(url, json={"motivo_anulacion": "b"}, headers=jef)).status_code == 409
    assert (await client.patch(f"{BASE}/{der['id']}", json={"motivo": "c"}, headers=jef)).status_code == 409


async def test_listado_vigencias(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    a1, a2, a3 = await _alumno("A1"), await _alumno("A2"), await _alumno("A3")
    futura = await _crear(
        client, jef, a1, fecha_inicio=(HOY + timedelta(days=7)).isoformat(), fecha_fin=(HOY + timedelta(days=8)).isoformat()
    )
    actual = await _crear(client, jef, a2)
    anulada = await _crear(client, jef, a3)
    await client.post(f"{BASE}/{anulada['id']}/anulacion", json={"motivo_anulacion": "x"}, headers=jef)
    # Una ya finalizada, insertada directamente (las altas pasadas no se admiten).
    await get_db()["convivencia_derivaciones"].insert_one(
        {
            "alumno_id": a1,
            "fecha_inicio": (HOY - timedelta(days=10)).isoformat(),
            "fecha_fin": (HOY - timedelta(days=9)).isoformat(),
            "franjas": [],
            "motivo": "m",
            "trabajo": "t",
            "estado": "activa",
            "creado_por_id": "x",
            "creado_en": datetime(2026, 1, 1),
            "actualizado_en": datetime(2026, 1, 1),
        }
    )

    async def ids(**params: str) -> list[str]:
        res = await client.get(BASE, params=params, headers=jef)
        assert res.status_code == 200
        return [d["id"] for d in res.json()]

    assert await ids() == [actual["id"]]
    assert await ids(vigencia="hoy") == [actual["id"]]
    assert await ids(vigencia="proximas") == [futura["id"]]
    historico = await ids(vigencia="historico")
    assert len(historico) == 4
    assert set(historico[1:]) == {actual["id"], anulada["id"], futura["id"]}
    assert historico[0] != actual["id"]  # la finalizada (más antigua) va primero
    assert await ids(vigencia="historico", alumno_id=a2) == [actual["id"]]
    assert (await client.get(BASE, params={"vigencia": "otra"}, headers=jef)).status_code == 422
    assert (await client.get(BASE, params={"alumno_id": "no-valido"}, headers=jef)).status_code == 422


async def test_permisos_derivaciones(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    alumno_id = await _alumno()
    assert (await client.get(BASE)).status_code == 401
    doc = await _activate_as(client, monkeypatch, email="doc@example.com", sub="g-doc", roles=[Role.docente])
    for res in (
        await client.get(BASE, headers=doc),
        await client.post(BASE, json=_cuerpo(alumno_id), headers=doc),
        await client.get(f"{BASE}/{ObjectId()}", headers=doc),
        await client.patch(f"{BASE}/{ObjectId()}", json={"motivo": "x"}, headers=doc),
        await client.post(f"{BASE}/{ObjectId()}/anulacion", json={"motivo_anulacion": "x"}, headers=doc),
    ):
        assert res.status_code == 403
    dir_ = await _activate_as(client, monkeypatch, email="dir@example.com", sub="g-dir", roles=[Role.directiva])
    assert (await client.get(BASE, headers=dir_)).status_code == 403
    admin = await _activate_as(client, monkeypatch, email="adm@example.com", sub="g-adm", roles=[Role.admin])
    assert (await client.post(BASE, json=_cuerpo(alumno_id), headers=admin)).status_code == 201
    assert await get_db()["convivencia_derivaciones"].count_documents({}) == 1


async def test_mutaciones_auditadas_sin_textos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    der = await _crear(client, jef, alumno_id)
    nuevo_texto = "otro-texto-nuevo"
    assert (
        await client.patch(
            f"{BASE}/{der['id']}",
            json={"motivo": nuevo_texto, "fecha_fin": (HOY + timedelta(days=3)).isoformat()},
            headers=jef,
        )
    ).status_code == 200
    await client.get(BASE, params={"vigencia": "historico"}, headers=jef)
    await client.get(f"{BASE}/{der['id']}", headers=jef)
    # Intentos fallidos (409 por solape y 422) con los mismos textos.
    assert (await client.post(BASE, json=_cuerpo(alumno_id), headers=jef)).status_code == 409
    assert (
        await client.post(BASE, json=_cuerpo(alumno_id, fecha_inicio="2020-01-01"), headers=jef)
    ).status_code == 422
    assert (
        await client.post(
            f"{BASE}/{der['id']}/anulacion", json={"motivo_anulacion": TEXTO_ANULACION}, headers=jef
        )
    ).status_code == 200
    assert (
        await client.post(
            f"{BASE}/{der['id']}/anulacion", json={"motivo_anulacion": TEXTO_ANULACION}, headers=jef
        )
    ).status_code == 409
    registros = {r["accion"]: r async for r in get_db()["auditoria"].find({"recurso_tipo": "convivencia"})}
    assert {
        "convivencia.crear",
        "convivencia.editar",
        "convivencia.anular",
        "convivencia.listar",
        "convivencia.detalle",
    } <= set(registros)
    assert registros["convivencia.crear"]["detalle"]["alumno_id"] == alumno_id
    assert registros["convivencia.editar"]["detalle"]["campos"] == ["fecha_fin", "motivo"]
    assert registros["convivencia.anular"]["recurso_id"] == der["id"]
    # Se revisan TODOS los documentos de auditoría, enteros.
    volcado = " ".join([str(d) async for d in get_db()["auditoria"].find({})])
    for texto in (TEXTO_MOTIVO, TEXTO_TRABAJO, TEXTO_ANULACION, nuevo_texto):
        assert texto not in volcado


async def test_ediciones_concurrentes_no_pierden_cambios(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    url = f"{BASE}/{der['id']}"
    r1, r2 = await asyncio.gather(
        client.patch(url, json={"motivo": "motivo-A"}, headers=jef),
        client.patch(url, json={"trabajo": "trabajo-B"}, headers=jef),
    )
    assert {r1.status_code, r2.status_code} <= {200, 409}
    assert 200 in (r1.status_code, r2.status_code)
    final = await get_db()["convivencia_derivaciones"].find_one({"_id": ObjectId(der["id"])})
    if r1.status_code == 200:
        assert final["motivo"] == "motivo-A"
    else:
        assert final["motivo"] == TEXTO_MOTIVO
    if r2.status_code == 200:
        assert final["trabajo"] == "trabajo-B"
    else:
        assert final["trabajo"] == TEXTO_TRABAJO


async def test_undo_edicion_no_resucita_anulada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import convivencia_service

    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    oid = ObjectId(der["id"])

    async def cas_fallido(_db, _alumno) -> bool:
        # Entre la escritura y el CAS alguien anula la derivación.
        await get_db()["convivencia_derivaciones"].update_one(
            {"_id": oid}, {"$set": {"estado": "anulada", "motivo_anulacion": "x"}, "$inc": {"rev": 1}}
        )
        return False

    monkeypatch.setattr(convivencia_service, "_cerrar_version", cas_fallido)
    res = await client.patch(f"{BASE}/{der['id']}", json={"motivo": "nuevo"}, headers=jef)
    assert res.status_code == 409
    final = await get_db()["convivencia_derivaciones"].find_one({"_id": oid})
    assert final["estado"] == "anulada"
    assert final["motivo_anulacion"] == "x"


async def test_undo_fallido_devuelve_503(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import convivencia_service

    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()

    async def cas_fallido(_db, _alumno) -> bool:
        return False

    monkeypatch.setattr(convivencia_service, "_cerrar_version", cas_fallido)
    original = convivencia_service._deshacer

    async def deshacer_roto(operacion, derivacion_id):
        async def falla() -> None:
            raise RuntimeError("mongo caído")

        return await original(falla, derivacion_id)

    monkeypatch.setattr(convivencia_service, "_deshacer", deshacer_roto)
    res = await client.post(BASE, json=_cuerpo(alumno_id), headers=jef)
    assert res.status_code == 503
    assert "revisa la derivación" in res.json()["detail"]


async def test_lecturas_jefatura_auditadas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    alumno_id = await _alumno()
    der = await _crear(client, jef, alumno_id)
    await client.get(BASE, params={"vigencia": "historico", "alumno_id": alumno_id}, headers=jef)
    await client.get(f"{BASE}/{der['id']}", headers=jef)
    col = get_db()["auditoria"]
    listar = await col.find_one({"accion": "convivencia.listar"})
    assert listar["detalle"] == {"vigencia": "historico", "alumno_id": alumno_id, "derivacion_ids": [der["id"]]}
    detalle = await col.find_one({"accion": "convivencia.detalle"})
    assert detalle["recurso_id"] == der["id"]
    assert detalle["detalle"]["derivacion_ids"] == [der["id"]]


async def test_detalle_incluye_asistencias(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    der = await _crear(client, jef, await _alumno())
    docente = await get_db()["usuarios"].find_one({"email": "jefa@example.com"})
    await get_db()["convivencia_asistencias"].insert_one(
        {
            "derivacion_id": der["id"],
            "alumno_id": der["alumno_id"],
            "fecha": HOY.isoformat(),
            "franja": "1",
            "asistio": True,
            "marcado_por_id": str(docente["_id"]),
        }
    )
    res = await client.get(f"{BASE}/{der['id']}", headers=jef)
    assert res.json()["asistencias"] == [
        {"fecha": HOY.isoformat(), "franja": "1", "asistio": True, "marcado_por_nombre": "jefa"}
    ]
    assert (await client.get(f"{BASE}/{ObjectId()}", headers=jef)).status_code == 404


async def test_get_alumnos_jefatura_200(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    await _alumno("Lucía Pérez")
    jef = await _jefatura(client, monkeypatch)
    res = await client.get("/api/v1/alumnos", params={"q": "lucía"}, headers=jef)
    assert res.status_code == 200
    assert [a["nombre"] for a in res.json()] == ["Lucía Pérez"]
    tutor = await _activate_as(client, monkeypatch, email="tut@example.com", sub="g-tut", roles=[Role.tutor])
    assert (await client.get("/api/v1/alumnos", headers=tutor)).status_code == 403
