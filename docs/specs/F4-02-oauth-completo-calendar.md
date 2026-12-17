# F4-02 — OAuth completo y sincronización con Google Calendar (I4-04, I4-05)

| Campo | Valor |
|---|---|
| Tareas | I4-04 (OAuth completo) · I4-05 (Google Calendar) |
| Responsable | Adrián |
| Estado de la spec | **Borrador para negociar** (17-12-2026). No se programa hasta que el profesorado responda §3 (T0-7) y Adrián apruebe la versión final |
| Requisitos de origen | memoria §5.9.2 (OAuth de Google sin restricción de dominio), §7 «Servicios externos» (Google Calendar: sincronización), §5.14 Fase 4 («OAuth completo; integración con Google Calendar»), §5.9.3 (RGPD: consentimientos) |
| Depende de | T0-7 (respuestas del profesorado) · I3-08 (guardias, hecho) · I3-03 (ausencias, **Aymen**) solo para la parte de ausencias · X-4 (consentimientos RGPD, Aymen, obligatoriedad por confirmar) |

## 1. Problema

Hoy el login usa **solo autenticación**: el front obtiene un `id_token` de Google Identity Services y el backend lo verifica (`auth_service.verify_google_id_token`), crea o enlaza el usuario por `google_sub` y emite el JWT propio. La intranet **no tiene autorización delegada**: no puede actuar en Google en nombre del docente, así que no puede escribir en su calendario. La memoria pide «OAuth completo» y «sincronización con Google Calendar» en la Fase 4 sin concretar el alcance.

## 2. Objetivo (propuesta)

1. Mantener el login actual tal cual (no pide permisos adicionales).
2. Añadir, **opcional y por usuario**, la conexión con Google Calendar mediante **autorización incremental**: el permiso de calendario se pide solo cuando el docente pulsa «Conectar Google Calendar» en su perfil.
3. Con la conexión activa, sus **guardias** (y, cuando exista I3-03, sus **ausencias aprobadas**) aparecen como eventos en su calendario y se actualizan o borran al cambiar en la intranet.
4. El docente puede **desconectar** en cualquier momento: se revoca el permiso en Google y se borra el token.

## 3. Preguntas para el profesorado (T0-7) y propuesta por defecto

Cada pregunta lleva la propuesta técnica que se aplicará si el profesorado no indica otra cosa. Las respuestas se anotan aquí y pasan a requisitos (§4) antes de programar.

| # | Pregunta | Propuesta por defecto | Respuesta |
|---|---|---|---|
| Q1 | ¿Qué significa «OAuth completo»? ¿Basta con el login actual (`id_token`) o se exige autorización delegada (código de autorización, `access_token` + `refresh_token`) para usar APIs de Google en nombre del docente? | Autorización delegada **solo** para Calendar, con flujo de código y autorización incremental; el login no cambia | PENDIENTE |
| Q2 | ¿Qué permisos de Google necesita la aplicación? | Únicamente `https://www.googleapis.com/auth/calendar.app.created` (la intranet crea un calendario secundario propio «Intranet IES Ramón Arcas» y solo gestiona ese calendario). Alternativa si no se acepta un calendario aparte: `calendar.events` (eventos en el calendario principal). Nunca lectura del calendario personal | PENDIENTE |
| Q3 | ¿Se restringe a cuentas del dominio del centro? | No: la memoria §5.9.2 dice «sin restricción de dominio» | Resuelta por la memoria |
| Q4 | ¿Qué datos de Google se piden y se guardan? | Login: `sub`, email verificado, nombre (como hoy). Calendar: `refresh_token` **cifrado**, ámbitos concedidos, fecha de conexión, id del calendario creado y, por guardia o ausencia, el id del evento. No se guarda el `access_token` (vive en memoria unos minutos) ni la foto | PENDIENTE |
| Q5 | ¿Qué consentimiento hace falta? ¿Basta la pantalla de Google o se necesita una propia con información RGPD (finalidad, base jurídica, conservación)? | Texto informativo propio en Perfil antes de abrir la ventana de Google (qué se sincroniza, que es voluntario y cómo desconectar) + la pantalla de consentimiento de Google. Se registra en auditoría (`google.calendar.conectar`). Si X-4 llega a existir, se enlaza con él | PENDIENTE |
| Q6 | ¿Cómo se guardan los tokens de Google? | `refresh_token` cifrado con AES-GCM (`cryptography`, ya instalada como dependencia de `google-auth`; se declara explícitamente) y clave en la variable de entorno `GOOGLE_TOKEN_KEY` (32 bytes, base64), nunca en el repo; en Mongo solo el texto cifrado + nonce. El `client_secret` de OAuth va en `GOOGLE_CLIENT_SECRET` (solo backend) | PENDIENTE |
| Q7 | ¿Quién gestiona la rotación de la clave de cifrado y el `client_secret`? | Administración del despliegue (I4-06, Aymen); se documenta el procedimiento: si se pierde o rota la clave, las conexiones se invalidan y cada docente vuelve a conectar | PENDIENTE |
| Q8 | ¿Cómo se revocan los permisos? ¿Qué pasa con los eventos ya creados? | «Desconectar» en Perfil: revocación en `https://oauth2.googleapis.com/revoke`, borrado del token y, por defecto, **se dejan** los eventos ya creados (el docente puede borrar el calendario «Intranet» entero). Si un administrador desactiva al usuario, se revoca y se borra igual. Si Google devuelve `invalid_grant` (el docente revocó desde su cuenta), la conexión pasa a «desconectada» sin error para el resto | PENDIENTE |
| Q9 | ¿Qué se sincroniza con Calendar? | Fase A: guardias asignadas al docente (crear al asignar, actualizar al cambiar quién cubre, borrar al quitarle la guardia). Fase B (cuando exista I3-03): ausencias propias aprobadas. ¿También el horario lectivo semanal? Propuesta: **no** (es recurrente y ya está en la intranet) | PENDIENTE |
| Q10 | ¿Sincronización en un sentido o en los dos? | Solo intranet → Google. Lo que el docente edite en Google no vuelve a la intranet | PENDIENTE |
| Q11 | ¿Qué datos aparecen en el evento? | Título «Guardia · <franja>», hora de la franja (`Europe/Madrid`), lugar (aula) y enlace a `/guardias`. **Sin** datos de alumnado ni el nombre del docente ausente (el calendario puede compartirse) | PENDIENTE |
| Q12 | ¿Es obligatoria para toda la plantilla o voluntaria? | Voluntaria por docente | PENDIENTE |
| Q13 | ¿La app de Google pasará la verificación de Google? | Para el proyecto basta el modo «Testing» con los docentes como usuarios de prueba. Aviso: en ese modo **el `refresh_token` caduca a los 7 días**; para producción hace falta verificar la app (ámbito sensible) | PENDIENTE |

## 4. Requisitos funcionales (propuestos; se cierran tras §3)

- **RF-1** Perfil → panel «Google Calendar» con estados `no-configurado` (falta `GOOGLE_CLIENT_SECRET` o `GOOGLE_TOKEN_KEY` en el servidor), `desconectado`, `conectado` (con fecha y cuenta) y `error` (token revocado o caducado: invita a reconectar).
- **RF-2** Conectar: el front abre el *code client* de Google Identity Services (`initCodeClient`, `ux_mode: 'popup'`, `scope` de Q2, `include_granted_scopes: true`, `select_account` con la cuenta del login) y envía el `code` al backend; el backend lo intercambia en `https://oauth2.googleapis.com/token` (`httpx`), comprueba que el ámbito concedido es el pedido y que el `sub` del `id_token` coincide con el del usuario autenticado, crea el calendario propio (si Q2 = `calendar.app.created`) y guarda el `refresh_token` cifrado.
- **RF-3** Desconectar: revoca en Google (mejor esfuerzo), borra el token y deja `desconectado`. Auditoría `google.calendar.desconectar`.
- **RF-4** Sincronización de guardias: al asignar, cambiar quién cubre o quitar una guardia, se encola la operación para el docente afectado si tiene conexión. Idempotente: el id del evento se guarda por guardia y docente; reintentos con espera ante `429`/`5xx`; `invalid_grant` → estado `error`.
- **RF-5** (Fase B, depende de I3-03) Ausencias aprobadas → evento de día o de franjas; se borra al anularse.
- **RF-6** Baja o desactivación del usuario por un administrador → RF-3.
- **RF-7** Los errores de Google nunca bloquean la operación de la intranet (la guardia se asigna aunque Calendar falle).

## 5. Requisitos no funcionales

- **RNF-1** Ninguna dependencia nueva salvo declarar `cryptography` (ya instalada como dependencia de `google-auth`); llamadas HTTP con `httpx` (ya en el stack); en el front, el script de Google Identity Services que ya se carga.
- **RNF-2** El `refresh_token` nunca sale del backend ni aparece en logs, respuestas, auditoría ni exportación RGPD (la exportación indica solo «conectado desde <fecha>»).
- **RNF-3** Mínimo privilegio (Q2) y consentimiento informado (Q5).

## 6. Contratos (borrador)

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/v1/integraciones/google-calendar` | Estado de la conexión del usuario autenticado: `{ estado, conectado_en, ambitos }` |
| POST | `/api/v1/integraciones/google-calendar` | `{ code }` → conecta (RF-2); `409` si ya conectado; `422` si el ámbito o el `sub` no coinciden |
| DELETE | `/api/v1/integraciones/google-calendar` | Desconecta (RF-3) → `204` |

Colección `google_conexiones` (una por usuario): `usuario_id`, `google_sub`, `refresh_token_cifrado`, `nonce`, `ambitos`, `calendario_id`, `conectado_en`, `estado`. En `guardias`: `calendar_eventos: { <usuario_id>: <event_id> }`. Se publica en OpenAPI y `api-contract.md` en el mismo cambio. El prefijo `/integraciones` es una propuesta (PENDIENTE DE DECISIÓN con Aymen por coherencia de la API).

## 7. Seguridad

- Parámetro `state` / protección CSRF: con `ux_mode: 'popup'` GIS entrega el `code` al propio origen; el `POST` además exige el JWT del usuario.
- El `code` se intercambia una sola vez; el `redirect_uri` para el modo popup es `postmessage`.
- Comprobación de que la cuenta de Google conectada es la del login (`sub`).
- Clave de cifrado y `client_secret` solo en variables de entorno; `.env.example` con los nombres vacíos.
- Rate limit (M-3) aplicado también al `POST`.

## 8. Criterios de aceptación (borrador)

1. Con las variables sin configurar el panel muestra `no-configurado` y no aparece ningún botón.
2. Conectar pide solo el ámbito acordado; en Mongo el token está cifrado (no legible) y en auditoría hay `google.calendar.conectar`.
3. Asignar una guardia a un docente conectado crea el evento en su calendario; cambiar quién cubre la mueve; quitarla la borra.
4. Revocar el acceso desde la cuenta de Google → la siguiente sincronización pone la conexión en `error` sin afectar a la guardia.
5. Desconectar revoca en Google y borra el token.
6. `pytest` (con Google simulado con `httpx.MockTransport` en tests; nunca llamadas reales), `lint` y `build` en verde; OpenAPI válido.

## 9. Plan SDD (tras aprobar §3 y §4)

| Orden | Tarea | Depende de | h |
|---|---|---|---|
| T1 | Cerrar la spec con las respuestas de T0-7; publicar el contrato (OpenAPI, `api-contract.md`) | T0-7 | 1 |
| T2 | Backend: `app/core/cifrado.py` (AES-GCM) + ajustes + tests | T1 | 1,5 |
| T3 | Backend: servicio y endpoints de conexión (intercambio de `code`, revocación) con Google simulado en tests | T2 | 3 |
| T4 | Front: panel «Google Calendar» en Perfil con GIS `initCodeClient` | T3 | 2 |
| T5 | Backend: sincronización de guardias (ganchos en `guardia_service`, cola en Redis o `BackgroundTasks`, idempotencia) + tests | T3 | 4 |
| T6 | Comprobación manual con una cuenta de prueba real y docs; I4-04 e I4-05 (parte de guardias) → `COMPLETADA` | T4, T5 | 2 |
| T7 | Fase B: ausencias aprobadas | I3-03 (Aymen) | 2 |

Total estimado: unas 15,5 h (I4-04 8 h + I4-05 10 h previstas en el seguimiento).
