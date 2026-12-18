"""F3-05 I3-12: comisiones de servicio (RF-10, RF-11). Requiere Mongo + Redis (BD _test).

Mismo reloj inyectado que las ausencias (`ausencia_service.ahora`) y mismos helpers.
"""

from datetime import datetime, timedelta

import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.core.database import get_db
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import auditoria_service, usuario_service
from tests.test_ausencias import LUNES, Reloj, activar, alta, client, madrid, reloj  # noqa: F401 (fixtures)

URL = "/api/v1/comisiones"
URL_AUSENCIAS = "/api/v1/ausencias"
ORGANISMO = "Consejería de Educación y Formación Profesional"


def comision(dia=LUNES, hasta=None, **extra: object) -> dict:
    return {
        "motivo": "Jornada de coordinación de la FP Dual",
        "organismo": ORGANISMO,
        "lugar": "CPR Región de Murcia, Murcia",
        "fecha_inicio": dia.isoformat(),
        "fecha_fin": (hasta or dia).isoformat(),
        **extra,
    }


# --- Alta (RF-10) ----------------------------------------------------------------------------


async def test_alta_nace_pendiente_de_firma(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, ana = await activar(client, monkeypatch, "ana")
    res = await client.post(URL, json=comision(franjas=["2", "3"], observaciones="  Salida a las 9:00  "), headers=h)
    assert res.status_code == 201, res.text
    body = res.json()
    assert res.headers["Location"] == f"{URL}/{body['id']}"
    assert body["estado"] == "pendiente_firma" and body["firmada"] is False
    assert body["docente_id"] == ana and body["docente_nombre"] == "Ana" and body["registrada_por_id"] == ana
    assert body["organismo"] == ORGANISMO and body["lugar"] == "CPR Región de Murcia, Murcia"
    assert body["observaciones"] == "Salida a las 9:00" and body["franjas"] == ["2", "3"]
    assert datetime.fromisoformat(body["inicio_en"]) == madrid(LUNES, "09:10")
    assert "tipo" not in body and "justificante" not in body
    guardado = await get_db()["comisiones"].find_one({"_id": ObjectId(body["id"])})
    # Mismo esquema que leen las guardias (F3-05 §6.2).
    assert (guardado["docente_id"], guardado["fecha_inicio"], guardado["fecha_fin"]) == (ana, "2027-01-11", "2027-01-11")
    entrada = await get_db()["auditoria"].find_one({"accion": "comisiones.crear"})
    assert entrada["recurso_id"] == body["id"] and entrada["recurso_tipo"] == "comision"


@pytest.mark.parametrize(
    "cuerpo",
    [
        comision(motivo="   "),
        comision(organismo=""),
        {k: v for k, v in comision().items() if k != "lugar"},
        comision(organismo="x" * 201),
        comision(observaciones="x" * 501),
        comision(dia=LUNES + timedelta(days=1), hasta=LUNES),
        comision(hasta=LUNES + timedelta(days=1), franjas=["1"]),
        comision(franjas=["9"]),
        comision(tipo="generica"),
    ],
)
async def test_alta_validaciones_422(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, cuerpo: dict) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=cuerpo, headers=h)).status_code == 422
    assert await get_db()["comisiones"].count_documents({}) == 0


async def test_solape_cruzado_con_ausencias(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    martes = LUNES + timedelta(days=1)
    assert (await client.post(URL_AUSENCIAS, json=alta(franjas=["1"]), headers=h)).status_code == 201
    choca = await client.post(URL, json=comision(), headers=h)
    assert choca.status_code == 409 and "coincide" in choca.json()["detail"]
    assert (await client.post(URL, json=comision(franjas=["3"]), headers=h)).status_code == 201

    assert (await client.post(URL, json=comision(dia=martes), headers=h)).status_code == 201
    assert (await client.post(URL_AUSENCIAS, json=alta("administrativa", dia=martes), headers=h)).status_code == 409
    assert (await client.post(URL, json=comision(dia=martes), headers=h)).status_code == 409


async def test_registro_en_nombre_de_otro(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    he, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    await usuario_service.patch_usuario(get_db(), luis, UsuarioPatch(estado=UsuarioEstado.inactivo))
    hj, jefe = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    res = await client.post(URL, json=comision(docente_id=eva), headers=hj)
    assert res.status_code == 201 and res.json()["docente_id"] == eva and res.json()["registrada_por_id"] == jefe
    assert (await client.post(URL, json=comision(docente_id=luis, dia=LUNES + timedelta(days=1)), headers=hj)).status_code == 422
    h, _ = await activar(client, monkeypatch, "ana")
    assert (await client.post(URL, json=comision(docente_id=eva), headers=h)).status_code == 403


async def test_si_la_auditoria_falla_no_se_crea(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")

    async def falla(*_a: object, **_k: object) -> None:
        raise RuntimeError("Mongo caído")

    monkeypatch.setattr(auditoria_service, "_insert", falla)
    assert (await client.post(URL, json=comision(), headers=h)).status_code == 503
    assert await get_db()["comisiones"].count_documents({}) == 0


# --- Listado y detalle (RF-11) ---------------------------------------------------------------


async def test_listado_y_detalle(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    he, eva = await activar(client, monkeypatch, "eva")
    h, ana = await activar(client, monkeypatch, "ana")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    hd, _ = await activar(client, monkeypatch, "dire", [Role.directiva, Role.docente])
    for dias in (0, 3):
        assert (await client.post(URL, json=comision(dia=LUNES + timedelta(days=dias)), headers=h)).status_code == 201
    de_eva = (await client.post(URL, json=comision(dia=LUNES + timedelta(days=1)), headers=he)).json()

    propias = (await client.get(URL, headers=h)).json()
    assert propias["total"] == 2 and [c["fecha_inicio"] for c in propias["items"]] == ["2027-01-14", "2027-01-11"]
    assert (await client.get(URL, params={"alcance": "todas"}, headers=h)).status_code == 403
    assert (await client.get(URL, params={"alcance": "todas"}, headers=hj)).json()["total"] == 3
    filtrado = (await client.get(URL, params={"alcance": "todas", "docente_id": eva}, headers=hj)).json()
    assert [c["id"] for c in filtrado["items"]] == [de_eva["id"]]
    assert (await client.get(URL, params={"estado": "firmada"}, headers=h)).json()["total"] == 0
    assert (await client.get(URL, params={"desde": "2027-01-12", "hasta": "2027-01-11"}, headers=h)).status_code == 422
    assert (await client.get(URL, params={"tipo": "generica"}, headers=h)).json()["total"] == 2  # sin filtro de tipo

    assert (await client.get(f"{URL}/{de_eva['id']}", headers=he)).status_code == 200
    assert (await client.get(f"{URL}/{de_eva['id']}", headers=hj)).status_code == 200
    assert (await client.get(f"{URL}/{de_eva['id']}", headers=h)).status_code == 403
    assert (await client.get(f"{URL}/{de_eva['id']}", headers=hd)).status_code == 403  # D-11
    assert (await client.get(f"{URL}/{ObjectId()}", headers=h)).status_code == 404
    assert (await client.get(f"{URL}/no-es-un-id", headers=h)).status_code == 404
    assert (await client.get(URL)).status_code == 401


# --- Anulación, guardias, PDF y firma (RF-11, CA-6…CA-9) --------------------------------------


async def test_comision_genera_guardia_y_anularla_la_retira(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_ausencias import con_clases, generar_guardias

    h, ana = await activar(client, monkeypatch, "ana")
    await con_clases(ana, ["1", "3"])
    creada = (await client.post(URL, json=comision(franjas=["3"]), headers=h)).json()
    guardias = await generar_guardias()
    assert [(g["ausente_id"], g["franja"]) for g in guardias] == [(ana, "3")]  # CA-9: genera guardia

    res = await client.post(f"{URL}/{creada['id']}/anulacion", json={"motivo": "Se aplaza la jornada"}, headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["estado"] == "anulada" and body["motivo_anulacion"] == "Se aplaza la jornada"
    assert await get_db()["guardias"].count_documents({}) == 0
    assert await generar_guardias() == []
    assert await get_db()["auditoria"].count_documents({"accion": "comisiones.anular"}) == 1
    otra = await client.post(f"{URL}/{creada['id']}/anulacion", headers=h)
    assert otra.status_code == 409 and otra.json()["detail"].startswith("La comisión está en anulada")


async def test_anulacion_reglas_de_dueno_y_gestor(client: AsyncClient, monkeypatch: pytest.MonkeyPatch, reloj: Reloj) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    creada = (await client.post(URL, json=comision(), headers=h)).json()
    assert (await client.post(f"{URL}/{creada['id']}/anulacion", headers=he)).status_code == 403
    reloj.momento = madrid(LUNES, "08:15")
    assert (await client.post(f"{URL}/{creada['id']}/anulacion", headers=h)).status_code == 403
    assert (await client.post(f"{URL}/{creada['id']}/anulacion", headers=hj)).status_code == 200


async def test_anulacion_con_guardia_cubierta_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ausencias import con_clases, generar_guardias

    h, ana = await activar(client, monkeypatch, "ana")
    await con_clases(ana, ["1"])
    creada = (await client.post(URL, json=comision(), headers=h)).json()
    guardia = (await generar_guardias())[0]
    await get_db()["guardias"].update_one({"_id": guardia["_id"]}, {"$set": {"estado": "cubierta"}})
    assert (await client.post(f"{URL}/{creada['id']}/anulacion", headers=h)).status_code == 409
    assert (await client.get(f"{URL}/{creada['id']}", headers=h)).json()["estado"] == "pendiente_firma"


async def test_pdf_y_firma_de_una_comision(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib

    from tests.test_ausencias import con_dni, firma_valida, texto_pdf

    for col in ("documentos.files", "documentos.chunks"):
        await get_db()[col].delete_many({})
    h, ana = await activar(client, monkeypatch, "ana")
    he, _ = await activar(client, monkeypatch, "eva")
    hj, _ = await activar(client, monkeypatch, "jefe", [Role.jefatura])
    await con_dni(client, h)
    await con_dni(client, hj)
    creada = (await client.post(URL, json=comision(observaciones="Salida en coche oficial"), headers=h)).json()

    pdf = await client.get(f"{URL}/{creada['id']}/pdf", headers=h)
    assert pdf.status_code == 200
    assert pdf.headers["content-disposition"] == f'inline; filename="comision-{creada["id"]}.pdf"'
    contenido = texto_pdf(pdf.content)
    for esperado in ("Solicitud de comisión de servicio", ORGANISMO, "CPR Región de Murcia, Murcia", "Salida en coche oficial"):
        assert esperado in contenido
    assert (await client.get(f"{URL}/{creada['id']}/pdf", headers=hj)).status_code == 200
    assert (await client.get(f"{URL}/{creada['id']}/pdf", headers=he)).status_code == 403

    assert (await client.post(f"{URL}/{creada['id']}/firma", json=firma_valida(), headers=hj)).status_code == 403
    assert (await client.post(f"{URL}/{creada['id']}/firma", json=firma_valida("autofirma"), headers=h)).status_code == 501
    firmada = await client.post(f"{URL}/{creada['id']}/firma", json=firma_valida(), headers=h)
    assert firmada.status_code == 200 and firmada.json()["estado"] == "firmada"
    guardado = (await client.get(f"{URL}/{creada['id']}/pdf", headers=h)).content
    assert hashlib.sha256(guardado).hexdigest() == firmada.json()["documento_sha256"]
    assert "Firmado en pantalla" in texto_pdf(guardado)
    documento = await get_db()["documentos.files"].find_one({})
    assert documento["metadata"]["tipo_expediente"] == "comision" and documento["metadata"]["docente_id"] == ana
    assert await get_db()["auditoria"].count_documents({"accion": "comisiones.firmar"}) == 1
    assert (await client.post(f"{URL}/{creada['id']}/firma", json=firma_valida(), headers=h)).status_code == 409


async def test_pdf_de_una_comision_anulada_409(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h, _ = await activar(client, monkeypatch, "ana")
    creada = (await client.post(URL, json=comision(), headers=h)).json()
    await client.post(f"{URL}/{creada['id']}/anulacion", headers=h)
    res = await client.get(f"{URL}/{creada['id']}/pdf", headers=h)
    assert res.status_code == 409 and "anulada" in res.json()["detail"]


async def test_tras_cambio_tambien_para_comisiones(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import ausencia_service

    eventos: list[str] = []

    async def registrar(_db: object, _doc: dict, evento: str) -> None:
        eventos.append(evento)

    monkeypatch.setattr(ausencia_service, "_tras_cambio", registrar)
    h, _ = await activar(client, monkeypatch, "ana")
    creada = (await client.post(URL, json=comision(), headers=h)).json()
    await client.post(f"{URL}/{creada['id']}/anulacion", headers=h)
    assert eventos == ["creada", "anulada"]
