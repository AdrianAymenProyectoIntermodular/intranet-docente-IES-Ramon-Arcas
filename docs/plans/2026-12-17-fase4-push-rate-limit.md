# Fase 4 (parte de Adrián) — Rate limit, service worker, Web Push y bandeja: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** cerrar M-3 (rate limit en login y subidas) e I4-03 (service worker, avisos push en el dispositivo y bandeja `/notificaciones`), que son las tareas de Adrián sin bloqueos de aquí a la entrega del 22-12-2026, y dejar ordenadas las subfases siguientes.

**Architecture:** M-3 añade `app/core/rate_limit.py` (ventana fija en Redis con `INCR` + `EXPIRE NX`) como dependencia de FastAPI en dos rutas. I4-03 es solo front: un `public/sw.js` escrito a mano (sin Workbox), helpers puros en `src/lib/`, un servicio que consume el contrato de notificaciones ya publicado, un panel en Perfil, la página de bandeja y un contador en la navegación. El backend de notificaciones y el envío Web Push son de Aymen (I4-01); la spec fija el payload que debe enviar.

**Tech Stack:** FastAPI + redis.asyncio + pytest/httpx (Mongo y Redis reales, BD `_test`, Redis índice 1) · React 19 + TypeScript + Vite 8 + react-router 8 + lucide-react, sin dependencias nuevas.

**Spec:** [M-3](../specs/M-3-rate-limit.md) · [F4-01](../specs/F4-01-pwa-push-bandeja.md). Aprobadas por Adrián e implementadas.

**Estado (17-12-2026):** plan **ejecutado**. T1–T6 implementadas y revisadas (PR #16 en `main`); la comprobación manual de I4-03 (F4-01 §8, criterios 1–8) se hizo el 17-12-2026 en la rama `Adrian-fase4-cierre-i4-03`, con dos correcciones (ver F4-01 §8.1 y el seguimiento). El criterio 9 queda para I4-08. Durante la ejecución algunos valores cambiaron respecto a este plan; mandan las specs: límite de login 60/300 s (no 10), fixture del cliente no `autouse`, caché `intranet-shell-v3` con logos y `ignoreVary`.

**Responsable:** Adrián. **Rama:** `Adrian-fase4-pwa-push` (creada desde `main` el 17-12-2026; contiene las specs y este plan). **Sin commits ni push** salvo petición expresa de Adrián: el paso de cierre de cada tarea es la revisión del diff por el orquestador (Opus); la implementación la hacen subagentes Sonnet.

## Global Constraints

- Stack fijo de `AGENTS.md`; ninguna dependencia nueva en backend ni frontend.
- Routers finos; la lógica vive en `app/core/rate_limit.py` y en `src/lib/`.
- Endpoint cambiado → `openapi/openapi.yaml`, `docs/api-contract.md` y tests en el mismo cambio.
- No tocar el backend de notificaciones (`/api/v1/notificaciones*`): es I4-01 de Aymen.
- El JWT sigue solo en memoria; el service worker nunca cachea peticiones a la API ni con `Authorization`.
- Textos de la interfaz en castellano; sin `dangerouslySetInnerHTML`.
- Verificación: `cd backend && .venv/Scripts/python -m pytest -q` (con `docker compose up -d mongo redis`), `cd frontend && npm run lint && npm run build`, `python -c "import yaml; yaml.safe_load(open('openapi/openapi.yaml', encoding='utf-8'))"`.

## Review Focus

1. **URL de destino maliciosa en un push** (`https://…`, `//evil.example`, `javascript:`): `destinoSeguro` debe devolver `/notificaciones`. Comprobación en la Tarea 2 (paso de DevTools → Push con las tres URLs).
2. **Equipo compartido:** tras cerrar sesión no queda suscripción push del usuario anterior. Comprobación en la Tarea 3.
3. **Respuestas de la API servidas desde caché** tras desplegar el SW (datos de otro usuario o caducados). Comprobación en la Tarea 2 (Network: nada de `:8000` «from ServiceWorker»).
4. **Backend de notificaciones aún inexistente:** la bandeja y el perfil no deben mostrar errores rojos ni dejar una suscripción del navegador sin registrar en el servidor. Comprobación en las Tareas 3 y 4.
5. **El rate limit rompe la suite o el login normal:** desactivado por defecto en `conftest.py`; 10 logins seguidos siguen funcionando. Tests en la Tarea 1.

## Orden y paralelismo

```
T1 (M-3, backend) ─────────────────────────────┐
T2 (SW) → T3 (servicios + perfil + logout) → T4 (bandeja) → T5 (contador) → T6 (docs + cierre)
```

T1 no comparte archivos con T2–T5 y puede ir en paralelo.

---

### Task 1: Rate limit en `POST /auth/google` y `POST /tickets/{id}/adjuntos` (M-3)

**Files:**
- Create: `backend/app/core/rate_limit.py`
- Modify: `backend/app/core/config.py`, `backend/app/api/auth.py`, `backend/app/api/tickets.py`, `backend/.env.example`, `backend/tests/conftest.py`, `openapi/openapi.yaml`, `docs/api-contract.md`
- Test: `backend/tests/test_rate_limit.py`

**Interfaces:**
- Produces: `async def consumir(redis: Redis, clave: str, limite: int, ventana_s: int) -> int | None` (devuelve segundos de espera ≥ 1 si se supera el límite, `None` si pasa); `def limitar_por_ip(nombre: str, limite: Callable[[Settings], int], ventana: Callable[[Settings], int])` y `def limitar_por_usuario(...)` con la misma firma → dependencias FastAPI. Ajustes `rate_limit_activo`, `rate_limit_login=60`, `rate_limit_login_ventana_s=300`, `rate_limit_adjuntos=20`, `rate_limit_adjuntos_ventana_s=600`.

- [x] **Step 1: Desactivar el límite por defecto en tests.** En `conftest.py`, `os.environ["RATE_LIMIT_ACTIVO"] = "false"` junto a `MONGODB_DB`.
- [x] **Step 2: Escribir los tests que fallan** en `test_rate_limit.py`. Fixture `client` propio (no `autouse`, ver spec M-3 §6) que hace `monkeypatch.setattr(get_settings(), "rate_limit_activo", True)` y borra `rl:*` en Redis antes y después. Tests (spec M-3 §7):
  - `test_login_peticion_siguiente_al_limite_misma_ip_da_429_con_retry_after` (spec M-3 §7; el límite final es `get_settings().rate_limit_login` = 60): hasta el límite con `id_token` inválido → ninguno 429; el siguiente → `429`, `1 <= int(r.headers["Retry-After"]) <= 300`, `"Demasiadas peticiones" in r.json()["detail"]`.
  - `test_login_otra_ip_no_comparte_contador`: tras agotar con el cliente por defecto, un cliente con `ASGITransport(app=app, client=("203.0.113.9", 1234))` no recibe 429.
  - `test_adjuntos_21_subidas_da_429_y_no_crea_adjunto`: 20 subidas válidas del mismo docente repartidas en tantos tickets propios como exija `adjunto_service.MAX_POR_TICKET` → todas `201`; la 21.ª → `429` y el número total de adjuntos sigue siendo 20.
  - `test_adjuntos_contador_por_usuario`: otro usuario sube tras el 429 del primero → `201`.
  - `test_redis_caido_no_bloquea`: `monkeypatch` de `app.core.rate_limit.consumir` que lanza `redis.exceptions.ConnectionError` → la petición no da 429.
  - `test_desactivado_no_cuenta`: con `rate_limit_activo=False`, 12 logins → ninguno 429 y no existe la clave `rl:auth_google:*`.
- [x] **Step 3: Ejecutar** `.venv/Scripts/python -m pytest tests/test_rate_limit.py -q` → FAIL (módulo inexistente).
- [x] **Step 4: Implementar** `rate_limit.py` (pipeline `INCR` + `EXPIRE clave ventana NX`; si supera, `TTL` con mínimo 1), los ajustes en `Settings`, y añadir las dependencias: `Depends(limitar_por_ip("auth_google", ...))` en `auth_google` y `Depends(limitar_por_usuario("adjuntos", ...))` en la subida, declarada después de la dependencia de usuario y antes del `UploadFile`. IP = `request.client.host` o `"0.0.0.0"`. Error de Redis → `logger.warning` y pasa (RF-5).
- [x] **Step 5: Contrato.** `components/responses/TooManyRequests` con cabecera `Retry-After` (integer) y `'429'` en las dos operaciones; tabla de límites en `docs/api-contract.md`; las cinco variables comentadas en `backend/.env.example`.
- [x] **Step 6: Verificar.** `pytest -q` completo en verde (línea base: 244 passed + 6) y YAML válido.

### Task 2: Service worker y registro (F4-01 RF-1…RF-4)

**Files:**
- Create: `frontend/public/sw.js`, `frontend/src/lib/pwa.ts`
- Modify: `frontend/src/main.tsx`

**Interfaces:**
- Produces: `registrarServiceWorker(): Promise<ServiceWorkerRegistration | null>` (null si no hay soporte o falla el registro; nunca lanza). En `sw.js`, funciones puras de nivel superior `destinoSeguro(url)` → ruta segura o `'/notificaciones'`, y `leerPayload(texto)` → `{ id, titulo, mensaje, url }` con los valores por defecto de RF-3. Mensaje a ventanas: `{ tipo: 'notificacion-recibida' }`.

- [x] **Step 1: Escribir `sw.js`** con `const CACHE` (versión final `'intranet-shell-v3'`), la lista de precache de RF-2 (`/`, `/index.html`, `/manifest.webmanifest`, iconos y logos `/sol.png`, `/logoIES3.png`), los manejadores `install`, `activate`, `fetch`, `push` y `notificationclick` según RF-2…RF-4. `destinoSeguro` acepta solo `/^\/(?!\/)/` y rechaza el resto.
- [x] **Step 2: Escribir `pwa.ts`** y llamarlo desde `main.tsx` tras `createRoot(...).render(...)`, con `window.addEventListener('load', …)`.
- [x] **Step 3: Verificar build y lint.** `npm run lint` 0 errores; `npm run build` OK y existe `dist/sw.js`.
- [x] **Step 4: Comprobación manual** (`npm run build && npm run preview`, Chrome): criterios 1–4 de F4-01 §8, incluyendo push con `"url":"https://example.com"` y `"url":"//evil.example"` → abre `/notificaciones`. Apuntar el resultado para el seguimiento.

### Task 3: Servicios de notificaciones, avisos push en Perfil y logout (RF-5…RF-7, RF-10)

**Files:**
- Create: `frontend/src/services/notificaciones.ts`, `frontend/src/lib/push.ts`, `frontend/src/pages/perfil/AvisosPushPanel.tsx` (o junto a `PerfilPage` si no hay carpeta)
- Modify: `frontend/src/services/types.ts`, `frontend/src/pages/PerfilPage.tsx`, `frontend/src/auth/AuthProvider.tsx`, `frontend/.env.example`, `frontend/src/vite-env.d.ts` (tipo de `VITE_VAPID_PUBLIC_KEY`)

**Interfaces:**
- Consumes: `registrarServiceWorker` (Tarea 2) o `navigator.serviceWorker.ready`.
- Produces:
  - tipos `Notificacion`, `NotificacionPaginated`, `SuscripcionPush` (campos exactos de OpenAPI);
  - `fetchNotificaciones(params: { leida?: boolean; page?: number; limit?: number }): Promise<NotificacionPaginated>`, `patchNotificacion(id: string, leida: boolean): Promise<Notificacion>`, `crearSuscripcion(body: { endpoint: string; keys: { p256dh: string; auth: string }; dispositivo?: string }): Promise<SuscripcionPush>`, `borrarSuscripcion(id: string): Promise<void>` (404 → resuelve);
  - `type EstadoPush = 'no-soportado' | 'bloqueado' | 'inactivo' | 'activo'`; `estadoPush(): Promise<EstadoPush>`; `activarPush(): Promise<EstadoPush>`; `desactivarPush(): Promise<void>`; puros `urlBase64ToUint8Array(b64: string): Uint8Array` y `etiquetaDispositivo(ua: string): string` (≤ 100 caracteres, p. ej. «Chrome en Windows»);
  - `function esServicioNoDisponible(e: unknown): boolean` (ApiError 404/405) reutilizado por la Tarea 4.
  - clave `localStorage`: `'intranet.push.suscripcion_id'`.

- [x] **Step 1: Tipos y servicio** con `apiFetch` (mismo patrón que `services/usuarios.ts`).
- [x] **Step 2: `push.ts`.** Si `crearSuscripcion` falla, deshacer con `subscription.unsubscribe()` y relanzar; el panel muestra «Los avisos se activarán cuando el servidor de notificaciones esté disponible» si `esServicioNoDisponible`.
- [x] **Step 3: Panel** «Avisos en este dispositivo» en Perfil con los cuatro estados y textos de RF-5/RF-7; botones con estado en texto y `aria-busy` durante la operación; toasts de resultado.
- [x] **Step 4: Logout (RF-6).** En `AuthProvider.logout`, `await desactivarPush().catch(() => {})` antes de `apiLogout()`.
- [x] **Step 5: `.env.example`** con `VITE_VAPID_PUBLIC_KEY=` comentado (cómo generarla: `npx web-push generate-vapid-keys` en la máquina del backend, la privada nunca en el front).
- [x] **Step 6: Verificar.** `npm run lint`, `npm run build`; manual: criterios 5 y 6 de F4-01 §8 (con una clave VAPID de prueba en `frontend/.env`, la suscripción del navegador se crea y, ante el 404 del backend actual, se deshace con el mensaje de RF-10).

### Task 4: Bandeja `/notificaciones` (RF-8, RF-10)

**Files:**
- Create: `frontend/src/pages/NotificacionesPage.tsx`, `frontend/src/lib/notificaciones.ts`
- Modify: `frontend/src/App.tsx`, `frontend/src/lib/navigation.ts` (`disponible: true`, quitar `fase`), `frontend/src/styles/pages.css`

**Interfaces:**
- Consumes: `fetchNotificaciones`, `patchNotificacion`, `esServicioNoDisponible` (Tarea 3).
- Produces: `rutaDeNotificacion(n: Pick<Notificacion, 'recurso_tipo'>): string | null` (tabla F4-01 §5.2) y `textoContador(n: number): string` (`''` si 0, `'99+'` si > 99) para la Tarea 5.

- [x] **Step 1: `lib/notificaciones.ts`** con las dos funciones puras.
- [x] **Step 2: Página** con pestañas «No leídas» / «Todas» (estado en `?ver=todas`), 20 por página, elementos como botones/enlaces accesibles, «Marcar como leída/no leída», y al abrir uno con destino: `patchNotificacion(id, true)` y `navigate(ruta)`. Estado vacío de RF-10 si `esServicioNoDisponible`; vacío normal «No tienes notificaciones sin leer».
- [x] **Step 3: Ruta** `notificaciones` explícita en `App.tsx` antes del bucle de módulos en desarrollo.
- [x] **Step 4: Verificar.** Lint y build; manual: criterio 7 de F4-01 §8.

### Task 5: Contador de no leídas (RF-9)

**Files:**
- Create: `frontend/src/hooks/useNoLeidas.ts`
- Modify: `frontend/src/components/layout/Sidebar.tsx`, `frontend/src/components/layout/MobileNav.tsx`, `frontend/src/pages/NotificacionesPage.tsx` (avisar al cambiar el estado), `frontend/src/styles/layout.css`

**Interfaces:**
- Consumes: `fetchNotificaciones`, `textoContador`, `esServicioNoDisponible`.
- Produces: `useNoLeidas(): { noLeidas: number | null; refrescar: () => void }` (`null` = no disponible → sin insignia) y el evento de ventana `'intranet:notificaciones-cambiadas'` que la bandeja despacha tras cada `PATCH`.

- [x] **Step 1: Hook** con refresco al montar, en `visibilitychange` (visible), cada 60 s solo si `document.visibilityState === 'visible'`, al recibir `message` del SW con `tipo === 'notificacion-recibida'` y con el evento de ventana. Un único hook compartido (contexto o módulo) para que Sidebar y MobileNav no dupliquen peticiones.
- [x] **Step 2: Insignia** en el item `notificaciones` de ambas navegaciones con `aria-label` «N notificaciones sin leer» y texto visible `textoContador(n)`.
- [x] **Step 3: Verificar.** Lint y build; con el backend actual (sin I4-01) no aparece insignia ni errores en consola salvo el 404 de red.

### Task 6: Documentación, seguimiento y cierre

**Files:**
- Modify: `docs/architecture.md` (service worker implementado; estrategia de caché), `docs/api-contract.md` (payload push de F4-01 §5.3), `README.md` (variable VAPID y cómo probar push), `docs/seguimiento.md`, `docs/specs/F4-01-pwa-push-bandeja.md` y `docs/specs/M-3-rate-limit.md` (estado), `../SEGUIMIENTO.md` (tablero maestro, fuera del repo)

- [x] **Step 1: Docs** de los cambios anteriores.
- [x] **Step 2: Verificación completa:** `pytest -q`, YAML OpenAPI, `npm run lint`, `npm run build`.
- [x] **Step 3: Revisión final** de toda la rama por un revisor Opus (seguridad del SW y del rate limit incluidas).
- [x] **Step 4: Seguimiento:** M-3 → `COMPLETADA`; I4-03 → `COMPLETADA` si pasan los criterios 1–8 de F4-01 §8 (el 9 queda para I4-08 con Aymen); registro de sesión con comandos y resultados.

---

## Subfases siguientes (fuera de este plan; cada una necesita su spec antes de programar)

| Orden | Subfase | Tareas | Bloqueo | Qué hacer para desbloquear |
|---|---|---|---|---|
| 1 | Integración de notificaciones | I4-03 criterio 9 dentro de I4-08 | I4-01 y I4-02 (Aymen) | Pasar a Aymen el payload de F4-01 §5.3 y PD-F4-1 (clave VAPID por API o variable de build) |
| 2 | OAuth completo + Google Calendar | I4-04, I4-05 | T0-7: qué significa «OAuth completo»; I3-03 (ausencias, Aymen) para Calendar | Preguntar al profesorado en T0-7; spec F4-02 con permisos incrementales (`calendar.events`), token de Google cifrado en Mongo y sincronización de guardias primero (ausencias cuando exista I3-03) |
| 3 | KPIs 4 y 9 | I3-14b | I3-03, I3-12 (Aymen) y PD-4 | Decidir el cálculo con Aymen (F3-04 §11) |
| 4 | Cierre de Fase 3 | I3-16 (`Entrega3`), I3-17 | Todas las tareas de Fase 3 de Aymen | Revisión cruzada de PRs en cuanto Aymen abra los de ausencias |
| 5 | Cierre de Fase 4 | I4-07 (memoria, 5 h de Adrián), I4-08 (`Entrega4`) | Todas las de Fase 4 | — |
| — | Pendientes de Adrián sin código | M-16 (vídeos del onboarding), T0-2 (borrar ramas obsoletas con acuerdo), T0-7 (preguntas al profesorado) | Acuerdo con Aymen / profesorado | Hacer antes del 22-12 si entran en la entrega |
| — | Web pública (opcional) | M-1 (sesión solo cuando haga falta), M-2 (cabeceras de seguridad en Nginx) | — | Spec corta en `web/docs/specs/` y mismo flujo SDD |
