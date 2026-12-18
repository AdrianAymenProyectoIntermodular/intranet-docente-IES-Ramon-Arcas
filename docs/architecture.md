# Arquitectura — Intranet Docente

## Sistemas

El Proyecto Intermodular DAW del IES Ramón Arcas Meca tiene **dos sistemas independientes**:

| Sistema | Stack | Este repo |
|---------|-------|-----------|
| Web Pública | PHP nativo + MySQL/MariaDB | No |
| Intranet Docente | FastAPI + MongoDB + Redis + React PWA | **Sí** |

No comparten base de datos, sesión ni autenticación.

## Stack tecnológico

### Backend

- Python 3.x
- FastAPI (>= 0.110)
- Uvicorn (>= 0.29)
- PyJWT (>= 2.8)
- google-auth (verificación de `id_token`)
- python-multipart, python-dotenv / pydantic-settings
- Pytest, Httpx
- Driver MongoDB (Motor) y cliente Redis

### Frontend (PWA)

- React + Vite + TypeScript
- `react-router` (rutas reales sin recarga), `lucide-react` (iconografía), fuentes autoalojadas `@fontsource-variable` (Roboto Slab + Figtree)
- `leaflet` + `react-leaflet` para el mapa FEM (teselas OpenStreetMap; geocodificación Nominatim en el backend)
- Animaciones solo con CSS (sin librería de animación), respetando `prefers-reduced-motion`
- Manifest + iconos instalables y service worker escrito a mano (`frontend/public/sw.js`, sin Workbox; registrado en `src/lib/pwa.ts`). Estrategia de caché `intranet-shell-v3` (se sube a mano cuando cambian `sw.js`, iconos, logos o el manifest): navegaciones network-first; `index.html` en caché como respaldo sin conexión, refrescado en cada navegación online; `/assets`, `/icons` y manifest cache-first; **la API nunca se cachea**. Gestiona los eventos `push` y `notificationclick` (el destino se valida: solo rutas relativas internas, si no `/notificaciones`). Suscripción Web Push desde Perfil (`VITE_VAPID_PUBLIC_KEY`) y bandeja `/notificaciones` con contador de no leídas; el envío del push es del backend (I4-01)
- Rate limit (M-3): ventana fija en Redis (`app/core/rate_limit.py`, `INCR` + `EXPIRE NX`, requiere Redis ≥ 7) en `POST /auth/google` (por IP) y subida de adjuntos (por usuario); responde `429` con `Retry-After`; si Redis falla, deja pasar (fail-open)

### Infraestructura local

- Docker Compose: MongoDB, Redis, backend
- Healthchecks en los tres servicios; el backend arranca solo cuando Mongo y Redis están healthy
- Red Docker `intranet`; volumen persistente `mongo_data`
- Frontend: fuera de Compose (`npm run dev`)

## Capas del backend

```
Router (api/) → Service (services/) → Persistencia (models / acceso a datos)
```

- **Routers**: HTTP fino — validación de entrada vía esquemas, llamada al servicio, respuesta.
- **Services**: reglas de negocio (guardias, ausencias, tickets, PDF, etc.).
- **Models**: esquemas Pydantic / documentos MongoDB.
- **Core**: configuración, seguridad JWT, dependencias FastAPI (`Depends()`).
- **Utils**: helpers (email, push, etc.) cuando existan.

La lógica de negocio **no** vive en el router.

## Autenticación

```
POST /api/v1/auth/google  { "id_token": "..." }
        ↓
access token (JWT en JSON) + refresh (cookie HttpOnly)
        ↓
GET /api/v1/auth/me
        ↓
POST /api/v1/auth/refresh  → lee cookie, emite nuevo access
        ↓
POST /api/v1/auth/logout   → invalidación del refresh (Redis) + borra cookie
```

- Endpoints protegidos: header `Authorization: Bearer <access_token>`.
- El backend valida siempre identidad y roles; no confiar en datos de autorización del frontend.
- Refresh: cookie HttpOnly `refresh_token`; valor opaco guardado en Redis.
- Access JWT en el frontend: solo en memoria (no `localStorage`); tras recargar se recupera con `/auth/refresh`.
- `GET /auth/me` y logout admiten usuario `pendiente`; el resto de negocio exige `estado == activo`.
- OAuth Google sin restricción de dominio; exige `email_verified`; usuarios nuevos quedan en `pendiente` hasta aprobación admin.
- **Google Calendar (F4-02):** autorización delegada separada del login, voluntaria y por usuario, con su propio proyecto/cliente OAuth (`GOOGLE_CALENDAR_CLIENT_ID`/`_SECRET`) y ámbito mínimo `calendar.app.created` (solo el calendario «Intranet IES Ramón Arcas» que crea la app). Flujo de código de GIS en popup con `state` de un solo uso en Redis. El `refresh_token` se guarda cifrado con AES-256-GCM (`app/core/cifrado.py`, anillo `GOOGLE_TOKEN_KEYS` con versiones, AAD = `usuario_id`, rotación con `scripts/rotar_clave_google.py`); el `access_token` solo en memoria. Sincronización intranet → Google con cola `calendar_pendientes` (outbox) procesada por una tarea del `lifespan`: reconciliación idempotente con id de evento determinista, reintentos con espera creciente y errores de Google que nunca bloquean las guardias.
- Fuera de `ENVIRONMENT=development`, `JWT_SECRET` debe ser fuerte (≥32 caracteres, no el default inseguro).

## Frontend

```
pages/ → hooks/ + services/ → API HTTP (Bearer JWT + credentials include)
components/ui → sistema de diseño (tokens en styles/tokens.css)
components/layout → AppShell (sidebar escritorio / barra inferior móvil), RequireRole
auth/ → AuthProvider (refresh → /auth/me) y pantallas de acceso
lib/ → permisos (espejo de roles-and-permissions.md), navegación, formato
```

- Sin datos simulados: cada vista consume la API real. Los módulos sin API se muestran como "En desarrollo" sin datos.
- `lib/permissions.ts` solo decide visibilidad; la autorización real es siempre del backend.

Priorizar para el arranque de la PWA:

- `GET /api/v1/auth/me`
- `GET /api/v1/usuarios/me/horario`

## Health

Endpoints operativos (fuera del contrato de negocio):

- `GET /health` — proceso vivo
- `GET /health/ready` — dependencias (Mongo, Redis) disponibles

## Temporalización (fases)

Alineada a la memoria del proyecto ([memoria-proyecto.md](memoria-proyecto.md), apartado 5.14) y al estado del repositorio:

| Fase | Contenido memoria | Estado en este repo |
|------|-------------------|---------------------|
| **1 — Cimientos** | Esquema / temporalización; auth básica; núcleo de roles | **Hecho.** OpenAPI + docs, Google OAuth + JWT/Redis, roles, Docker Compose, PWA mínima |
| **2 — Núcleo funcional** | Anuncios, FEM, RRSS/IA, retrasos, aula, roles completos, onboarding, RMI/compras | **Hecha.** Runtime + UI: anuncios (ámbito + curso), tickets (RMI/RRSS/compras + adjuntos, visibilidad por usuario), borrador RRSS (generador mock), FEM (alumnos/horas, empresas, mapa Leaflet), dashboard (KPIs 3, 5, 6 y 7; umbral de retrasos configurable), retrasos, emplazamiento en el aula, roles/auditoría completa (+ UI), onboarding (guía + vídeos sugeridos), CI. Detalle: [fase-2-reparto.md](fase-2-reparto.md#cierre-de-la-fase-2) |
| **3 — Guardias y firma** | Guardias + ausencias/firma; convivencia; comisiones; módulo ticket restante | **En curso.** Implementados: franjas + horario editable con editor en la PWA ([F3-01](specs/F3-01-horario-franjas.md)), guardias ([F3-02](specs/F3-02-guardias.md), PWA [F3-03](specs/F3-03-pwa-guardias.md)) y aula de convivencia con PWA y KPI 8 ([F3-04](specs/F3-04-convivencia.md)); estado de verificación en [seguimiento.md](seguimiento.md). Ausencias, firma y comisiones: contrato completo en [F3-05](specs/F3-05-ausencias-comisiones.md) (borrador pendiente de revisión de Aymen), runtime pendiente (Aymen). Reservas / repositorio documental: fuera de contrato aún |
| **4 — Integraciones** | OAuth completo, Calendar, notificaciones push/email, docs técnicas | **En curso.** Service worker, push en el dispositivo y bandeja ([F4-01](specs/F4-01-pwa-push-bandeja.md)); OAuth para Calendar y sincronización de guardias ([F4-02](specs/F4-02-oauth-completo-calendar.md)). Backend de notificaciones y email (I4-01/I4-02, Aymen): pendiente |

### Ownership orientativo

- **Adrian**: horarios y franjas, guardias, aula de convivencia, KPIs 4/8/9, service worker y push en la PWA, OAuth completo y Google Calendar.
- **Aymen**: ausencias, justificante, PDF, firma manuscrita, comisiones de servicio, notificaciones y email en backend, despliegue.
- Reparto tarea a tarea: [seguimiento.md](seguimiento.md).
- Módulos ya en `main` (auth, usuarios, anuncios, tickets, FEM, dashboard): base compartida; cambios vía PR a `main`.

## Fuera de este contrato (fases posteriores)

Sin endpoints en OpenAPI todavía (detalle en [api-contract.md](api-contract.md)):

- Comparador de horarios
- Repositorio documental, reservas de espacios/recursos
- Onboarding / primeros pasos (contenido)

## Decisiones cerradas

- Payload `POST /auth/google`: `id_token`.
- Sin whitelist de dominio Google.
- Refresh token en cookie HttpOnly (no body).
- Errores API: `{"detail": "..."}` (norma FastAPI / apuntes).
- Listados paginados: `{ items, page, limit, total }`, con excepciones documentadas (anuncios, tickets, guardias → array).
- Guardias: `asignado_id` (ronda) vs `cubre_id` (quien realiza); regla de rondas en OpenAPI / api-contract.
- Firma PDF: `proveedor` `manuscrita` \| `autofirma` + `firma_base64` (manuscrita = objetivo garantizado).
- Perfil para PDF: `UsuarioMePatch` con `name`, `dni`, `telefono`.
- Adjuntos de tickets en GridFS (MongoDB), sin infraestructura adicional; validación por bytes mágicos.
- Solicitudes asignadas por competencias del usuario (`competencias`), no por roles nuevos.

## Pendiente de decisión

- Librerías concretas: generación PDF, email, push (VAPID), AutoFirma cliente.
- Proveedor de IA para el borrador RRSS. **Decidido (IA-1, 18-12-2026):** no se conecta ningún proveedor; el generador por defecto `prompt` deja en el ticket un prompt que el administrador de RRSS copia en una IA. La interfaz `GeneradorBorrador` en `app/services/ia/` y `IA_PROVEEDOR` permiten conectar un modelo real si algún día se decide.
