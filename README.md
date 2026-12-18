# Intranet Docente — IES Ramón Arcas Meca

PWA de gestión interna para profesorado y equipo directivo. Forma parte del Proyecto Intermodular de 2º DAW y es **independiente** de la Web Pública del centro (otro repositorio, otra BD, otra sesión).

## Estado actual

### Contrato (definición de endpoints)

- OpenAPI 3.x ([`openapi/openapi.yaml`](openapi/openapi.yaml)) + tabla humana ([`docs/api-contract.md`](docs/api-contract.md))
- 79 operaciones: Auth, Usuarios, Anuncios, Franjas, Guardias, Ausencias (+ detalle), Tickets, FEM, Dashboard, Alumnado, Retrasos, Emplazamientos, Convivencia, Notificaciones, Auditoría, Health
- Normas: errores `{detail}`, `201` + `Location`, recurso en mutaciones; paginación `{items,page,limit,total}` con excepciones documentadas (anuncios / tickets / guardias)
- Guardias: `asignado_id` vs `cubre_id` + regla de rondas; firma: `manuscrita` \| `autofirma` + `firma_base64`

### Runtime en `main`

Base ejecutable (auth/usuarios + módulos Aymen + cierre de sesión Google + auditoría):

- Backend FastAPI: health, auth Google + JWT + refresh HttpOnly (Redis), usuarios (+ RGPD), anuncios, tickets (+ adjuntos y borrador RRSS con generador mock), FEM (alumnado, horas, empresas geocodificadas), dashboard (KPIs 3, 5, 6, 7 y 8), **auditoría**, **alumnado + retrasos** (consultas auditadas), **emplazamiento en el aula**, **franjas y horarios editables**, **guardias** (asignación por rondas), **aula de convivencia** (derivaciones, sustituciones y asistencia)
- Frontend PWA (React + Vite + TS, react-router, Lucide): navegación lateral en escritorio y barra inferior en móvil; Inicio ("Tu día"), tablón, solicitudes RMI/compras/RRSS, horario semanal y su editor (admin/jefatura), guardias, aula de convivencia, emplazamiento en el aula, retrasos, FEM, indicadores de dirección, auditoría, usuarios y roles, perfil/RGPD y primeros pasos. Sin mocks: todo viene del backend; los módulos sin API aparecen como "Pronto".
- Docker Compose: MongoDB, Redis, backend (healthchecks + red `intranet`)
- Datos de demostración ficticios: `docker compose exec backend python -m scripts.seed_demo --admin-email tu@correo`

### Runtime pendiente (contrato ya definido)

- Ausencias (+ justificante/PDF/firma), notificaciones (runtime completo)

### Fuera de contrato aún (fases posteriores)

Comparador de horarios, repositorio documental, reservas, comisiones, proveedor real de IA para RRSS. Ver [docs/architecture.md](docs/architecture.md) (temporalización) y [docs/api-contract.md](docs/api-contract.md).

## Arranque rápido

```bash
# 1) Variables del backend (obligatorio: docker compose usa env_file)
copy backend\.env.example backend\.env
# Edita GOOGLE_CLIENT_ID y JWT_SECRET en backend\.env

# 2) Infra + API (Mongo, Redis y backend con healthchecks)
docker compose up --build

# 3) Frontend (otra terminal; no va en Compose)
cd frontend
copy .env.example .env
# Edita VITE_GOOGLE_CLIENT_ID (mismo Client ID que el backend)
npm install
npm run dev
```

- API: http://localhost:8000/docs  
- Front: http://localhost:5173  
- Health (liveness): http://localhost:8000/health  
- Ready (Mongo + Redis): http://localhost:8000/health/ready  

Compose espera a que Mongo y Redis estén healthy antes de arrancar el backend. El servicio `backend` expone su propio healthcheck sobre `/health`.

### Login Google

1. Crea un OAuth Client ID (aplicación web) en Google Cloud.
2. Orígenes de JavaScript autorizados: `http://localhost:5173` y `http://127.0.0.1:5173`.
3. Pon el **mismo** Client ID en:
   - `GOOGLE_CLIENT_ID` → `backend/.env`
   - `VITE_GOOGLE_CLIENT_ID` → `frontend/.env`
4. Recrea el backend (`docker compose up -d --force-recreate backend`) y reinicia Vite.
5. Abre el front en **Chrome o Edge del sistema** (el preview embebido del editor suele bloquear el popup de Google). Si hace falta, permite ventanas emergentes para `localhost:5173`.

### Service worker, avisos push y rate limit

- El service worker (`frontend/public/sw.js`) se registra al cargar la página (`load`); para probarlo con la caché real usa `npm run build && npm run preview`. La API nunca se cachea.
- **Clave VAPID:** el panel Perfil → «Avisos en este dispositivo» necesita `VITE_VAPID_PUBLIC_KEY` en `frontend/.env`. Para generar un par de claves: `npx web-push generate-vapid-keys` (la pública va al front; la privada es del backend, I4-01). Sin la variable el panel indica que los avisos no están disponibles.
- **Probar un push sin backend:** Chrome DevTools → Application → Service Workers → campo *Push* con un JSON como `{"id":"1","tipo":"guardia_asignada","titulo":"Guardia","mensaje":"Tienes una guardia","url":"/guardias"}`. Con una `url` externa (`https://…`, `//host`) la notificación abre `/notificaciones`. El contrato del payload está en [docs/api-contract.md](docs/api-contract.md) (Notificaciones).
- **Rate limit (M-3):** variables opcionales de `backend/.env` (ver `.env.example`): `RATE_LIMIT_ACTIVO` (`true`), `RATE_LIMIT_LOGIN` / `RATE_LIMIT_LOGIN_VENTANA_S` (60 por 300 s y por IP en `POST /auth/google`; el centro sale a Internet con una IP compartida (NAT), así que conviene ajustar `RATE_LIMIT_LOGIN` según el claustro), `RATE_LIMIT_ADJUNTOS` / `RATE_LIMIT_ADJUNTOS_VENTANA_S` (20 por 600 s y por usuario en subidas). Superado el límite: `429` con `Retry-After`. Requiere Redis ≥ 7 (`EXPIRE NX`; Compose usa `redis:7-alpine`). Detrás de un proxy, Uvicorn debe arrancar con `--proxy-headers` (despliegue, I4-06). Todo el profesorado tras la NAT del centro comparte el límite de login por IP.

### Google Calendar (F4-02)

- Opcional y por docente: Perfil → «Google Calendar». La intranet crea en la cuenta del docente el calendario «Intranet IES Ramón Arcas» y mantiene en él sus guardias (solo intranet → Google).
- Configuración del backend (`backend/.env`, ver `.env.example`): `GOOGLE_CALENDAR_CLIENT_ID` y `GOOGLE_CALENDAR_CLIENT_SECRET` de un **proyecto de Google Cloud propio para Calendar** (distinto del de login; Calendar API habilitada, pantalla de consentimiento externa en *Testing* con usuarios de prueba, cliente web con origen `http://localhost:5173`), y el anillo de claves `GOOGLE_TOKEN_KEYS` / `GOOGLE_TOKEN_KEY_VERSION` para cifrar los tokens. Sin ellas el panel indica que no está configurado. Pasos detallados: [F4-02 §10](docs/specs/F4-02-oauth-completo-calendar.md).
- En modo *Testing* de Google las autorizaciones caducan a los 7 días: el panel pasará a «volver a conectar».
- Rotación de la clave de cifrado: añadir la nueva versión al anillo, cambiar `GOOGLE_TOKEN_KEY_VERSION` y ejecutar `docker compose exec backend python -m scripts.rotar_clave_google`.

### Altas y aprobación admin

- El primer login OAuth crea el usuario en estado `pendiente` (puede ver `/auth/me`, no el resto de negocio).
- Un **admin activo** aprueba desde la PWA (Administración → Usuarios y roles → Pendientes).
- En local, si aún no hay admin: `docker compose exec backend python -m scripts.seed_demo --admin-email tu@correo` activa tu cuenta como admin y carga datos ficticios.

## Ramas de trabajo

- Integrar cambios a **`main`** mediante Pull Request (mismo repo, sin forks).
- Features grandes en ramas propias (p. ej. `Adrian-fase3-horario-guardias`).
- Antes de seguir o de abrir PR: `git fetch` y `git merge origin/main` en tu rama para evitar conflictos grandes.

### Checklist de verificación (cimientos)

1. `docker compose ps` — `mongo`, `redis` y `backend` en estado healthy (o running con health ok).
2. `GET /health` → `{"status":"ok"}` (o equivalente 200).
3. `GET /health/ready` → mongo y redis ok.
4. Login Google en el front → `POST /api/v1/auth/google` ok.
5. Tras login (o F5 con cookie): `GET /api/v1/auth/me` devuelve identidad, roles y estado.

## Capturas

Generadas con los datos ficticios del seed sobre el stack local (`node docs/capturas/capturar.mjs`; cómo regenerarlas en [docs/capturas](docs/capturas/README.md)).

| Inicio («Tu día») | Inicio (móvil) | Solicitudes (móvil) |
|---|---|---|
| ![Inicio](docs/capturas/inicio.png) | ![Inicio en móvil](docs/capturas/inicio-movil.png) | ![Solicitudes en móvil](docs/capturas/solicitudes-movil.png) |

| Tablón de anuncios | Solicitudes RMI, compras y RRSS | Horario semanal |
|---|---|---|
| ![Tablón de anuncios](docs/capturas/anuncios.png) | ![Solicitudes](docs/capturas/solicitudes.png) | ![Horario semanal](docs/capturas/horario.png) |

| FEM: mapa de empresas | Indicadores de dirección | Retrasos |
|---|---|---|
| ![Mapa de empresas FEM](docs/capturas/fem-mapa.png) | ![Indicadores de dirección](docs/capturas/direccion.png) | ![Registro de retrasos](docs/capturas/retrasos.png) |

| Usuarios y roles | Franjas del centro | Mi perfil |
|---|---|---|
| ![Usuarios y roles](docs/capturas/usuarios.png) | ![Franjas del centro](docs/capturas/franjas.png) | ![Mi perfil](docs/capturas/perfil.png) |

| Horario (móvil) |
|---|
| ![Horario en móvil](docs/capturas/horario-movil.png) |

## Ver el contrato en Swagger Editor

1. Abre [https://editor.swagger.io](https://editor.swagger.io)
2. File → Import file (`openapi/openapi.yaml`)
3. Tags: Auth, Usuarios, Anuncios, Guardias, Ausencias, Tickets, FEM, Dashboard, Health (y Retrasos, Notificaciones, Auditoria en contrato)

## Documentación

| Documento | Contenido |
|-----------|-----------|
| [AGENTS.md](AGENTS.md) | Contexto permanente para agentes / Cursor |
| [docs/memoria-proyecto.md](docs/memoria-proyecto.md) | Requisitos funcionales de la memoria (apartado 5) y notas del equipo |
| [docs/architecture.md](docs/architecture.md) | Stack, capas, fases / temporalización |
| [docs/api-contract.md](docs/api-contract.md) | Tabla oficial de endpoints |
| [docs/roles-and-permissions.md](docs/roles-and-permissions.md) | Roles y permisos |
| [docs/verification-cimientos.md](docs/verification-cimientos.md) | Checklist health + auth + `/auth/me` |
| [docs/fase-2-reparto.md](docs/fase-2-reparto.md) | Dueños y estado de la Fase 2 (Aymen / Adrian) |
| [docs/seguimiento.md](docs/seguimiento.md) | Estado de todas las tareas, responsables y specs SDD (`docs/specs/`) |
| [openapi/openapi.yaml](openapi/openapi.yaml) | Contrato OpenAPI |
| [backend/README.md](backend/README.md) | Arranque API, auth, tests |
| [frontend/README.md](frontend/README.md) | Arranque PWA y sesión |
| [docs/capturas/README.md](docs/capturas/README.md) | Capturas de la PWA y cómo regenerarlas |

## Estructura

```
├── frontend/          # React + Vite + TypeScript
├── backend/           # FastAPI
├── openapi/
├── docs/
└── docker-compose.yml
```

## Próximos pasos

1. Validar contrato con el profesorado.
2. **Fase 2** según [docs/fase-2-reparto.md](docs/fase-2-reparto.md) (Aymen: Anuncios/Tickets/FEM/Dashboard UI; Adrian: roles/retrasos/emplazamiento; auditoría runtime ya arrancada).
3. Fase 3: guardias, ausencias, justificante, PDF y firma manuscrita (AutoFirma = mejor esfuerzo), convivencia y comisiones. Estado tarea a tarea y responsables en [docs/seguimiento.md](docs/seguimiento.md).
4. Runtime de notificaciones sobre la norma `{detail}`.
5. Definir en contrato (fase correspondiente) los módulos aún fuera de OpenAPI.

## Licencia

[MIT](LICENSE) © 2026 Adrián Rosel Martínez y Aymen Hadane El Mouadan.
