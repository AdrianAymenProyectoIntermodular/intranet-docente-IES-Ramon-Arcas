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
from app.services import auditoria_service, ausencia_service, auth_service, franja_service, guardia_service, usuario_service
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


# --- Anulación (RF-7, CA-8, CA-9, CA-10) ------------------------------------------------------


async def con_clases(uid: str, franjas: list[str], dia: str = "lunes") -> None:
    horas = {f["id"]: (f["inicio"], f["fin"]) for f in FRANJAS}
    bloques = [
        {"inicio": horas[f][0], "fin": horas[f][1], "franja": f, "tipo": "clase", "asignatura": "DWES", "grupo": "2DAW"}
        for f in franjas
    ]
    await get_db()["usuarios"].update_one({"_id": ObjectId(uid)}, {"$set": {f"horario.{dia}": bloques}})


async def generar_guardias(dia: date = LUNES) -> list[dict]:
    db = get_db()
    await guardia_service.generar(db, dia, await franja_service.listar(db))
    return await db["guardias"].find({"fecha": dia.isoformat()}).sort("franja", 1).to_list(None)


async def test_dueno_anula_antes_del_inicio(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", json={"motivo": " Al final no falto "}, headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["estado"] == "anulada" and body["anulada_por_id"] == ana and body["anulada_por_nombre"] == "Ana"
    assert body["motivo_anulacion"] == "Al final no falto" and body["anulada_en"]
    entrada = await get_db()["auditoria"].find_one({"accion": "ausencias.anular"})
    assert entrada["recurso_id"] == ausencia["id"] and entrada["detalle"]["estado_anterior"] == "registrada"


async def test_anulacion_sin_cuerpo(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)
    assert res.status_code == 200 and res.json()["motivo_anulacion"] is None


async def test_dueno_no_anula_tras_el_inicio_y_gestor_si(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = (await client.post(URL, json=alta(franjas=["2"]), headers=h)).json()
    reloj.momento = madrid(LUNES, "09:10")  # empieza la franja 2
    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)
    assert res.status_code == 403 and "ya ha empezado" in res.json()["detail"]
    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=hj)
    assert res.status_code == 200 and res.json()["estado"] == "anulada"


async def test_anulacion_permisos_y_estados_finales(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    assert (await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=he)).status_code == 403
    assert (await client.post(f"{URL}/{ObjectId()}/anulacion", headers=h)).status_code == 404
    assert (await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)).status_code == 200
    otra = await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)
    assert otra.status_code == 409 and "anulada" in otra.json()["detail"]

    firmada = await get_db()["ausencias"].insert_one(
        {
            "docente_id": ana, "tipo": "administrativa", "estado": "firmada", "fecha_inicio": "2027-01-20",
            "fecha_fin": "2027-01-20", "franjas": [], "registrada_por_id": ana, "creado_en": datetime.now(),
        }
    )
    res = await client.post(f"{URL}/{firmada.inserted_id}/anulacion", headers=h)
    assert res.status_code == 409 and "firmada" in res.json()["detail"]


async def test_anulacion_retira_las_guardias_pendientes_y_asignadas(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    await con_clases(ana, ["1", "2"])
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    guardias = await generar_guardias()
    assert [(g["franja"], g["estado"]) for g in guardias] == [("1", "pendiente"), ("2", "pendiente")]
    await get_db()["guardias"].update_one({"_id": guardias[0]["_id"]}, {"$set": {"estado": "asignada"}})

    assert (await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)).status_code == 200
    assert await get_db()["guardias"].count_documents({}) == 0
    # CA-9: anulada, ya no genera guardias.
    assert await generar_guardias() == []


async def test_anulacion_con_guardia_cubierta_409_y_no_cambia_nada(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    await con_clases(ana, ["1", "2"])
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    guardias = await generar_guardias()
    await get_db()["guardias"].update_one({"_id": guardias[1]["_id"]}, {"$set": {"estado": "cubierta"}})

    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=hj)
    assert res.status_code == 409 and "guardias realizadas" in res.json()["detail"]
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=h)).json()["estado"] == "registrada"
    assert await get_db()["guardias"].count_documents({}) == 2


async def test_si_la_auditoria_de_la_anulacion_falla_vuelve_a_su_estado(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    assert (await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)).status_code == 503
    guardado = await get_db()["ausencias"].find_one({"_id": ObjectId(ausencia["id"])})
    assert guardado["estado"] == "pendiente_firma"
    assert "anulada_en" not in guardado and "anulada_por_id" not in guardado


async def test_anular_la_actividad_entera(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    he, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    h, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    creada = (await client.post(URL, json=extraescolar([eva, luis]), headers=h)).json()
    de_eva = await get_db()["ausencias"].find_one({"docente_id": eva})

    # Un participante anula solo la suya; el resto sigue vigente.
    assert (await client.post(f"{URL}/{de_eva['_id']}/anulacion", headers=he)).status_code == 200
    assert await get_db()["ausencias"].count_documents({"estado": "pendiente_firma"}) == 2

    assert (await client.post(f"{URL}/{creada['id']}/anulacion", params={"actividad": "true"}, headers=h)).status_code == 403
    res = await client.post(f"{URL}/{creada['id']}/anulacion", params={"actividad": "true"}, headers=hj)
    assert res.status_code == 200 and res.json()["id"] == creada["id"]
    assert await get_db()["ausencias"].count_documents({"estado": "anulada"}) == 3
    assert await get_db()["auditoria"].count_documents({"accion": "ausencias.anular"}) == 3


async def test_anular_actividad_es_todo_o_nada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    h, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    await con_clases(ana, ["1"])
    await con_clases(luis, ["2"])
    creada = (await client.post(URL, json=extraescolar([eva, luis]), headers=h)).json()
    guardias = await generar_guardias()
    de_luis = next(g for g in guardias if g["ausente_id"] == luis)
    await get_db()["guardias"].update_one({"_id": de_luis["_id"]}, {"$set": {"estado": "cubierta"}})

    res = await client.post(f"{URL}/{creada['id']}/anulacion", params={"actividad": "true"}, headers=hj)
    assert res.status_code == 409
    assert await get_db()["ausencias"].count_documents({"estado": "anulada"}) == 0
    assert await get_db()["guardias"].count_documents({}) == 2  # tampoco se retira la de Ana

    await get_db()["ausencias"].update_one({"docente_id": eva}, {"$set": {"estado": "firmada"}})
    await get_db()["guardias"].delete_many({})
    res = await client.post(f"{URL}/{creada['id']}/anulacion", params={"actividad": "true"}, headers=hj)
    assert res.status_code == 409 and "firmada" in res.json()["detail"]
    assert await get_db()["ausencias"].count_documents({"estado": "anulada"}) == 0


async def test_anular_actividad_en_una_que_no_es_extraescolar_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/anulacion", params={"actividad": "true"}, headers=hj)
    assert res.status_code == 422


# --- Consulta para guardias (RF-9) y punto de integraciones (G-3) ------------------------------


async def test_ausencias_en_franja(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    he, eva = await activar(client, monkeypatch, "eva")
    db = get_db()
    por_horas = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    anulada = (await client.post(URL, json=alta(franjas=["2"], dia=LUNES + timedelta(days=1)), headers=he)).json()
    await client.post(f"{URL}/{anulada['id']}/anulacion", headers=he)
    await db["comisiones"].insert_one(
        {"docente_id": eva, "estado": "pendiente_firma", "fecha_inicio": LUNES.isoformat(), "fecha_fin": LUNES.isoformat(), "franjas": []}
    )

    en_1 = await ausencia_service.ausencias_en_franja(db, LUNES, "1")
    assert {(d["coleccion"], d["docente_id"]) for d in en_1} == {("ausencias", ana), ("comisiones", eva)}
    assert str(next(d for d in en_1 if d["coleccion"] == "ausencias")["_id"]) == por_horas["id"]
    en_3 = await ausencia_service.ausencias_en_franja(db, LUNES, "3")
    assert [(d["coleccion"], d["docente_id"]) for d in en_3] == [("comisiones", eva)]
    assert await ausencia_service.ausencias_en_franja(db, LUNES + timedelta(days=1), "2") == []


async def test_tras_cambio_recibe_cada_evento(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    eventos: list[tuple[str, str]] = []

    async def registrar(_db: object, doc: dict, evento: str) -> None:
        eventos.append((evento, doc["estado"]))

    monkeypatch.setattr(ausencia_service, "_tras_cambio", registrar)
    h, _ = await activar(client, monkeypatch, "ana")
    generica = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    otra = (await client.post(URL, json=alta("administrativa", dia=LUNES + timedelta(days=1)), headers=h)).json()
    reloj.momento = madrid(LUNES, "12:00")
    await client.get(f"{URL}/{generica['id']}", headers=h)
    await client.post(f"{URL}/{otra['id']}/anulacion", headers=h)
    assert eventos == [
        ("creada", "registrada"),
        ("creada", "pendiente_firma"),
        ("pendiente_justificante", "pendiente_justificante"),
        ("anulada", "anulada"),
    ]


# --- PDF (RF-12, CA-6) -----------------------------------------------------------------------


def texto_pdf(contenido: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    return "\n".join(p.extract_text() for p in PdfReader(BytesIO(contenido)).pages)


async def test_pdf_al_vuelo_con_datos_del_perfil(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await client.patch("/api/v1/usuarios/me", json={"dni": "12345678Z", "telefono": "600111222"}, headers=h)
    ausencia = (await client.post(URL, json=alta(franjas=["1"], motivo="Cita médica"), headers=h)).json()
    res = await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"] == f'inline; filename="ausencia-{ausencia["id"]}.pdf"'
    assert res.headers["cache-control"] == "no-store"
    assert res.content.startswith(b"%PDF-")
    contenido = texto_pdf(res.content)
    for esperado in ("Ana", "ana@example.com", "12345678Z", "600111222", "Genérica", "08:15–09:10", "Cita médica"):
        assert esperado in contenido, esperado
    # Mismo expediente y mismo reloj → mismos bytes (no se guarda: se genera cada vez).
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)).content == res.content


async def test_pdf_extraescolar_cuenta_participantes(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=extraescolar([eva]), headers=h)).json()
    contenido = texto_pdf((await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)).content)
    assert "Visita al Museo Arqueológico de Lorca" in contenido and "Participantes" in contenido


async def test_pdf_permisos_y_anulada(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hd, _ = await activar(client, monkeypatch, "dire", [Role.directiva, Role.docente])
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = (await client.post(URL, json=alta(), headers=h)).json()
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=hj)).status_code == 200
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=he)).status_code == 403
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=hd)).status_code == 403
    assert (await client.get(f"{URL}/{ObjectId()}/pdf", headers=h)).status_code == 404
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf")).status_code == 401
    await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)
    res = await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)
    assert res.status_code == 409 and "anulada" in res.json()["detail"]


# --- Firma manuscrita (RF-13, CA-7) ------------------------------------------------------------


def firma_valida(proveedor: str = "manuscrita") -> dict:
    import base64

    from tests.test_firma import imagen

    return {"proveedor": proveedor, "firma_base64": "data:image/png;base64," + base64.b64encode(imagen()).decode()}


async def con_dni(client: AsyncClient, h: dict, dni: str = "12345678Z") -> None:
    assert (await client.patch("/api/v1/usuarios/me", json={"dni": dni}, headers=h)).status_code == 200


async def documentos_en_gridfs() -> list[dict]:
    return await get_db()["documentos.files"].find({}).to_list(None)


@pytest_asyncio.fixture
async def sin_documentos(client: AsyncClient) -> None:
    for col in ("documentos.files", "documentos.chunks"):
        await get_db()[col].delete_many({})


async def test_firma_correcta_guarda_el_pdf_firmado(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, sin_documentos: None
) -> None:
    import hashlib

    h, ana = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta("administrativa", motivo="Juicio"), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["estado"] == "firmada" and body["firmada"] is True
    assert body["firma_proveedor"] == "manuscrita" and body["firmada_en"]

    descargado = (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)).content
    assert hashlib.sha256(descargado).hexdigest() == body["documento_sha256"]
    contenido = texto_pdf(descargado)
    assert "Firmado en pantalla el 11/01/2027 a las 07:00" in contenido and "12345678Z" in contenido

    documentos = await documentos_en_gridfs()
    assert len(documentos) == 1
    assert documentos[0]["metadata"] == {
        "tipo_expediente": "ausencia",
        "expediente_id": ausencia["id"],
        "docente_id": ana,
        "sha256": body["documento_sha256"],
    }
    entrada = await get_db()["auditoria"].find_one({"accion": "ausencias.firmar"})
    assert entrada["recurso_id"] == ausencia["id"] and "firma_base64" not in str(entrada["detalle"])

    # El firmado no cambia aunque cambie el perfil: se devuelve el guardado.
    await con_dni(client, h, "87654321X")
    assert (await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)).content == descargado

    otra = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)
    assert otra.status_code == 409 and "firmada" in otra.json()["detail"]
    assert (await client.post(f"{URL}/{ausencia['id']}/anulacion", headers=h)).status_code == 409


async def test_firma_sin_dni_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, sin_documentos: None) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)
    assert res.status_code == 409 and res.json()["detail"] == "Completa tu DNI en Mi perfil antes de firmar"
    assert await documentos_en_gridfs() == []


async def test_autofirma_501(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()
    res = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida("autofirma"), headers=h)
    assert res.status_code == 501 and "AutoFirma" in res.json()["detail"]


async def test_firma_solo_el_dueno(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    for cabeceras in (he, hj):
        await con_dni(client, cabeceras)
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()
    for otro in (he, hj):
        assert (await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=otro)).status_code == 403
    assert (await client.post(f"{URL}/{ObjectId()}/firma", json=firma_valida(), headers=h)).status_code == 404
    assert (await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida())).status_code == 401


async def test_firma_antes_del_justificante_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    reloj.momento = madrid(LUNES, "10:00")
    res = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)
    assert res.status_code == 409
    assert res.json()["detail"] == "La ausencia está en pendiente_justificante: sube el justificante antes de firmar"


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"proveedor": "manuscrita", "firma_base64": "no es base64 ***"},
        {"proveedor": "manuscrita", "firma_base64": "data:image/gif;base64,R0lGODlh"},
        {"proveedor": "con_el_dedo", "firma_base64": "AAAA"},
        {"proveedor": "manuscrita"},
    ],
)
async def test_firma_invalida_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, sin_documentos: None, cuerpo: dict
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()
    assert (await client.post(f"{URL}/{ausencia['id']}/firma", json=cuerpo, headers=h)).status_code == 422
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=h)).json()["estado"] == "pendiente_firma"
    assert await documentos_en_gridfs() == []


async def test_si_la_auditoria_de_la_firma_falla_no_queda_firmada(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, sin_documentos: None
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta("administrativa"), headers=h)).json()

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    assert (await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)).status_code == 503
    guardado = await get_db()["ausencias"].find_one({"_id": ObjectId(ausencia["id"])})
    assert guardado["estado"] == "pendiente_firma" and guardado["documento_id"] is None and guardado["firmada"] is False
    assert await documentos_en_gridfs() == []


async def test_flujo_completo_de_una_generica(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj, sin_documentos: None
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    await con_dni(client, h)
    ausencia = (await client.post(URL, json=alta(franjas=["1"]), headers=h)).json()
    reloj.momento = madrid(LUNES, "09:30")
    pdf = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
    subida = await client.post(
        f"{URL}/{ausencia['id']}/justificante",
        files={"archivo": ("parte.pdf", pdf, "application/pdf")},
        data={"motivo": "Médico"},
        headers=h,
    )
    assert subida.status_code == 200
    firmada = await client.post(f"{URL}/{ausencia['id']}/firma", json=firma_valida(), headers=h)
    assert firmada.status_code == 200 and firmada.json()["estado"] == "firmada"
    contenido = texto_pdf((await client.get(f"{URL}/{ausencia['id']}/pdf", headers=h)).content)
    assert "Justificante aportado" in contenido and "parte.pdf" in contenido
