# Seguimiento del desarrollo — Intranet docente

Fuente de verdad del **estado de cada tarea** de este repositorio. Origen: plan aprobado el 16-12-2026 por Adrián y Aymen (copia local fuera del repo: `proyects/PLAN-analisis-y-reparto-2026-12-16.md`). Requisitos: [memoria-proyecto.md](memoria-proyecto.md) §5.

- **Estados:** `PENDIENTE` · `EN CURSO` · `COMPLETADA` (implementada, probada y verificada) · `BLOQUEADA` (con motivo).
- **Responsables:** Adrián (`adrirosel`) · Aymen. La IA trabaja por defecto en tareas de Adrián y no asume las de Aymen.
- **Specs SDD:** `docs/specs/<ID>-<nombre>.md`. Una tarea no se empieza a programar sin spec.
- **Esfuerzo:** horas ideales de una persona, incluidos tests y docs.
- **Cómo actualizar:** cambiar el estado en la tabla, añadir una línea en «Registro de sesiones» con las pruebas ejecutadas y su resultado. Si el código contradice este documento, manda el código.

**Última actualización:** 17-12-2026 · en `main` (PRs #13–#16 mergeados: Fase 3 de Adrián, M-3 e I4-03) · rama `Adrian-fase4-cierre-i4-03`: cierre de **I4-03 (COMPLETADA)** tras la comprobación manual de los criterios 1–8 de [F4-01 §8.1](specs/F4-01-pwa-push-bandeja.md) y dos correcciones (caché con `ignoreVary` y mensaje en castellano si falla el servicio push); criterio 9 (push E2E) en I4-08 con I4-01 · M-3 COMPLETADA ([spec](specs/M-3-rate-limit.md)) · verificación: `250 passed`, `lint` 0 errores, `build` OK, OpenAPI válido. Próxima entrega: **22-12-2026**.

## Fases

| Fase | Contenido (memoria §5.14) | Estado | Notas |
|---|---|---|---|
| 1 — Cimientos | Esquema, temporalización, auth básica, roles mínimos | COMPLETADA | tag `Entrega1` |
| 2 — Núcleo funcional | Tablón, FEM, RRSS, retrasos, emplazamiento, roles completos, onboarding, RMI/compras | EN CURSO | Funcionalidad completa y etiquetada `Entrega2`; faltan requisitos formales T0-1 (vídeos del onboarding: M-16 completada salvo Notificaciones) |
| 3 — Guardias y firma | Guardias + ausencias + firma, convivencia, comisiones, ticket restante | EN CURSO | RMI y compras ya hechos; horarios, guardias, convivencia y KPI 8 completados (I3-02, I3-08…I3-11, I3-14a); resto en tareas I3-* |
| 4 — Integraciones | OAuth completo, Calendar, notificaciones push/email, documentación final | EN CURSO | I4-03 completada (falta su criterio 9 en I4-08); I4-01/I4-02 de Aymen pendientes; I4-04 completada; I4-05 con guardias sincronizadas (falta la fase de ausencias, que depende de I3-03) |

## Tablero de tareas

### Cierre de la Fase 2

| ID | Tarea | Resp. | Estado | Depende de | h | Spec |
|---|---|---|---|---|---|---|
| T0-1 | `LICENSE` MIT + capturas en el README | Aymen | PENDIENTE | — | 3 | — |
| T0-2 | Corregir docs desfasadas + limpiar ramas remotas obsoletas | Adrián | EN CURSO | acuerdo de ambos para borrar ramas | 1,5 | — |
| T0-7 | Comprobar el Anexo + preguntas al profesorado (conjunta, compartida con la web) | Ambos | PENDIENTE | — | 2+2 | — |
| M-16 | Grabar los vídeos del onboarding y poner su `url` en `frontend/src/lib/onboarding.ts` | Adrián | COMPLETADA | spec [M-16](specs/M-16-videos-onboarding.md) · 14 vídeos en `frontend/public/videos/`, reproducidos dentro de la guía. El de Notificaciones queda BLOQUEADO hasta I4-01 (Aymen): guion escrito, se genera con `videos/` cuando exista la bandeja | 4 | — |

### Fase 3 — Guardias y firma

| ID | Tarea | Resp. | Estado | Depende de | h | Spec |
|---|---|---|---|---|---|---|
| I3-01 | Modelo de datos + contrato OpenAPI de la Fase 3 | Ambos (Adrián: horario/franjas/guardias/convivencia · Aymen: ausencias/comisiones/PDF/firma) | COMPLETADA | — | 3+3 | horario, franjas y guardias publicados en OpenAPI (F3-01, F3-02); convivencia publicada en OpenAPI ([F3-04](specs/F3-04-convivencia.md) §5, plan T4); ausencias, comisiones, PDF y firma redactados por Adrián en [F3-05](specs/F3-05-ausencias-comisiones.md) y publicados en OpenAPI (17-12-2026); revisados y aprobados por Aymen el 18-12-2026 sin cambios (PD-5) |
| I3-02 | Horario real editable + franjas del centro + quitar horario ficticio | Adrián | COMPLETADA | I3-01 (parte de Adrián, hecha) | 10 | [F3-01](specs/F3-01-horario-franjas.md): etapa 1 y 2 implementadas y probadas en backend/lint/build y comprobadas manualmente en el navegador |
| I3-03 | Ausencias backend (máquina de estados, tipos, `GET /ausencias`) | Aymen | EN CURSO | I3-01; debe respetar el contrato de ausencias de [F3-02 §Contrato con ausencias](specs/F3-02-guardias.md) | 14 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.1 |
| I3-04 | Justificante (solo tras la guardia) | Aymen | PENDIENTE | I3-03 | 4 | [F3-05](specs/F3-05-ausencias-comisiones.md) RF-4, RF-5 |
| I3-05 | Servicio PDF reutilizable | Aymen | PENDIENTE | I3-03 | 8 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.3 |
| I3-06 | Firma manuscrita en PDF | Aymen | PENDIENTE | I3-05 | 8 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.4 |
| I3-07 | PWA Ausencias + `SignaturePad` | Aymen | PENDIENTE | I3-03…06 | 14 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.5 |
| I3-08 | Algoritmo de guardias por rondas + endpoints + tests | Adrián | COMPLETADA | I3-02 (etapa 1, hecha); la prueba con ausencias reales de I3-03 se hace en I3-16 | 18 | [F3-02](specs/F3-02-guardias.md) |
| I3-09 | PWA Guardias + «Tu día» | Adrián | COMPLETADA | I3-08 ✔ · tests automáticos de front pendientes de M-4 (Aymen) | 12 | [F3-03](specs/F3-03-pwa-guardias.md) · plan: [2026-12-16-I3-09-pwa-guardias](plans/2026-12-16-I3-09-pwa-guardias.md) |
| I3-10 | Aula de convivencia backend (vista solo en su hora, auditada) | Adrián | COMPLETADA | I3-02 etapa 2 (`destino` en el horario, D-1) · contrato I3-01 | 12 | [F3-04](specs/F3-04-convivencia.md) (Aprobada) · plan T5–T6 |
| I3-11 | PWA convivencia | Adrián | COMPLETADA | I3-10 | 8 | [F3-04](specs/F3-04-convivencia.md) §7 · plan T7–T8: implementada, lint/build OK y comprobada manualmente en el navegador |
| I3-12 | Comisiones de servicio backend | Aymen | PENDIENTE | I3-05, I3-06 | 8 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.2 |
| I3-13 | PWA comisiones | Aymen | PENDIENTE | I3-07, I3-12 | 6 | [F3-05](specs/F3-05-ausencias-comisiones.md) §5.5 |
| I3-14a | KPI 8 (uso del aula de convivencia) en el panel de Dirección | Adrián | COMPLETADA | I3-10 | 4 | [F3-04](specs/F3-04-convivencia.md) RF-11 · plan T9: backend/tests/panel implementados y comprobados manualmente en el navegador |
| I3-14b | KPIs 4 y 9 en el panel de Dirección | Adrián | COMPLETADA | PD-4 decidida en [F3-06](specs/F3-06-enganches-ausencias-kpis.md) §4; probados con datos de prueba: se llenan solos cuando I3-03 e I3-12 (Aymen) escriban `ausencias` y `comisiones` | 4 | [F3-06](specs/F3-06-enganches-ausencias-kpis.md) |
| I3-16 | Integración E2E Fase 3 + tag `Entrega3` | Ambos | PENDIENTE | todas F3 | 3+3 | — |
| I3-17 | Revisión cruzada de PRs | Ambos | PENDIENTE | — | 4+4 | — |

### Fase 4 — Integraciones

| ID | Tarea | Resp. | Estado | Depende de | h |
|---|---|---|---|---|---|
| I4-01 | Notificaciones backend + Web Push | Aymen | PENDIENTE | I3-02, I3-08 | 14 |
| I4-02 | Email (responsable de ticket + canal alternativo) + Mailpit | Aymen | PENDIENTE | I4-01 | 8 |
| I4-03 | Service worker + bandeja + suscripción en Perfil | Adrián | COMPLETADA | contrato de notificaciones (ya existe) · spec [F4-01](specs/F4-01-pwa-push-bandeja.md): criterios 1–8 comprobados el 17-12-2026 (§8.1); el criterio 9 (estado `activo` real, `DELETE` 204 y push E2E) se comprueba en I4-08 con I4-01 (Aymen). La bandeja muestra «no disponible» hasta que exista el backend de notificaciones | 12 |
| I4-04 | OAuth completo (permisos incrementales, token cifrado) | Adrián | COMPLETADA | spec [F4-02](specs/F4-02-oauth-completo-calendar.md) Aprobada (decisiones Q1–Q14 de Adrián); implementada, 303 passed y verificada con cuenta real el 17-12-2026 (§11.1) | 8 |
| I4-05 | Google Calendar (guardias y ausencias) | Adrián | EN CURSO | fase A (guardias) COMPLETADA y verificada con cuenta real (F4-02 §11.1); fase B (ausencias) espera a I3-03 (Aymen) | 10 |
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
| M-3 | Rate limit en `POST /auth/google` y subidas ([spec](specs/M-3-rate-limit.md)) | Adrián | COMPLETADA | 3 |
| M-4 | Vitest + Testing Library en la PWA y en la CI | Aymen | PENDIENTE | 8 |
| M-5 | Auditoría axe-core de las pantallas principales | Aymen | PENDIENTE | 3 |

### Pendientes de decisión surgidos en la Fase 3

| ID | Tema | Origen | Estado |
|---|---|---|---|
| PD-1 | Asignar personal auxiliar (p. ej. secretaría) a guardias ordinarias cuando no hay docentes disponibles | D-6 (entrevista 17-12-2026) | PENDIENTE DE DECISIÓN (fuera de la Fase 3) |
| PD-2 | Ausencia de un docente con guardia de recreo | D-22 | PENDIENTE DE DECISIÓN |
| PD-3 | Plazo de conservación de derivaciones, asistencias y auditoría (RGPD) | D-19 | PENDIENTE DE DECISIÓN |
| PD-4 | Cálculo de los KPIs 4 y 9 | D-31, [F3-04 §11](specs/F3-04-convivencia.md) | DECIDIDA el 18-12-2026 en [F3-06](specs/F3-06-enganches-ausencias-kpis.md) §4 (Aymen puede proponer cambios con un PR a la spec) |
| PD-5 | Decisiones D-1…D-11 de [F3-05 §11](specs/F3-05-ausencias-comisiones.md) (estado `anulada`, extraescolar, límites de fechas, comisión genera guardias…) | F3-05 | DECIDIDA el 18-12-2026: Aymen aprueba F3-05 y acepta D-1…D-11 sin cambios |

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
- **I3-14a/I3-14b:** KPI 8 (F3-04 RF-11) y KPIs 4 y 9 en `/dashboard` solo para directiva/admin.
- **I4-01…I4-08:** ver plan §4.2.

## Registro de sesiones

| Fecha | Quién | Qué se hizo | Pruebas | Resultado |
|---|---|---|---|---|
| 16-12-2026 | Adrián + IA | Análisis integral y plan aprobado; creado este seguimiento; specs F3-01 y F3-02 | — | — |
| 16-12-2026 | Adrián + IA (Sonnet implementa, Opus revisa) | **I3-08 completada:** `guardia_algoritmo.elegir_docentes` (pura), `guardia_service`, `ausencias_consulta.ausentes_en` (adaptador del contrato con Aymen), `GET/POST/PATCH /guardias`, auditoría, `tzdata`. **I3-02 etapa 1:** franjas del centro (`GET/PUT /franjas`), `PUT /usuarios/{id}/horario`, sin horario ficticio (`DEFAULT_HORARIO_DIAS` eliminado), seed con franjas. OpenAPI, `api-contract.md`, `architecture.md`, README y tipo `BloqueHorario.franja` en el front | `backend: .venv/Scripts/python -m pytest -q` · subconjunto `test_guardias*` + `test_horario_franjas` · `yaml.safe_load(openapi.yaml)` · `frontend: npm run lint` · `npm run build` · seed sobre BD `_test` | 133 passed · 57 passed · OK · 0 errores (2 avisos previos) · OK · OK |
| 16-12-2026 | Adrián + IA (subagentes Sonnet por tarea; revisiones Sonnet y Opus) | **I3-09 completada:** `GET /guardias/{id}/disponibles` con contadores; tipos, servicios y `lib/guardias.ts`; página `/guardias` (cuadrante por franja, días lectivos, mis guardias destacadas); acciones de jefatura (asignar, cambiar quién cubre, marcar cubierta); «Tus guardias de hoy» en Inicio; etiquetas de auditoría. Comprobación manual operativa en escritorio y móvil; tests automáticos de front pendientes de M-4 (Aymen) | `pytest -q` · `yaml.safe_load(openapi.yaml)` · `npm run lint` · `npm run build` · comprobación manual Tarea 7 | 139 passed · OK · 0 errores (3 avisos previos en archivos no tocados) · OK · OK |
| 17-12-2026 | Adrián + IA (Opus) | Auditoría de solo lectura del repositorio y entrevista de requisitos (decisiones D-1…D-31). Ampliada [F3-01 §11](specs/F3-01-horario-franjas.md) (etapa 2) y creada [F3-04](specs/F3-04-convivencia.md) (convivencia + KPI 8). Plan [2026-12-17](plans/2026-12-17-fase3-horarios-convivencia.md) con tareas T1–T10. I3-14 dividida en I3-14a/I3-14b. Sin cambios de código | — (solo documentación) | Pendiente de aprobación |
| 17-12-2026 | Adrián + IA (Opus orquesta y revisa; subagentes Sonnet implementan; revisión de seguridad de T6 con Opus) | Ejecución del plan T1–T8: franjas con `tipo` y cascada idempotente; horario con `destino`, recreos, unicidad de convivencia, control de versión y permisos de jefatura (sin exponer DNI/teléfono); página Administración → Horarios; contrato OpenAPI de convivencia; backend de derivaciones (solapes serializados, edición con `rev`, deshacer seguro); acceso al aula con reloj inyectable en `Europe/Madrid`, sustituciones, asistencia, cuadrante y mis-franjas; PWA de convivencia (jefatura y aula del docente). Cada tarea con revisión independiente y rondas de corrección. Detalle y decisiones: ledger local `.superpowers/sdd/…/progress.md` y specs F3-01 §11 y F3-04 | `docker compose exec -T backend python -m pytest -q` · YAML OpenAPI · `npm run lint` · `npm run build` | 238 passed (línea base 139) · OK · 0 errores (4 avisos, 1 nuevo falso positivo en AulaPanel) · OK · comprobación manual en navegador PENDIENTE (T10) |
| 17-12-2026 | Adrián + IA | **T9 y T10 (KPI 8, detalles menores, seguridad y cierre):** `GET /dashboard/convivencia` (`dashboard_service.get_convivencia`) + 6 tests TDD (`test_dashboard_convivencia.py`); `ConvivenciaPanel.tsx` y tarjeta KPI 8 disponible en `DireccionPage.tsx`. Detalles menores resueltos: 404 al quitar sustitución cierra diálogo, franjas con hora en `DerivacionesPanel`, aviso `set-state-in-effect` resuelto en `AulaPanel`, E302 en `convivencia_acceso.py`, `FranjaConvivencia.via` con `null` en `enum` OpenAPI, `HTTP_422_UNPROCESSABLE_CONTENT` en Fase 3, etiquetas de auditoría en `labels.ts`. Revisión de seguridad sobre `23bc5b6..HEAD` documentada en F3-04 §13 (spec Aprobada). `I3-10` → `COMPLETADA`; `I3-02`, `I3-11`, `I3-14a` en `EN CURSO` solo a falta de comprobación manual interactiva con Google OAuth en `localhost:5173` (desplegada y sembrada con `seed_demo`) | `docker compose exec -T backend python -m pytest -q` · YAML OpenAPI · `npm run lint` · `npm run build` · `seed_demo` (`_test` e `intranet_docente`) · `GET /health` y `http://localhost:5173/` · revisión seguridad `23bc5b6..HEAD` | 244 passed (11 avisos; antes 37) · OK · 0 errores (3 avisos previos) · OK · OK · HTTP 200 · sin hallazgos críticos · comprobación manual en navegador pendiente de sesión Google OAuth |
| 17-12-2026 | Adrián + IA | Documentación contrastada con el código y corregida. Cierre de I3-02, I3-11 e I3-14a tras la comprobación manual en el navegador hecha por Adrián | `npm run lint` · `npm run build` · comprobación manual (Adrián) | 0 errores (3 avisos previos) · OK · OK |
| 17-12-2026 | Adrián + IA (Opus) | Specs en borrador [F4-01](specs/F4-01-pwa-push-bandeja.md) (I4-03: service worker, push en el dispositivo, bandeja y contador; fija el payload push que debe enviar I4-01 de Aymen) y [M-3](specs/M-3-rate-limit.md) (rate limit con Redis). Plan [2026-12-17-fase4-push-rate-limit](plans/2026-12-17-fase4-push-rate-limit.md) con T1–T6 y orden de las subfases siguientes. Sin cambios de código | — (solo documentación) | Pendiente de aprobación |
| 17-12-2026 | Adrián + IA (Opus orquesta y revisa; Sonnet implementa) | **M-3 completada:** `app/core/rate_limit.py` (ventana fija Redis, `INCR` + `EXPIRE NX`, fail-open), `429` + `Retry-After` en `POST /auth/google` (60/300 s por IP tras la revisión final, por el NAT del centro) y subida de adjuntos (20/600 s por usuario), ajustes `RATE_LIMIT_*`, OpenAPI y contrato, 6 tests. **I4-03 implementada (EN CURSO):** `public/sw.js` (caché de shell, API nunca cacheada, `push` y `notificationclick` con destino validado; tras la revisión final, caché `intranet-shell-v2` con assets del build y logos, e `index.html` refrescado en cada navegación), `lib/pwa.ts`, `lib/push.ts`, panel «Avisos en este dispositivo» en Perfil (`VITE_VAPID_PUBLIC_KEY`), baja de suscripción al cerrar sesión, página `/notificaciones` y contador de no leídas en navegación. Docs: architecture, api-contract (payload push, PD-F4-1), README. Pendiente: comprobación manual en navegador (criterios 5–7) y push E2E (criterio 9, I4-08 con I4-01) | `.venv/Scripts/python -m pytest -q` · `yaml.safe_load(openapi.yaml)` · `npm run lint` · `npm run build` | 250 passed (11 avisos) · OK · 0 errores (4 avisos: 3 previos + 1 `set-state-in-effect` en `AvisosPushPanel`) · OK |
| 17-12-2026 | Adrián + IA (Opus) | **Cierre de I4-03.** Auditoría (la PR #16 ya estaba en `main`; seguimiento y plan desfasados, corregidos). Comprobación manual con el build de producción en `localhost:5173` contra el backend real (Brave 159, clave VAPID de prueba solo local): criterios 1–8 de F4-01 OK (detalle en §8.1). Defectos encontrados y corregidos (spec primero): 1) `sw.js` no encontraba en caché CSS/JS servidos con `Vary: Origin` → `caches.match(…, { ignoreVary: true })` y caché `intranet-shell-v3`; 2) si `pushManager.subscribe()` falla, el toast mostraba el error técnico en inglés → mensaje en castellano. F4-01 §8: la parte de los criterios 5 y 6 que necesita backend operativo pasa al criterio 9 (aprobado por Adrián). Nuevo PD-F4-2 (reasignar `endpoint` de otro usuario) para I4-01 | `node` sobre `dist/sw.js` (21 casos de `destinoSeguro`/`leerPayload`) · comprobación manual en navegador (Claude in Chrome + Adrián en DevTools → Push) · `.venv/Scripts/python -m pytest -q` · `yaml.safe_load(openapi.yaml)` · `npm run lint` · `npm run build` | 21/21 OK · criterios 1–8 OK · 250 passed (11 avisos) · OK · 0 errores (4 avisos previos) · OK |
| 17-12-2026 | Adrián + IA (Opus) | Spec en borrador [F4-02](specs/F4-02-oauth-completo-calendar.md) (I4-04 + I4-05): 13 preguntas para el profesorado (T0-7) con propuesta por defecto, requisitos, contrato, seguridad y plan T1–T7. Sin cambios de código | — (solo documentación) | Pendiente de respuestas de T0-7 y aprobación de Adrián |
| 17-12-2026 | Adrián + IA (Opus orquesta y revisa; subagentes Sonnet implementan) | **F4-02 (I4-04 + I4-05 fase A).** Adrián responde Q1–Q14 (Q14 nueva) y aprueba la spec. Implementado: contrato OpenAPI `/integraciones/google-calendar` (4 operaciones), cifrado AES-256-GCM con anillo de claves y script de rotación, conexión OAuth (flujo de código GIS, `state` de un solo uso en Redis, cuenta ligada al login, ámbito `calendar.app.created`), desconexión con revocación y cola de revocaciones, desactivación por admin, exportación RGPD, sincronización de guardias con outbox, id de evento determinista, reintentos y trabajador en el `lifespan`, panel «Google Calendar» en Perfil con texto informativo. Revisión Opus: dos ajustes de spec (refresh_token y pendientes al desconectar) y un defecto encontrado en el navegador (la ventana de Google se abría tras esperar a la red → ahora el `state` se pide al marcar la casilla). Prueba en navegador con configuración ficticia temporal: estados `no-configurado` y `desconectado`, información obligatoria, `state` en Redis con TTL 600 s, ventana abierta con activación del usuario | `pytest -q` · YAML OpenAPI · `npm run lint` · `npm run build` · backend en Docker (`/health`, 401 sin token) · `scripts.rotar_clave_google` · comprobación en navegador (Claude in Chrome) | 303 passed (31 + 22 tests nuevos) · OK · 0 errores (4 avisos previos) · OK · OK · mensaje controlado sin claves · OK; prueba con cuenta real pendiente (criterio 10) |
| 17-12-2026 | Adrián + IA (Opus) | **Prueba real de F4-02** con el proyecto `intranet-docente-calendar-dev` (Testing) y la cuenta de Adrián: conexión (permisos mínimos, token cifrado, calendario creado, auditoría), guardia asignada desde la PWA → evento en Google Calendar (comprobado por Adrián), cambio de quién cubre (borrado) y vuelta (recreado sin duplicado), desconexión con revocación aceptada. Detectado en la preparación: una clave mal formada en `GOOGLE_TOKEN_KEYS` detiene el arranque con un mensaje claro (comportamiento esperado). Datos de prueba borrados. **I4-04 COMPLETADA**; I4-05 fase A completada (fase B pendiente de I3-03) | comprobación manual en navegador + consultas a Mongo y logs del backend | Criterios 1–10 de F4-02 OK (§11.1) |
| 17-12-2026 | Adrián + IA (Opus) | **I3-01, parte de ausencias y comisiones:** spec en borrador [F3-05](specs/F3-05-ausencias-comisiones.md) (máquina de estados única con `anulada`, alta por horas y extraescolar, justificante tras el fin, PDF ReportLab, firma manuscrita validada, comisiones, enganches G-1…G-8 con dueño, criterios CA-1…CA-12). Publicado en `openapi.yaml` (`/ausencias*` rehecho, `/comisiones*` nuevo, 501 de AutoFirma), `api-contract.md`, `roles-and-permissions.md`, `architecture.md` y F4-02 RF-16. Detectados para G-7/G-8: la exportación RGPD busca ausencias por `usuario_id` y «Ausencias hoy» usa UTC y cuenta anuladas | YAML cargado con PyYAML; `$ref` resueltos; `operationId` únicos; etiquetas declaradas (solo docs: sin pytest) | OK; spec pendiente de revisión de Aymen |
| 18-12-2026 | Adrián + IA (Opus) | **M-16:** spec [M-16](specs/M-16-videos-onboarding.md) con 15 guiones (14 + Notificaciones bloqueado). Carpeta `videos/`: voz ElevenLabs (Liam, `eleven_v4`, plan gratuito, 5.663 caracteres), grabación con Playwright sobre backend aislado (`intranet_videos`, puerto 8001) y montaje con Remotion. 14 MP4 1080p de 26–48 s revisados fotograma a fotograma. `onboarding.ts`: resúmenes y duraciones reales, entradas nuevas `notificaciones`, `convivencia`, `horarios-admin`. Decisión de Adrián: verlos dentro de la intranet (~79 MB en `frontend/public/videos/`, con portada); la guía los abre en un `Modal` nuevo tamaño `xl` con `<video controls>`; el service worker no los cachea. **M-16 completada** (Notificaciones bloqueado por I4-01) | `npm run lint` · `npm run build` · revisión visual de los 14 vídeos · Playwright en `/bienvenida`: 14 botones, reproduce `anuncios.mp4` (1920 px, 41,7 s) y al cerrar el diálogo no queda ningún `<video>` | 0 errores (4 avisos previos) · OK · OK · OK |
| 18-12-2026 | Adrián + IA (Opus planifica, aprueba por delegación de Adrián e implementa) | **F3-06:** enganches de guardias con ausencias y comisiones según el contrato de F3-05: G-1 (`ausentes_en` sin anuladas y con `comisiones`), G-2 (`guardia_service.retirar_guardias_de`, 409 con guardias cubiertas, conserva huecos con otro expediente vigente; la cola de Calendar borra los eventos huérfanos), G-7 (exportación RGPD por `docente_id` + `comisiones`), G-8 («Ausencias hoy»: docentes distintos, sin anuladas, día de Madrid). **I3-14b COMPLETADA:** `GET /dashboard/ausencias` (KPI 4) y `GET /dashboard/comisiones` (KPI 9), paneles en Dirección y cifra «Ausencias hoy» visible. OpenAPI y `api-contract.md`. G-4 (Calendar de ausencias) queda para después de I3-03 | `.venv/Scripts/python -m pytest -q` · `npm run lint` · `npm run build` · YAML OpenAPI (operationId únicos) | 315 passed (12 tests nuevos) · 0 errores (4 avisos previos) · OK · OK |
| 18-12-2026 | Adrián + IA (Opus) | **IA-1 COMPLETADA** ([spec](specs/IA-1-prompt-rrss.md)): aclarado por Adrián que no hay proveedor de IA real; el ticket RRSS lleva un prompt que el administrador copia en una IA. Proveedor `prompt` nuevo y por defecto (`plantilla` sigue disponible); en la PWA, «Prompt para la IA» con «Copiar prompt». Docs: api-contract, architecture, memoria-proyecto | `.venv/Scripts/python -m pytest -q` · `npm run lint` · `npm run build` | 305 passed (2 tests nuevos) · 0 errores (4 avisos previos) · OK |
| 18-12-2026 | Adrián + IA (Opus) | **Corrección F4-01 (RF-1, RF-1b nuevo):** con el servidor de desarrollo parado, al recargar la página quedaba en blanco porque el service worker, registrado también en desarrollo, devolvía el `index.html` de Vite guardado en caché. Ahora el SW solo se registra en el build de producción; en desarrollo se da de baja cualquier SW anterior y se borran las cachés `intranet-shell-*`, y el panel de avisos push indica que solo funcionan con la versión compilada | `npm run lint` · `npm run build` · navegador: SW antiguo registrado a mano en `localhost:5173` → recarga → 0 registros y 0 cachés; servidor parado → «conexión rechazada» (antes, página en blanco); `npm run preview` en 4173 → SW registrado y caché `intranet-shell-v3` | 0 errores (4 avisos previos) · OK · OK · OK · OK |
