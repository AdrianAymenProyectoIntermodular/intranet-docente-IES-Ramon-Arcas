"""Rate limit de ventana fija en Redis (M-3).

Las dependencias se aplican a rutas concretas. Si Redis falla, la petición pasa (fail-open).
"""

import logging
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings
from app.core.database import get_redis
from app.core.deps import CurrentActiveUser

logger = logging.getLogger(__name__)


async def consumir(redis: Redis, clave: str, limite: int, ventana_s: int) -> int | None:
    """Cuenta una petición. Devuelve los segundos de espera (>= 1) si se supera el límite, o None."""
    pipe = redis.pipeline()
    pipe.incr(clave)
    pipe.expire(clave, ventana_s, nx=True)
    actual, _ = await pipe.execute()
    if int(actual) <= limite:
        return None
    ttl = await redis.ttl(clave)
    return max(int(ttl), 1)


async def _aplicar(clave: str, limite: int, ventana_s: int) -> None:
    try:
        espera = await consumir(get_redis(), clave, limite, ventana_s)
    except RedisError as exc:
        logger.warning("Rate limit omitido: Redis no disponible (%s)", exc)
        return
    if espera is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Demasiadas peticiones. Inténtalo de nuevo en {espera} s.",
            headers={"Retry-After": str(espera)},
        )


def limitar_por_ip(
    nombre: str,
    limite: Callable[[Settings], int],
    ventana: Callable[[Settings], int],
) -> Callable[..., Awaitable[None]]:
    """Dependencia: límite por IP de la conexión (X-Forwarded-For se ignora)."""

    async def dependencia(request: Request) -> None:
        settings = get_settings()
        if not settings.rate_limit_activo:
            return
        ip = request.client.host if request.client else "0.0.0.0"
        await _aplicar(f"rl:{nombre}:{ip}", limite(settings), ventana(settings))

    return dependencia


def limitar_por_usuario(
    nombre: str,
    limite: Callable[[Settings], int],
    ventana: Callable[[Settings], int],
) -> Callable[..., Awaitable[None]]:
    """Dependencia: límite por usuario autenticado y activo."""

    async def dependencia(current: CurrentActiveUser) -> None:
        settings = get_settings()
        if not settings.rate_limit_activo:
            return
        await _aplicar(f"rl:{nombre}:{current.id}", limite(settings), ventana(settings))

    return dependencia
