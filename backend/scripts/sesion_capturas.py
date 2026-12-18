"""Sesión local de un usuario del seed para generar capturas sin pasar por Google (solo desarrollo).

El login real es OAuth con Google, que no se puede automatizar en un navegador headless. Este script
crea directamente en Redis una sesión de refresco (el mismo valor opaco que emite ``/auth/google``)
para un usuario **activo** ya existente; la PWA la usa sola al arrancar (``POST /auth/refresh`` con la
cookie). No cambia nada de la aplicación ni crea usuarios.

Uso (contenedor), lo llama ``docs/capturas/capturar.mjs``:
    docker compose exec -T backend python -m scripts.sesion_capturas crear --email demo.admin@iesramonarcas.example
    docker compose exec -T backend python -m scripts.sesion_capturas revocar --email demo.admin@iesramonarcas.example

``crear`` imprime solo el token por la salida estándar; ``revocar`` cierra todas las sesiones de ese
usuario (por eso hay que usar la cuenta ficticia de demostración, no una real).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from motor.motor_asyncio import AsyncIOMotorClient
from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.security import new_refresh_token_value
from app.services.auth_service import REFRESH_PREFIX, revoke_refresh, store_refresh

# Basta para recorrer todas las pantallas; si el script de capturas falla, la sesión no queda viva días.
TTL_SEGUNDOS = 15 * 60


async def crear(email: str) -> str:
    settings = get_settings()
    client: AsyncIOMotorClient = AsyncIOMotorClient(settings.mongodb_uri)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        usuario = await client[settings.mongodb_db]["usuarios"].find_one({"email": email.strip().lower()})
        if usuario is None:
            raise SystemExit(f"No existe el usuario {email}: ejecuta antes scripts.seed_demo --admin-email {email}")
        if usuario.get("estado") != "activo":
            raise SystemExit(f"El usuario {email} no está activo")
        token = new_refresh_token_value()
        await store_refresh(redis, token, str(usuario["_id"]))
        await redis.expire(f"{REFRESH_PREFIX}{token}", TTL_SEGUNDOS)
        return token
    finally:
        await redis.aclose()
        client.close()


async def revocar(email: str) -> int:
    """
    Cierra todas las sesiones de refresco del usuario. La PWA rota el token en cada recarga y un
    refresco cortado por la navegación deja tokens que el navegador nunca guardó: revocar solo la
    última cookie no basta. Por eso las capturas usan una cuenta ficticia que nadie más usa.
    """
    settings = get_settings()
    client: AsyncIOMotorClient = AsyncIOMotorClient(settings.mongodb_uri)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        usuario = await client[settings.mongodb_db]["usuarios"].find_one({"email": email.strip().lower()})
        if usuario is None:
            return 0
        user_id = str(usuario["_id"])
        revocadas = 0
        async for clave in redis.scan_iter(f"{REFRESH_PREFIX}*"):
            if await redis.get(clave) == user_id:
                await revoke_refresh(redis, clave.removeprefix(REFRESH_PREFIX))
                revocadas += 1
        return revocadas
    finally:
        await redis.aclose()
        client.close()


def main() -> None:
    if get_settings().environment != "development":
        raise SystemExit("sesion_capturas solo puede ejecutarse con ENVIRONMENT=development")
    parser = argparse.ArgumentParser(description="Sesión local para generar capturas (solo desarrollo).")
    sub = parser.add_subparsers(dest="accion", required=True)
    p_crear = sub.add_parser("crear", help="Crea una sesión de refresco e imprime el token.")
    p_crear.add_argument("--email", required=True, help="Email de un usuario activo del seed.")
    p_revocar = sub.add_parser("revocar", help="Cierra todas las sesiones del usuario.")
    p_revocar.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.accion == "crear":
        sys.stdout.write(asyncio.run(crear(args.email)) + "\n")
    else:
        sys.stdout.write(f"{asyncio.run(revocar(args.email))} sesiones revocadas\n")


if __name__ == "__main__":
    main()
