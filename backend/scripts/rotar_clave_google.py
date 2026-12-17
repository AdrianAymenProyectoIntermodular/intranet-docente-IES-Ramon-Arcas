"""Vuelve a cifrar con la versión activa los tokens de Google guardados (F4-02, RF-12).

Uso (venv local, Mongo expuesto en localhost):
    python -m scripts.rotar_clave_google

Flujo de rotación planificada: añadir la clave nueva a GOOGLE_TOKEN_KEYS, poner su versión en
GOOGLE_TOKEN_KEY_VERSION y ejecutar este script. Es idempotente: solo toca lo que no esté ya en la
versión activa. Imprime cuántos documentos rotó.
"""

from __future__ import annotations

import asyncio

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.cifrado import CredencialesNoDisponibles, cifrar, descifrar
from app.core.config import get_settings


async def _rotar_coleccion(db: AsyncIOMotorDatabase, nombre: str, campo_aad: str) -> int:
    version = get_settings().google_token_key_version
    rotados = 0
    async for doc in db[nombre].find({"key_version": {"$ne": version}}):
        aad = str(doc[campo_aad])
        try:
            claro = descifrar(doc["refresh_token_cifrado"], doc["nonce"], doc["key_version"], aad)
        except CredencialesNoDisponibles:
            print(f"Aviso: {nombre} {doc['_id']} no se puede descifrar; se omite")
            continue
        cifrado, nonce, nueva = cifrar(claro, aad)
        await db[nombre].update_one(
            {"_id": doc["_id"], "key_version": doc["key_version"]},
            {"$set": {"refresh_token_cifrado": cifrado, "nonce": nonce, "key_version": nueva}},
        )
        rotados += 1
    return rotados


async def rotar(db: AsyncIOMotorDatabase) -> int:
    """Re-cifra conexiones y revocaciones pendientes con la versión activa. Devuelve cuántas rotó."""
    return await _rotar_coleccion(db, "google_conexiones", "usuario_id") + await _rotar_coleccion(
        db, "google_revocaciones_pendientes", "aad"
    )


async def _main() -> None:
    ajustes = get_settings()
    if not ajustes.google_token_keys:
        raise SystemExit("GOOGLE_TOKEN_KEYS no está configurado")
    cliente = AsyncIOMotorClient(ajustes.mongodb_uri)
    try:
        total = await rotar(cliente[ajustes.mongodb_db])
    finally:
        cliente.close()
    print(f"Rotados {total} documento(s) a la versión {ajustes.google_token_key_version}")


if __name__ == "__main__":
    asyncio.run(_main())
