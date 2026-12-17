# M-3 — Rate limit en el login y en las subidas

| Campo | Valor |
|---|---|
| Tarea | M-3 (mejora recomendada antes de entregar) |
| Responsable | Adrián |
| Estado de la spec | Implementada (17-12-2026) |
| Requisitos de origen | `docs/seguimiento.md` (M-3); `AGENTS.md` §6 (seguridad) |

## 1. Problema

`POST /api/v1/auth/google` y `POST /api/v1/tickets/{id}/adjuntos` no tienen límite de peticiones. El primero permite martillear la verificación de `id_token` contra Google y llenar Redis de refresh tokens; el segundo, llenar el almacenamiento con subidas en bucle de un usuario autenticado.

## 2. Objetivo

Limitar ambas rutas con una ventana fija en Redis (ya disponible en el stack) y responder `429` con `Retry-After`.

## 3. Requisitos

- **RF-1** `POST /auth/google`: máx. **60 peticiones por IP en 300 s**. Clave `rl:auth_google:<ip>`. El centro sale a Internet con una IP compartida (NAT), por eso el valor es holgado; ajustar `RATE_LIMIT_LOGIN` según el claustro.
- **RF-2** `POST /tickets/{id}/adjuntos`: máx. **20 peticiones por usuario en 600 s** (todas las solicitudes juntas). Clave `rl:adjuntos:<usuario_id>`. Se cuenta **después** de autenticar y **antes** de validar y guardar el archivo (FastAPI ya ha recibido el cuerpo multipart al resolver las dependencias; evitarlo exigiría un middleware, fuera de alcance).
- **RF-3** Al superar el límite: `429` con cuerpo `{"detail": "Demasiadas peticiones. Inténtalo de nuevo en N s."}` y cabecera `Retry-After: N` (segundos que le quedan a la ventana, mínimo 1).
- **RF-4** IP = `request.client.host` (la conexión real). `X-Forwarded-For` se ignora: si en producción hay proxy, se arranca Uvicorn con `--proxy-headers --forwarded-allow-ips=<ip del proxy>` (lo documenta I4-06, despliegue, de Aymen). Sin `request.client` → `"0.0.0.0"`.
- **RF-5** Si Redis falla al contar, la petición sigue adelante (fail-open) y se registra un `logger.warning`. Justificación: el login ya depende de Redis para el refresh token y fallará igualmente con un error claro; no se duplica el fallo.
- **RF-6** Ajustes en `Settings`: `rate_limit_activo: bool = True`, `rate_limit_login: int = 60`, `rate_limit_login_ventana_s: int = 300`, `rate_limit_adjuntos: int = 20`, `rate_limit_adjuntos_ventana_s: int = 600`.
- **RF-7** Las peticiones rechazadas por 429 no se auditan (no hay acción de negocio) y no cuentan de nuevo: el contador sigue creciendo pero la ventana no se reinicia.

## 4. Contrato

- `openapi/openapi.yaml`: respuesta `'429'` (nuevo `components/responses/TooManyRequests` con cabecera `Retry-After`) en `POST /auth/google` y `POST /tickets/{id}/adjuntos`.
- `docs/api-contract.md`: tabla de límites en la sección de seguridad/errores.
- Front: `errorMessage` ya muestra `detail`; no requiere cambios.

## 5. Casos límite

| Caso | Resultado |
|---|---|
| 60 logins desde la misma IP en 300 s | los 60 pasan (aunque fallen por token inválido: también cuentan) |
| 61.º login | 429, `Retry-After` entre 1 y 300 |
| 61.º login desde otra IP | pasa |
| 21.ª subida del mismo usuario (a cualquier ticket) | 429 sin validar ni guardar el archivo |
| Subida de otro usuario | pasa |
| Redis caído | pasa + warning (RF-5) |
| `rate_limit_activo=false` | no se cuenta nada |

## 6. Diseño técnico

- `backend/app/core/rate_limit.py` (nuevo):
  - `async def consumir(redis: Redis, clave: str, limite: int, ventana_s: int) -> int | None` — `INCR`; si el valor es 1, `EXPIRE clave ventana_s`; si supera `limite`, devuelve los segundos restantes (`TTL`, mínimo 1); si no, `None`. Pipeline `INCR` + `EXPIRE NX` para no dejar claves sin caducidad.
  - `def limitar_por_ip(nombre: str, limite: Callable[[Settings], int], ventana: Callable[[Settings], int])` y `def limitar_por_usuario(...)` (misma firma) → dependencias de FastAPI que lanzan `HTTPException(429, headers={"Retry-After": str(n)})`. Los límites se leen de `settings` en cada petición (los tests pueden cambiarlos).
- `backend/app/api/auth.py` y `backend/app/api/tickets.py`: añadir la dependencia a las dos rutas (routers finos).
- `backend/app/core/config.py`: RF-6. `backend/.env.example`: las cinco variables comentadas.
- Tests: `backend/tests/test_rate_limit.py` con Redis real (BD 1 de tests). Un fixture borra `rl:*` antes y después de cada test; el resto de la suite no se ve afectada porque `conftest.py` fija `RATE_LIMIT_ACTIVO=false`; `test_rate_limit.py` lo reactiva con `monkeypatch.setattr(get_settings(), "rate_limit_activo", True)` en el fixture `client` que usan sus tests (no en un fixture `autouse`). Los tests de login leen `get_settings().rate_limit_login`.

## 7. Pruebas (criterios de aceptación)

1. `test_login_peticion_siguiente_al_limite_misma_ip_da_429_con_retry_after`
2. `test_login_otra_ip_no_comparte_contador` (cliente httpx con `ASGITransport(client=("203.0.113.9", 1234))`)
3. `test_adjuntos_21_subidas_da_429_y_no_crea_adjunto`
4. `test_adjuntos_contador_por_usuario`
5. `test_redis_caido_no_bloquea` (monkeypatch de `consumir` que lanza `RedisError`)
6. `test_desactivado_no_cuenta`
7. Suite completa `pytest -q` en verde; YAML OpenAPI válido.
