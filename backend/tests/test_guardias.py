"""Tests de guardias (F3-02). Requieren Mongo + Redis reales (BD _test)."""

import asyncio
import os
import random
from collections.abc import AsyncIterator
from datetime import date, timedelta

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
from app.services import auth_service, guardia_algoritmo, guardia_service, usuario_service
from app.services.ausencias_consulta import ausentes_en

FRANJAS = [
    {"id": "1", "inicio": "08:15", "fin": "09:10"},
    {"id": "2", "inicio": "09:10", "fin": "10:05"},
    {"id": "3", "inicio": "10:05", "fin": "11:00"},
    {"id": "4", "inicio": "11:30", "fin": "12:25"},
]
HORAS = {f["id"]: (f["inicio"], f["fin"]) for f in FRANJAS}
LUNES = date(2026, 12, 14)
MARTES = LUNES + timedelta(days=1)
SABADO = LUNES + timedelta(days=5)
COLECCIONES = ("usuarios", "auditoria", "configuracion", "guardias", "contadores_guardia", "ausencias")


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


async def _jefatura(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    return await _activate_as(client, monkeypatch, email="jefa@example.com", sub="g-jef", roles=[Role.jefatura])


def _bloque(franja: str, tipo: str, **extra: str) -> dict:
    inicio, fin = HORAS[franja]
    return {"inicio": inicio, "fin": fin, "franja": franja, "tipo": tipo, **extra}


async def _usuario(nombre: str, horario: dict[str, list[dict]], *, estado: str = "activo") -> str:
    """Inserta un usuario con horario ya normalizado (como lo deja PUT /horario)."""
    res = await get_db()["usuarios"].insert_one(
        {
            "name": nombre,
            "email": f"{nombre.lower().replace(' ', '.')}@example.com",
            "departamento": "Test",
            "roles": ["docente"],
            "estado": estado,
            "horario": horario,
        }
    )
    return str(res.inserted_id)


async def _con_guardia(nombre: str, dia: str = "lunes", franja: str = "3", **kw: str) -> str:
    return await _usuario(nombre, {dia: [_bloque(franja, "guardia")]}, **kw)


async def _con_clase(nombre: str, dia: str = "lunes", franja: str = "3") -> str:
    clase = _bloque(franja, "clase", asignatura="Matemáticas", grupo="1ESO-A", aula="A1")
    return await _usuario(nombre, {dia: [clase]})


async def _ausencia(
    docente_id: str, desde: date, hasta: date | None = None, franjas: list[str] | None = None
) -> None:
    doc: dict = {
        "docente_id": docente_id,
        "fecha_inicio": desde.isoformat(),
        "fecha_fin": (hasta or desde).isoformat(),
    }
    if franjas is not None:
        doc["franjas"] = franjas
    await get_db()["ausencias"].insert_one(doc)


async def _contador(docente_id: str, dia: str, franja: str, n: int) -> None:
    await get_db()["contadores_guardia"].insert_one(
        {"docente_id": docente_id, "dia_semana": dia, "franja": franja, "realizadas": n}
    )


async def _realizadas(docente_id: str, dia: str = "lunes", franja: str = "3") -> int:
    doc = await get_db()["contadores_guardia"].find_one(
        {"docente_id": docente_id, "dia_semana": dia, "franja": franja}
    )
    return doc["realizadas"] if doc else 0


async def _asignar(client: AsyncClient, headers: dict[str, str], fecha: date, franja: str | None = None):
    cuerpo: dict = {"fecha": fecha.isoformat()}
    if franja:
        cuerpo["franja"] = franja
    return await client.post("/api/v1/guardias/asignar", json=cuerpo, headers=headers)


# ---------------------------------------------------------------- Regla de la memoria


@pytest.mark.asyncio
async def test_ejemplo_memoria_rondas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    a = await _con_guardia("Docente A")
    b = await _con_guardia("Docente B")
    ausente = await _con_clase("Docente Ausente")
    await _contador(a, "lunes", "3", 3)
    await _contador(b, "lunes", "3", 5)

    # Lunes 1: corresponde a A (3 < 5). Jefatura lo sustituye por B, que la cubre.
    await _ausencia(ausente, LUNES)
    res = await _asignar(client, jefa, LUNES, "3")
    assert res.status_code == 200
    guardia = res.json()[0]
    assert guardia["asignado_id"] == a and guardia["cubre_id"] == a and guardia["estado"] == "asignada"
    patch = await client.patch(
        f"/api/v1/guardias/{guardia['id']}", json={"cubre_id": b, "estado": "cubierta"}, headers=jefa
    )
    assert patch.status_code == 200
    assert patch.json()["asignado_id"] == a and patch.json()["cubre_id"] == b
    assert patch.json()["estado"] == "cubierta"
    assert await _realizadas(b) == 6
    assert await _realizadas(a) == 3

    # Tres lunes siguientes: siempre A (3 < 6), que las cubre él mismo: 4, 5, 6.
    for semana, esperado in ((1, 4), (2, 5), (3, 6)):
        fecha = LUNES + timedelta(weeks=semana)
        await _ausencia(ausente, fecha)
        guardia = (await _asignar(client, jefa, fecha, "3")).json()[0]
        assert guardia["asignado_id"] == a, semana
        marcada = await client.patch(
            f"/api/v1/guardias/{guardia['id']}", json={"estado": "cubierta"}, headers=jefa
        )
        assert marcada.status_code == 200
        assert await _realizadas(a) == esperado
    assert await _realizadas(b) == 6

    # Quinto lunes: A = B = 6, decide el sorteo. Hay semillas que dan cada resultado; se
    # buscan con la misma lista de candidatos (ordenada por id) que usa el servicio.
    contadores = {a: 6, b: 6}
    semilla_por_docente: dict[str, int] = {}
    for semilla in range(100):
        elegido = guardia_algoritmo.elegir_docentes(sorted([a, b]), contadores, 1, random.Random(semilla))[0]
        semilla_por_docente.setdefault(elegido, semilla)
    assert set(semilla_por_docente) == {a, b}
    for semana, docente in ((4, a), (5, b)):
        fecha = LUNES + timedelta(weeks=semana)
        await _ausencia(ausente, fecha)
        monkeypatch.setattr(guardia_service, "rng", random.Random(semilla_por_docente[docente]))
        guardia = (await _asignar(client, jefa, fecha, "3")).json()[0]
        assert guardia["asignado_id"] == docente


@pytest.mark.asyncio
async def test_contador_es_por_hueco_concreto(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)

    def horario() -> dict[str, list[dict]]:
        return {
            "lunes": [_bloque("3", "guardia"), _bloque("4", "guardia")],
            "martes": [_bloque("3", "guardia")],
        }

    a = await _usuario("Docente A", horario())
    b = await _usuario("Docente B", horario())
    ausente = await _con_clase("Docente Ausente")
    await _contador(a, "lunes", "3", 1)
    await _contador(b, "lunes", "3", 3)
    # A acumula muchas guardias en otros huecos: no debe influir en lunes/3.
    await _contador(a, "martes", "3", 10)
    await _contador(a, "lunes", "4", 10)
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["asignado_id"] == a


@pytest.mark.asyncio
async def test_solo_disponibles_del_hueco(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    a = await _con_guardia("Docente A")
    await _contador(a, "lunes", "3", 9)
    # C tiene contador 0 pero guardia en otra franja y otro día: nunca puede ser elegido.
    await _usuario("Docente C", {"lunes": [_bloque("4", "guardia")], "martes": [_bloque("3", "guardia")]})
    await _con_clase("Docente Sin Guardias", "lunes", "1")
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["asignado_id"] == a


# ---------------------------------------------------------------- Generación y asignación


@pytest.mark.asyncio
async def test_ausente_sin_clase_no_genera_guardia(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    await _con_guardia("Docente A")
    reduccion = await _usuario("Docente Con Reduccion", {"lunes": [_bloque("3", "reduccion")]})
    en_otra_franja = await _con_clase("Docente Otra Franja", "lunes", "1")
    await _ausencia(reduccion, LUNES)
    await _ausencia(en_otra_franja, LUNES, franjas=["1"])  # ausente solo en la franja 1
    res = await _asignar(client, jefa, LUNES, "3")
    assert res.status_code == 200
    assert res.json() == []
    assert await get_db()["guardias"].count_documents({}) == 0


@pytest.mark.asyncio
async def test_asignar_es_idempotente(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    await _con_guardia("Docente A")
    await _con_guardia("Docente B")
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    primera = (await _asignar(client, jefa, LUNES)).json()
    # Un tercer docente disponible no provoca reasignaciones.
    await _con_guardia("Docente C")
    segunda = (await _asignar(client, jefa, LUNES)).json()
    assert len(primera) == len(segunda) == 1
    assert primera == segunda
    assert await get_db()["guardias"].count_documents({}) == 1
    assert await get_db()["contadores_guardia"].count_documents({}) == 0


@pytest.mark.asyncio
async def test_faltan_disponibles_queda_pendiente(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    a = await _con_guardia("Docente A")
    ausente1 = await _con_clase("Ausente Uno")
    ausente2 = await _con_clase("Ausente Dos")
    await _ausencia(ausente1, LUNES)
    await _ausencia(ausente2, LUNES)
    res = await _asignar(client, jefa, LUNES, "3")
    assert res.status_code == 200
    assert sorted(g["estado"] for g in res.json()) == ["asignada", "pendiente"]
    pendiente = next(g for g in res.json() if g["estado"] == "pendiente")
    assert pendiente["asignado_id"] is None and pendiente["cubre_id"] is None
    # El mismo docente no se asigna a dos guardias del mismo hueco.
    assert [g["asignado_id"] for g in res.json() if g["estado"] == "asignada"] == [a]

    # Al aparecer otro disponible, la siguiente ejecución asigna la pendiente sin tocar la asignada.
    b = await _con_guardia("Docente B")
    res2 = await _asignar(client, jefa, LUNES, "3")
    assert sorted(g["estado"] for g in res2.json()) == ["asignada", "asignada"]
    assert sorted(g["asignado_id"] for g in res2.json()) == sorted([a, b])
    asignada_antes = next(g for g in res.json() if g["estado"] == "asignada")
    asignada_despues = next(g for g in res2.json() if g["id"] == asignada_antes["id"])
    assert asignada_despues["asignado_id"] == a


@pytest.mark.asyncio
async def test_ausente_no_esta_disponible(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    ausente_total = await _con_guardia("Docente Ausente Todo El Dia")
    ausente_otra_franja = await _con_guardia("Docente Ausente Franja 1")
    libre = await _con_guardia("Docente Libre")
    # Los dos primeros tienen menos guardias: ganarían si estuvieran disponibles.
    await _contador(libre, "lunes", "3", 5)
    await _ausencia(ausente_total, LUNES)  # sin `franjas`: día completo
    await _ausencia(ausente_otra_franja, LUNES, franjas=["1"])  # no afecta a la franja 3
    sustituido = await _con_clase("Docente Con Clase")
    await _ausencia(sustituido, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    # Gana quien está ausente solo en otra franja (contador 0); el ausente de día completo, nunca.
    assert guardia["asignado_id"] == ausente_otra_franja
    # Con un único hueco más, el ausente de día completo sigue sin poder cubrir.
    ausente2 = await _con_clase("Ausente Dos")
    await _ausencia(ausente2, LUNES)
    res = await _asignar(client, jefa, LUNES, "3")
    asignados = {g["asignado_id"] for g in res.json()}
    assert ausente_total not in asignados
    assert libre in asignados


@pytest.mark.asyncio
async def test_docente_inactivo_no_disponible(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    await _con_guardia("Docente Inactivo", estado="inactivo")
    await _con_guardia("Docente Pendiente", estado="pendiente")
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    res = await _asignar(client, jefa, LUNES, "3")
    assert [g["estado"] for g in res.json()] == ["pendiente"]


@pytest.mark.asyncio
async def test_fin_de_semana_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    assert (await _asignar(client, jefa, SABADO)).status_code == 422
    assert (await _asignar(client, jefa, SABADO + timedelta(days=1))).status_code == 422
    res = await client.get("/api/v1/guardias", params={"fecha": SABADO.isoformat()}, headers=jefa)
    assert res.status_code == 422
    res = await client.get("/api/v1/guardias", params={"fecha": "no-es-fecha"}, headers=jefa)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_franja_inexistente_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    assert (await _asignar(client, jefa, LUNES, "99")).status_code == 422
    res = await client.get(
        "/api/v1/guardias", params={"fecha": LUNES.isoformat(), "franja": "99"}, headers=jefa
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_sin_franjas_configuradas_asignar_devuelve_vacio(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    await get_db()["configuracion"].delete_many({})
    res = await _asignar(client, jefa, LUNES)
    assert res.status_code == 200
    assert res.json() == []


@pytest.mark.asyncio
async def test_asignar_sin_fecha_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    assert (await client.post("/api/v1/guardias/asignar", json={}, headers=jefa)).status_code == 422
    assert (await client.post("/api/v1/guardias/asignar", json={"franja": "3"}, headers=jefa)).status_code == 422
    assert (await client.post("/api/v1/guardias/asignar", headers=jefa)).status_code == 422


# ---------------------------------------------------------------- PATCH


async def _guardia_asignada(
    client: AsyncClient, jefa: dict[str, str], *, extra_disponibles: tuple[str, ...] = ()
) -> tuple[dict, str, list[str]]:
    """Una guardia lunes/3 asignada a «Docente A»; devuelve (guardia, id de A, ids de extras)."""
    a = await _con_guardia("Docente A")
    extras = [await _con_guardia(n) for n in extra_disponibles]
    for e in extras:
        await _contador(e, "lunes", "3", 50)  # A (contador 0) siempre gana la ronda
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["asignado_id"] == a
    return guardia, a, extras


@pytest.mark.asyncio
async def test_patch_cubre_no_disponible_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, a, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}"
    sin_bloque = await _con_clase("Docente Sin Bloque", "lunes", "1")
    ausente_hoy = await _con_guardia("Docente Ausente Hoy")
    await _ausencia(ausente_hoy, LUNES)
    inactivo = await _con_guardia("Docente Inactivo", estado="inactivo")
    otro_hueco = await _con_guardia("Docente Otro Hueco", "martes", "3")
    for cubre in (sin_bloque, ausente_hoy, inactivo, otro_hueco, str(ObjectId()), "no-es-un-id"):
        res = await client.patch(url, json={"cubre_id": cubre}, headers=jefa)
        assert res.status_code == 422, cubre

    # Ya cubre otra guardia del mismo hueco: B es el único disponible para la segunda guardia.
    b = await _con_guardia("Docente B")
    ausente2 = await _con_clase("Ausente Dos")
    await _ausencia(ausente2, LUNES)
    segunda = [g for g in (await _asignar(client, jefa, LUNES, "3")).json() if g["id"] != guardia["id"]][0]
    assert segunda["cubre_id"] == b
    res = await client.patch(url, json={"cubre_id": b}, headers=jefa)
    assert res.status_code == 422
    # La guardia original sigue intacta.
    assert (await get_db()["guardias"].find_one({"_id": ObjectId(guardia["id"])}))["cubre_id"] == a


@pytest.mark.asyncio
async def test_patch_cubierta_incrementa_solo_cubre(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, a, (b,) = await _guardia_asignada(client, jefa, extra_disponibles=("Docente B",))
    res = await client.patch(
        f"/api/v1/guardias/{guardia['id']}", json={"cubre_id": b, "estado": "cubierta"}, headers=jefa
    )
    assert res.status_code == 200
    cuerpo = res.json()
    assert (cuerpo["asignado_id"], cuerpo["cubre_id"], cuerpo["estado"]) == (a, b, "cubierta")
    assert await _realizadas(b) == 51
    assert await _realizadas(a) == 0

    # Marcar cubierta sin sustituir suma al propio asignado, en su hueco (martes/3).
    ausente = await _con_clase("Docente Ausente Dos", "martes", "3")
    await _ausencia(ausente, MARTES)
    martes = await _usuario("Docente Martes", {"martes": [_bloque("3", "guardia")]})
    g2 = (await _asignar(client, jefa, MARTES, "3")).json()[0]
    assert g2["cubre_id"] == martes
    ok = await client.patch(f"/api/v1/guardias/{g2['id']}", json={"estado": "cubierta"}, headers=jefa)
    assert ok.status_code == 200
    assert await _realizadas(martes, "martes", "3") == 1


@pytest.mark.asyncio
async def test_patch_sobre_cubierta_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, a, (b,) = await _guardia_asignada(client, jefa, extra_disponibles=("Docente B",))
    url = f"/api/v1/guardias/{guardia['id']}"
    assert (await client.patch(url, json={"estado": "cubierta"}, headers=jefa)).status_code == 200
    assert (await client.patch(url, json={"estado": "cubierta"}, headers=jefa)).status_code == 409
    assert (await client.patch(url, json={"cubre_id": b}, headers=jefa)).status_code == 409
    assert await _realizadas(a) == 1  # el contador no se duplica


@pytest.mark.asyncio
async def test_patch_cubierta_concurrente_incrementa_una_vez(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, a, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}"
    resultados = await asyncio.gather(
        *(client.patch(url, json={"estado": "cubierta"}, headers=jefa) for _ in range(4))
    )
    assert sorted(r.status_code for r in resultados) == [200, 409, 409, 409]
    assert await _realizadas(a) == 1


@pytest.mark.asyncio
async def test_patch_vacio_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, _, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}"
    assert (await client.patch(url, json={}, headers=jefa)).status_code == 422
    assert (await client.patch(url, json={"cubre_id": None}, headers=jefa)).status_code == 422


@pytest.mark.asyncio
async def test_patch_estado_no_cubierta_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, _, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}"
    for estado in ("pendiente", "asignada", "otra-cosa"):
        assert (await client.patch(url, json={"estado": estado}, headers=jefa)).status_code == 422


@pytest.mark.asyncio
async def test_patch_cubierta_sin_cubre_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]  # sin disponibles: pendiente
    assert guardia["estado"] == "pendiente"
    res = await client.patch(f"/api/v1/guardias/{guardia['id']}", json={"estado": "cubierta"}, headers=jefa)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_patch_pendiente_con_cubre_pasa_a_asignada(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["estado"] == "pendiente"
    voluntario = await _con_guardia("Docente Voluntario")
    res = await client.patch(f"/api/v1/guardias/{guardia['id']}", json={"cubre_id": voluntario}, headers=jefa)
    assert res.status_code == 200
    cuerpo = res.json()
    assert cuerpo["estado"] == "asignada"
    assert cuerpo["asignado_id"] is None
    assert cuerpo["cubre_id"] == voluntario
    # Con cubre_id y estado a la vez se aplica primero el cambio de cubre_id.
    otro = await _con_guardia("Docente Otro")
    ausente2 = await _con_clase("Ausente Dos")
    await _ausencia(ausente2, LUNES)
    g2 = [g for g in (await _asignar(client, jefa, LUNES, "3")).json() if g["id"] != guardia["id"]][0]
    assert g2["cubre_id"] == otro  # única persona libre: asignada por la ronda
    res = await client.patch(
        f"/api/v1/guardias/{g2['id']}", json={"cubre_id": otro, "estado": "cubierta"}, headers=jefa
    )
    assert res.status_code == 200
    assert await _realizadas(otro) == 1


@pytest.mark.asyncio
async def test_patch_id_inexistente_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    for gid in (str(ObjectId()), "no-es-un-id"):
        res = await client.patch(f"/api/v1/guardias/{gid}", json={"estado": "cubierta"}, headers=jefa)
        assert res.status_code == 404


# ---------------------------------------------------------------- Disponibles (F3-03)


@pytest.mark.asyncio
async def test_disponibles_ordenados_por_contador_y_nombre(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    # Contadores lunes/3: B=2, A=0, C=2 → orden esperado A(0), B(2), C(2).
    c = await _con_guardia("Docente C")
    b = await _con_guardia("Docente B")
    a = await _con_guardia("Docente A")
    await _contador(b, "lunes", "3", 2)
    await _contador(c, "lunes", "3", 2)
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    # Quien la tiene asignada hoy sería Docente A (0); ahí aparece igualmente.
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["cubre_id"] == a
    res = await client.get(f"/api/v1/guardias/{guardia['id']}/disponibles", headers=jefa)
    assert res.status_code == 200
    assert [d["name"] for d in res.json()] == ["Docente A", "Docente B", "Docente C"]
    assert [d["realizadas"] for d in res.json()] == [0, 2, 2]
    assert [d["id"] for d in res.json()] == [a, b, c]


@pytest.mark.asyncio
async def test_disponibles_orden_alfabetico_ignora_tildes(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    # Mismo contador (0): el desempate por nombre ignora tildes y mayúsculas.
    for nombre in ("Zoe Prueba", "Álvaro Prueba", "óscar Prueba"):
        await _con_guardia(nombre)
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    res = await client.get(f"/api/v1/guardias/{guardia['id']}/disponibles", headers=jefa)
    assert res.status_code == 200
    assert [d["name"] for d in res.json()] == ["Álvaro Prueba", "óscar Prueba", "Zoe Prueba"]


@pytest.mark.asyncio
async def test_disponibles_incluye_al_que_cubre_y_excluye_ausentes_y_ocupados(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    cubre_actual = await _con_guardia("Docente Cubre")
    ausente_hoy = await _con_guardia("Docente Ausente Hoy")
    libre = await _con_guardia("Docente Libre")
    await _contador(libre, "lunes", "3", 9)  # cubre_actual (0) gana la primera ronda
    await _ausencia(ausente_hoy, LUNES)
    ausente1 = await _con_clase("Ausente Uno")
    await _ausencia(ausente1, LUNES)
    g1 = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert g1["cubre_id"] == cubre_actual
    # Segunda guardia en el mismo hueco: la cubre «libre», que queda ocupado para la primera.
    ausente2 = await _con_clase("Ausente Dos")
    await _ausencia(ausente2, LUNES)
    g2 = [g for g in (await _asignar(client, jefa, LUNES, "3")).json() if g["id"] != g1["id"]][0]
    ocupado_otra = g2["cubre_id"]
    assert ocupado_otra == libre
    res = await client.get(f"/api/v1/guardias/{g1['id']}/disponibles", headers=jefa)
    assert res.status_code == 200
    ids = {d["id"] for d in res.json()}
    assert cubre_actual in ids
    assert ausente_hoy not in ids
    assert ocupado_otra not in ids


@pytest.mark.asyncio
async def test_disponibles_guardia_cubierta_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, _, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}"
    assert (await client.patch(url, json={"estado": "cubierta"}, headers=jefa)).status_code == 200
    res = await client.get(f"{url}/disponibles", headers=jefa)
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_disponibles_id_inexistente_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    assert (
        await client.get("/api/v1/guardias/000000000000000000000000/disponibles", headers=jefa)
    ).status_code == 404
    assert (await client.get("/api/v1/guardias/no-es-un-id/disponibles", headers=jefa)).status_code == 404


@pytest.mark.asyncio
async def test_disponibles_permisos(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, _, _ = await _guardia_asignada(client, jefa)
    url = f"/api/v1/guardias/{guardia['id']}/disponibles"
    docente = await _activate_as(client, monkeypatch, email="doc@example.com", sub="g-doc", roles=[Role.docente])
    assert (await client.get(url, headers=docente)).status_code == 403
    assert (await client.get(url)).status_code == 401
    admin = await _activate_as(client, monkeypatch, email="admin@example.com", sub="g-adm", roles=[Role.admin])
    assert (await client.get(url, headers=admin)).status_code == 200


# ---------------------------------------------------------------- Permisos, listado y auditoría


@pytest.mark.asyncio
async def test_permisos_guardias(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    docente = await _activate_as(client, monkeypatch, email="doc@example.com", sub="g-doc", roles=[Role.docente])
    cuerpo = {"fecha": LUNES.isoformat()}
    assert (await client.post("/api/v1/guardias/asignar", json=cuerpo, headers=docente)).status_code == 403
    patch_url = f"/api/v1/guardias/{ObjectId()}"
    assert (await client.patch(patch_url, json={"estado": "cubierta"}, headers=docente)).status_code == 403
    assert (await client.post("/api/v1/guardias/asignar", json=cuerpo)).status_code == 401
    assert (await client.patch(patch_url, json={"estado": "cubierta"})).status_code == 401
    assert (await client.get("/api/v1/guardias", params={"fecha": LUNES.isoformat()})).status_code == 401
    assert (
        await client.get("/api/v1/guardias", params={"fecha": LUNES.isoformat()}, headers=docente)
    ).status_code == 200
    # admin también puede gestionar guardias.
    admin = await _activate_as(client, monkeypatch, email="admin@example.com", sub="g-adm", roles=[Role.admin])
    assert (await client.post("/api/v1/guardias/asignar", json=cuerpo, headers=admin)).status_code == 200


@pytest.mark.asyncio
async def test_listado_incluye_nombres_y_datos_de_clase(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    jefa = await _jefatura(client, monkeypatch)
    a = await _con_guardia("Docente A")
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    await _asignar(client, jefa, LUNES)
    res = await client.get("/api/v1/guardias", params={"fecha": LUNES.isoformat()}, headers=jefa)
    assert res.status_code == 200
    (guardia,) = res.json()
    assert guardia["fecha"] == LUNES.isoformat() and guardia["franja"] == "3"
    assert guardia["ausente_id"] == ausente and guardia["ausente_nombre"] == "Docente Ausente"
    assert guardia["asignado_id"] == a and guardia["asignado_nombre"] == "Docente A"
    assert guardia["cubre_nombre"] == "Docente A"
    assert (guardia["asignatura"], guardia["grupo"], guardia["aula"]) == ("Matemáticas", "1ESO-A", "A1")
    # El filtro por franja excluye otras franjas y el día sin guardias da [].
    otra = await client.get(
        "/api/v1/guardias", params={"fecha": LUNES.isoformat(), "franja": "4"}, headers=jefa
    )
    assert otra.json() == []
    vacio = await client.get("/api/v1/guardias", params={"fecha": MARTES.isoformat()}, headers=jefa)
    assert vacio.json() == []


@pytest.mark.asyncio
async def test_listado_sin_fecha_usa_hoy_en_madrid(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    await _con_guardia("Docente A")
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    await _asignar(client, jefa, LUNES)
    monkeypatch.setattr(guardia_service, "hoy", lambda: LUNES)
    res = await client.get("/api/v1/guardias", headers=jefa)
    assert res.status_code == 200
    assert len(res.json()) == 1


@pytest.mark.asyncio
async def test_listado_ordenado_por_franja_y_creacion(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    tarde = await _con_clase("Ausente Tarde", "lunes", "4")
    temprano = await _con_clase("Ausente Temprano", "lunes", "1")
    await _ausencia(tarde, LUNES)
    await _ausencia(temprano, LUNES)
    res = await _asignar(client, jefa, LUNES)
    assert [g["franja"] for g in res.json()] == ["1", "4"]


@pytest.mark.asyncio
async def test_mutaciones_auditadas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    jefa = await _jefatura(client, monkeypatch)
    guardia, a, _ = await _guardia_asignada(client, jefa)
    await client.patch(f"/api/v1/guardias/{guardia['id']}", json={"estado": "cubierta"}, headers=jefa)
    db = get_db()
    asignar = await db["auditoria"].find_one({"accion": "guardias.asignar"})
    assert asignar is not None
    assert asignar["usuario_nombre"] == "jefa"
    assert asignar["detalle"]["antes"] == []
    assert asignar["detalle"]["despues"][0]["asignado_id"] == a
    patch = await db["auditoria"].find_one({"accion": "guardias.patch"})
    assert patch is not None
    assert patch["recurso_id"] == guardia["id"]
    assert patch["detalle"]["antes"]["estado"] == "asignada"
    assert patch["detalle"]["despues"]["estado"] == "cubierta"


# ---------------------------------------------------------------- Adaptador de ausencias


@pytest.mark.asyncio
async def test_ausentes_en_respeta_rango_y_franjas(client: AsyncClient) -> None:
    db = get_db()
    await _ausencia("completa", LUNES - timedelta(days=1), LUNES + timedelta(days=1))
    await _ausencia("vacia", LUNES, franjas=[])
    await _ausencia("solo-3", LUNES, franjas=["3"])
    await _ausencia("solo-1", LUNES, franjas=["1"])
    await _ausencia("otro-dia", MARTES)
    await _ausencia("pasada", date(2026, 1, 1), date(2026, 1, 2))
    assert await ausentes_en(db, LUNES, "3") == {"completa", "vacia", "solo-3"}
    assert await ausentes_en(db, LUNES, "1") == {"completa", "vacia", "solo-1"}
    assert await ausentes_en(db, MARTES, "3") == {"completa", "otro-dia"}


@pytest.mark.asyncio
async def test_guardia_convivencia_no_esta_disponible(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA-14: quien tiene guardia de convivencia en el hueco no entra en las guardias ordinarias."""
    jefa = await _jefatura(client, monkeypatch)
    ordinaria = await _con_guardia("Docente Ordinaria")
    sin_destino = await _con_guardia("Docente Antigua")  # bloque sin `destino`: cuenta como ordinaria
    convivencia = await _usuario("Docente Convivencia", {"lunes": [_bloque("3", "guardia", destino="convivencia")]})
    ausente = await _con_clase("Docente Ausente")
    await _ausencia(ausente, LUNES)
    assert await guardia_service.disponibles(get_db(), LUNES, "3") == sorted([ordinaria, sin_destino])
    assert convivencia not in await guardia_service.disponibles(get_db(), LUNES, "3")
    guardia = (await _asignar(client, jefa, LUNES, "3")).json()[0]
    assert guardia["asignado_id"] in {ordinaria, sin_destino}
