# CLAUDE.md — Intranet docente

Normas del repositorio (stack fijo, API, roles, forma de trabajar):

@AGENTS.md

## Contexto del equipo

- Proyecto de **Adrián** (usuario principal de las sesiones) y **Aymen**. El reparto de tareas aprobado está en [docs/seguimiento.md](docs/seguimiento.md): la IA trabaja por defecto en tareas de Adrián y **no implementa tareas de Aymen** sin petición explícita.
- La Web pública es otro repositorio independiente (no compartir BD, sesión ni login).

## Estado y forma de trabajar

1. Leer [docs/seguimiento.md](docs/seguimiento.md): fases, tareas, responsables y estados.
2. Desarrollo **SDD**: cada tarea tiene una spec en `docs/specs/<ID>-<nombre>.md` (requisitos, contratos, criterios de aceptación, pruebas y diseño técnico) antes de programar. Cambios de requisitos → primero la spec.
3. Al cambiar un endpoint: `openapi/openapi.yaml`, `docs/api-contract.md`, esquemas y tests en el mismo cambio.
4. Una tarea solo pasa a `COMPLETADA` con sus pruebas en verde; registrar las pruebas en el «Registro de sesiones» del seguimiento.
5. No hacer commits ni push sin que Adrián lo pida.

## Comandos (Windows, desde `backend/`)

- Tests: `.venv/Scripts/python -m pytest -q` (necesita Mongo y Redis en `localhost`: `docker compose up -d mongo redis`; usan la BD `intranet_docente_test`).
- Frontend (desde `frontend/`): `npm run lint` y `npm run build`.
