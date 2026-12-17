# F4-02 (I4-04 + I4-05, fase A) — OAuth para Calendar y sincronización de guardias: plan de implementación

> Ejecución: subagentes Sonnet implementan cada tarea a partir de la spec; Opus revisa cada diff y la rama completa.

**Spec:** [F4-02](../specs/F4-02-oauth-completo-calendar.md) (Aprobada el 17-12-2026). **Rama:** `Adrian-fase4-oauth-calendar` (desde `main` tras la PR #17). **Responsable:** Adrián.

**Estado (17-12-2026):** T1–T6 hechas y verificadas (303 passed, lint 0 errores, build OK); T7 (prueba con cuenta real) hecha y superada (F4-02 §11.1).

## Global Constraints

- Stack fijo; única dependencia que se declara: `cryptography` (ya instalada por `google-auth`). HTTP con `httpx`.
- Routers finos; lógica en `services/` y `core/`.
- Contrato: `openapi/openapi.yaml` + `docs/api-contract.md` en el mismo cambio que los endpoints.
- Tests con Mongo y Redis reales (BD `_test`, Redis índice 1) y **Google simulado con `httpx.MockTransport`**: ninguna llamada real.
- Tokens jamás en respuestas, logs, auditoría ni exportación.
- No tocar módulos de Aymen (ausencias, notificaciones backend). La fase B (ausencias) queda fuera.
- Textos de interfaz en castellano; sin `dangerouslySetInnerHTML`.
- Verificación: `cd backend && .venv/Scripts/python -m pytest -q`, YAML de OpenAPI, `cd frontend && npm run lint && npm run build`.

## Tareas

| # | Tarea | Archivos | Depende de | h |
|---|---|---|---|---|
| T1 | Contrato OpenAPI y `api-contract.md` (§7) | `openapi/openapi.yaml`, `docs/api-contract.md` | — | 1 |
| T2 | Config + cifrado + script de rotación + tests (RF-12, §7.3) | `config.py`, `core/cifrado.py`, `scripts/rotar_clave_google.py`, `requirements.txt`, `.env.example`, `conftest.py`, `test_cifrado.py` | — | 1,5 |
| T3 | Clientes de Google (OAuth y Calendar) + servicio de conexión + router + desactivación + exportación + tests (RF-1…RF-5, RF-11, RF-15) | `google_oauth.py`, `google_calendar_api.py`, `google_calendar_service.py`, `models/google_calendar.py`, `api/integraciones.py`, `main.py`, `usuario_service.py`, `test_google_calendar_conexion.py` | T1, T2 | 4 |
| T4 | Sincronización: outbox, reconciliación, trabajador, disparadores en guardias + tests (RF-6…RF-10, RF-13) | `google_calendar_service.py`, `guardia_service.py`, `main.py`, `test_google_calendar_sync.py` | T3 | 4 |
| T5 | Front: panel Google Calendar en Perfil (RF-14, §6) | `services/googleCalendar.ts`, `services/types.ts`, `lib/googleCalendar.ts`, `pages/perfil/GoogleCalendarPanel.tsx`, `PerfilPage.tsx`, `vite-env.d.ts`, `lib/labels.ts` | T1 | 2,5 |
| T6 | Docs, verificación completa, revisión Opus de la rama, seguimiento | `README.md`, `architecture.md`, `roles-and-permissions.md`, `seguimiento.md` | T1–T5 | 1,5 |
| T7 | Comprobación manual con cuenta de prueba real (criterio 10) | — | §10 de la spec (Google Cloud, Adrián) | 1 |

Paralelismo: T1+T2+T3 los hace un mismo subagente (comparten archivos); T5 en paralelo con T2–T4 (solo front). T4 tras revisar T3.

## Riesgos

- Sin proyecto de Google Cloud configurado, T7 no puede hacerse: I4-04/I4-05 quedan `EN CURSO` hasta entonces.
- El modo *Testing* caduca los `refresh_token` a los 7 días: en la demo puede aparecer el estado `error` (comportamiento esperado, RF-11).
- Varias réplicas del backend: cubierto con `bloqueado_hasta`.
