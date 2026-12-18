"""F3-05 RF-3b: directorio del personal activo (`GET /usuarios/directorio`). Requiere Mongo + Redis (BD _test)."""

import pytest
from httpx import AsyncClient

from app.core.database import get_db
from app.models.usuario import Role, UsuarioEstado, UsuarioPatch
from app.services import auth_service, usuario_service
from tests.test_ausencias import activar, client, reloj  # noqa: F401 (fixtures)

URL = "/api/v1/usuarios/directorio"


async def test_cualquier_docente_ve_el_personal_activo_con_datos_minimos(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, eva = await activar(client, monkeypatch, "eva")
    _, luis = await activar(client, monkeypatch, "luis")
    await usuario_service.patch_usuario(get_db(), luis, UsuarioPatch(estado=UsuarioEstado.inactivo))
    _, ana = await activar(client, monkeypatch, "ana", [Role.docente, Role.tutor])
    await get_db()["usuarios"].update_one({"email": "eva@example.com"}, {"$set": {"dni": "12345678Z", "telefono": "600111222"}})
    h, _ = await activar(client, monkeypatch, "bea")

    res = await client.get(URL, headers=h)
    assert res.status_code == 200
    directorio = res.json()
    assert [p["name"] for p in directorio] == ["Ana", "Bea", "Eva"]  # por nombre, sin Luis (inactivo)
    assert {p["id"] for p in directorio} >= {ana, eva}
    for persona in directorio:
        assert set(persona) == {"id", "name", "departamento"}  # sin email, DNI, teléfono ni roles


async def test_cuenta_pendiente_403_y_sin_token_401(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    claims = {"email": "nueva@example.com", "sub": "g-nueva", "name": "Nueva", "email_verified": True}
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda _t: claims)
    login = await client.post("/api/v1/auth/google", json={"id_token": "fake-g-nueva"})
    pendiente = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await client.get(URL, headers=pendiente)).status_code == 403
    assert (await client.get(URL)).status_code == 401
