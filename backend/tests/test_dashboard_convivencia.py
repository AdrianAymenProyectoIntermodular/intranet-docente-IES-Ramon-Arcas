"""Tests del KPI 8 (uso del aula de convivencia, F3-04 RF-11). Requiere Mongo + Redis (BD _test)."""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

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
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import auth_service, convivencia_acceso, usuario_service

COLECCIONES = (
    "usuarios",
    "auditoria",
    "configuracion",
    "alumnos",
    "ausencias",
    "convivencia_derivaciones",
    "convivencia_sustituciones",
    "convivencia_asistencias",
)
FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10", "tipo": "lectiva"},
    {"id": "2", "inicio": "09:10", "fin": "10:05", "tipo": "lectiva"},
]
BASE = "/api/v1/dashboard/convivencia"


def _fijar_reloj(mp: pytest.MonkeyPatch, iso: str) -> None:
    momento = datetime.fromisoformat(iso).astimezone(UTC)
    mp.setattr(convivencia_acceso, "ahora", lambda: momento)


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


async def _activate(
    client: AsyncClient, mp: pytest.MonkeyPatch, email: str, roles: list[Role]
) -> tuple[dict[str, str], str]:
    claims = {"email": email, "sub": f"g-{email}", "name": email.split("@")[0], "email_verified": True}
    mp.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": f"tok-{email}"})
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    uid = me.json()["id"]
    await usuario_service.patch_usuario(get_db(), uid, UsuarioPatch(roles=roles, estado=UsuarioEstado.activo))
    login2 = await client.post("/api/v1/auth/google", json={"id_token": f"tok-{email}"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}, uid


async def _crear_alumnos(db: Any) -> tuple[str, str, str]:
    res = await db["alumnos"].insert_many(
        [
            {"nombre": "AlumnoSecretoUno", "grupo": "1DAW", "curso": "1º DAW"},
            {"nombre": "AlumnoSecretoDos", "grupo": "2DAW", "curso": "2º DAW"},
            {"nombre": "AlumnoSecretoTres", "grupo": "2DAW", "curso": "2º DAW"},
        ]
    )
    return tuple(str(i) for i in res.inserted_ids)


def _derivacion(
    alumno_id: str,
    inicio: str,
    fin: str,
    franjas: list[str],
    *,
    estado: str = "activa",
) -> dict[str, Any]:
    return {
        "alumno_id": alumno_id,
        "fecha_inicio": inicio,
        "fecha_fin": fin,
        "franjas": franjas,
        "motivo": "Motivo reservado",
        "trabajo": "Ejercicios",
        "estado": estado,
        "motivo_anulacion": "Error" if estado == "anulada" else None,
        "creado_por_id": "u-jef",
        "creado_en": datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
        "actualizado_en": datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
    }


@pytest.mark.asyncio
async def test_kpi8_cifras_caso_conocido(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    db = get_db()
    _fijar_reloj(monkeypatch, "2026-11-10T10:00:00+00:00")
    directiva, _ = await _activate(client, monkeypatch, "dir@x.com", [Role.directiva])
    _, doc_id = await _activate(client, monkeypatch, "doc@x.com", [Role.docente])

    from bson import ObjectId

    await db["usuarios"].update_one(
        {"_id": ObjectId(doc_id)},
        {
            "$set": {
                "horario": {
                    "lunes": [{"franja": "1", "tipo": "guardia", "destino": "convivencia", "inicio": "08:15", "fin": "09:10"}],
                    "martes": [{"franja": "1", "tipo": "guardia", "destino": "convivencia", "inicio": "08:15", "fin": "09:10"}],
                }
            }
        },
    )

    a, b, c = await _crear_alumnos(db)
    ins = await db["convivencia_derivaciones"].insert_many(
        [
            _derivacion(a, "2026-11-02", "2026-11-03", ["1"]),
            _derivacion(b, "2026-11-02", "2026-11-02", []),
            _derivacion(c, "2026-11-04", "2026-11-04", ["2"], estado="anulada"),
        ]
    )
    id_a, id_b = str(ins.inserted_ids[0]), str(ins.inserted_ids[1])
    await db["convivencia_asistencias"].insert_many(
        [
            {"derivacion_id": id_a, "alumno_id": a, "fecha": "2026-11-02", "franja": "1", "asistio": True},
            {"derivacion_id": id_b, "alumno_id": b, "fecha": "2026-11-02", "franja": "1", "asistio": False},
        ]
    )

    res = await client.get(BASE, headers=directiva)
    assert res.status_code == 200
    body = res.json()
    assert body["curso_escolar"] == "2026/2027"
    assert body["derivaciones"] == 2
    assert body["alumnos_distintos"] == 2
    assert body["franjas_previstas"] == 4
    assert body["asistencias"] == {"asistio": 1, "no_asistio": 1, "sin_marcar": 2}
    assert body["franjas_sin_docente"] == 1
    por_grupo = {g["grupo"]: g for g in body["por_grupo"]}
    assert por_grupo == {
        "1DAW": {"grupo": "1DAW", "derivaciones": 1, "franjas_previstas": 2},
        "2DAW": {"grupo": "2DAW", "derivaciones": 1, "franjas_previstas": 2},
    }
    assert body["por_mes"] == [{"mes": "2026-11", "derivaciones": 2, "franjas_previstas": 4}]


@pytest.mark.asyncio
async def test_kpi8_excluye_anuladas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    db = get_db()
    _fijar_reloj(monkeypatch, "2026-11-10T10:00:00+00:00")
    directiva, _ = await _activate(client, monkeypatch, "dir@x.com", [Role.directiva])
    a, b, _ = await _crear_alumnos(db)
    ins = await db["convivencia_derivaciones"].insert_many(
        [
            _derivacion(a, "2026-11-02", "2026-11-02", ["1"], estado="anulada"),
            _derivacion(b, "2026-11-03", "2026-11-03", ["2"], estado="anulada"),
        ]
    )
    await db["convivencia_asistencias"].insert_one(
        {"derivacion_id": str(ins.inserted_ids[0]), "alumno_id": a, "fecha": "2026-11-02", "franja": "1", "asistio": True}
    )

    res = await client.get(BASE, headers=directiva, params={"curso_escolar": "2026/2027"})
    assert res.status_code == 200
    assert res.json() == {
        "curso_escolar": "2026/2027",
        "derivaciones": 0,
        "alumnos_distintos": 0,
        "franjas_previstas": 0,
        "asistencias": {"asistio": 0, "no_asistio": 0, "sin_marcar": 0},
        "por_grupo": [],
        "por_mes": [],
        "franjas_sin_docente": 0,
    }


@pytest.mark.asyncio
async def test_kpi8_sin_nombres(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    db = get_db()
    _fijar_reloj(monkeypatch, "2026-11-10T10:00:00+00:00")
    admin, _ = await _activate(client, monkeypatch, "adm@x.com", [Role.admin])
    a, b, _ = await _crear_alumnos(db)
    await db["convivencia_derivaciones"].insert_many(
        [
            _derivacion(a, "2026-11-02", "2026-11-02", ["1"]),
            _derivacion(b, "2026-11-02", "2026-11-02", ["2"]),
        ]
    )

    res = await client.get(BASE, headers=admin)
    assert res.status_code == 200
    raw = res.text
    for prohibido in ("AlumnoSecretoUno", "AlumnoSecretoDos", a, b, "alumno_id", "alumno_nombre", "motivo"):
        assert prohibido not in raw


@pytest.mark.asyncio
async def test_kpi8_permisos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _fijar_reloj(monkeypatch, "2026-11-10T10:00:00+00:00")
    docente, _ = await _activate(client, monkeypatch, "doc@x.com", [Role.docente])
    jefatura, _ = await _activate(client, monkeypatch, "jef@x.com", [Role.jefatura])
    directiva, _ = await _activate(client, monkeypatch, "dir@x.com", [Role.directiva])
    admin, _ = await _activate(client, monkeypatch, "adm@x.com", [Role.admin])

    assert (await client.get(BASE)).status_code == 401
    assert (await client.get(BASE, headers=docente)).status_code == 403
    assert (await client.get(BASE, headers=jefatura)).status_code == 403
    assert (await client.get(BASE, headers=directiva)).status_code == 200
    assert (await client.get(BASE, headers=admin)).status_code == 200


@pytest.mark.asyncio
async def test_kpi8_curso_invalido_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    directiva, _ = await _activate(client, monkeypatch, "dir@x.com", [Role.directiva])
    assert (await client.get(BASE, headers=directiva, params={"curso_escolar": "abc"})).status_code == 422
    assert (await client.get(BASE, headers=directiva, params={"curso_escolar": "2026-2027"})).status_code == 422


@pytest.mark.asyncio
async def test_kpi8_en_curso_y_sustituto(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Las franjas futuras o en curso no son `sin_marcar` ni `sin_docente`; un sustituto cubre la franja."""
    db = get_db()
    # 2026-11-02 09:30 Madrid (UTC+1) = 08:30Z -> franja 1 (08:15-09:10) terminada, franja 2 (09:10-10:05) en curso
    _fijar_reloj(monkeypatch, "2026-11-02T08:30:00+00:00")
    directiva, _ = await _activate(client, monkeypatch, "dir@x.com", [Role.directiva])
    _, sustituto_id = await _activate(client, monkeypatch, "sus@x.com", [Role.docente])
    a, _, _ = await _crear_alumnos(db)
    await db["convivencia_derivaciones"].insert_one(_derivacion(a, "2026-11-02", "2026-11-02", []))
    await db["convivencia_sustituciones"].insert_one(
        {"fecha": "2026-11-02", "franja": "1", "usuario_id": sustituto_id, "creado_por_id": "u-jef"}
    )

    res = await client.get(BASE, headers=directiva)
    assert res.status_code == 200
    body = res.json()
    assert body["franjas_previstas"] == 2
    assert body["asistencias"] == {"asistio": 0, "no_asistio": 0, "sin_marcar": 1}
    assert body["franjas_sin_docente"] == 0

    otro_curso = await client.get(BASE, headers=directiva, params={"curso_escolar": "2025/2026"})
    assert otro_curso.status_code == 200
    assert otro_curso.json()["derivaciones"] == 0
