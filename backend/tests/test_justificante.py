"""F3-05 I3-04: justificante de las ausencias genéricas (RF-4, RF-5, CA-5). Requiere Mongo + Redis (BD _test)."""

from datetime import timedelta

import pytest
from bson import ObjectId
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

from app.core.config import get_settings
from app.core.database import get_db, get_redis
from app.models.usuario import Role
from app.services import adjunto_service, auditoria_service
from tests.test_ausencias import LUNES, URL, Reloj, activar, alta, client, madrid, reloj  # noqa: F401 (fixtures)

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 32


def archivo(nombre: str = "parte-medico.pdf", datos: bytes = PDF, mime: str = "application/pdf") -> dict:
    return {"archivo": (nombre, datos, mime)}


async def generica_terminada(client: AsyncClient, h: dict, reloj: Reloj, **extra: object) -> dict:
    """Genérica de la franja 1 del lunes con el reloj ya pasado su fin (09:10)."""
    ausencia = (await client.post(URL, json=alta(franjas=["1"], **extra), headers=h)).json()
    reloj.momento = madrid(LUNES, "09:30")
    return ausencia


async def archivos_en_gridfs() -> list[dict]:
    return await get_db()["justificantes.files"].find({}).to_list(None)


@pytest.fixture(autouse=True)
async def limpiar_gridfs(client: AsyncClient) -> None:
    for col in ("justificantes.files", "justificantes.chunks"):
        await get_db()[col].delete_many({})
    async for key in get_redis().scan_iter("rl:*"):
        await get_redis().delete(key)


# --- Subida (RF-4) -------------------------------------------------------------------------


async def test_subida_correcta_pasa_a_pendiente_firma(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj, motivo="Consulta médica")
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo("../../parte medico.pdf"), headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["estado"] == "pendiente_firma" and body["motivo"] == "Consulta médica"
    assert body["justificante"]["nombre"] == "parte medico.pdf"  # sin rutas
    assert body["justificante"]["mime"] == "application/pdf" and body["justificante"]["tamano"] == len(PDF)

    ficheros = await archivos_en_gridfs()
    assert len(ficheros) == 1
    assert ficheros[0]["metadata"]["ausencia_id"] == ausencia["id"] and ficheros[0]["metadata"]["docente_id"] == ana
    bucket = AsyncIOMotorGridFSBucket(get_db(), bucket_name="justificantes")
    assert await (await bucket.open_download_stream(ficheros[0]["_id"])).read() == PDF
    entrada = await get_db()["auditoria"].find_one({"accion": "ausencias.justificante"})
    assert entrada["recurso_id"] == ausencia["id"] and entrada["detalle"]["nombre"] == "parte medico.pdf"


async def test_motivo_obligatorio_si_no_lo_tenia_y_sustituye_al_anterior(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj)
    sin_motivo = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert sin_motivo.status_code == 422 and "motivo" in sin_motivo.json()["detail"]
    largo = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), data={"motivo": "x" * 501}, headers=h)
    assert largo.status_code == 422
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), data={"motivo": " Gripe "}, headers=h)
    assert res.status_code == 200 and res.json()["motivo"] == "Gripe"
    assert len(await archivos_en_gridfs()) == 1


async def test_imagenes_jpg_y_png(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo("foto.png", PNG, "image/png"), headers=h)
    assert res.status_code == 200 and res.json()["justificante"]["mime"] == "image/png"


async def test_antes_del_fin_409_con_la_fecha(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta(franjas=["2"], motivo="Médico"), headers=h)).json()
    reloj.momento = madrid(LUNES, "09:30")  # la franja 2 termina a las 10:05
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert res.status_code == 409
    assert res.json()["detail"] == "Podrás subir el justificante a partir del 11/01/2027 a las 10:05"
    assert await archivos_en_gridfs() == []


async def test_en_administrativa_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = (await client.post(URL, json=alta("administrativa", motivo="Juicio"), headers=h)).json()
    reloj.momento = madrid(LUNES + timedelta(days=1), "12:00")
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert res.status_code == 409 and "genéricas" in res.json()["detail"]


async def test_solo_el_dueno(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    for otro in (he, hj):
        res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=otro)
        assert res.status_code == 403
    assert (await client.post(f"{URL}/{ObjectId()}/justificante", files=archivo(), headers=h)).status_code == 404
    assert (await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo())).status_code == 401


@pytest.mark.parametrize(
    ("ficheros", "codigo"),
    [
        (archivo(datos=PDF + b"\x00" * adjunto_service.MAX_BYTES), 413),
        (archivo(datos=b""), 422),
        (archivo("foto.pdf", PNG, "application/pdf"), 415),  # PNG renombrado a .pdf
        (archivo("foto.png", PNG, "application/pdf"), 415),  # MIME declarado distinto
        (archivo("anim.gif", GIF, "image/gif"), 415),
        (archivo("foto.webp", b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 16, "image/webp"), 415),
    ],
)
async def test_validacion_del_archivo(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj, ficheros: dict, codigo: int
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=ficheros, headers=h)
    assert res.status_code == codigo
    assert await archivos_en_gridfs() == []
    assert (await client.get(f"{URL}/{ausencia['id']}", headers=h)).json()["estado"] == "pendiente_justificante"


async def test_un_solo_justificante(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    assert (await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)).status_code == 200
    otra = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert otra.status_code == 409 and "pendiente_firma" in otra.json()["detail"]
    assert len(await archivos_en_gridfs()) == 1


async def test_si_la_auditoria_falla_no_queda_nada(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj)

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), data={"motivo": "Gripe"}, headers=h)
    assert res.status_code == 503
    guardado = await get_db()["ausencias"].find_one({"_id": ObjectId(ausencia["id"])})
    assert guardado["estado"] == "pendiente_justificante" and guardado["justificante"] is None
    assert guardado["motivo"] is None
    assert await archivos_en_gridfs() == []


async def test_comparte_el_limite_de_subidas(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_activo", True)
    monkeypatch.setattr(get_settings(), "rate_limit_adjuntos", 1)
    h, _ = await activar(client, monkeypatch, "ana")
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    assert (await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)).status_code == 200
    res = await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert res.status_code == 429 and "Retry-After" in res.headers


# --- Descarga (RF-5) -----------------------------------------------------------------------


async def test_descarga_dueno_y_gestor_y_auditoria_de_terceros(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    hj, jefe = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ha, _ = await activar(client, monkeypatch, "admin", [Role.admin])
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo("parte médico.pdf"), headers=h)

    propia = await client.get(f"{URL}/{ausencia['id']}/justificante", headers=h)
    assert propia.status_code == 200 and propia.content == PDF
    assert propia.headers["content-type"] == "application/pdf"
    assert propia.headers["content-disposition"] == "attachment; filename*=UTF-8''parte%20m%C3%A9dico.pdf"
    assert propia.headers["x-content-type-options"] == "nosniff"
    assert propia.headers["cache-control"] == "no-store"
    assert await get_db()["auditoria"].count_documents({"accion": "ausencias.justificante.leer"}) == 0

    for gestor in (hj, ha):
        assert (await client.get(f"{URL}/{ausencia['id']}/justificante", headers=gestor)).content == PDF
    lecturas = await get_db()["auditoria"].find({"accion": "ausencias.justificante.leer"}).to_list(None)
    assert len(lecturas) == 2
    assert lecturas[0]["usuario_id"] == jefe and lecturas[0]["detalle"]["docente_id"] == ana


async def test_descarga_permisos_y_404(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hd, _ = await activar(client, monkeypatch, "dire", [Role.directiva, Role.docente])
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    assert (await client.get(f"{URL}/{ausencia['id']}/justificante", headers=h)).status_code == 404  # aún no hay
    await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)
    assert (await client.get(f"{URL}/{ausencia['id']}/justificante", headers=he)).status_code == 403
    assert (await client.get(f"{URL}/{ausencia['id']}/justificante", headers=hd)).status_code == 403  # D-11
    assert (await client.get(f"{URL}/{ObjectId()}/justificante", headers=h)).status_code == 404
    assert (await client.get(f"{URL}/{ausencia['id']}/justificante")).status_code == 401


async def test_si_no_se_puede_auditar_la_lectura_no_se_entrega(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj
) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    ausencia = await generica_terminada(client, h, reloj, motivo="Médico")
    await client.post(f"{URL}/{ausencia['id']}/justificante", files=archivo(), headers=h)

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    res = await client.get(f"{URL}/{ausencia['id']}/justificante", headers=hj)
    assert res.status_code == 503 and res.content != PDF
    assert (await client.get(f"{URL}/{ausencia['id']}/justificante", headers=h)).content == PDF  # el dueño no se audita
