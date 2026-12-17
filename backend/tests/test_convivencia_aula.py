"""Tests del aula de convivencia: acceso, sustituciones, asistencia, cuadrante (F3-04 RF-6..RF-10).

El reloj del servidor se sustituye con `convivencia_acceso.ahora`. Requieren Mongo + Redis (BD _test).
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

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
from app.services import auditoria_service, auth_service, convivencia_acceso, guardia_service, usuario_service

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10", "tipo": "lectiva"},
    {"id": "2", "inicio": "09:10", "fin": "10:05", "tipo": "lectiva"},
    {"id": "3", "inicio": "10:05", "fin": "11:00", "tipo": "lectiva"},
    {"id": "R", "inicio": "11:00", "fin": "11:30", "tipo": "recreo"},
]
HOY = date(2026, 12, 14)  # lunes; en diciembre Madrid = UTC+1
EN_FRANJA_3 = "2026-12-14T09:30:00+00:00"  # 10:30 Madrid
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
BASE = "/api/v1/convivencia"
TEXTO_MOTIVO = "motivo-secreto-xyz"
TEXTO_TRABAJO = "trabajo-visible-abc"


def _reloj(mp: pytest.MonkeyPatch, iso: str) -> None:
    momento = datetime.fromisoformat(iso).astimezone(UTC)
    mp.setattr(convivencia_acceso, "ahora", lambda: momento)


@pytest.fixture(autouse=True)
def relojes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guardia_service, "hoy", lambda: HOY)
    _reloj(monkeypatch, EN_FRANJA_3)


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


def _bloque(franja: str, tipo: str = "guardia", destino: str | None = "convivencia") -> dict:
    inicio, fin = {"1": ("08:15", "09:10"), "2": ("09:10", "10:05"), "3": ("10:05", "11:00")}[franja]
    bloque = {"franja": franja, "tipo": tipo, "inicio": inicio, "fin": fin}
    if tipo == "guardia" and destino:
        bloque["destino"] = destino
    return bloque


class Persona:
    def __init__(self, headers: dict[str, str], user_id: str) -> None:
        self.h = headers
        self.id = user_id


async def _docente(
    client: AsyncClient,
    mp: pytest.MonkeyPatch,
    nombre: str,
    franjas_convivencia: list[str] | tuple[str, ...] = (),
    dia: str = "lunes",
    roles: list[Role] | None = None,
) -> Persona:
    h = await _activate_as(
        client, mp, email=f"{nombre}@example.com", sub=f"g-{nombre}", roles=roles or [Role.docente]
    )
    horario = {dia: [_bloque(f) for f in franjas_convivencia]} if franjas_convivencia else {}
    doc = await get_db()["usuarios"].find_one_and_update(
        {"email": f"{nombre}@example.com"}, {"$set": {"horario": horario}}
    )
    return Persona(h, str(doc["_id"]))


async def _jefatura(client: AsyncClient, mp: pytest.MonkeyPatch) -> Persona:
    return await _docente(client, mp, "jefa", roles=[Role.jefatura])


async def _derivar(
    client: AsyncClient, jef: Persona, nombre: str = "Lucía Pérez", franjas: list[str] | None = None, **extra
) -> dict:
    res = await get_db()["alumnos"].insert_one({"nombre": nombre, "grupo": "1ESO-A", "curso": "1º ESO"})
    cuerpo = {
        "alumno_id": str(res.inserted_id),
        "fecha_inicio": HOY.isoformat(),
        "fecha_fin": (HOY + timedelta(days=2)).isoformat(),
        "franjas": franjas if franjas is not None else ["3"],
        "motivo": TEXTO_MOTIVO,
        "trabajo": TEXTO_TRABAJO,
    }
    cuerpo.update(extra)
    r = await client.post(f"{BASE}/derivaciones", json=cuerpo, headers=jef.h)
    assert r.status_code == 201, r.text
    return r.json()


async def _ausencia(docente_id: str, franjas: list[str] | None = None) -> None:
    doc: dict = {"docente_id": docente_id, "fecha_inicio": HOY.isoformat(), "fecha_fin": HOY.isoformat()}
    if franjas is not None:
        doc["franjas"] = franjas
    await get_db()["ausencias"].insert_one(doc)


async def _aula(client: AsyncClient, p: Persona, **params):
    return await client.get(f"{BASE}/aula", params=params or None, headers=p.h)


async def _sustituir(client: AsyncClient, jef: Persona, usuario_id: str, franja: str = "3", fecha: date = HOY):
    return await client.put(
        f"{BASE}/sustituciones/{fecha.isoformat()}/{franja}", json={"usuario_id": usuario_id}, headers=jef.h
    )


# ------------------------------------------------------------------ acceso


async def test_titular_ve_alumnos_en_su_franja(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    res = await _aula(client, titular)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["fecha"] == "2026-12-14"
    assert body["franja"]["id"] == "3"
    assert body["via"] == "titular"
    assert body["alumnos"] == [
        {
            "derivacion_id": der["id"],
            "alumno_nombre": "Lucía Pérez",
            "grupo": "1ESO-A",
            "trabajo": TEXTO_TRABAJO,
            "asistio": None,
        }
    ]


async def test_respuesta_sin_motivo_ni_alumno_id(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    res = await _aula(client, titular)
    assert set(res.json()["alumnos"][0]) == {"derivacion_id", "alumno_nombre", "grupo", "trabajo", "asistio"}
    assert TEXTO_MOTIVO not in res.text
    assert der["alumno_id"] not in res.text
    marca = await client.put(f"{BASE}/aula/asistencias/{der['id']}", json={"asistio": True}, headers=titular.h)
    assert TEXTO_MOTIVO not in marca.text
    assert der["alumno_id"] not in marca.text


@pytest.mark.parametrize(
    ("iso", "esperado"),
    [
        ("2026-12-14T07:15:00+00:00", 200),  # 08:15 Madrid = inicio exacto de la franja 1
        ("2026-12-14T08:09:59+00:00", 200),  # 09:09:59
        ("2026-12-14T08:10:00+00:00", 403),  # 09:10 = fin exacto de la franja 1 (ya es la 2)
        ("2026-12-14T07:14:59+00:00", 403),  # 08:14:59
    ],
)
async def test_limite_inicio_inclusivo_fin_exclusivo(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, iso: str, esperado: int
) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["1"])
    _reloj(monkeypatch, iso)
    assert (await _aula(client, titular)).status_code == esperado


@pytest.mark.parametrize(
    "iso",
    [
        "2026-12-14T10:00:00+00:00",  # 11:00 Madrid: recreo (y fin exacto de la 3)
        "2026-12-14T10:15:00+00:00",  # 11:15 recreo
        "2026-12-14T13:00:00+00:00",  # 14:00 fuera de horario
        "2026-12-14T05:00:00+00:00",  # 06:00 antes de clase
        "2026-12-19T09:30:00+00:00",  # sábado
        "2026-12-20T09:30:00+00:00",  # domingo
    ],
)
async def test_recreo_y_fin_de_semana_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, iso: str) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["1", "2", "3"])
    _reloj(monkeypatch, iso)
    res = await _aula(client, titular)
    assert res.status_code == 403
    assert res.json()["detail"] == "No tienes guardia en el aula de convivencia en este momento"


async def test_otro_docente_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    await _docente(client, monkeypatch, "titular", ["3"])
    otro = await _docente(client, monkeypatch, "otro")
    await _derivar(client, jef)
    res = await _aula(client, otro)
    assert res.status_code == 403
    assert TEXTO_TRABAJO not in res.text


async def test_jefatura_sin_guardia_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    await _docente(client, monkeypatch, "titular", ["3"])
    assert (await _aula(client, jef)).status_code == 403


async def test_titular_de_otra_franja_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    de_la_2 = await _docente(client, monkeypatch, "dos", ["2"])
    de_otro_dia = await _docente(client, monkeypatch, "martes", ["3"], dia="martes")
    ordinaria = await _docente(client, monkeypatch, "ordinaria")
    await get_db()["usuarios"].update_one(
        {"_id": ObjectId(ordinaria.id)},
        {"$set": {"horario": {"lunes": [_bloque("3", destino=None)]}}},  # guardia ordinaria
    )
    await _derivar(client, jef)
    assert (await _aula(client, de_la_2)).status_code == 403
    assert (await _aula(client, de_otro_dia)).status_code == 403
    assert (await _aula(client, ordinaria)).status_code == 403


async def test_titular_ausente_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    await _derivar(client, jef)
    await _ausencia(titular.id, franjas=["3"])
    res = await _aula(client, titular)
    assert res.status_code == 403
    assert TEXTO_TRABAJO not in res.text


async def test_titular_ausente_otra_franja_conserva_acceso(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    await _ausencia(titular.id, franjas=["1"])
    assert (await _aula(client, titular)).status_code == 200


async def test_sustituto_ve_y_titular_pierde_acceso(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    sustituto = await _docente(client, monkeypatch, "sustituto")
    der = await _derivar(client, jef)
    assert (await _aula(client, titular)).status_code == 200
    assert (await _sustituir(client, jef, sustituto.id)).status_code == 200
    # Sin reiniciar nada: el titular pierde el acceso en la siguiente petición.
    assert (await _aula(client, titular)).status_code == 403
    res = await _aula(client, sustituto)
    assert res.status_code == 200
    assert res.json()["via"] == "sustituto"
    assert [a["derivacion_id"] for a in res.json()["alumnos"]] == [der["id"]]
    # Quitar la sustitución devuelve el acceso al titular y se lo quita al sustituto.
    assert (await client.delete(f"{BASE}/sustituciones/{HOY.isoformat()}/3", headers=jef.h)).status_code == 204
    assert (await _aula(client, titular)).status_code == 200
    assert (await _aula(client, sustituto)).status_code == 403


async def test_sustituto_inactivo_no_devuelve_acceso_al_titular(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    sustituto = await _docente(client, monkeypatch, "sustituto")
    await _sustituir(client, jef, sustituto.id)
    await get_db()["usuarios"].update_one({"_id": ObjectId(sustituto.id)}, {"$set": {"estado": "inactivo"}})
    assert (await _aula(client, titular)).status_code == 403
    assert await convivencia_acceso.responsable(get_db(), HOY, "3") is None


async def test_sustitucion_de_otra_franja_no_da_acceso(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    sustituto = await _docente(client, monkeypatch, "sustituto")
    await _sustituir(client, jef, sustituto.id, franja="2")
    assert (await _aula(client, sustituto)).status_code == 403
    await _sustituir(client, jef, sustituto.id, franja="3", fecha=HOY + timedelta(days=1))
    assert (await _aula(client, sustituto)).status_code == 403


async def test_sustitucion_sin_titular(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    sustituto = await _docente(client, monkeypatch, "sustituto")
    der = await _derivar(client, jef)
    assert (await _aula(client, sustituto)).status_code == 403
    assert (await _sustituir(client, jef, sustituto.id)).status_code == 200
    res = await _aula(client, sustituto)
    assert res.status_code == 200
    assert res.json()["via"] == "sustituto"
    assert res.json()["alumnos"][0]["derivacion_id"] == der["id"]


async def test_dos_titulares_ambos_con_acceso_y_responsable_determinista(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = await _docente(client, monkeypatch, "a", ["3"])
    b = await _docente(client, monkeypatch, "b", ["3"])
    assert (await _aula(client, a)).status_code == 200
    assert (await _aula(client, b)).status_code == 200
    esperado = min(a.id, b.id)
    assert await convivencia_acceso.responsable(get_db(), HOY, "3") == (esperado, "titular")
    await _ausencia(esperado, franjas=["3"])
    assert await convivencia_acceso.responsable(get_db(), HOY, "3") == (max(a.id, b.id), "titular")


@pytest.mark.parametrize(
    ("iso", "esperado"),
    [
        ("2027-03-29T06:30:00+00:00", 200),  # 08:30 Madrid (CEST, UTC+2)
        ("2026-10-26T07:30:00+00:00", 200),  # 08:30 Madrid (CET, UTC+1)
        ("2027-03-29T07:30:00+00:00", 403),  # 09:30 Madrid: ya es la franja 2
    ],
)
async def test_cambio_horario(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, iso: str, esperado: int
) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["1"])
    _reloj(monkeypatch, iso)
    res = await _aula(client, titular)
    assert res.status_code == esperado, res.text
    if esperado == 200:
        assert res.json()["franja"]["id"] == "1"


async def test_cambio_horario_verano_con_alumnos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["1"])
    der = await _derivar(client, jef, franjas=["1"], fecha_fin="2027-04-01")
    _reloj(monkeypatch, "2027-03-29T06:30:00+00:00")
    res = await _aula(client, titular)
    assert res.status_code == 200
    assert res.json()["fecha"] == "2027-03-29"
    assert [a["derivacion_id"] for a in res.json()["alumnos"]] == [der["id"]]


async def test_derivaciones_no_vigentes_no_aparecen(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    await _derivar(client, jef, "Otra franja", franjas=["2"])
    await _derivar(client, jef, "Futura", fecha_inicio="2026-12-15", fecha_fin="2026-12-16")
    anulada = await _derivar(client, jef, "Anulada")
    await client.post(
        f"{BASE}/derivaciones/{anulada['id']}/anulacion", json={"motivo_anulacion": "x"}, headers=jef.h
    )
    dia_completo = await _derivar(client, jef, "Día completo", franjas=[])
    res = await _aula(client, titular)
    assert [a["derivacion_id"] for a in res.json()["alumnos"]] == [dia_completo["id"]]


# ------------------------------------------------------------------ asistencia


async def test_asistencia_marca_y_corrige(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    url = f"{BASE}/aula/asistencias/{der['id']}"
    r1 = await client.put(url, json={"asistio": True}, headers=titular.h)
    assert r1.status_code == 200, r1.text
    assert r1.json() == {
        "derivacion_id": der["id"],
        "alumno_nombre": "Lucía Pérez",
        "grupo": "1ESO-A",
        "trabajo": TEXTO_TRABAJO,
        "asistio": True,
    }
    r2 = await client.put(url, json={"asistio": False}, headers=titular.h)
    assert r2.json()["asistio"] is False
    assert (await _aula(client, titular)).json()["alumnos"][0]["asistio"] is False
    marcas = [m async for m in get_db()["convivencia_asistencias"].find({})]
    assert len(marcas) == 1
    assert marcas[0]["derivacion_id"] == der["id"]
    assert marcas[0]["alumno_id"] == der["alumno_id"]
    assert marcas[0]["fecha"] == "2026-12-14"
    assert marcas[0]["franja"] == "3"
    assert marcas[0]["asistio"] is False
    assert marcas[0]["marcado_por_id"] == titular.id
    auditado = [r async for r in get_db()["auditoria"].find({"accion": "convivencia.asistencia"}).sort("_id")]
    assert len(auditado) == 2
    assert auditado[0]["recurso_tipo"] == "convivencia"
    assert auditado[0]["detalle"] == {
        "derivacion_id": der["id"],
        "fecha": "2026-12-14",
        "franja": "3",
        "asistio": True,
    }


async def test_asistencia_entrada_invalida_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    url = f"{BASE}/aula/asistencias/{der['id']}"
    assert (await client.put(url, json={}, headers=titular.h)).status_code == 422
    assert (await client.put(url, json={"asistio": "quizá"}, headers=titular.h)).status_code == 422
    extra = {"asistio": True, "fecha": "2026-12-01", "franja": "1", "marcado_por_id": "x"}
    assert (await client.put(url, json=extra, headers=titular.h)).status_code == 422
    assert await get_db()["convivencia_asistencias"].count_documents({}) == 0


async def test_asistencia_derivacion_ajena_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    otra_franja = await _derivar(client, jef, "Otra franja", franjas=["2"])
    futura = await _derivar(client, jef, "Futura", fecha_inicio="2026-12-15", fecha_fin="2026-12-16")
    anulada = await _derivar(client, jef, "Anulada")
    await client.post(
        f"{BASE}/derivaciones/{anulada['id']}/anulacion", json={"motivo_anulacion": "x"}, headers=jef.h
    )
    ids = [otra_franja["id"], futura["id"], anulada["id"], str(ObjectId()), "no-es-un-objectid", "123"]
    for derivacion_id in ids:
        res = await client.put(
            f"{BASE}/aula/asistencias/{derivacion_id}", json={"asistio": True}, headers=titular.h
        )
        assert res.status_code == 404, (derivacion_id, res.text)
        assert res.json()["detail"] == "Derivación no encontrada en tu franja"
    assert await get_db()["convivencia_asistencias"].count_documents({}) == 0


async def test_asistencia_sin_acceso_403_no_escribe(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    await _docente(client, monkeypatch, "titular", ["3"])
    otro = await _docente(client, monkeypatch, "otro")
    der = await _derivar(client, jef)
    res = await client.put(f"{BASE}/aula/asistencias/{der['id']}", json={"asistio": True}, headers=otro.h)
    assert res.status_code == 403
    assert await get_db()["convivencia_asistencias"].count_documents({}) == 0
    denegado = await get_db()["auditoria"].find_one({"accion": "convivencia.aula_denegado"})
    assert denegado["usuario_id"] == otro.id


async def test_asistencia_tras_fin_de_franja_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    url = f"{BASE}/aula/asistencias/{der['id']}"
    assert (await client.put(url, json={"asistio": True}, headers=titular.h)).status_code == 200
    _reloj(monkeypatch, "2026-12-14T10:00:00+00:00")  # 11:00 Madrid: fin exacto
    assert (await client.put(url, json={"asistio": False}, headers=titular.h)).status_code == 403
    marca = await get_db()["convivencia_asistencias"].find_one({})
    assert marca["asistio"] is True


async def test_asistencia_titular_desplazado_403(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    sustituto = await _docente(client, monkeypatch, "sustituto")
    der = await _derivar(client, jef)
    await _sustituir(client, jef, sustituto.id)
    url = f"{BASE}/aula/asistencias/{der['id']}"
    assert (await client.put(url, json={"asistio": True}, headers=titular.h)).status_code == 403
    assert (await client.put(url, json={"asistio": True}, headers=sustituto.h)).status_code == 200


async def test_parametros_extra_ignorados_no_cambian_identidad(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    otro = await _docente(client, monkeypatch, "otro")
    der = await _derivar(client, jef)
    res = await client.get(
        f"{BASE}/aula",
        params={"usuario_id": titular.id, "franja": "3", "fecha": HOY.isoformat(), "via": "titular"},
        headers=otro.h,
    )
    assert res.status_code == 403
    assert TEXTO_TRABAJO not in res.text
    res = await client.put(
        f"{BASE}/aula/asistencias/{der['id']}",
        params={"usuario_id": titular.id, "fecha": HOY.isoformat(), "franja": "3"},
        json={"asistio": True},
        headers={**otro.h, "X-Usuario-Id": titular.id},
    )
    assert res.status_code == 403
    # Un parámetro `fecha`/`franja` no mueve el reloj del titular legítimo.
    _reloj(monkeypatch, "2026-12-14T05:00:00+00:00")
    res = await client.get(f"{BASE}/aula", params={"franja": "3", "fecha": HOY.isoformat()}, headers=titular.h)
    assert res.status_code == 403


async def test_sin_token_401(client: AsyncClient) -> None:
    assert (await client.get(f"{BASE}/aula")).status_code == 401
    assert (await client.put(f"{BASE}/aula/asistencias/x", json={"asistio": True})).status_code == 401
    assert (await client.get(f"{BASE}/aula/mis-franjas")).status_code == 401


# ------------------------------------------------------------------ auditoría


async def test_denegado_auditado(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    otro = await _docente(client, monkeypatch, "otro")
    assert (await _aula(client, otro)).status_code == 403  # franja 3, sin guardia
    _reloj(monkeypatch, "2026-12-14T10:15:00+00:00")  # recreo
    assert (await _aula(client, otro)).status_code == 403
    _reloj(monkeypatch, "2026-12-19T09:30:00+00:00")  # sábado
    assert (await _aula(client, otro)).status_code == 403
    registros = [r async for r in get_db()["auditoria"].find({"accion": "convivencia.aula_denegado"}).sort("_id")]
    assert [r["detalle"] for r in registros] == [
        {"fecha": "2026-12-14", "franja": "3", "motivo": "sin_acceso"},
        {"fecha": "2026-12-14", "franja": None, "motivo": "fuera_de_franja"},
        {"fecha": "2026-12-19", "franja": None, "motivo": "fuera_de_franja"},
    ]
    assert all(r["usuario_id"] == otro.id and r["recurso_tipo"] == "convivencia" for r in registros)


async def test_consulta_auditada_con_ids(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    d1 = await _derivar(client, jef, "Uno")
    d2 = await _derivar(client, jef, "Dos")
    assert (await _aula(client, titular)).status_code == 200
    reg = await get_db()["auditoria"].find_one({"accion": "convivencia.aula_consultar"})
    assert reg["usuario_id"] == titular.id
    assert reg["recurso_tipo"] == "convivencia"
    assert reg["detalle"] == {
        "fecha": "2026-12-14",
        "franja": "3",
        "via": "titular",
        "derivacion_ids": [d1["id"], d2["id"]],
    }
    volcado = " ".join([str(d) async for d in get_db()["auditoria"].find({})])
    assert TEXTO_MOTIVO not in volcado
    assert TEXTO_TRABAJO not in volcado


async def test_auditoria_falla_503_sin_datos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)

    async def falla(*_a, **_k) -> None:
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    res = await _aula(client, titular)
    assert res.status_code == 503
    assert "alumnos" not in res.json()
    assert TEXTO_TRABAJO not in res.text
    res = await client.put(f"{BASE}/aula/asistencias/{der['id']}", json={"asistio": True}, headers=titular.h)
    assert res.status_code == 503
    assert TEXTO_TRABAJO not in res.text
    res = await client.get(f"{BASE}/cuadrante", headers=jef.h)
    assert res.status_code == 503
    assert TEXTO_TRABAJO not in res.text


# ------------------------------------------------------------------ sustituciones


async def test_sustitucion_crud_y_auditoria(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    s1 = await _docente(client, monkeypatch, "uno")
    s2 = await _docente(client, monkeypatch, "dos")
    r1 = await _sustituir(client, jef, s1.id)
    assert r1.status_code == 200, r1.text
    assert r1.json() == {
        "fecha": "2026-12-14",
        "franja": "3",
        "usuario_id": s1.id,
        "usuario_nombre": "uno",
        "creado_por_id": jef.id,
    }
    r2 = await _sustituir(client, jef, s2.id)  # idempotente: cambia
    assert r2.json()["usuario_id"] == s2.id
    assert await get_db()["convivencia_sustituciones"].count_documents({}) == 1
    lista = await client.get(f"{BASE}/sustituciones", params={"fecha": "2026-12-14"}, headers=jef.h)
    assert [(s["franja"], s["usuario_id"], s["usuario_nombre"]) for s in lista.json()] == [("3", s2.id, "dos")]
    por_defecto = await client.get(f"{BASE}/sustituciones", headers=jef.h)  # hoy
    assert len(por_defecto.json()) == 1
    otro_dia = await client.get(f"{BASE}/sustituciones", params={"fecha": "2026-12-15"}, headers=jef.h)
    assert otro_dia.json() == []
    assert (await client.delete(f"{BASE}/sustituciones/2026-12-14/3", headers=jef.h)).status_code == 204
    assert (await client.delete(f"{BASE}/sustituciones/2026-12-14/3", headers=jef.h)).status_code == 404
    puts = [r async for r in get_db()["auditoria"].find({"accion": "convivencia.sustitucion_put"}).sort("_id")]
    assert [r["detalle"] for r in puts] == [
        {"fecha": "2026-12-14", "franja": "3", "usuario_id_antes": None, "usuario_id_despues": s1.id},
        {"fecha": "2026-12-14", "franja": "3", "usuario_id_antes": s1.id, "usuario_id_despues": s2.id},
    ]
    borrado = await get_db()["auditoria"].find_one({"accion": "convivencia.sustitucion_delete"})
    assert borrado["detalle"] == {"fecha": "2026-12-14", "franja": "3", "usuario_id_antes": s2.id}
    assert borrado["recurso_tipo"] == "convivencia"


async def test_sustitucion_validaciones_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    activo = await _docente(client, monkeypatch, "activo")
    pendiente = await _docente(client, monkeypatch, "pendiente")
    await get_db()["usuarios"].update_one({"_id": ObjectId(pendiente.id)}, {"$set": {"estado": "pendiente"}})
    inactivo = await _docente(client, monkeypatch, "inactivo")
    await get_db()["usuarios"].update_one({"_id": ObjectId(inactivo.id)}, {"$set": {"estado": "inactivo"}})
    ayer = HOY - timedelta(days=1)
    assert (await _sustituir(client, jef, activo.id, fecha=ayer)).status_code == 422
    assert (await _sustituir(client, jef, activo.id, fecha=date(2026, 12, 19))).status_code == 422  # sábado
    assert (await _sustituir(client, jef, activo.id, franja="R")).status_code == 422  # recreo
    assert (await _sustituir(client, jef, activo.id, franja="9")).status_code == 422  # no existe
    for uid in (pendiente.id, inactivo.id, str(ObjectId()), "no-es-un-objectid"):
        assert (await _sustituir(client, jef, uid)).status_code == 422, uid
    res = await client.put(
        f"{BASE}/sustituciones/2026-12-14/3", json={"usuario_id": activo.id, "x": 1}, headers=jef.h
    )
    assert res.status_code == 422
    res = await client.put(f"{BASE}/sustituciones/no-fecha/3", json={"usuario_id": activo.id}, headers=jef.h)
    assert res.status_code == 422
    assert await get_db()["convivencia_sustituciones"].count_documents({}) == 0
    # Hoy mismo sí vale (fecha >= hoy).
    assert (await _sustituir(client, jef, activo.id)).status_code == 200


async def test_sustitucion_usa_reloj_inyectable(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    activo = await _docente(client, monkeypatch, "activo")
    # 00:30 Madrid del martes 15 = 23:30Z del lunes 14: «hoy» ya es martes.
    _reloj(monkeypatch, "2026-12-14T23:30:00+00:00")
    assert (await _sustituir(client, jef, activo.id, fecha=HOY)).status_code == 422
    assert (await _sustituir(client, jef, activo.id, fecha=HOY + timedelta(days=1))).status_code == 200


async def test_permisos_sustituciones_y_cuadrante(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    directiva = await _docente(client, monkeypatch, "directiva", roles=[Role.directiva])
    admin = await _docente(client, monkeypatch, "admin", roles=[Role.admin])
    for p in (titular, directiva):
        assert (await client.get(f"{BASE}/sustituciones", headers=p.h)).status_code == 403
        assert (await _sustituir(client, p, titular.id)).status_code == 403
        assert (await client.delete(f"{BASE}/sustituciones/2026-12-14/3", headers=p.h)).status_code == 403
        assert (await client.get(f"{BASE}/cuadrante", headers=p.h)).status_code == 403
    assert (await client.get(f"{BASE}/sustituciones")).status_code == 401
    assert (await client.get(f"{BASE}/cuadrante")).status_code == 401
    assert (await client.get(f"{BASE}/sustituciones", headers=admin.h)).status_code == 200
    assert (await client.get(f"{BASE}/cuadrante", headers=admin.h)).status_code == 200
    assert (await _sustituir(client, admin, titular.id)).status_code == 200


# ------------------------------------------------------------------ cuadrante


async def test_cuadrante_sin_docente(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    t1 = await _docente(client, monkeypatch, "uno", ["1"])
    t3 = await _docente(client, monkeypatch, "tres", ["3"])
    sust = await _docente(client, monkeypatch, "sust")
    der = await _derivar(client, jef, franjas=["2", "3"])
    await _ausencia(t3.id, franjas=["3"])  # titular de la 3 ausente, sin sustituto
    await _ausencia(t1.id, franjas=["1"])  # titular de la 1 ausente, con sustituto
    await _sustituir(client, jef, sust.id, franja="1")
    res = await client.get(f"{BASE}/cuadrante", params={"fecha": "2026-12-14"}, headers=jef.h)
    assert res.status_code == 200, res.text
    f1, f2, f3 = res.json()
    assert [f["franja"]["id"] for f in (f1, f2, f3)] == ["1", "2", "3"]  # lectivas por inicio, sin recreo
    assert (f1["responsable_id"], f1["responsable_nombre"], f1["via"], f1["titular_ausente"]) == (
        sust.id,
        "sust",
        "sustituto",
        False,
    )
    assert f1["alumnos"] == []
    assert (f2["responsable_id"], f2["responsable_nombre"], f2["via"], f2["titular_ausente"]) == (
        None,
        None,
        None,
        False,
    )
    assert [a["derivacion_id"] for a in f2["alumnos"]] == [der["id"]]
    assert (f3["responsable_id"], f3["via"], f3["titular_ausente"]) == (None, None, True)
    assert [a["derivacion_id"] for a in f3["alumnos"]] == [der["id"]]
    assert set(f3["alumnos"][0]) == {"derivacion_id", "alumno_nombre", "grupo", "trabajo", "asistio"}
    assert TEXTO_MOTIVO not in res.text
    reg = await get_db()["auditoria"].find_one({"accion": "convivencia.cuadrante"})
    assert reg["detalle"]["fecha"] == "2026-12-14"
    assert reg["detalle"]["derivacion_ids"] == [der["id"]]
    assert reg["recurso_tipo"] == "convivencia"


async def test_cuadrante_titular_presente_y_asistencias(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    der = await _derivar(client, jef)
    await client.put(f"{BASE}/aula/asistencias/{der['id']}", json={"asistio": False}, headers=titular.h)
    res = await client.get(f"{BASE}/cuadrante", headers=jef.h)  # sin fecha: hoy
    f3 = res.json()[2]
    assert (f3["responsable_id"], f3["responsable_nombre"], f3["via"], f3["titular_ausente"]) == (
        titular.id,
        "titular",
        "titular",
        False,
    )
    assert f3["alumnos"][0]["asistio"] is False
    # El 15 la derivación sigue vigente pero sin marca; el titular solo tiene horario el lunes.
    otro = await client.get(f"{BASE}/cuadrante", params={"fecha": "2026-12-15"}, headers=jef.h)
    assert otro.json()[2]["alumnos"][0]["asistio"] is None
    assert otro.json()[2]["responsable_id"] is None


async def test_cuadrante_fecha_invalida_o_fin_de_semana_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jef = await _jefatura(client, monkeypatch)
    assert (await client.get(f"{BASE}/cuadrante", params={"fecha": "2026-12-19"}, headers=jef.h)).status_code == 422
    assert (await client.get(f"{BASE}/cuadrante", params={"fecha": "mañana"}, headers=jef.h)).status_code == 422


# ------------------------------------------------------------------ mis franjas


async def test_mis_franjas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _reloj(monkeypatch, "2026-12-14T07:00:00+00:00")  # 08:00 Madrid: ninguna franja ha terminado
    jef = await _jefatura(client, monkeypatch)
    titular = await _docente(client, monkeypatch, "titular", ["3", "2", "1"])
    ausente_en_2 = await _docente(client, monkeypatch, "ausente", ["2"])
    sust = await _docente(client, monkeypatch, "sust")
    ninguno = await _docente(client, monkeypatch, "ninguno")
    await _derivar(client, jef)
    await _ausencia(ausente_en_2.id, franjas=["2"])
    await _sustituir(client, jef, sust.id, franja="1")
    res = await client.get(f"{BASE}/aula/mis-franjas", headers=titular.h)
    assert res.status_code == 200
    # La 1 la ocupa el sustituto: el titular la pierde. Ordenadas por inicio.
    assert [(m["franja"]["id"], m["via"]) for m in res.json()] == [("2", "titular"), ("3", "titular")]
    assert set(res.json()[0]) == {"franja", "via"}
    del_sust = await client.get(f"{BASE}/aula/mis-franjas", headers=sust.h)
    assert [(m["franja"]["id"], m["via"]) for m in del_sust.json()] == [("1", "sustituto")]
    assert (await client.get(f"{BASE}/aula/mis-franjas", headers=ausente_en_2.h)).json() == []
    assert (await client.get(f"{BASE}/aula/mis-franjas", headers=ninguno.h)).json() == []


async def test_mis_franjas_fin_de_semana_vacio(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["3"])
    _reloj(monkeypatch, "2026-12-19T09:30:00+00:00")
    res = await client.get(f"{BASE}/aula/mis-franjas", headers=titular.h)
    assert res.status_code == 200
    assert res.json() == []


async def test_indices_unicos(client: AsyncClient) -> None:
    info_s = await get_db()["convivencia_sustituciones"].index_information()
    info_a = await get_db()["convivencia_asistencias"].index_information()
    assert any(i.get("unique") and [k for k, _ in i["key"]] == ["fecha", "franja"] for i in info_s.values())
    assert any(
        i.get("unique") and [k for k, _ in i["key"]] == ["derivacion_id", "fecha", "franja"]
        for i in info_a.values()
    )


async def test_mis_franjas_oculta_terminadas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    titular = await _docente(client, monkeypatch, "titular", ["1", "2", "3"])
    # 10:30 Madrid: la 1 y la 2 ya terminaron; la 3 está en curso y se devuelve.
    res = await client.get(f"{BASE}/aula/mis-franjas", headers=titular.h)
    assert [(m["franja"]["id"], m["via"]) for m in res.json()] == [("3", "titular")]
    _reloj(monkeypatch, "2026-12-14T10:00:00+00:00")  # 11:00 exacto: la 3 termina (fin exclusivo)
    assert (await client.get(f"{BASE}/aula/mis-franjas", headers=titular.h)).json() == []
    _reloj(monkeypatch, "2026-12-14T08:09:59+00:00")  # 09:09:59: la 1 aún no terminó
    res = await client.get(f"{BASE}/aula/mis-franjas", headers=titular.h)
    assert [m["franja"]["id"] for m in res.json()] == ["1", "2", "3"]
