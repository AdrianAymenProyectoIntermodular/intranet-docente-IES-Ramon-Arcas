"""F3-06: enganches de guardias con ausencias y comisiones (G-1, G-2, G-7, G-8) y KPIs 4 y 9.

Los expedientes se insertan con el esquema de F3-05 §6: el módulo de Aymen no hace falta.
Requiere Mongo + Redis (BD _test).
"""

import os
import random
from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest
import pytest_asyncio
from fastapi import HTTPException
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
from app.services import auth_service, dashboard_service, guardia_service, usuario_service
from app.services.ausencias_consulta import ausentes_en

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10"},
    {"id": "3", "inicio": "10:05", "fin": "11:00"},
]
LUNES = date(2026, 12, 14)
MARTES = LUNES + timedelta(days=1)
COLECCIONES = (
    "usuarios",
    "auditoria",
    "configuracion",
    "guardias",
    "contadores_guardia",
    "ausencias",
    "comisiones",
    "calendar_pendientes",
)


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


@pytest.fixture(autouse=True)
def rng_sembrado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guardia_service, "rng", random.Random(0))


async def _activate(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, email: str, roles: list[Role]
) -> tuple[dict[str, str], str]:
    sub = "g-" + email.split("@")[0]
    claims = {"email": email, "sub": sub, "name": email.split("@")[0], "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    access = login.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    uid = me.json()["id"]
    await usuario_service.patch_usuario(get_db(), uid, UsuarioPatch(roles=roles, estado=UsuarioEstado.activo))
    login2 = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}, uid


def _bloque(franja: str, tipo: str, **extra: str) -> dict:
    horas = {f["id"]: (f["inicio"], f["fin"]) for f in FRANJAS}
    inicio, fin = horas[franja]
    return {"inicio": inicio, "fin": fin, "franja": franja, "tipo": tipo, **extra}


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


async def _expediente(
    coleccion: str,
    docente_id: str,
    desde: date,
    hasta: date | None = None,
    *,
    franjas: list[str] | None = None,
    estado: str = "pendiente_firma",
    **extra: object,
) -> str:
    doc = {
        "docente_id": docente_id,
        "estado": estado,
        "fecha_inicio": desde.isoformat(),
        "fecha_fin": (hasta or desde).isoformat(),
        "franjas": franjas or [],
        **extra,
    }
    return str((await get_db()[coleccion].insert_one(doc)).inserted_id)


async def _guardia(ausente_id: str, fecha: date, franja: str = "3", estado: str = "pendiente", **extra: object) -> str:
    doc = {
        "fecha": fecha.isoformat(),
        "dia_semana": guardia_service.dia_semana(fecha),
        "franja": franja,
        "estado": estado,
        "ausente_id": ausente_id,
        "asignado_id": None,
        "cubre_id": None,
        **extra,
    }
    return str((await get_db()["guardias"].insert_one(doc)).inserted_id)


# ------------------------------------------------------------------------------ G-1


@pytest.mark.asyncio
async def test_g1_anulada_no_cuenta_y_comision_si(client: AsyncClient) -> None:
    db = get_db()
    await _expediente("ausencias", "a", LUNES, estado="anulada")
    await _expediente("comisiones", "c", LUNES, franjas=["3"])
    await _expediente("ausencias", "g", LUNES, estado="registrada", tipo="generica")
    assert await ausentes_en(db, LUNES, "3") == {"c", "g"}
    assert await ausentes_en(db, LUNES, "1") == {"g"}


@pytest.mark.asyncio
async def test_g1_comision_genera_guardia_y_anulada_no(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefatura, _ = await _activate(client, monkeypatch, "jefa@example.com", [Role.jefatura])
    clase = {"lunes": [_bloque("3", "clase", asignatura="Lengua", grupo="2ESO-B", aula="B2")]}
    en_comision = await _usuario("En comision", clase)
    anulado = await _usuario("Anulado", clase)
    await _usuario("Libre", {"lunes": [_bloque("3", "guardia")]})
    await _expediente("comisiones", en_comision, LUNES)
    await _expediente("ausencias", anulado, LUNES, estado="anulada")

    res = await client.post(
        "/api/v1/guardias/asignar", json={"fecha": LUNES.isoformat(), "franja": "3"}, headers=jefatura
    )
    assert res.status_code == 200, res.text
    assert [g["ausente_id"] for g in res.json()] == [en_comision]


# ------------------------------------------------------------------------------ G-2


@pytest.mark.asyncio
async def test_g2_retira_pendientes_y_asignadas_del_rango(client: AsyncClient) -> None:
    db = get_db()
    await _guardia("x", LUNES, "3", "pendiente")
    await _guardia("x", MARTES, "3", "asignada", cubre_id="b", asignado_id="b")
    await _guardia("x", MARTES + timedelta(days=1), "3")  # fuera del rango
    await _guardia("otro", LUNES, "3")  # otro docente
    assert await guardia_service.retirar_guardias_de(db, "x", LUNES, MARTES, []) == 2
    restantes = sorted([(g["ausente_id"], g["fecha"]) async for g in db["guardias"].find()])
    assert restantes == [("otro", LUNES.isoformat()), ("x", (MARTES + timedelta(days=1)).isoformat())]


@pytest.mark.asyncio
async def test_g2_solo_las_franjas_indicadas(client: AsyncClient) -> None:
    db = get_db()
    await _guardia("x", LUNES, "1")
    await _guardia("x", LUNES, "3")
    assert await guardia_service.retirar_guardias_de(db, "x", LUNES, LUNES, ["3"]) == 1
    assert [g["franja"] async for g in db["guardias"].find()] == ["1"]


@pytest.mark.asyncio
async def test_g2_con_guardia_cubierta_409_y_no_borra_nada(client: AsyncClient) -> None:
    db = get_db()
    await _guardia("x", LUNES, "3", "cubierta", cubre_id="b")
    await _guardia("x", MARTES, "3", "pendiente")
    with pytest.raises(HTTPException) as exc:
        await guardia_service.retirar_guardias_de(db, "x", LUNES, MARTES, [])
    assert exc.value.status_code == 409
    assert await db["guardias"].count_documents({}) == 2


@pytest.mark.asyncio
async def test_g2_conserva_huecos_con_otro_expediente_vigente(client: AsyncClient) -> None:
    db = get_db()
    anular = await _expediente("ausencias", "x", LUNES, MARTES)
    await _expediente("comisiones", "x", MARTES)  # el martes sigue fuera por la comisión
    await _guardia("x", LUNES)
    await _guardia("x", MARTES)
    borradas = await guardia_service.retirar_guardias_de(db, "x", LUNES, MARTES, [], excluir_expediente_id=anular)
    assert borradas == 1
    assert [g["fecha"] async for g in db["guardias"].find()] == [MARTES.isoformat()]


# ------------------------------------------------------------------------------ G-7


@pytest.mark.asyncio
async def test_g7_exportacion_por_docente_id_con_comisiones(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    yo, uid = await _activate(client, monkeypatch, "doc@example.com", [Role.docente])
    await _expediente("ausencias", uid, LUNES, tipo="generica", franjas=["3"])
    await _expediente("comisiones", uid, MARTES, organismo="Consejería", lugar="Murcia")
    await _expediente("ausencias", "otro", LUNES, tipo="generica")
    res = await client.get("/api/v1/usuarios/me/datos", headers=yo)
    assert res.status_code == 200, res.text
    datos = res.json()
    assert [(a["tipo"], a["franjas"]) for a in datos["ausencias"]] == [("generica", ["3"])]
    assert [(c["organismo"], c["lugar"]) for c in datos["comisiones"]] == [("Consejería", "Murcia")]
    assert "justificante" not in datos["ausencias"][0]


# ------------------------------------------------------------------------------ G-8


@pytest.mark.asyncio
async def test_g8_ausencias_hoy_docentes_distintos_en_madrid(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    db = get_db()
    monkeypatch.setattr(dashboard_service, "hoy_centro", lambda: LUNES)
    await _expediente("ausencias", "a", LUNES, franjas=["1"])
    await _expediente("ausencias", "a", LUNES, franjas=["3"])  # mismo docente: cuenta una vez
    await _expediente("comisiones", "b", LUNES)
    await _expediente("ausencias", "c", LUNES, estado="anulada")
    await _expediente("ausencias", "d", MARTES)
    assert (await dashboard_service.get_kpis(db)).ausencias_hoy == 2


# ------------------------------------------------------------------------------ KPIs 4 y 9


@pytest.mark.asyncio
async def test_kpi4_ausencias_del_curso(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    directiva, _ = await _activate(client, monkeypatch, "dir@example.com", [Role.directiva])
    await _expediente("ausencias", "a", date(2026, 10, 5), tipo="generica")
    await _expediente("ausencias", "a", date(2026, 12, 14), tipo="extraescolar")
    await _expediente("ausencias", "b", date(2026, 12, 15), tipo="generica")
    await _expediente("ausencias", "c", date(2026, 12, 16), tipo="administrativa", estado="anulada")
    await _expediente("ausencias", "d", date(2026, 6, 1), tipo="generica")  # curso anterior
    await _guardia("a", LUNES, estado="cubierta", cubre_id="z")
    await _guardia("b", MARTES)

    res = await client.get("/api/v1/dashboard/ausencias", headers=directiva, params={"curso_escolar": "2026/2027"})
    assert res.status_code == 200, res.text
    kpi = res.json()
    assert kpi["curso_escolar"] == "2026/2027"
    assert (kpi["total"], kpi["anuladas"], kpi["docentes_distintos"]) == (3, 1, 2)
    assert kpi["por_tipo"] == [
        {"clave": "generica", "total": 2},
        {"clave": "administrativa", "total": 0},
        {"clave": "extraescolar", "total": 1},
    ]
    assert kpi["por_mes"] == [{"mes": "2026-10", "total": 1}, {"mes": "2026-12", "total": 2}]
    assert kpi["guardias"] == {"generadas": 2, "cubiertas": 1, "porcentaje_cubiertas": 50.0}


@pytest.mark.asyncio
async def test_kpi9_comisiones_del_curso(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    directiva, _ = await _activate(client, monkeypatch, "dir@example.com", [Role.directiva])
    await _expediente("comisiones", "a", date(2026, 11, 3), estado="firmada")
    await _expediente("comisiones", "a", date(2026, 11, 20), estado="pendiente_firma")
    await _expediente("comisiones", "b", date(2026, 12, 1), estado="anulada")
    res = await client.get("/api/v1/dashboard/comisiones", headers=directiva, params={"curso_escolar": "2026/2027"})
    assert res.status_code == 200, res.text
    kpi = res.json()
    assert (kpi["total"], kpi["anuladas"], kpi["docentes_distintos"]) == (2, 1, 1)
    assert kpi["por_estado"] == [
        {"clave": "registrada", "total": 0},
        {"clave": "pendiente_firma", "total": 1},
        {"clave": "firmada", "total": 1},
    ]
    assert kpi["por_mes"] == [{"mes": "2026-11", "total": 2}]


@pytest.mark.asyncio
async def test_kpis_4_y_9_vacios_y_solo_direccion(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    docente, _ = await _activate(client, monkeypatch, "doc@example.com", [Role.docente])
    for ruta in ("/api/v1/dashboard/ausencias", "/api/v1/dashboard/comisiones"):
        assert (await client.get(ruta, headers=docente)).status_code == 403
    admin, _ = await _activate(client, monkeypatch, "adm@example.com", [Role.admin])
    vacio = (await client.get("/api/v1/dashboard/ausencias", headers=admin)).json()
    assert vacio["total"] == 0 and vacio["guardias"]["porcentaje_cubiertas"] == 0.0
    assert (await client.get("/api/v1/dashboard/comisiones", headers=admin, params={"curso_escolar": "26/27"})).status_code == 422
