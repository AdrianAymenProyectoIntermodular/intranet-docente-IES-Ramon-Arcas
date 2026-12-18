# F4-01 — Service worker, Web Push y bandeja de notificaciones en la PWA (I4-03)

| Campo | Valor |
|---|---|
| Tarea | I4-03 (Fase 4) |
| Responsable | Adrián |
| Estado de la spec | Implementada y verificada (criterios 1–8, 17-12-2026); criterio 9 pendiente de I4-08 |
| Requisitos de origen | memoria §5 (notificaciones push y email), `docs/architecture.md` (service worker pendiente, Fase 4), contrato de notificaciones ya publicado (`openapi/openapi.yaml`, tag `Notificaciones`) |
| Depende de | Backend de notificaciones y envío Web Push: **I4-01 (Aymen)**. Esta spec fija el contrato que I4-01 debe cumplir (§5.3); no implementa nada del backend |

## 1. Problema

La PWA es instalable (manifest e iconos) pero no tiene service worker: no funciona sin conexión, no puede recibir Web Push y la entrada «Notificaciones» del menú es un módulo «en desarrollo». El contrato de la API (bandeja y suscripciones) existe desde la Fase 1, pero nadie lo consume.

## 2. Objetivo

1. Service worker propio que sirve la aplicación sin conexión (sin cachear datos de la API) y muestra las notificaciones push.
2. En **Mi perfil**, activar o desactivar los avisos push **en este dispositivo**.
3. Página **/notificaciones** (bandeja) con filtro, paginación y marcar leída/no leída, y contador de no leídas en el menú.

## 3. Requisitos funcionales

- **RF-1** `frontend/public/sw.js` (JavaScript plano, sin dependencias ni build propio) se registra en el arranque (`src/main.tsx`) si `'serviceWorker' in navigator`, con `scope: '/'`, **solo en el build de producción** (`import.meta.env.PROD`; se prueba con `npm run build && npm run preview`). Cambio del 18-12-2026: registrado también en desarrollo, el SW guardaba el `index.html` de Vite (que carga `/@vite/client` y `/src/main.tsx`) y, con el servidor de desarrollo parado, al recargar devolvía ese `index.html` y la página quedaba en blanco en vez de mostrar el error de conexión.
- **RF-1b** En desarrollo, al arrancar, la PWA da de baja cualquier service worker registrado en su origen y borra las cachés `intranet-shell-*`, para que un SW de una sesión anterior no siga sirviendo páginas. En desarrollo los avisos push no están disponibles: el panel de Perfil lo indica («Los avisos push solo funcionan con la versión compilada…») y no registra el SW.
- **RF-2** Caché (`CACHE = 'intranet-shell-v3'`; al activar se borran las cachés con otro nombre):
  - navegaciones (`request.mode === 'navigate'`): red primero; si falla, `index.html` en caché;
  - mismo origen y ruta `/assets/*`, `/icons/*`, `/manifest.webmanifest`: caché primero (los assets de Vite llevan hash);
  - las búsquedas en caché usan `ignoreVary: true` (el servidor puede enviar `Vary: Origin` y Vite pide CSS/JS con `crossorigin`; sin ello el respaldo sin conexión fallaba; corregido el 17-12-2026 tras la comprobación manual);
  - **cualquier otra petición** (en particular la API, otro origen, o con cabecera `Authorization`) no pasa por la caché: el SW no llama a `respondWith`.
  - en `install` se precachea `/`, `/index.html`, `/manifest.webmanifest`, iconos y logos (`/sol.png`, `/logoIES3.png`), y, best effort, los `/assets/*` que referencia `index.html`; `skipWaiting()` y `clients.claim()`.
- **RF-3** Evento `push`: el cuerpo es el JSON de §5.3. Se muestra `showNotification(titulo, { body: mensaje, icon: '/icons/icon-192.png', badge: '/icons/icon-192.png', tag: id, data: { url } })`. Si el cuerpo no es JSON válido o le falta `titulo`, se muestra «Intranet docente» / «Tienes una notificación nueva» con `url: '/notificaciones'` (el navegador exige mostrar algo con `userVisibleOnly`).
- **RF-4** Evento `notificationclick`: cierra la notificación; la URL de destino solo se acepta si es una ruta relativa que empieza por `/` y no por `//`; si no, `/notificaciones`. Si hay una ventana de la PWA abierta, se enfoca y navega; si no, `clients.openWindow`. Además envía `postMessage({ tipo: 'notificacion-recibida' })` a las ventanas en el evento `push` para que refresquen el contador.
- **RF-5** Perfil → panel «Avisos en este dispositivo» con estados: `no-soportado` (sin `serviceWorker`, `PushManager` o `Notification`, o sin clave VAPID configurada), `bloqueado` (`Notification.permission === 'denied'`, con instrucción de cómo desbloquear en el navegador), `inactivo` y `activo`. Botón «Activar avisos» / «Desactivar avisos».
  - Activar: `Notification.requestPermission()` → `registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey })` → `POST /api/v1/notificaciones/suscripciones` con `{ endpoint, keys: { p256dh, auth }, dispositivo }`. Se guarda el `id` devuelto en `localStorage['intranet.push.suscripcion_id']` (no es un secreto). Junto a él se guarda el usuario propietario en `localStorage['intranet.push.suscripcion_usuario']`; al iniciar sesión, `limpiarSuscripcionAjena(usuarioId)` anula la suscripción del navegador si pertenece a otro usuario (equipo compartido). Si el navegador conserva una suscripción con otra clave VAPID, se anula y se vuelve a suscribir.
  - Desactivar: `DELETE /api/v1/notificaciones/suscripciones/{id}` (404 se trata como ya borrada) y `subscription.unsubscribe()`; se borra la clave de `localStorage`.
  - `dispositivo`: etiqueta corta «<navegador> en <sistema>» derivada de `navigator.userAgent` (máx. 100 caracteres; nunca el user agent completo).
- **RF-6** Al **cerrar sesión**, antes de llamar a `/auth/logout`, se desactiva la suscripción del dispositivo (mejor esfuerzo: un fallo no impide el logout). Así un equipo compartido no recibe avisos del usuario anterior.
- **RF-7** Clave pública VAPID: variable de entorno de build `VITE_VAPID_PUBLIC_KEY` (base64url). Se documenta en `frontend/.env.example`. Sin clave → estado `no-soportado` con el texto «Los avisos push no están configurados en este servidor».
- **RF-8** Página `/notificaciones` (sustituye al módulo «en desarrollo»; `disponible: true` en `navigation.ts`): pestañas «No leídas» (por defecto, `leida=false`) y «Todas»; 20 por página con «Anterior/Siguiente»; cada elemento muestra título, mensaje, fecha relativa y estado; botón «Marcar como leída/no leída» (`PATCH {leida}`); al abrir un elemento con destino (§5.2) se marca leída y se navega. Botón «Marcar todas como leídas» **no** se incluye (no está en el contrato).
- **RF-9** Contador de no leídas en el icono de Notificaciones del `Sidebar` y del `MobileNav`: `GET /notificaciones?leida=false&limit=1` → `no_leidas`. Se refresca al montar, al volver la pestaña visible, cada 60 s mientras está visible y al recibir el mensaje del SW. `0` → sin insignia; `> 99` → «99+». Texto accesible «N notificaciones sin leer».
- **RF-10** Mientras I4-01 no exista, `GET /notificaciones` responde 404/405: la bandeja muestra «La bandeja se activará cuando el servidor de notificaciones esté disponible» (estado vacío, no error rojo) y el contador no se muestra. Igual con `POST /suscripciones` → mensaje en el panel del perfil y la suscripción del navegador se deshace.

## 4. Requisitos no funcionales

- **RNF-1** Sin dependencias nuevas (ni `vite-plugin-pwa` ni Workbox): stack fijo de `AGENTS.md`.
- **RNF-2** El JWT sigue solo en memoria; el SW nunca ve ni guarda tokens ni respuestas de la API.
- **RNF-3** Accesibilidad: el contador es texto accesible; los botones del perfil indican su estado con texto, no solo color; foco visible.
- **RNF-4** Funciona en `http://localhost` (contexto seguro) y en producción solo bajo HTTPS.

## 5. Contratos

### 5.1 API (ya publicada; sin cambios)

`GET /api/v1/notificaciones?leida=&page=&limit=` → `NotificacionPaginated` · `PATCH /api/v1/notificaciones/{id}` `{leida}` → `Notificacion` · `POST /api/v1/notificaciones/suscripciones` → `SuscripcionPush` (201 o 200) · `DELETE /api/v1/notificaciones/suscripciones/{id}` → 204.

### 5.2 Destino de cada notificación (front)

| `recurso_tipo` | Ruta |
|---|---|
| `anuncio` | `/anuncios` |
| `guardia` | `/guardias` |
| `horario` | `/horario` |
| `ticket` | `/solicitudes` |
| otro o `null` | sin navegación |

### 5.3 Payload del push (contrato con I4-01, Aymen)

El backend cifra y envía (VAPID) un JSON UTF-8 de máx. 3 KB:

```json
{ "id": "<id de la notificación>", "tipo": "guardia_asignada", "titulo": "…", "mensaje": "…", "url": "/guardias" }
```

`url` se calcula con la tabla de §5.2 y siempre es una ruta relativa. Sin datos personales de terceros en `mensaje` (el aviso puede verse en la pantalla bloqueada). Este bloque se añade a `docs/api-contract.md` §Notificaciones.

## 6. Casos límite

| Caso | Comportamiento |
|---|---|
| Navegador sin Push (Safari iOS fuera de la PWA instalada, Firefox privado) | `no-soportado`, sin botón |
| Permiso denegado | `bloqueado`, texto de ayuda; no se vuelve a pedir |
| `pushManager.subscribe()` falla (servicio push del navegador desactivado o inalcanzable, p. ej. Brave con «Usar los servicios de Google para la mensajería push» desactivado) | Toast en castellano «Este navegador no ha podido activar los avisos push. Comprueba que el servicio de notificaciones push del navegador está habilitado.»; nunca el mensaje técnico del navegador; estado `inactivo` (añadido el 17-12-2026 tras la comprobación manual) |
| `localStorage` sin `id` pero el navegador tiene suscripción (otro login, borrado de datos) | Activar reenvía el `POST` con la misma suscripción (el backend responde 200 con el `id`); desactivar sin `id` solo hace `unsubscribe()` |
| Dos usuarios en el mismo navegador | RF-6 borra la suscripción al cerrar sesión |
| `push` con JSON inválido o `url` externa (`https://…`, `//evil`) | RF-3 / RF-4: texto genérico y `/notificaciones` |
| Nueva versión del front desplegada | `CACHE` se sube **a mano** cuando cambian `sw.js`, iconos, logos o el manifest; las navegaciones van a red primero y cada navegación con red refresca `/index.html` en la caché, así que el HTML nuevo llega en la siguiente carga y el respaldo sin conexión no queda obsoleto |
| Sin conexión y sin caché previa | el navegador muestra su error normal (no hay página offline propia) |

## 7. Seguridad

- El SW no cachea nada fuera de RF-2 y nunca peticiones con `Authorization`.
- `notificationclick` no abre URLs externas (RF-4).
- Las claves `p256dh`/`auth` solo viajan en el `POST` y el contrato garantiza que no se devuelven.
- El `id` de suscripción en `localStorage` no permite nada sin JWT (DELETE exige ser el dueño).

## 8. Criterios de aceptación

1. `npm run build` genera `dist/sw.js`; en Chrome DevTools → Application, el SW está activo con scope `/`.
2. Con la app cargada una vez, en modo sin conexión al recargar `/guardias` se ve el shell de la app (los datos muestran su error de red).
3. En la pestaña Network, ninguna respuesta de `:8000/api/v1/*` aparece servida «from ServiceWorker».
4. DevTools → Application → Push con `{"id":"x","titulo":"Prueba","mensaje":"Hola","url":"/guardias"}` muestra la notificación y al pulsarla abre `/guardias`; con `"url":"https://example.com"` abre `/notificaciones`.
5. Perfil: los estados `no-soportado` (sin clave VAPID), `bloqueado` e `inactivo` se ven según el navegador/permisos; activar hace el `POST` y, mientras I4-01 no exista, muestra el mensaje de RF-10 y deshace la suscripción del navegador (`getSubscription()` → `null`, `localStorage` sin `id`).
6. Cerrar sesión con una suscripción en el navegador y un `id` guardado hace el `DELETE` (404 tratado como borrada) **antes** de `/auth/logout` y deja `pushManager.getSubscription()` en `null` y `localStorage` limpio; al iniciar sesión, una suscripción guardada a nombre de otro usuario se anula (`limpiarSuscripcionAjena`).
7. `/notificaciones` aparece como disponible en el menú y muestra el estado de RF-10 contra el backend actual.
8. `npm run lint` 0 errores y `npm run build` OK.
9. Cuando I4-01 esté integrada (I4-08): estado `activo` real (el `POST` devuelve `201`/`200` y se guarda el `id`), «Desactivar avisos» con `DELETE` → `204`, cierre de sesión con suscripción registrada en el servidor, una guardia asignada genera push y entrada en la bandeja, y el contador baja al marcarla leída.

> **Cambio del 17-12-2026 (aprobado por Adrián):** la parte de los criterios 5 y 6 que exige un backend de notificaciones operativo (estado `activo` real y `DELETE` con `204`) pasa al criterio 9 (I4-08), porque sin I4-01 no puede comprobarse sin simular el servidor.

### 8.1 Verificación (17-12-2026)

Build de producción (`vite preview` en `localhost:5173`) contra el backend real en Docker, en Brave 159 (Chromium) con la mensajería push de Google activada; clave VAPID **de prueba** solo en `frontend/.env` local durante la prueba (privada descartada, `.env` restaurado después).

| Criterio | Resultado |
|---|---|
| 1 | OK: SW `activated`, scope `http://localhost:5173/`, controla la página; caché solo con el shell |
| 2 | OK: con el servidor del front parado, `/guardias` carga shell, CSS y JS desde la caché (tras corregir `ignoreVary`, ver RF-2) |
| 3 | OK: ninguna entrada de `:8000` ni `/api/` en Cache Storage; las peticiones a la API llegan al servidor (200/404 reales) |
| 4 | OK (Adrián, DevTools → Push): `/guardias` abre `/guardias`; `https://example.com` y `//evil.example` abren `/notificaciones`; payload no JSON → texto genérico. Además, `destinoSeguro`/`leerPayload` comprobadas en Node sobre `dist/sw.js` con 21 casos (`//`, `/\`, tabulador, `javascript:`, `/../..//`, JSON inválido) |
| 5 | OK: `no-soportado` («no están configurados»), `bloqueado`, `inactivo`; activar → `POST` 404 → mensaje RF-10 y `getSubscription()` `null`. Si el servicio push del navegador falla, toast en castellano (§6) |
| 6 | OK: `DELETE …/prueba-id-inexistente` 404 antes de `POST /auth/logout` 200 (logs del backend); `getSubscription()` `null`; suscripción marcada de otro usuario anulada al recargar con sesión |
| 7 | OK: menú «Notificaciones» disponible; «Bandeja no disponible todavía» sin error rojo; sin insignia; sin errores de consola salvo el 404 de red |
| 8 | OK: `lint` 0 errores (4 avisos previos), `build` OK |
| 9 | Pendiente de I4-08 (con I4-01 de Aymen) |

## 9. Pruebas

- No hay tests automáticos de front (Vitest es M-4, de Aymen). La lógica pura va en módulos separados para poder probarla después: `src/lib/push.ts` (`urlBase64ToUint8Array`, `etiquetaDispositivo`), `src/lib/notificaciones.ts` (`rutaDeNotificacion`, `textoContador`), y `public/sw.js` con `destinoSeguro(url)` y `leerPayload(texto)` puros.
- Comprobación manual guiada por §8 (pasos 1–7) en Chrome escritorio y Chrome Android (o emulación).
- Backend: sin cambios; la suite `pytest` debe seguir en verde.

## 10. Diseño técnico

| Archivo | Cambio |
|---|---|
| `frontend/public/sw.js` | Nuevo: RF-2…RF-4 |
| `frontend/src/lib/pwa.ts` | Nuevo: `registrarServiceWorker(): Promise<ServiceWorkerRegistration \| null>` |
| `frontend/src/lib/pwa.ts` (18-12-2026) | `swHabilitado()` (solo producción), `registrarServiceWorker()` devuelve `null` en desarrollo, `desactivarServiceWorkerDesarrollo()` (RF-1b) |
| `frontend/src/main.tsx` | Llama a `registrarServiceWorker()` |
| `frontend/src/lib/push.ts` | Nuevo: helpers puros + `estadoPush()`, `activarPush()`, `desactivarPush()` |
| `frontend/src/services/notificaciones.ts` | Nuevo: `fetchNotificaciones`, `patchNotificacion`, `crearSuscripcion`, `borrarSuscripcion` |
| `frontend/src/services/types.ts` | Tipos `Notificacion`, `NotificacionPaginated`, `SuscripcionPush` según OpenAPI |
| `frontend/src/lib/notificaciones.ts` | Nuevo: `rutaDeNotificacion`, `textoContador` |
| `frontend/src/hooks/useNoLeidas.ts` | Nuevo: RF-9 |
| `frontend/src/pages/NotificacionesPage.tsx` | Nuevo: RF-8, RF-10 |
| `frontend/src/pages/PerfilPage.tsx` | Panel «Avisos en este dispositivo» (componente `AvisosPushPanel`) |
| `frontend/src/auth/AuthProvider.tsx` | RF-6 en `logout` |
| `frontend/src/lib/navigation.ts`, `App.tsx`, `Sidebar.tsx`, `MobileNav.tsx` | Ruta y contador |
| `frontend/.env.example`, `docs/architecture.md`, `docs/api-contract.md` (§5.3), README | Documentación |

Orden: SW y registro → servicios y tipos → perfil y logout → bandeja → contador → docs.

## 11. Pendiente de decisión

- **PD-F4-1** ¿Se expone la clave VAPID pública por API (`GET /notificaciones/vapid`) en lugar de variable de build? Decidir con Aymen en I4-01; esta spec usa la variable de build y no bloquea.
- **PD-F4-2** `POST /suscripciones` con un `endpoint` ya registrado a nombre de otro usuario: propuesta de reasignarlo al usuario autenticado ([api-contract](../api-contract.md) §Notificaciones). Decidir con Aymen en I4-01.
