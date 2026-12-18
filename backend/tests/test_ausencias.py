"""F3-05 I3-03: ausencias (alta, listado, detalle, extraescolar, anulación). Requiere Mongo + Redis (BD _test).

Reloj inyectado: `ausencia_service.ahora` se sustituye por un instante fijo en Europe/Madrid.
"""

import os
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta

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

from bson import ObjectId

from app.core.database import get_db, get_redis
from app.main import app
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import auditoria_service, ausencia_service, auth_service, usuario_service
from app.services.flujo_firma import ZONA_CENTRO

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10"},
    {"id": "2", "inicio": "09:10", "fin": "10:05"},
    {"id": "R1", "inicio": "10:05", "fin": "10:30", "tipo": "recreo"},
    {"id": "3", "inicio": "10:30", "fin": "11:25"},
]
LUNES = date(2027, 1, 11)
URL = "/api/v1/ausencias"
COLECCIONES = ("usuarios", "auditoria", "configuracion", "ausencias", "comisiones", "guardias", "calendar_pendientes")


def madrid(dia: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(dia.year, dia.month, dia.day, h, m, tzinfo=ZONA_CENTRO)


class Reloj:
    """Reloj del servicio que el test puede mover."""

    def __init__(self, momento: datetime) -> None:
        self.momento = momento

    def __call__(self) -> datetime:
        return self.momento


@pytest.fixture
def reloj(monkeypatch: pytest.MonkeyPatch) -> Reloj:
    r = Reloj(madrid(LUNES, "07:00"))
    monkeypatch.setattr(ausencia_service, "ahora", r)
    return r


@pytest_asyncio.fixture
async def client(reloj: Reloj) -> AsyncIterator[AsyncClient]:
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


async def activar(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, nombre: str, roles: list[Role] | None = None
) -> tuple[dict[str, str], str]:
    sub = "g-" + nombre
    claims = {"email": f"{nombre}@example.com", "sub": sub, "name": nombre.title(), "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    access = login.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    uid = me.json()["id"]
    await usuario_service.patch_usuario(
        get_db(), uid, UsuarioPatch(roles=roles or [Role.docente], estado=UsuarioEstado.activo)
    )
    login2 = await client.post("/api/v1/auth/google", json={"id_token": f"fake-{sub}"})
    return {"Authorization": f"Bearer {login2.json()['access_token']}"}, uid


def alta(tipo: str = "generica", dia: date = LUNES, hasta: date | None = None, **extra: object) -> dict:
    return {"tipo": tipo, "fecha_inicio": dia.isoformat(), "fecha_fin": (hasta or dia).isoformat(), **extra}


# --- Alta (CA-2) ---------------------------------------------------------------------------


async def test_alta_generica_futura_queda_registrada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, uid = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=alta(franjas=["2", "3"], motivo="  Cita médica  "), headers=h)
    assert res.status_code == 201, res.text
    body = res.json()
    assert res.headers["Location"] == f"{URL}/{body['id']}"
    assert body["estado"] == "registrada"
    assert body["docente_id"] == uid and body["registrada_por_id"] == uid
    assert body["docente_nombre"] == "Ana" and body["registrada_por_nombre"] == "Ana"
    assert body["franjas"] == ["2", "3"] and body["motivo"] == "Cita médica"
    assert body["firmada"] is False and body["justificante"] is None
    assert datetime.fromisoformat(body["inicio_en"]) == madrid(LUNES, "09:10")
    assert datetime.fromisoformat(body["fin_en"]) == madrid(LUNES, "11:25")
    guardado = await get_db()["ausencias"].find_one({"_id": ObjectId(body["id"])})
    # Esquema que leen las guardias (F3-05 §6.1, RNF-5).
    assert guardado["docente_id"] == uid
    assert guardado["fecha_inicio"] == "2027-01-11" and guardado["fecha_fin"] == "2027-01-11"
    assert guardado["franjas"] == ["2", "3"]


@pytest.mark.parametrize("tipo", ["administrativa"])
async def test_alta_sin_justificante_pasa_a_pendiente_firma(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tipo: str
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=alta(tipo), headers=h)
    assert res.status_code == 201 and res.json()["estado"] == "pendiente_firma"


async def test_generica_a_posteriori_nace_pendiente_de_justificante(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=alta(dia=LUNES - timedelta(days=7)), headers=h)
    assert res.status_code == 201 and res.json()["estado"] == "pendiente_justificante"


async def test_promocion_perezosa_al_leer(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    creada = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    assert creada["estado"] == "registrada"

    reloj.momento = madrid(LUNES, "09:09")
    assert (await client.get(f"{URL}/{creada['id']}", headers=h)).json()["estado"] == "registrada"

    reloj.momento = madrid(LUNES, "09:10")
    filtrado = (await client.get(URL, params={"estado": "pendiente_justificante"}, headers=h)).json()
    assert [a["id"] for a in filtrado["items"]] == [creada["id"]]
    detalle = await client.get(f"{URL}/{creada['id']}", headers=h)
    assert detalle.json()["estado"] == "pendiente_justificante"
    guardado = await get_db()["ausencias"].find_one({"_id": ObjectId(creada["id"])})
    assert guardado["estado"] == "pendiente_justificante"


@pytest.mark.parametrize(
    ("cuerpo", "fragmento"),
    [
        (alta(dia=LUNES + timedelta(days=1), hasta=LUNES), "posterior"),
        (alta(hasta=LUNES + timedelta(days=31)), "31 días"),
        (alta(dia=LUNES + timedelta(days=5), hasta=LUNES + timedelta(days=6)), "lunes a viernes"),
        (alta(dia=LUNES - timedelta(days=31)), "30 días"),
        (alta(hasta=LUNES + timedelta(days=1), franjas=["1"]), "un solo día"),
        (alta(franjas=["9"]), "no existen"),
        (alta(franjas=["1", "1"]), "repetidos"),
        (alta(motivo="x" * 501), None),
        (alta(actividad="Excursión"), "extraescolar"),
        (alta(participantes=[]), "extraescolar"),
        ({**alta(), "tipo": "vacaciones"}, None),
        ({**alta(), "campo_raro": 1}, None),
    ],
)
async def test_alta_validaciones_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, cuerpo: dict, fragmento: str | None
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=cuerpo, headers=h)
    assert res.status_code == 422, res.text
    if fragmento:
        assert fragmento in str(res.json()["detail"])
    assert await get_db()["ausencias"].count_documents({}) == 0


async def test_rango_con_31_dias_y_30_atras_es_valido(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=alta(hasta=LUNES + timedelta(days=30)), headers=h)).status_code == 201
    # Sábado de hace 30 días hasta el lunes siguiente (el rango necesita algún día de lunes a viernes).
    hace_30 = alta(dia=LUNES - timedelta(days=30), hasta=LUNES - timedelta(days=28))
    assert (await client.post(URL, json=hace_30, headers=h)).status_code == 201


async def test_solape_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, uid = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=alta(franjas=["1", "2"]), headers=h)).status_code == 201
    choca = await client.post(URL, json=alta("administrativa", franjas=["2"]), headers=h)
    assert choca.status_code == 409 and "coincide" in choca.json()["detail"]
    dia_completo = await client.post(URL, json=alta("administrativa", hasta=LUNES + timedelta(days=2)), headers=h)
    assert dia_completo.status_code == 409
    otra_hora = await client.post(URL, json=alta("administrativa", franjas=["3"]), headers=h)
    assert otra_hora.status_code == 201


async def test_solape_con_comision_y_no_con_anulada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, uid = await activar(client, monkeypatch, "ana")
    db = get_db()
    martes, miercoles = LUNES + timedelta(days=1), LUNES + timedelta(days=2)
    await db["comisiones"].insert_one(
        {"docente_id": uid, "estado": "pendiente_firma", "fecha_inicio": martes.isoformat(), "fecha_fin": martes.isoformat(), "franjas": []}
    )
    await db["ausencias"].insert_one(
        {"docente_id": uid, "tipo": "generica", "estado": "anulada", "fecha_inicio": miercoles.isoformat(), "fecha_fin": miercoles.isoformat(), "franjas": []}
    )
    assert (await client.post(URL, json=alta(dia=martes), headers=h)).status_code == 409
    assert (await client.post(URL, json=alta(dia=miercoles), headers=h)).status_code == 201


# --- Registro en nombre de otro (RF-2) -------------------------------------------------------


async def test_gestor_registra_en_nombre_de_otro(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, docente = await activar(client, monkeypatch, "ana")
    hj, jefe = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    res = await client.post(URL, json=alta(docente_id=docente), headers=hj)
    assert res.status_code == 201
    body = res.json()
    assert body["docente_id"] == docente and body["registrada_por_id"] == jefe
    assert body["docente_nombre"] == "Ana" and body["registrada_por_nombre"] == "Jefe"


async def test_docente_no_puede_registrar_para_otro(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, otra = await activar(client, monkeypatch, "eva")
    h, _ = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=alta(docente_id=otra), headers=h)
    assert res.status_code == 403


async def test_gestor_con_docente_inexistente_o_inactivo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, otra = await activar(client, monkeypatch, "eva")
    await usuario_service.patch_usuario(get_db(), otra, UsuarioPatch(estado=UsuarioEstado.inactivo))
    ha, _ = await activar(client, monkeypatch, "admin", [Role.admin])
    assert (await client.post(URL, json=alta(docente_id=otra), headers=ha)).status_code == 422
    assert (await client.post(URL, json=alta(docente_id=str(ObjectId())), headers=ha)).status_code == 422
    assert (await client.post(URL, json=alta(docente_id="no-es-un-id"), headers=ha)).status_code == 422


# --- Listado y detalle (RF-6, RF-8, CA-4) -----------------------------------------------------


async def test_listado_propias_todas_y_filtros(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    he, eva = await activar(client, monkeypatch, "eva")
    ha, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    for dias in (0, 2, 4):
        assert (await client.post(URL, json=alta(dia=LUNES + timedelta(days=dias)), headers=ha)).status_code == 201
    assert (await client.post(URL, json=alta("administrativa", dia=LUNES + timedelta(days=1)), headers=he)).status_code == 201

    propias = (await client.get(URL, headers=ha)).json()
    assert propias["total"] == 3 and propias["page"] == 1 and propias["limit"] == 10
    assert [a["fecha_inicio"] for a in propias["items"]] == ["2027-01-15", "2027-01-13", "2027-01-11"]
    assert {a["docente_id"] for a in propias["items"]} == {ana}

    pagina = (await client.get(URL, params={"limit": 2, "page": 2}, headers=ha)).json()
    assert pagina["total"] == 3 and [a["fecha_inicio"] for a in pagina["items"]] == ["2027-01-11"]

    assert (await client.get(URL, params={"alcance": "todas"}, headers=ha)).status_code == 403
    assert (await client.get(URL, params={"docente_id": eva}, headers=ha)).status_code == 403

    todas = (await client.get(URL, params={"alcance": "todas"}, headers=hj)).json()
    assert todas["total"] == 4
    de_eva = (await client.get(URL, params={"alcance": "todas", "docente_id": eva}, headers=hj)).json()
    assert [a["docente_id"] for a in de_eva["items"]] == [eva]
    por_tipo = (await client.get(URL, params={"alcance": "todas", "tipo": "administrativa"}, headers=hj)).json()
    assert por_tipo["total"] == 1
    rango = (await client.get(URL, params={"desde": "2027-01-12", "hasta": "2027-01-13"}, headers=ha)).json()
    assert [a["fecha_inicio"] for a in rango["items"]] == ["2027-01-13"]
    assert (await client.get(URL, params={"desde": "2027-01-13", "hasta": "2027-01-12"}, headers=ha)).status_code == 422


async def test_detalle_permisos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ha, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hd, _ = await activar(client, monkeypatch, "dire", [Role.directiva, Role.docente])
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = (await client.post(URL, json=alta(), headers=ha)).json()
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=ha)).status_code == 200
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=hj)).status_code == 200
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=he)).status_code == 403
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=hd)).status_code == 403  # D-11
    assert (await client.get(f"{URL}/no-es-un-id", headers=ha)).status_code == 404
    assert (await client.get(f"{URL}/{ObjectId()}", headers=ha)).status_code == 404


async def test_sin_token_401(client: AsyncClient) -> None:
    assert (await client.get(URL)).status_code == 401
    assert (await client.post(URL, json=alta())).status_code == 401
    assert (await client.get(f"{URL}/{ObjectId()}")).status_code == 401


# --- Auditoría (CA-10) -----------------------------------------------------------------------


async def test_alta_auditada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, uid = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta(motivo="Médico"), headers=h)).json()
    entrada = await get_db()["auditoria"].find_one({"accion": "ausencias.crear"})
    assert entrada["recurso_id"] == ausencia["id"] and entrada["usuario_id"] == uid
    assert "motivo" not in entrada["detalle"]  # posible dato de salud


async def test_si_la_auditoria_falla_no_se_crea(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    res = await client.post(URL, json=alta(), headers=h)
    assert res.status_code == 503
    assert await get_db()["ausencias"].count_documents({}) == 0


# --- Extraescolar (RF-3, CA-3) ---------------------------------------------------------------


def extraescolar(participantes: list[str], **extra: object) -> dict:
    return alta("extraescolar", actividad="Visita al Museo Arqueológico de Lorca", participantes=participantes, **extra)


async def test_extraescolar_crea_una_por_participante(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    h, ana = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=extraescolar([eva, luis, ana]), headers=h)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["docente_id"] == ana and body["estado"] == "pendiente_firma"
    assert body["actividad"] == "Visita al Museo Arqueológico de Lorca" and body["actividad_id"]

    docs = await get_db()["ausencias"].find({"actividad_id": body["actividad_id"]}).to_list(None)
    assert sorted(d["docente_id"] for d in docs) == sorted([ana, eva, luis])  # el creador una sola vez
    assert {d["registrada_por_id"] for d in docs} == {ana}
    assert {d["estado"] for d in docs} == {"pendiente_firma"}
    assert await get_db()["auditoria"].count_documents({"accion": "ausencias.crear"}) == 3

    de_actividad = (await client.get(URL, params={"actividad_id": body["actividad_id"]}, headers=h)).json()
    assert de_actividad["total"] == 1  # alcance=propias: solo la suya


async def test_extraescolar_el_creador_siempre_participa(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=extraescolar([]), headers=h)
    assert res.status_code == 201 and res.json()["docente_id"] == ana


async def test_extraescolar_gestor_devuelve_la_del_titular(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    _, ana = await activar(client, monkeypatch, "ana")
    hj, jefe = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    res = await client.post(URL, json=extraescolar([eva], docente_id=ana), headers=hj)
    assert res.status_code == 201 and res.json()["docente_id"] == ana
    docentes = {d["docente_id"] async for d in get_db()["ausencias"].find({})}
    assert docentes == {ana, eva}  # el gestor no se añade: el titular es Ana


async def test_extraescolar_con_un_solape_no_crea_ninguna(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    he, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    h, _ = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=alta("administrativa"), headers=he)).status_code == 201
    res = await client.post(URL, json=extraescolar([luis, eva]), headers=h)
    assert res.status_code == 409 and "Eva" in res.json()["detail"]
    assert await get_db()["ausencias"].count_documents({"tipo": "extraescolar"}) == 0


async def test_extraescolar_participante_no_activo_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    await usuario_service.patch_usuario(get_db(), eva, UsuarioPatch(estado=UsuarioEstado.inactivo))
    h, _ = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=extraescolar([eva, str(ObjectId())]), headers=h)
    assert res.status_code == 422 and "Eva" in res.json()["detail"]
    assert await get_db()["ausencias"].count_documents({}) == 0


@pytest.mark.parametrize(
    "cuerpo",
    [
        alta("extraescolar", participantes=[]),  # sin actividad
        alta("extraescolar", actividad="Excursión"),  # sin participantes
        alta("extraescolar", actividad="x" * 121, participantes=[]),
        alta("extraescolar", actividad="Excursión", participantes=[str(ObjectId()) for _ in range(41)]),
    ],
)
async def test_extraescolar_validaciones_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, cuerpo: dict) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=cuerpo, headers=h)).status_code == 422


async def test_extraescolar_si_falla_la_auditoria_no_queda_ninguna(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    h, _ = await activar(client, monkeypatch, "ana")
    original = auditoria_service._insert
    llamadas = {"n": 0}

    async def falla_la_segunda(*args: object, **kwargs: object) -> None:
        llamadas["n"] += 1
        if llamadas["n"] == 2:
            raise RuntimeError("Mongo caído")
        await original(*args, **kwargs)

    monkeypatch.setattr(auditoria_service, "_insert", falla_la_segunda)
    res = await client.post(URL, json=extraescolar([eva]), headers=h)
    assert res.status_code == 503
    assert await get_db()["ausencias"].count_documents({}) == 0
