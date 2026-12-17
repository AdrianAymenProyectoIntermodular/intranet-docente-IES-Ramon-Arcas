# F4-02 — OAuth completo y sincronización con Google Calendar (I4-04, I4-05)

| Campo | Valor |
|---|---|
| Tareas | I4-04 (OAuth completo) · I4-05 (Google Calendar) |
| Responsable | Adrián |
| Estado de la spec | **Aprobada** por Adrián el 17-12-2026 (decisiones Q1–Q14 de §3). Fase A (guardias) **implementada y verificada** con cuenta real (§11.1); fase B (ausencias) depende de I3-03 (Aymen) |
| Requisitos de origen | memoria §5.9.2 (OAuth de Google sin restricción de dominio), §7 «Servicios externos» (Google Calendar: sincronización), §5.14 Fase 4 («OAuth completo; integración con Google Calendar»), §5.9.3 (RGPD) |
| Depende de | I3-08 (guardias, hecho) · I3-03 (ausencias, **Aymen**) solo para la fase B · configuración de Google Cloud por Adrián (§10) para la comprobación manual |

## 1. Problema

Hoy el login usa **solo autenticación**: el front obtiene un `id_token` de Google Identity Services (GIS) y el backend lo verifica (`auth_service.verify_google_id_token`), crea o enlaza el usuario por `google_sub` y emite el JWT propio. La intranet no tiene **autorización delegada**: no puede actuar en Google en nombre del docente y no puede escribir en su calendario. La memoria pide «OAuth completo» y «sincronización con Google Calendar» en la Fase 4.

## 2. Objetivo

1. El login no cambia.
2. Conexión **voluntaria y por usuario** con Google Calendar mediante autorización delegada (flujo de código con acceso *offline*), pedida solo cuando el docente pulsa «Conectar Google Calendar» en su perfil.
3. La intranet crea en la cuenta del docente un calendario secundario propio, **«Intranet IES Ramón Arcas»**, y mantiene en él sus **guardias** (fase A) y, cuando exista I3-03, sus **ausencias aprobadas** (fase B).
4. Sincronización en un solo sentido (intranet → Google), tolerante a fallos, idempotente y sin duplicados.
5. Desconexión en cualquier momento: se detiene la sincronización, se revoca el permiso y se borran las credenciales.

## 3. Decisiones (respuestas de Adrián a T0-7, 17-12-2026)

| # | Tema | Decisión |
|---|---|---|
| Q1 | «OAuth completo» | Login actual con `id_token` sin cambios + flujo **independiente** de autorización para Calendar: flujo de código con `access_type=offline`, `include_granted_scopes=true` y validación de `state` (CSRF). Google no siempre devuelve `refresh_token` en autorizaciones posteriores: si ya hay uno guardado, **nunca se sobrescribe con un valor vacío** |
| Q2 | Permisos | Solo `https://www.googleapis.com/auth/calendar.app.created` (crear calendarios secundarios y gestionar eventos solo en ellos), más `openid` para identificar la cuenta. Nunca `calendar.events` ni lectura del calendario personal |
| Q3 | Dominio | Sin restricción (memoria §5.9.2): pantalla de consentimiento de tipo **externo** |
| Q4 | Datos guardados | `refresh_token` cifrado + `key_version`, ámbitos concedidos, `google_sub` de la cuenta conectada, fecha de conexión, `calendario_id` y la relación guardia/ausencia ↔ id de evento. No se guarda el `access_token` (solo en memoria del proceso) ni la foto |
| Q5 | Información y consentimiento | Tres cosas separadas: (a) **pantalla informativa propia** en Perfil (qué se trata, para qué, responsable, conservación, derechos, cómo desconectar) que el docente debe leer y aceptar antes de continuar; (b) **autorización OAuth** en la ventana de Google; (c) **base jurídica**: la determina el centro como responsable del tratamiento, con su delegado de protección de datos → **PENDIENTE DE DECISIÓN del centro**; la pantalla no afirma ninguna base jurídica concreta |
| Q6 | Cifrado | AES-256-GCM (`cryptography`, declarada como dependencia **directa**), nonce aleatorio de 12 bytes por cifrado, se guarda texto cifrado + etiqueta (el `AESGCM` de `cryptography` la concatena) + nonce + `key_version`; dato asociado (AAD) = `usuario_id`, para que un token cifrado no pueda moverse a otro usuario |
| Q7 | Rotación | **Planificada:** se añade la clave nueva al anillo, se cambia la versión activa y un script vuelve a cifrar los tokens sin desconectar a nadie. **Pérdida o compromiso:** se retira la clave del anillo; las conexiones cifradas con ella pasan a `error` y cada docente vuelve a conectar. `GOOGLE_TOKEN_KEYS` (cifrado) y `GOOGLE_CALENDAR_CLIENT_SECRET` (OAuth) son secretos distintos con ciclos de vida distintos |
| Q8 | Revocación | Al desconectar: 1) se detiene la sincronización; 2) se intenta revocar en Google; 3) se borran las credenciales locales y se audita; 4) si la revocación falla por red o 5xx, el token cifrado pasa a una cola de revocaciones pendientes que se reintenta; 5) se **conservan** el calendario y los eventos ya creados. Igual cuando un administrador desactiva al usuario. Para que revocar Calendar no afecte al login, Calendar usa **su propio proyecto OAuth** de Google Cloud (cliente distinto del de login) |
| Q9 | Qué se sincroniza | Fase A: guardias que **cubre** el docente (crear al asignarle, mover al cambiar quién cubre, borrar de quien deja de cubrirla). Fase B: ausencias aprobadas (con I3-03). Horario lectivo: no. La intranet es la fuente de verdad; cola de pendientes (*outbox*) con reintentos e ids de evento persistentes |
| Q10 | Sentido | Solo intranet → Google. Lo editado en Google no vuelve a la intranet; si el docente borra un evento, se vuelve a crear en la siguiente sincronización de esa guardia |
| Q11 | Contenido del evento | Título «Guardia · <franja>», hora de la franja en `Europe/Madrid` (con cambio de hora), lugar = aula y enlace a `/guardias`. **Sin** alumnado ni nombre del docente ausente. `visibility: private` |
| Q12 | Obligatoriedad | Voluntaria. La intranet funciona igual sin conectar Calendar |
| Q13 | Entornos de Google | Dos proyectos OAuth separados: **desarrollo** (en *Testing*, usuarios de prueba; las autorizaciones caducan a los 7 días) y **producción** (publicación y verificación según la clasificación del ámbito, a comprobar en Google Cloud Console antes de la puesta en producción, en I4-06) |
| Q14 | Fallos de sincronización | La intranet siempre manda; los errores temporales de Google (red, 429, 5xx) nunca impiden guardar guardias o ausencias; los pendientes se reintentan con espera creciente; sin duplicados; los errores permanentes de autorización (`invalid_grant`, clave no disponible) dejan la conexión en `error` y paran su sincronización; los fallos se registran (log y, al agotar reintentos, auditoría) para diagnóstico |

## 4. Requisitos funcionales

- **RF-1 Estado.** `GET /integraciones/google-calendar` devuelve el estado del usuario autenticado: `no-configurado` (faltan `GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET` o `GOOGLE_TOKEN_KEYS`), `desconectado`, `conectado` (con `conectado_en`, `email` de la cuenta de Google y `calendario_nombre`) o `error` (con `motivo`: `autorizacion-revocada` o `credenciales-no-disponibles`).
- **RF-2 Inicio de la autorización.** `POST /integraciones/google-calendar/autorizacion` (requiere `informacion_aceptada: true` y la versión del texto informativo) devuelve `{ client_id, ambitos, state }`. El `state` son 32 bytes aleatorios en base64url, se guarda en Redis `gcal:state:<state>` → `usuario_id` con TTL de 10 min y es de **un solo uso**.
- **RF-3 Conexión.** El front abre `google.accounts.oauth2.initCodeClient({ client_id, scope: 'openid email <calendar.app.created>', ux_mode: 'popup', state, include_granted_scopes: true, select_account: true })` (GIS ya cargado para el login). El código devuelto se envía a `POST /integraciones/google-calendar` `{ code, state }`. El backend:
  1. consume el `state` (`GETDEL`); si no existe o es de otro usuario → `400`;
  2. intercambia el código en `https://oauth2.googleapis.com/token` (`redirect_uri=postmessage`, `access_type=offline` va implícito en el flujo de código de GIS; se envían `client_id` y `client_secret` de Calendar);
  3. verifica el `id_token` devuelto con el `client_id` de Calendar y que su `sub` coincide con el `google_sub` del usuario autenticado → si no, `422` «Conecta la misma cuenta de Google con la que entras en la intranet»;
  4. comprueba que los ámbitos concedidos incluyen `calendar.app.created` → si no, `422`;
  5. si Google no devuelve `refresh_token` → `422` pidiendo volver a conectar (el front reintenta con `prompt=consent`). Nunca se sobrescribe un token guardado con un valor vacío: con una conexión `conectado` el `POST` ya responde `409`, y una conexión en `error` tiene un token que ya no sirve, así que no hay token que conservar;
  6. crea el calendario «Intranet IES Ramón Arcas» (`timeZone: Europe/Madrid`) si no existe ya uno válido;
  7. guarda la conexión cifrada (RF-12), audita `google.calendar.conectar` (con `version_informacion`) y **encola todas las guardias futuras** (desde hoy) que cubre el usuario.
  Respuesta: el estado de RF-1. `409` si ya está conectado y operativo.
- **RF-4 Desconexión.** `DELETE /integraciones/google-calendar` → `204`: borra la conexión (con ello se detiene su sincronización: la reconciliación ignora a los usuarios sin conexión; los pendientes, que son por guardia, no se borran porque pueden incluir cambios de otros usuarios), intenta `POST https://oauth2.googleapis.com/revoke`; si falla por red/5xx, guarda el token cifrado en `google_revocaciones_pendientes`; audita `google.calendar.desconectar`. No borra el calendario ni los eventos. Sin conexión → `204` igualmente (idempotente).
- **RF-5 Desactivación por un administrador.** Cuando `PATCH /usuarios/{id}` deja al usuario `inactivo`, se aplica RF-4 (mejor esfuerzo: un fallo no impide desactivar).
- **RF-6 Disparadores de sincronización (fase A).** Tras `guardia_service.asignar` (cada guardia que pasa a `asignada`) y tras `guardia_service.patch` cuando cambia `cubre_id`, se encola la guardia. Encolar nunca lanza: un fallo al encolar se registra y la operación de la intranet continúa.
- **RF-7 Cola de pendientes (*outbox*).** Colección `calendar_pendientes`, un documento por guardia (`guardia_id` único: encolar dos veces la misma guardia no duplica, solo adelanta `proximo_intento`). Campos: `guardia_id`, `intentos`, `proximo_intento`, `bloqueado_hasta`, `ultimo_error`, `creado_en` y `cambios` (contador que se incrementa en cada encolado: si la guardia se vuelve a encolar mientras se procesa, el pendiente no se borra al terminar y se vuelve a procesar).
- **RF-8 Reconciliación idempotente.** Procesar una guardia calcula el **estado deseado** a partir de la guardia actual: el usuario que la cubre, si tiene conexión `conectado`, debe tener su evento; cualquier otro usuario que figure en `guardias.calendar_eventos` debe dejar de tenerlo. Para cada diferencia:
  - **crear/actualizar:** el id del evento es **determinista** (`"g" + sha256(guardia_id + ":" + usuario_id)` en hexadecimal, 32 caracteres, válido en base32hex). Se hace `PUT …/events/{id}` (actualizar, `status: confirmed`); si Google responde `404`, `POST …/events` con ese `id`; si responde `409` (existe, p. ej. cancelado), `PUT`. Así un reintento nunca duplica;
  - **borrar:** `DELETE …/events/{id}`; `404`/`410` se consideran ya borrados;
  - se actualiza `guardias.calendar_eventos.<usuario_id>` (o se quita).
  Si el calendario ya no existe (`404` en el calendario), se recrea, se guarda el nuevo `calendario_id` y se repite.
- **RF-9 Trabajador.** Tarea asíncrona en el `lifespan` de FastAPI (activable con `CALENDAR_SYNC_ACTIVO`, desactivada en tests) que cada `CALENDAR_SYNC_INTERVALO_S` (por defecto 30 s) reclama pendientes vencidos con `find_one_and_update` (`bloqueado_hasta` = ahora + 120 s, para varios procesos) y los procesa (RF-8), y reintenta revocaciones pendientes (RF-4). Los tests llaman directamente a `procesar_pendientes()`.
- **RF-10 Reintentos (Q14).** Error temporal (red, `429`, `5xx`): `intentos += 1`, espera `min(2^intentos × 30 s, 6 h)`; al llegar a `CALENDAR_SYNC_MAX_INTENTOS` (por defecto 8) se deja de reintentar, se registra en log y se audita `google.calendar.sincronizacion_fallida` (sin datos personales en el detalle salvo ids). Éxito → se borra el pendiente.
- **RF-11 Errores permanentes.** `invalid_grant` al renovar el `access_token` → conexión `error`/`autorizacion-revocada`; versión de clave ausente o descifrado fallido → `error`/`credenciales-no-disponibles`. En ambos casos se paran sus sincronizaciones (los pendientes de guardias de ese usuario se resuelven quitando solo sus cambios) y el panel invita a reconectar. Reconectar desde `error` está permitido (RF-3 sustituye la conexión).
- **RF-12 Cifrado (Q6, Q7).** `app/core/cifrado.py`: `cifrar(texto, aad) -> (cifrado_b64, nonce_b64, key_version)` y `descifrar(cifrado_b64, nonce_b64, key_version, aad) -> texto`. Anillo de claves `GOOGLE_TOKEN_KEYS` = JSON `{"<versión>": "<32 bytes en base64>"}` y versión activa `GOOGLE_TOKEN_KEY_VERSION`. Clave de longitud distinta de 32 bytes → error de configuración al arrancar. Script `backend/scripts/rotar_clave_google.py` que vuelve a cifrar todas las conexiones y revocaciones pendientes con la versión activa (idempotente).
- **RF-13 Evento (Q11).** `summary`: «Guardia · <id de la franja>» (las franjas no tienen nombre propio; si la franja ya no existe no se crea el evento); `start`/`end`: `{ dateTime: "<fecha>T<inicio>:00", timeZone: "Europe/Madrid" }`; `location`: aula si existe; `description`: «Guardia asignada en la intranet. Detalles: <FRONTEND_URL>/guardias»; `visibility: private`; `transparency: opaque`; sin asistentes. Ningún nombre de persona ni dato de alumnado.
- **RF-14 Panel en Perfil.** «Google Calendar» con los estados de RF-1:
  - `no-configurado`: «La sincronización con Google Calendar no está configurada en este servidor», sin botón.
  - `desconectado`: botón «Conectar Google Calendar» que muestra antes la información de §6 con la casilla «He leído la información sobre el tratamiento de mis datos»; sin marcarla no se puede continuar.
  - `conectado`: cuenta y fecha, texto «Tus guardias se añaden al calendario “Intranet IES Ramón Arcas”» y botón «Desconectar».
  - `error`: motivo en castellano y botones «Volver a conectar» y «Desconectar».
  Errores de la ventana de Google (cerrada por el usuario, permiso denegado) → toast en castellano, sin cambiar el estado.
  El `state` (RF-2) se pide al marcar la casilla y «Continuar con Google» está deshabilitado hasta tenerlo: la ventana de Google se abre **directamente desde el clic** (sin esperar a la red), porque los navegadores bloquean las ventanas emergentes abiertas sin activación del usuario. Tras cada intento se pide un `state` nuevo. Si el backend responde que falta el `refresh_token`, el siguiente clic fuerza `prompt: 'consent'` (añadido el 17-12-2026 tras la comprobación en el navegador).
- **RF-15 Exportación RGPD.** La exportación de «Descargar mis datos» incluye solo `{ google_calendar: { conectado: true|false, conectado_en } }`, nunca el token.
- **RF-16 Fase B (ausencias, con I3-03).** Mismo mecanismo con `recurso: ausencia`; se especificará al integrar I3-03 (fuera de esta entrega). «Aprobadas» = ausencias y comisiones no `anulada`; el punto de enganche es `ausencia_service._tras_cambio` ([F3-05](F3-05-ausencias-comisiones.md) §9.3, G-4).

## 5. Requisitos no funcionales

- **RNF-1** Dependencias: `cryptography` pasa a dependencia directa (ya instalada por `google-auth`); llamadas HTTP con `httpx` (ya en el stack), con `AsyncClient` inyectable para tests (`httpx.MockTransport`). En el front, GIS ya cargado. Nada más.
- **RNF-2** El `refresh_token` y el `access_token` nunca aparecen en respuestas, logs, auditoría ni exportación. El `access_token` vive en una caché en memoria del proceso hasta 60 s antes de su caducidad.
- **RNF-3** Ningún fallo de Google afecta a las operaciones de guardias (Q14).
- **RNF-4** Tests sin llamadas reales a Google.

## 6. Texto informativo (Q5)

Versión `2026-12-17`. Se muestra en Perfil antes de abrir la ventana de Google:

> **Sincronizar tus guardias con Google Calendar**
> - **Qué hace:** la intranet crea en tu cuenta de Google un calendario llamado «Intranet IES Ramón Arcas» y añade en él tus guardias. Solo puede ver y modificar ese calendario, nunca los demás.
> - **Qué datos se usan:** tu cuenta de Google (identificador y correo) y un permiso de acceso que se guarda cifrado. En los eventos solo aparecen la franja, la hora y el aula; nunca datos del alumnado ni de otros docentes.
> - **Responsable:** el IES Ramón Arcas Meca, como responsable de la intranet.
> - **Cuánto tiempo:** el permiso se guarda mientras tengas la sincronización conectada; al desconectar se revoca y se borra. Los eventos ya creados se quedan en tu calendario y puedes borrarlos tú.
> - **Es voluntario:** la intranet funciona igual sin conectarla. Puedes desconectarla cuando quieras desde aquí o desde la configuración de seguridad de tu cuenta de Google.
> - **Tus derechos:** puedes ejercer los derechos de acceso, rectificación y supresión ante la dirección del centro.

La base jurídica y el contacto del delegado de protección de datos se añadirán cuando el centro los determine (**PENDIENTE DE DECISIÓN del centro**).

## 7. Contratos

### 7.1 API (`/api/v1`, tag `Integraciones`)

| Método | Ruta | Cuerpo | Respuesta |
|---|---|---|---|
| GET | `/integraciones/google-calendar` | — | `200 GoogleCalendarEstado` |
| POST | `/integraciones/google-calendar/autorizacion` | `{ informacion_aceptada: true, version_informacion: string }` | `200 { client_id, ambitos: string[], state }` · `409` si no está configurado · `422` sin aceptar la información |
| POST | `/integraciones/google-calendar` | `{ code, state }` | `200 GoogleCalendarEstado` · `400` state inválido · `409` ya conectado · `422` cuenta distinta, ámbito no concedido o sin `refresh_token` · `502` Google no responde |
| DELETE | `/integraciones/google-calendar` | — | `204` |

`GoogleCalendarEstado`: `{ estado: 'no-configurado'|'desconectado'|'conectado'|'error', motivo?: 'autorizacion-revocada'|'credenciales-no-disponibles', email?: string, conectado_en?: datetime, calendario_nombre?: string }`. Todos requieren usuario autenticado (cualquier rol); solo actúan sobre el propio usuario. El `POST` de conexión lleva el rate limit de M-3 (por usuario, `RATE_LIMIT_GCAL=10` en 600 s).

### 7.2 Datos (MongoDB)

- `google_conexiones` (índice único `usuario_id`): `usuario_id`, `google_sub`, `email`, `refresh_token_cifrado`, `nonce`, `key_version`, `ambitos`, `calendario_id`, `estado` (`conectado`|`error`), `motivo`, `conectado_en`, `actualizado_en`.
- `calendar_pendientes` (índice único `guardia_id`; índice `proximo_intento`): RF-7.
- `google_revocaciones_pendientes`: `refresh_token_cifrado`, `nonce`, `key_version`, `aad`, `intentos`, `proximo_intento`.
- `guardias.calendar_eventos`: `{ <usuario_id>: <event_id> }` (opcional; no se expone en la API).

### 7.3 Configuración (backend)

`GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET`, `GOOGLE_TOKEN_KEYS`, `GOOGLE_TOKEN_KEY_VERSION`, `FRONTEND_URL` (por defecto `http://localhost:5173`), `CALENDAR_SYNC_ACTIVO` (por defecto `true`; `false` en tests), `CALENDAR_SYNC_INTERVALO_S` (30), `CALENDAR_SYNC_MAX_INTENTOS` (8), `RATE_LIMIT_GCAL` (10), `RATE_LIMIT_GCAL_VENTANA_S` (600). Documentadas en `backend/.env.example` vacías o con el valor por defecto.

### 7.4 Auditoría

`google.calendar.conectar` (detalle: `version_informacion`, ámbitos), `google.calendar.desconectar` (detalle: `origen`: `usuario`|`admin`, `revocacion`: `ok`|`pendiente`), `google.calendar.sincronizacion_fallida` (detalle: `guardia_id`, `codigo`). Etiquetas en el front (`labels.ts`).

## 8. Casos límite y errores

| Caso | Comportamiento |
|---|---|
| Ventana de Google cerrada o permiso denegado | Toast «No se ha completado la conexión con Google Calendar»; estado sin cambios |
| `state` caducado, reutilizado o de otro usuario | `400` «La autorización ha caducado; vuelve a intentarlo» |
| Cuenta de Google distinta de la del login | `422`, no se guarda nada; se intenta revocar el token recién obtenido |
| Ámbito de calendario desmarcado en la ventana de Google | `422` «Hace falta el permiso de calendario para sincronizar» y se revoca el token obtenido |
| Google no devuelve `refresh_token` y no hay uno guardado | `422` «Vuelve a conectar y acepta los permisos»; el front reintenta con `prompt: 'consent'` |
| El docente borra el evento en Google | Se recrea en la siguiente sincronización de esa guardia (Q10) |
| El docente borra el calendario «Intranet IES Ramón Arcas» | Se recrea al sincronizar (RF-8) |
| El docente revoca el acceso desde su cuenta de Google | `invalid_grant` → `error`/`autorizacion-revocada` (RF-11) |
| Google caído durante una asignación | La guardia se asigna; el pendiente se reintenta (RF-10) |
| Cambio de quién cubre de A a B | Se borra el evento de A (si estaba conectado) y se crea el de B |
| Guardia de un día pasado | Se sincroniza igual si se encola (no se encolan pasadas al conectar) |
| Clave de cifrado retirada del anillo | `error`/`credenciales-no-disponibles` (RF-11) |
| Dos procesos del backend | `bloqueado_hasta` evita procesar a la vez el mismo pendiente |

## 9. Seguridad

- CSRF: `state` de un solo uso, ligado al usuario, guardado en el servidor (RF-2); además, el `POST` exige el JWT.
- Mínimo privilegio (Q2); cuenta de Google ligada a la del login (`sub`).
- Secretos solo en variables de entorno; `.env.example` sin valores reales. El `client_secret` nunca llega al front (el `client_id` sí, es público).
- Cifrado autenticado con AAD = `usuario_id`; rotación sin pérdida (Q7).
- Errores de Google no se reenvían tal cual al cliente (mensajes propios en castellano; el detalle va al log).

## 10. Configuración en Google Cloud (Adrián, fuera del código)

1. Crear un proyecto **de desarrollo** propio para Calendar (distinto del de login), habilitar **Google Calendar API**.
2. Pantalla de consentimiento **externa** en modo *Testing*, con los docentes de prueba como usuarios de prueba; ámbitos `openid`, `email`, `calendar.app.created`.
3. Credencial «ID de cliente de OAuth» de tipo **aplicación web** con origen JavaScript autorizado `http://localhost:5173` (el flujo popup de GIS usa `redirect_uri=postmessage`).
4. Copiar `client_id` y `client_secret` a `backend/.env` (`GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET`) y generar `GOOGLE_TOKEN_KEYS` con el comando del `.env.example`.
5. Producción (I4-06): proyecto separado; comprobar la clasificación del ámbito y la verificación necesaria antes de publicar.

## 11. Criterios de aceptación

1. Sin la configuración de §7.3 el panel muestra `no-configurado` sin botones y la API responde `no-configurado`.
2. Sin aceptar la información no se puede iniciar la autorización (`422`).
3. Conectar con la cuenta del login crea el calendario «Intranet IES Ramón Arcas», guarda el token cifrado (no legible en Mongo), audita `google.calendar.conectar` y añade las guardias futuras que cubre el docente.
4. Asignar una guardia a un docente conectado crea un evento privado con la franja, la hora y el aula; cambiar quién cubre lo borra del anterior y lo crea en el nuevo; reintentar la misma operación no crea duplicados.
5. Con Google devolviendo `503`, la guardia se asigna igualmente y el evento aparece en un reintento posterior.
6. Revocar el acceso desde la cuenta de Google deja la conexión en `error` sin afectar a las guardias.
7. Desconectar revoca en Google, borra las credenciales y conserva el calendario; con la revocación fallando por red, queda pendiente y se completa después.
8. La rotación planificada de clave mantiene las conexiones; retirar una clave las pasa a `error`.
9. `pytest` (Google simulado con `httpx.MockTransport`), `lint`, `build` y OpenAPI en verde.
10. Comprobación manual con una cuenta de prueba real (requiere §10).

### 11.1 Verificación (17-12-2026)

Build de producción en `localhost:5173` contra el backend real (Docker), Brave 159, proyecto de Google Cloud `intranet-docente-calendar-dev` (*Testing*, usuarios de prueba) y cuenta real de Adrián.

| Criterio | Resultado |
|---|---|
| 1 | OK en navegador: sin configuración, «no está configurada» y sin botones. Además, una `GOOGLE_TOKEN_KEYS` mal formada impide arrancar el backend con un error claro (validación de RF-12) |
| 2 | OK: «Continuar con Google» deshabilitado hasta marcar la casilla; `422` sin aceptar (test) |
| 3 | OK con cuenta real: conexión `conectado`, solo `openid`, `userinfo.email` y `calendar.app.created`; calendario «Intranet IES Ramón Arcas» creado; token cifrado (no legible), `key_version` 1; auditoría con `version_informacion` |
| 4 | OK con cuenta real: «Asignar guardias del día» → evento el 23-12 09:10–10:05, «Guardia · 2», lugar B1, privado, sin nombres (comprobado por Adrián en Google Calendar); pasar la guardia a otro docente lo borra; devolverla lo recrea con el mismo id, sin duplicado |
| 5 | OK en tests (`503` → reintento sin duplicar) |
| 6 | OK en tests (`invalid_grant` → `error`) |
| 7 | OK con cuenta real: desconectar → revocación aceptada por Google (`revocacion: ok`), credenciales borradas, evento conservado; revocación pendiente y reintento, en tests |
| 8 | OK en tests (rotación con script y clave retirada) |
| 9 | OK: 303 passed, OpenAPI válido, `lint` 0 errores, `build` OK |
| 10 | OK (criterios 3, 4 y 7 con cuenta real) |

Datos de prueba usados (ausencia marcada `prueba_f4_02` y su guardia del 23-12) borrados al terminar.

## 12. Pruebas automáticas (backend)

- `test_cifrado.py`: ida y vuelta; nonce distinto en cada cifrado; AAD distinto → falla; clave de 31 bytes → error; versión ausente → error controlado; rotación (cifrar con v1, activar v2, script → v2, descifra).
- `test_google_calendar_conexion.py`: estados de RF-1; `autorizacion` exige aceptar la información; `state` de un solo uso, caducado y de otro usuario; intercambio de código con `sub` distinto, sin ámbito, sin `refresh_token` (con y sin uno guardado); conexión correcta crea calendario, cifra y audita; `409` si ya conectado; desconexión con revocación OK y con revocación fallida (pendiente y reintento); desactivación por admin; exportación RGPD sin token; rate limit.
- `test_google_calendar_sync.py`: asignar encola; reconciliación crea evento con id determinista y contenido de RF-13 (sin nombres, `private`, `Europe/Madrid`); cambio de quién cubre borra y crea; reintento tras `503` sin duplicar (`409` → `PUT`); `404` del evento → se recrea; calendario borrado → se recrea; `invalid_grant` → `error`; máximo de intentos → auditoría; un fallo al encolar no rompe `asignar`/`patch`; dos reclamaciones simultáneas no procesan dos veces.

## 13. Diseño técnico

| Archivo | Cambio |
|---|---|
| `backend/requirements.txt` | `cryptography>=42` (directa) |
| `backend/app/core/config.py` | Ajustes de §7.3 y validación del anillo de claves |
| `backend/app/core/cifrado.py` | Nuevo: RF-12 |
| `backend/app/services/google_oauth.py` | Nuevo: intercambio de código, verificación de `id_token`, renovación de `access_token` (caché en memoria), revocación; `httpx.AsyncClient` inyectable |
| `backend/app/services/google_calendar_api.py` | Nuevo: crear calendario, `PUT`/`POST`/`DELETE` de eventos con errores tipados (`ErrorTemporal`, `ErrorAutorizacion`, `NoEncontrado`, `Conflicto`) |
| `backend/app/services/google_calendar_service.py` | Nuevo: estado, autorización (`state`), conexión, desconexión, encolar, reconciliación, `procesar_pendientes`, revocaciones pendientes, `ensure_indexes` |
| `backend/app/models/google_calendar.py` | Nuevo: esquemas de §7.1 |
| `backend/app/api/integraciones.py` | Nuevo: router fino de §7.1 |
| `backend/app/main.py` | Router, índices y tarea del trabajador en `lifespan` |
| `backend/app/services/guardia_service.py` | Encolar en `asignar` y `patch` (RF-6) |
| `backend/app/services/usuario_service.py` (o su router) | RF-5 al pasar a `inactivo` |
| Exportación RGPD (servicio existente de «Descargar mis datos») | RF-15 |
| `backend/scripts/rotar_clave_google.py` | Nuevo: RF-12 |
| `backend/tests/conftest.py` | `CALENDAR_SYNC_ACTIVO=false` |
| `backend/tests/test_cifrado.py`, `test_google_calendar_conexion.py`, `test_google_calendar_sync.py` | Nuevos: §12 |
| `backend/.env.example`, `README.md`, `docs/architecture.md`, `docs/api-contract.md`, `openapi/openapi.yaml`, `docs/roles-and-permissions.md` | Contrato y documentación |
| `frontend/src/services/googleCalendar.ts`, `services/types.ts` | Nuevo: cliente de §7.1 |
| `frontend/src/lib/googleCalendar.ts` | Nuevo: apertura del *code client* de GIS (promesa con el `code`) |
| `frontend/src/pages/perfil/GoogleCalendarPanel.tsx`, `PerfilPage.tsx` | Nuevo panel RF-14 con el texto de §6 |
| `frontend/src/vite-env.d.ts` | Tipos de `google.accounts.oauth2` |
| `frontend/src/lib/labels.ts` | Etiquetas de auditoría |

Orden: contrato → cifrado → OAuth/API de Google + conexión → sincronización + disparadores → front → documentación y verificación.

## 14. Pendiente de decisión

- **PD-F4-3** Base jurídica del tratamiento y contacto del DPD (centro). No bloquea: el texto de §6 no afirma una base jurídica.
- **PD-F4-4** Prefijo `/integraciones` para integraciones externas: informar a Aymen por coherencia de la API.
