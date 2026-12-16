# Seguimiento del desarrollo — Intranet docente

Fuente de verdad del **estado de cada tarea** de este repositorio. Origen: plan aprobado el 16-12-2026 por Adrián y Aymen (copia local fuera del repo: `proyects/PLAN-analisis-y-reparto-2026-12-16.md`). Requisitos: [memoria-proyecto.md](memoria-proyecto.md) §5.

- **Estados:** `PENDIENTE` · `EN CURSO` · `COMPLETADA` (implementada, probada y verificada) · `BLOQUEADA` (con motivo).
- **Responsables:** Adrián (`adrirosel`) · Aymen. La IA trabaja por defecto en tareas de Adrián y no asume las de Aymen.
- **Specs SDD:** `docs/specs/<ID>-<nombre>.md`. Una tarea no se empieza a programar sin spec.
- **Esfuerzo:** horas ideales de una persona, incluidos tests y docs.
- **Cómo actualizar:** cambiar el estado en la tabla, añadir una línea en «Registro de sesiones» con las pruebas ejecutadas y su resultado. Si el código contradice este documento, manda el código.

**Última actualización:** 16-12-2026 · rama `Adrian-fase3-horario-guardias` (I3-08 hecha e I3-02 etapa 1 hecha, sin commit: falta commit + PR a `main`) · próxima entrega comunicada: **22-12-2026** (contenido a confirmar).

## Fases

| Fase | Contenido (memoria §5.14) | Estado | Notas |
|---|---|---|---|
| 1 — Cimientos | Esquema, temporalización, auth básica, roles mínimos | COMPLETADA | tag `Entrega1` |
| 2 — Núcleo funcional | Tablón, FEM, RRSS, retrasos, emplazamiento, roles completos, onboarding, RMI/compras | EN CURSO | Funcionalidad completa y etiquetada `Entrega2`; faltan requisitos formales T0-1 y los vídeos del onboarding (M-16) |
| 3 — Guardias y firma | Guardias + ausencias + firma, convivencia, comisiones, ticket restante | EN CURSO | RMI y compras ya hechos; backend de guardias hecho (I3-08); resto en tareas I3-* |
| 4 — Integraciones | OAuth completo, Calendar, notificaciones push/email, documentación final | PENDIENTE | |

## Tablero de tareas

### Cierre de la Fase 2

| ID | Tarea | Resp. | Estado | Depende de | h | Spec |
|---|---|---|---|---|---|---|
| T0-1 | `LICENSE` MIT + capturas en el README | Aymen | PENDIENTE | — | 3 | — |
| T0-2 | Corregir docs desfasadas + limpiar ramas remotas obsoletas | Adrián | EN CURSO | acuerdo de ambos para borrar ramas | 1,5 | — |
| T0-7 | Comprobar el Anexo + preguntas al profesorado (conjunta, compartida con la web) | Ambos | PENDIENTE | — | 2+2 | — |
| M-16 | Grabar los vídeos del onboarding y poner su `url` en `frontend/src/lib/onboarding.ts` | Adrián | PENDIENTE | — | 4 | — |

### Fase 3 — Guardias y firma

| ID | Tarea | Resp. | Estado | Depende de | h | Spec |
|---|---|---|---|---|---|---|
| I3-01 | Modelo de datos + contrato OpenAPI de la Fase 3 | Ambos (Adrián: horario/franjas/guardias/convivencia · Aymen: ausencias/comisiones/PDF/firma) | EN CURSO | — | 3+3 | horario, franjas y guardias publicados en OpenAPI (F3-01, F3-02); faltan convivencia (Adrián) y ausencias/comisiones/PDF/firma (Aymen) |
| I3-02 | Horario real editable + franjas del centro + quitar horario ficticio | Adrián | EN CURSO | I3-01 | 10 | [F3-01](specs/F3-01-horario-franjas.md): etapa 1 (backend) verificada; falta etapa 2 (editor en la PWA) |
| I3-03 | Ausencias backend (máquina de estados, tipos, `GET /ausencias`) | Aymen | PENDIENTE | I3-01; debe respetar el contrato de ausencias de [F3-02 §Contrato con ausencias](specs/F3-02-guardias.md) | 14 | — |
| I3-04 | Justificante (solo tras la guardia) | Aymen | PENDIENTE | I3-03 | 4 | — |
| I3-05 | Servicio PDF reutilizable | Aymen | PENDIENTE | I3-03 | 8 | — |
| I3-06 | Firma manuscrita en PDF | Aymen | PENDIENTE | I3-05 | 8 | — |
| I3-07 | PWA Ausencias + `SignaturePad` | Aymen | PENDIENTE | I3-03…06 | 14 | — |
| I3-08 | Algoritmo de guardias por rondas + endpoints + tests | Adrián | COMPLETADA | I3-02 (etapa 1, hecha); la prueba con ausencias reales de I3-03 se hace en I3-16 | 18 | [F3-02](specs/F3-02-guardias.md) |
| I3-09 | PWA Guardias + «Tu día» | Adrián | EN CURSO | I3-08 ✔ · falta la comprobación manual de Adrián (plan, Tarea 7) | 12 | [F3-03](specs/F3-03-pwa-guardias.md) · plan: [2026-12-16-I3-09-pwa-guardias](plans/2026-12-16-I3-09-pwa-guardias.md) |
| I3-10 | Aula de convivencia backend (vista solo en su hora, auditada) | Adrián | PENDIENTE | I3-08 ✔ | 12 | — |
| I3-11 | PWA convivencia | Adrián | PENDIENTE | I3-10 | 8 | — |
| I3-12 | Comisiones de servicio backend | Aymen | PENDIENTE | I3-05, I3-06 | 8 | — |
| I3-13 | PWA comisiones | Aymen | PENDIENTE | I3-07, I3-12 | 6 | — |
| I3-14 | KPIs 4, 8 y 9 + panel Dirección | Adrián | PENDIENTE | I3-03, I3-10, I3-12 | 8 | — |
| I3-16 | Integración E2E Fase 3 + tag `Entrega3` | Ambos | PENDIENTE | todas F3 | 3+3 | — |
| I3-17 | Revisión cruzada de PRs | Ambos | PENDIENTE | — | 4+4 | — |

### Fase 4 — Integraciones

| ID | Tarea | Resp. | Estado | Depende de | h |
|---|---|---|---|---|---|
| I4-01 | Notificaciones backend + Web Push | Aymen | PENDIENTE | I3-02, I3-08 | 14 |
| I4-02 | Email (responsable de ticket + canal alternativo) + Mailpit | Aymen | PENDIENTE | I4-01 | 8 |
| I4-03 | Service worker + bandeja + suscripción en Perfil | Adrián | PENDIENTE | contrato de notificaciones (ya existe) | 12 |
| I4-04 | OAuth completo (permisos incrementales, token cifrado) | Adrián | BLOQUEADA | confirmar con el profesorado qué significa «OAuth completo» (T0-7) | 8 |
| I4-05 | Google Calendar (guardias y ausencias) | Adrián | PENDIENTE | I4-04, I3-03, I3-08 | 10 |
| I4-06 | Despliegue de producción + entornos + lock de dependencias | Aymen | PENDIENTE | — | 6 |
| I4-07 | Memoria de módulo y documentación final | Aymen 6 · Adrián 5 | PENDIENTE | todas | 11 |
| I4-08 | Integración E2E Fase 4 + revisión + tag `Entrega4` | Ambos | PENDIENTE | todas F4 | 6+6 |

### Requisitos de la memoria sin fase (obligatoriedad a confirmar en T0-7)

| ID | Tarea | Resp. sugerido | Estado | h |
|---|---|---|---|---|
| X-1 | Comparador de horarios | Adrián | BLOQUEADA (confirmación) | 8 |
| X-2 | Reserva de espacios y recursos | Adrián | BLOQUEADA (confirmación) | 14 |
| X-3 | Repositorio documental | Aymen | BLOQUEADA (confirmación) | 14 |
| X-4 | Consentimientos RGPD | Aymen | BLOQUEADA (confirmación) | 6 |
| X-5 | KPIs 1–2 (abandono, rendimiento) | por asignar | BLOQUEADA (confirmación + origen de datos) | 10 |
| X-6 | Importación de alumnado + unificar `alumnos`/`fem_alumnos` | por asignar | BLOQUEADA (decisión) | 8 |

### Mejoras recomendadas antes de entregar (opcionales)

| ID | Mejora | Resp. | Estado | h |
|---|---|---|---|---|
| M-3 | Rate limit en `POST /auth/google` y subidas | Adrián | PENDIENTE | 3 |
| M-4 | Vitest + Testing Library en la PWA y en la CI | Aymen | PENDIENTE | 8 |
| M-5 | Auditoría axe-core de las pantallas principales | Aymen | PENDIENTE | 3 |

## Criterios de aceptación por tarea

Las tareas con spec tienen sus criterios completos en ella. Para las demás:

- **T0-1:** `LICENSE` MIT con los dos titulares; README con tabla de capturas de escritorio y móvil generadas con datos del seed.
- **T0-2:** README y `docs/architecture.md` sin referencias a runtime en `Adrian-guardias-ausencias`; ramas obsoletas borradas solo con el acuerdo de ambos.
- **I3-03:** ausencias persistidas con el esquema del contrato de F3-02; transiciones inválidas → 409; `GET /ausencias` propio y de jefatura/admin; auditoría; pytest de estados y permisos.
- **I3-04:** subir justificante antes de terminar la franja → 409; solo el dueño; validación por bytes mágicos.
- **I3-05/I3-06:** PDF con datos autocompletados; firma PNG/JPEG válida incrustada y PDF firmado guardado; base64 inválido o no imagen → 422.
- **I3-07/I3-13:** flujo completo en escritorio y móvil, firma con dedo y ratón.
- **I3-09:** cuadrante por fecha y franja; jefatura asigna, cambia quién cubre y marca cubierta; «Tu día» muestra mis guardias.
- **I3-10/I3-11:** el docente con guardia de destino convivencia ve a los alumnos derivados solo durante su franja (`Europe/Madrid`); cada consulta queda auditada.
- **I3-12:** reutiliza estados, PDF y firma de ausencias; pytest.
- **I3-14:** KPIs 4, 8 y 9 en `/dashboard` solo para directiva/admin.
- **I4-01…I4-08:** ver plan §4.2.

## Registro de sesiones

| Fecha | Quién | Qué se hizo | Pruebas | Resultado |
|---|---|---|---|---|
| 16-12-2026 | Adrián + IA | Análisis integral y plan aprobado; creado este seguimiento; specs F3-01 y F3-02 | — | — |
| 16-12-2026 | Adrián + IA (Sonnet implementa, Opus revisa) | **I3-08 completada:** `guardia_algoritmo.elegir_docentes` (pura), `guardia_service`, `ausencias_consulta.ausentes_en` (adaptador del contrato con Aymen), `GET/POST/PATCH /guardias`, auditoría, `tzdata`. **I3-02 etapa 1:** franjas del centro (`GET/PUT /franjas`), `PUT /usuarios/{id}/horario`, sin horario ficticio (`DEFAULT_HORARIO_DIAS` eliminado), seed con franjas. OpenAPI, `api-contract.md`, `architecture.md`, README y tipo `BloqueHorario.franja` en el front | `backend: .venv/Scripts/python -m pytest -q` · subconjunto `test_guardias*` + `test_horario_franjas` · `yaml.safe_load(openapi.yaml)` · `frontend: npm run lint` · `npm run build` · seed sobre BD `_test` | 133 passed · 57 passed · OK · 0 errores (2 avisos previos) · OK · OK |
| 16-12-2026 | Adrián + IA (subagentes Sonnet por tarea; revisiones Sonnet y Opus) | **I3-09 implementada (falta comprobación manual):** `GET /guardias/{id}/disponibles` con contadores; tipos, servicios y `lib/guardias.ts`; página `/guardias` (cuadrante por franja, días lectivos, mis guardias destacadas); acciones de jefatura (asignar, cambiar quién cubre, marcar cubierta); «Tus guardias de hoy» en Inicio; etiquetas de auditoría. 1 ronda de corrección (carrera al asignar mientras carga) y 1 ola final de menores. Tests de front pendientes de M-4 (Aymen) | `pytest -q` · `npm run lint` · `npm run build` · revisión por tarea + revisión final de rama (Opus) | 139 passed · 0 errores (3 avisos previos en archivos no tocados) · OK · listo para mergear tras la comprobación manual |
