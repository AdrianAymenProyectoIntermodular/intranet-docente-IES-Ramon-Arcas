"""Cifrado AES-256-GCM de tokens de Google y rotación de claves (F4-02, RF-12)."""

import base64
import json
import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from motor.motor_asyncio import AsyncIOMotorClient

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB", "intranet_docente_test")
os.environ.setdefault("JWT_SECRET", "test-secret-at-least-32-characters!!")
os.environ.setdefault("ENVIRONMENT", "development")

from app.core.cifrado import CredencialesNoDisponibles, cifrar, descifrar
from app.core.config import Settings, get_settings
from scripts.rotar_clave_google import rotar


def _clave(n: int = 32) -> str:
    return base64.b64encode(os.urandom(n)).decode()


def _anillo(monkeypatch: pytest.MonkeyPatch, claves: dict[str, str], activa: str) -> None:
    ajustes = get_settings()
    monkeypatch.setattr(ajustes, "google_token_keys", json.dumps(claves))
    monkeypatch.setattr(ajustes, "google_token_key_version", activa)


def test_ida_y_vuelta(monkeypatch: pytest.MonkeyPatch) -> None:
    _anillo(monkeypatch, {"1": _clave()}, "1")
    cifrado, nonce, version = cifrar("refresh-secreto", "u1")
    assert version == "1"
    assert "refresh-secreto" not in cifrado
    assert descifrar(cifrado, nonce, version, "u1") == "refresh-secreto"


def test_nonce_distinto_en_cada_cifrado(monkeypatch: pytest.MonkeyPatch) -> None:
    _anillo(monkeypatch, {"1": _clave()}, "1")
    a = cifrar("mismo", "u1")
    b = cifrar("mismo", "u1")
    assert a[1] != b[1]
    assert a[0] != b[0]
    assert len(base64.b64decode(a[1])) == 12


def test_aad_distinto_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    _anillo(monkeypatch, {"1": _clave()}, "1")
    cifrado, nonce, version = cifrar("token", "u1")
    with pytest.raises(CredencialesNoDisponibles):
        descifrar(cifrado, nonce, version, "u2")


def test_clave_de_31_bytes_es_error_de_configuracion() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        Settings(google_token_keys=json.dumps({"1": _clave(31)}), google_token_key_version="1")


def test_anillo_invalido_o_version_activa_ausente() -> None:
    with pytest.raises(ValueError):
        Settings(google_token_keys="no-es-json", google_token_key_version="1")
    with pytest.raises(ValueError):
        Settings(google_token_keys=json.dumps(["x"]), google_token_key_version="1")
    with pytest.raises(ValueError, match="GOOGLE_TOKEN_KEY_VERSION"):
        Settings(google_token_keys=json.dumps({"1": _clave()}), google_token_key_version="2")


def test_calendar_configurado(monkeypatch: pytest.MonkeyPatch) -> None:
    ajustes = get_settings()
    _anillo(monkeypatch, {"1": _clave()}, "1")
    monkeypatch.setattr(ajustes, "google_calendar_client_id", "cid")
    monkeypatch.setattr(ajustes, "google_calendar_client_secret", "")
    assert ajustes.calendar_configurado is False
    monkeypatch.setattr(ajustes, "google_calendar_client_secret", "sec")
    assert ajustes.calendar_configurado is True


def test_version_ausente_es_error_controlado(monkeypatch: pytest.MonkeyPatch) -> None:
    _anillo(monkeypatch, {"1": _clave(), "2": _clave()}, "1")
    cifrado, nonce, version = cifrar("token", "u1")
    _anillo(monkeypatch, {"2": _clave()}, "2")  # se retira la v1
    with pytest.raises(CredencialesNoDisponibles):
        descifrar(cifrado, nonce, version, "u1")


@pytest_asyncio.fixture
async def db() -> AsyncIterator:
    cliente = AsyncIOMotorClient(get_settings().mongodb_uri)
    base = cliente[get_settings().mongodb_db]
    for col in ("google_conexiones", "google_revocaciones_pendientes"):
        await base[col].delete_many({})
    yield base
    for col in ("google_conexiones", "google_revocaciones_pendientes"):
        await base[col].delete_many({})
    cliente.close()


@pytest.mark.asyncio
async def test_rotacion_planificada(monkeypatch: pytest.MonkeyPatch, db) -> None:
    k1, k2 = _clave(), _clave()
    _anillo(monkeypatch, {"1": k1}, "1")
    c, n, v = cifrar("refresh-1", "u1")
    await db["google_conexiones"].insert_one(
        {"usuario_id": "u1", "refresh_token_cifrado": c, "nonce": n, "key_version": v}
    )
    c, n, v = cifrar("refresh-2", "u2")
    await db["google_revocaciones_pendientes"].insert_one(
        {"aad": "u2", "refresh_token_cifrado": c, "nonce": n, "key_version": v}
    )

    _anillo(monkeypatch, {"1": k1, "2": k2}, "2")
    assert await rotar(db) == 2
    assert await rotar(db) == 0  # idempotente

    con = await db["google_conexiones"].find_one({"usuario_id": "u1"})
    rev = await db["google_revocaciones_pendientes"].find_one({"aad": "u2"})
    assert con["key_version"] == "2" and rev["key_version"] == "2"

    _anillo(monkeypatch, {"2": k2}, "2")  # la v1 ya se puede retirar
    assert descifrar(con["refresh_token_cifrado"], con["nonce"], "2", "u1") == "refresh-1"
    assert descifrar(rev["refresh_token_cifrado"], rev["nonce"], "2", "u2") == "refresh-2"
