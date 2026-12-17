# Fase 3 — Editor de horarios, aula de convivencia y KPI 8: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** cerrar I3-02 (editor de horarios), I3-01 (contrato de convivencia), I3-10 (backend de convivencia), I3-11 (PWA de convivencia) e I3-14a (KPI 8).

**Architecture:** el horario embebido en `usuarios` gana `destino` en los bloques de guardia, `tipo` en las franjas y control de versión. La convivencia es un módulo nuevo (`convivencia_service` + `convivencia_acceso`) que decide el acceso en el servidor con el horario, las sustituciones, `ausentes_en` y un reloj inyectable en `Europe/Madrid`. La PWA añade la página Administración → Horarios, la ruta `/convivencia` y una sección en el panel de Dirección.

**Tech Stack:** FastAPI + Motor + Pydantic v2 + pytest/httpx (Mongo y Redis reales, BD `_test`) · React 19 + TypeScript + Vite + react-router 8 + lucide-react, sin dependencias nuevas.

**Spec:** [F3-01 §11](../specs/F3-01-horario-franjas.md#11-etapa-2--editor-de-horarios-en-la-pwa-ampliación-aprobada-el-17-12-2026) · [F3-04](../specs/F3-04-convivencia.md) (decisiones D-1…D-31 en su §12).

**Responsable:** Adrián. **Rama:** `Adrian-fase3-horarios-convivencia` desde `main` (crearla solo con la aprobación de Adrián). **Sin commits ni push** salvo petición expresa de Adrián (CLAUDE.md): el paso de cierre de cada tarea es la revisión del diff por el orquestador.

## Global Constraints

- Stack fijo de `AGENTS.md`; ninguna dependencia nueva (backend ni frontend).
- Routers finos; lógica en `services/`. Errores `{detail}` con `HTTPException`.
- Todo endpoint nuevo o cambiado: `openapi/openapi.yaml`, `docs/api-contract.md`, esquemas y tests en el mismo cambio.
- Roles solo de la lista oficial; identidad y roles siempre del JWT/Mongo (`require_roles`, `CurrentActiveUser`), nunca del cuerpo ni de parámetros.
- Mutaciones auditadas con `auditoria_service.record_required` (503 si falla).
- Hora del centro: `ZoneInfo("Europe/Madrid")` con `astimezone`; prohibido sumar o restar horas a mano.
- Entradas Pydantic con `extra="forbid"`; textos recortados.
- Frontend: sin `dangerouslySetInnerHTML`; nada de convivencia en `localStorage`; la UI oculta acciones pero el servidor decide.
- Verificación: `backend/.venv/Scripts/python -m pytest -q` (requiere `docker compose up -d mongo redis`), `frontend: npm run lint` y `npm run build`, `python -c "import yaml; yaml.safe_load(open('openapi/openapi.yaml', encoding='utf-8'))"`.
- Límite de uso: antes de lanzar cada tarea, el orquestador comprueba el consumo; si queda poco de la franja de 5 horas, se detiene y deja en el seguimiento un resumen corto de lo que falta.

## Review Focus

1. **Bordes de franja y cambio de hora:** `inicio` inclusivo, `fin` exclusivo, lunes tras el cambio de hora → acceso por hora local. Tests en la Tarea 6.
2. **Acceso horizontal en el aula:** un docente con guardia de convivencia en otra franja, un titular desplazado por sustituto o con ausencia, o una `derivacion_id` ajena en `PUT /aula/asistencias` no obtienen datos (403/404). Tests en la Tarea 6.
3. **Cascada de franjas sobre horarios con bloques antiguos sin `franja`:** no deben romperse ni modificarse. Test en la Tarea 1 (`test_put_franjas_cambio_hora_propaga_a_horarios` incluye un bloque sin `franja`).
4. **Regresión en guardias ordinarias:** el docente de convivencia no entra en `disponibles()`, y los horarios antiguos sin `destino` siguen funcionando como ordinarios. Tests en la Tarea 2.
5. **Pérdida silenciosa de horario al editar dos personas a la vez:** 409 por versión y la rejilla lo muestra sin perder lo editado en pantalla. Test en la Tarea 2 y comprobación manual en la Tarea 3.

## Orden y paralelismo

```
T1 → T2 → ┬→ T3 (PWA horarios) ─────────────┐
          └→ T4 (contrato) → T5 → T6 → ┬→ T7 → T8 → T10
                                       └→ T9 (KPI 8 backend+panel) ┘
```

- T3 ∥ T4: T3 solo toca `frontend/`; T4 solo `openapi/` y `docs/`. Ningún archivo en común.
- T9 ∥ T7: T9 toca `dashboard_*` y `pages/direccion/`; T7 `pages/convivencia/` y `services/convivencia.ts`. **`services/types.ts` es compartido**: T9 añade sus tipos en `services/types.ts` solo después de que T7 termine, o los define en su panel (decisión del orquestador al lanzar).
- El resto es secuencial porque comparte `usuario_service`, `guardia_service`, `openapi.yaml` o el módulo de convivencia.

| Tarea | Spec | Agente | Estado |
|---|---|---|---|
| T1 Franjas: `tipo` y cascada | F3-01 §11.1 | Sonnet | COMPLETADA (17-12, pytest 144 passed) |
| T2 Horario: `destino`, recreo, unicidad, versión, permisos jefatura | F3-01 §11.2–11.4 | Sonnet | COMPLETADA (17-12, pytest 158 passed) |
| T3 PWA Administración → Horarios | F3-01 §11.5 | Sonnet | IMPLEMENTADA (lint/build OK; comprobación manual pendiente en T10) |
| T4 Contrato OpenAPI de convivencia (I3-01) | F3-04 §5 | Sonnet | COMPLETADA (17-12, YAML OK, test_api 12 passed) |
| T5 Backend derivaciones | F3-04 RF-1…RF-5 | Sonnet | COMPLETADA (17-12, pytest 189 passed) |
| T6 Backend acceso al aula, sustituciones, asistencia, cuadrante | F3-04 RF-6…RF-10 | Sonnet | COMPLETADA (17-12, pytest 238 passed; revisión de seguridad Opus sin hallazgos críticos) |
| T7 PWA convivencia: jefatura | F3-04 §7 | Sonnet | IMPLEMENTADA (lint/build OK; comprobación manual pendiente en T10) |
| T8 PWA convivencia: aula del docente + «Tu día» | F3-04 §7 | Sonnet | IMPLEMENTADA (lint/build OK; comprobación manual pendiente en T10) |
| T9 KPI 8 backend + panel (I3-14a) | F3-04 RF-11 | Sonnet / Hydrogen | COMPLETADA (17-12, pytest 244 passed, lint/build OK) |
| T10 Integración, revisión de seguridad y cierre | todas | Opus / Hydrogen | COMPLETADA (17-12; comprobación manual interactiva pendiente de sesión OAuth Google del usuario) |

Cada tarea la implementa un subagente Sonnet con el texto de su tarea, la spec y las Global Constraints. El orquestador (Opus) revisa el diff línea a línea, ejecuta las pruebas, pide correcciones y actualiza `docs/seguimiento.md` antes de pasar a la siguiente.

---

### Task 1: Franjas con `tipo` y cambios de hora en cascada

**Files:**
- Modify: `backend/app/models/franja.py`, `backend/app/services/franja_service.py`, `backend/app/api/franjas.py`
- Test: `backend/tests/test_horario_franjas.py`

**Interfaces:**
- Produces: `Franja.tipo: Literal["lectiva", "recreo"] = "lectiva"`; `franja_service.reemplazar(db, franjas, actor) -> tuple[list[Franja], list[Franja], list[str]]` (antes, después, ids propagados); `franja_service.lectivas(db) -> list[Franja]`.

- [ ] **Step 1: Write the failing tests** `test_put_franjas_cambio_hora_propaga_a_horarios` (un usuario con bloques de franja `"2"` y un bloque antiguo sin `franja`; `PUT` con `"2"` 09:15–10:05 → 200; `GET /usuarios/{id}/horario` devuelve el bloque de `"2"` con `inicio == "09:15"`; el bloque sin `franja` queda intacto; la auditoría `franjas.put` tiene `detalle.propagadas == ["2"]`), `test_put_franjas_eliminar_en_uso_409`, `test_put_franjas_pasar_a_recreo_con_clase_409`, `test_franja_sin_tipo_se_lee_lectiva` (insertar el documento `configuracion/franjas` sin `tipo` → `GET /franjas` devuelve `tipo == "lectiva"`). Eliminar `test_put_franjas_conflicto_con_horario_existente_409`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_horario_franjas.py -q` → los nuevos FAIL.
- [ ] **Step 3: Implement.** `_ids_en_conflicto` pasa a devolver solo los ids eliminados y los que pasan a `recreo` con algún bloque `tipo != "guardia"` (409). La cascada se aplica con `update_many` por día, usando `array_filters=[{"b.franja": id}]` y `$set` de `horario.<dia>.$[b].inicio/fin`, después de guardar la configuración. `usuario_service.get_horario` ordena los bloques de cada día por `inicio`, porque la cascada puede alterar el orden. El router añade `propagadas` al `detalle`.
- [ ] **Step 4: Run** la suite completa → PASS (incluido `test_guardias*`).
- [ ] **Step 5: Revisión del orquestador** y fila en el seguimiento.

### Task 2: Horario con `destino`, reglas de recreo, unicidad de convivencia, versión y permisos de jefatura

**Files:**
- Modify: `backend/app/models/usuario.py`, `backend/app/services/usuario_service.py`, `backend/app/api/usuarios.py`, `backend/app/services/guardia_service.py`, `backend/scripts/seed_demo.py`, `openapi/openapi.yaml`, `docs/api-contract.md`, `docs/roles-and-permissions.md`
- Test: `backend/tests/test_horario_franjas.py`, `backend/tests/test_guardias.py`

**Interfaces:**
- Consumes: `Franja.tipo` (T1).
- Produces: `BloqueHorario.destino: Literal["ordinaria","convivencia"] | None`; `BloqueHorarioIn.destino` (igual); `HorarioPut.version: int` (obligatorio, `ge=0`); `Horario.version: int`; `usuario_service.put_horario(db, user_id, payload) -> tuple[Horario, Horario]` (sin cambio de firma). En Mongo: `usuarios.horario_version`. Los bloques `guardia` se guardan siempre con `destino` (por defecto `"ordinaria"`) y en la lectura se rellena `"ordinaria"` si falta.

- [ ] **Step 1: Write the failing tests** de F3-01 §11.7: `test_put_horario_destino_sin_guardia_422`, `test_put_horario_clase_en_recreo_422`, `test_put_horario_convivencia_en_recreo_422`, `test_put_horario_guardia_recreo_valida`, `test_put_horario_convivencia_ocupada_409` (assert de que `detail` contiene el nombre del otro docente), `test_put_horario_convivencia_mismo_usuario_se_puede_reguardar`, `test_put_horario_version_obsoleta_409` (dos `PUT` con `version` 0 → 200 y 409; el `GET` devuelve el primero y `version == 1`), `test_put_horario_sin_version_422`, `test_permisos_jefatura_horarios_y_usuarios` (CA-13 completo), `test_bloque_guardia_sin_destino_se_lee_ordinaria`; en `test_guardias.py`, `test_guardia_convivencia_no_esta_disponible`. Adaptar los `PUT` existentes para que envíen `version`.
- [ ] **Step 2: Run** → los nuevos FAIL.
- [ ] **Step 3: Implement.** El orden de las comprobaciones en `put_horario` es este: 404 → 409 sin franjas → 422 de validación por bloque → 409 convivencia ocupada (`find_one` de otro `_id` con `horario.<dia>` `$elemMatch {franja, tipo: "guardia", destino: "convivencia"}`) → escritura condicional `{_id, horario_version: v}` (para `v == 0`, `$in: [0, null]` o `$exists: false`), con `$set` del horario y `$inc: {horario_version: 1}`; si `matched_count == 0` y el usuario existe → 409 por versión. Router: `require_roles("admin", "jefatura")` en `PUT .../horario` y `GET /usuarios`; `GET .../horario` admite `admin`, `jefatura` o el propio usuario; auditoría con `usuario_id` del actor. `guardia_service.disponibles` añade `"destino": {"$ne": "convivencia"}` al `$elemMatch`. Seed: las franjas de recreo `R1` (10:05–10:30) y `R2` (12:20–12:40) con `tipo: "recreo"`, si encajan sin solapes con su constante `FRANJAS`; si no, ajustar `FRANJAS` a esas horas. Una guardia de convivencia por franja lectiva repartida entre docentes del seed. OpenAPI, `api-contract.md` y matriz de roles según F3-01 §11.4.
- [ ] **Step 4: Run** la suite completa, el `yaml.safe_load` del OpenAPI y `python -m scripts.seed_demo` contra la BD `_test` → PASS.
- [ ] **Step 5: Revisión del orquestador**, incluida la comprobación de que un docente no puede elevar privilegios con `GET /usuarios`.

### Task 3: PWA Administración → Horarios

**Files:**
- Create: `frontend/src/pages/horarios/HorariosPage.tsx`, `frontend/src/pages/horarios/RejillaHorario.tsx`, `frontend/src/pages/horarios/BloqueModal.tsx`, `frontend/src/pages/horarios/FranjasPanel.tsx`, `frontend/src/lib/horarioEditor.ts`
- Modify: `frontend/src/services/types.ts`, `frontend/src/services/usuarios.ts`, `frontend/src/services/modulos.ts`, `frontend/src/lib/permissions.ts`, `frontend/src/lib/navigation.ts`, `frontend/src/App.tsx`, `frontend/src/pages/UsuariosPage.tsx`, `frontend/src/pages/guardias/GuardiasPage.tsx`, `frontend/src/components/DiaTimeline.tsx`, `frontend/src/pages/HorarioPage.tsx`, `frontend/src/styles/pages.css`

**Interfaces:**
- Consumes: el contrato de la T2 (`Horario.version`, `destino`, `Franja.tipo`).
- Produces: las capacidades `'horarios.editar'` (`admin`, `jefatura`) y `'franjas.editar'` (`admin`); los servicios `listUsuarios(params)`, `fetchHorarioUsuario(id)`, `putHorarioUsuario(id, payload: HorarioPutPayload)` y `putFranjas(franjas)`; los helpers puros de `lib/horarioEditor.ts`: `aPayload(horario, cambios) -> HorarioPutPayload`, `siguienteIdFranja(franjas, tipo) -> string` y `diasConCambios(...)`.

- [ ] **Step 1: Implement** la página según F3-01 §11.5: la ruta `/admin/horarios` protegida por `RequireRole` con `horarios.editar`, la entrada «Horarios» en el grupo de Administración, la pestaña de franjas solo con `franjas.editar` y el parámetro `?usuario=` para preseleccionar. El aviso de cambios sin guardar usa `beforeunload` y el bloqueo de navegación de react-router. Ante un 409 por versión se mantienen los cambios en pantalla y se ofrece «Recargar». Las franjas `recreo` no se muestran en `GuardiasPage`. `DiaTimeline` y `HorarioPage` muestran los recreos y la etiqueta «Guardia · Aula de convivencia».
- [ ] **Step 2: Run** `npm run lint` (0 errores nuevos) y `npm run build` → OK.
- [ ] **Step 3: Comprobación manual** con el seed:
  - admin crea y edita un horario y guarda;
  - jefatura edita un horario y no ve la pestaña de franjas;
  - dos pestañas editan el mismo horario: la segunda recibe 409;
  - guardar una convivencia ocupada muestra el 409 con el nombre;
  - vista móvil (375 px);
  - cambiar la hora de una franja actualiza la rejilla.

  Los resultados se anotan en el seguimiento.
- [ ] **Step 4: Revisión del orquestador.**

### Task 4: Contrato de convivencia (I3-01)

**Files:**
- Modify: `openapi/openapi.yaml`, `docs/api-contract.md`, `docs/roles-and-permissions.md`, `docs/architecture.md`

**Interfaces:**
- Produces: los esquemas y operaciones de F3-04 §5 con estos `operationId`: `listDerivaciones`, `createDerivacion`, `getDerivacion`, `patchDerivacion`, `anularDerivacion`, `listSustituciones`, `putSustitucion`, `deleteSustitucion`, `getCuadranteConvivencia`, `getAulaConvivencia`, `putAsistenciaConvivencia`, `listMisFranjasConvivencia` y `getDashboardConvivencia`; y `jefatura` en `GET /alumnos`.

- [ ] **Step 1: Write** el contrato con `additionalProperties: false` en las entradas, `maxLength` según RNF-7 y respuestas de error 401, 403, 404, 409, 422 y 503 donde indica §5.
- [ ] **Step 2: Run** `yaml.safe_load` y `pytest tests/test_api.py -q` → OK.
- [ ] **Step 3: Revisión del orquestador** contra §5 y §6 de F3-04.

### Task 5: Backend de derivaciones

**Files:**
- Create: `backend/app/models/convivencia.py`, `backend/app/services/convivencia_service.py`, `backend/app/api/convivencia.py`
- Modify: `backend/app/main.py`, `backend/app/api/alumnos.py`
- Test: `backend/tests/test_convivencia_derivaciones.py`

**Interfaces:**
- Consumes: `franja_service.lectivas` (T1), el contrato de la T4 y `guardia_service.hoy()`.
- Produces: en `convivencia_service` las funciones `crear(db, payload, actor) -> Derivacion`, `editar(db, id, payload) -> tuple[Derivacion, Derivacion, list[str]]` (antes, después y campos cambiados), `anular(db, id, payload, actor) -> Derivacion`, `listar(db, vigencia, alumno_id) -> list[Derivacion]`, `detalle(db, id) -> DerivacionDetalle`, `vigentes(db, fecha, franja) -> list[dict]` (documentos crudos con el alumno resuelto) y `ensure_indexes(db)`; `COLLECTION_DERIVACIONES = "convivencia_derivaciones"`.

- [ ] **Step 1: Write the failing tests** de F3-04 §9 del archivo `test_convivencia_derivaciones.py`. `test_altas_concurrentes_solapadas_una_409` lanza dos `POST` con `asyncio.gather` y comprueba que hay exactamente un 201, un 409 y un documento en la colección. `test_mutaciones_auditadas_sin_textos` comprueba que el texto de `motivo` no aparece en ningún `detalle` de la colección `auditoria`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** según F3-04 §3 (RF-1 a RF-5), §5 (persistencia y serialización con `alumnos.convivencia_version` y deshacer la escritura) y §6. Las vigencias se calculan así:
  - `hoy`: el rango contiene hoy.
  - `proximas`: `fecha_inicio > hoy`.
  - `historico`: todas.

  Todas excluyen las anuladas salvo `historico`, y se ordenan por `fecha_inicio`. Los nombres de alumno y de creador se resuelven en lote, sin N+1.
- [ ] **Step 4: Run** la suite completa → PASS.
- [ ] **Step 5: Revisión del orquestador**, que incluye:
  - intentos de asignación masiva (mass assignment);
  - ids no válidos;
  - el 404 frente al 422 de un `alumno_id`.

### Task 6: Acceso al aula, sustituciones, asistencia, cuadrante y mis franjas

**Files:**
- Create: `backend/app/services/convivencia_acceso.py`
- Modify: `backend/app/services/convivencia_service.py`, `backend/app/api/convivencia.py`, `backend/app/models/convivencia.py`
- Test: `backend/tests/test_convivencia_aula.py`

**Interfaces:**
- Consumes: `vigentes` (T5), `ausentes_en`, `franja_service.lectivas`, `ZONA_CENTRO`.
- Produces:
  - `convivencia_acceso.ahora() -> datetime` (UTC aware; los tests usan `monkeypatch.setattr(convivencia_acceso, "ahora", lambda: datetime(..., tzinfo=UTC))`).
  - `franja_actual(db, momento: datetime) -> tuple[date, Franja] | None`.
  - `responsable(db, fecha: date, franja: str) -> tuple[str, Literal["titular","sustituto"]] | None`.
  - `acceso_actual(db, usuario_id: str) -> AccesoAula | None`, donde `AccesoAula = (fecha, franja, via)`.

- [ ] **Step 1: Write the failing tests** de F3-04 §9 del archivo `test_convivencia_aula.py`:
  - **Cambio de hora:** fijar el reloj a `2027-03-29T06:30Z` (08:30 de Madrid en horario de verano) y a `2026-10-26T07:30Z` (08:30 en horario de invierno), con una franja de 08:15 a 09:10 → acceso en ambos casos. Fijarlo además a `2027-03-29T07:30Z` (09:30 de Madrid) → 403.
  - **Bordes de franja:** acceso a las `inicio` exactas y 403 a las `fin` exactas.
  - **Manipulación de parámetros:** `test_parametros_extra_ignorados_no_cambian_identidad` llama a `GET /aula?usuario_id=<titular>&franja=3&fecha=...` con otro usuario y espera 403.
  - **Fallo de auditoría:** `test_auditoria_falla_503_sin_datos` sustituye `auditoria_service._insert` por una función que lanza una excepción y comprueba que la respuesta es 503 sin campo `alumnos`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** RF-6…RF-10. `GET /aula` hace lo siguiente:
  - Si `acceso_actual` no da acceso: `record` de `aula_denegado` y 403.
  - Si da acceso: `vigentes`, asistencias de esa `(fecha, franja)`, `record_required` de `aula_consultar` y respuesta `AulaActual`.

  `PUT /aula/asistencias/{id}` recalcula `acceso_actual` en cada petición y responde 404 si el id no está en las vigentes. El cuadrante calcula el responsable de cada franja lectiva en lote: una consulta para los titulares, una para las sustituciones y `ausentes_en` por franja.
- [ ] **Step 4: Run** la suite completa → PASS.
- [ ] **Step 5: Revisión de seguridad del orquestador.** Se repasa toda la lista de F3-04 §6 y CA-2 frente al código. Se confirma que ninguna ruta del aula lee usuario, fecha ni franja de la petición.

### Task 7: PWA convivencia — jefatura

**Files:**
- Create: `frontend/src/services/convivencia.ts`, `frontend/src/pages/convivencia/ConvivenciaPage.tsx`, `DerivacionesPanel.tsx`, `DerivacionModal.tsx`, `CuadrantePanel.tsx`, `SustitucionesPanel.tsx` (bajo `pages/convivencia/`)
- Modify: `frontend/src/services/types.ts`, `frontend/src/lib/permissions.ts` (`'convivencia.gestionar'`), `frontend/src/lib/navigation.ts` (`disponible: true`), `frontend/src/App.tsx`, `frontend/src/styles/pages.css`

**Interfaces:**
- Consumes: el contrato de la T4.
- Produces: `ConvivenciaPage` con un hueco para el `AulaPanel` de la T8, que muestra un marcador mientras tanto. `services/convivencia.ts` exporta una función por operación de la T4, con el mismo nombre que su `operationId`.

- [ ] **Step 1: Implement** según F3-04 §7 (vista de jefatura).
- [ ] **Step 2: Run** `npm run lint` y `npm run build` → OK.
- [ ] **Step 3: Comprobación manual** con el seed:
  - alta, edición y anulación;
  - 409 por solape;
  - nombrar y quitar sustitución;
  - cuadrante con «sin docente»;
  - docente sin jefatura no ve las pestañas;
  - vista móvil.
- [ ] **Step 4: Revisión del orquestador.**

### Task 8: PWA convivencia — aula del docente y «Tu día»

**Files:**
- Create: `frontend/src/pages/convivencia/AulaPanel.tsx`
- Modify: `frontend/src/pages/convivencia/ConvivenciaPage.tsx`, `frontend/src/components/DiaTimeline.tsx`, `frontend/src/pages/InicioPage.tsx`

**Interfaces:**
- Consumes: `getAulaConvivencia`, `putAsistenciaConvivencia` y `listMisFranjasConvivencia` (T7).

- [ ] **Step 1: Implement** la vista Aula de F3-04 §7:
  - Un 403 en la carga muestra «No tienes guardia…» y las franjas de `mis-franjas`.
  - Un 403 en una acción muestra «Tu franja ha terminado».
  - Desde «Tu día» se enlaza a `/convivencia`.
- [ ] **Step 2: Run** `npm run lint` y `npm run build` → OK.
- [ ] **Step 3: Comprobación manual.** Se usa un seed con una guardia de convivencia en la franja actual, o se ajusta la hora del equipo. Hay que verificar:
  - la lista de alumnos;
  - que se marca la asistencia;
  - que fuera de la franja aparece el mensaje;
  - que en la red no viaja ningún motivo.
- [ ] **Step 4: Revisión del orquestador.**

### Task 9: KPI 8 (I3-14a)

**Files:**
- Modify: `backend/app/models/dashboard.py`, `backend/app/services/dashboard_service.py`, `backend/app/api/dashboard.py`, `frontend/src/pages/DireccionPage.tsx`
- Create: `frontend/src/pages/direccion/ConvivenciaPanel.tsx`
- Test: `backend/tests/test_dashboard_convivencia.py`

**Interfaces:**
- Consumes: las colecciones de las tareas T5 y T6; `retraso_service.curso_escolar_de`; `convivencia_acceso.responsable`.
- Produces: `dashboard_service.get_convivencia(db, curso_escolar: str | None, momento: datetime) -> DashboardConvivencia`.

- [x] **Step 1: Write the failing tests** de F3-04 §9 del archivo `test_dashboard_convivencia.py`. `test_kpi8_cifras_caso_conocido` usa estos datos:
  - Franjas lectivas `1` y `2`.
  - Derivación A: alumno del grupo `1DAW`, del lunes 2026-11-02 al martes 2026-11-03, franja `["1"]`.
  - Derivación B: alumno del grupo `2DAW`, el lunes 2026-11-02, día completo.
  - Derivación C: anulada.
  - Asistencias: A el día 2 en la franja 1 `true`; B el día 2 en la franja 1 `false`.
  - Hay titular de convivencia en la franja 1 el lunes y el martes, y ninguno en la franja 2.
  - Reloj fijado al 2026-11-10.

  Resultados esperados:
  - `derivaciones == 2` y `alumnos_distintos == 2`.
  - `franjas_previstas == 4`: A tiene 2 (días 2 y 3) y B tiene 2 (franjas 1 y 2).
  - `asistencias == {asistio: 1, no_asistio: 1, sin_marcar: 2}`.
  - `franjas_sin_docente == 1`: el día 2 en la franja 2.
  - `por_grupo` con `1DAW: 2` y `2DAW: 2` franjas.
  - `por_mes == [{mes: "2026-11", derivaciones: 2, franjas_previstas: 4}]`.
- [x] **Step 2: Run** → FAIL.
- [x] **Step 3: Implement.** La expansión por días se hace en Python con las derivaciones no anuladas del curso; no hay calendario de festivos, limitación que se documenta en la spec. `responsable` usa el horario actual, también una limitación documentada. El panel sigue el patrón de `RetrasosPanel` y la tarjeta del KPI 8 pasa a `disponible`. Se añade la ruta en OpenAPI si no la dejó la T4.
- [x] **Step 4: Run** la suite completa, `npm run lint` y `npm run build` → OK.
- [x] **Step 5: Revisión del orquestador.**

### Task 10: Integración, seguridad y cierre

- [x] **Step 1: Run** la suite completa, el `yaml.safe_load`, `npm run lint`, `npm run build` y el seed. Se revisa `git status` y `git diff --stat`.
- [x] **Step 2: Revisión de seguridad final** con `/security-review`, o una revisión manual equivalente, sobre el diff completo. Hay que documentar en la spec, en «Decisiones tomadas durante la implementación», las medidas adoptadas y los riesgos que quedan.
- [x] **Step 3: Actualizar** `docs/seguimiento.md`:
  - estados: I3-02, I3-10, I3-11 e I3-14a pasan a `COMPLETADA` solo si cumplen sus CA; I3-01 queda EN CURSO por la parte de Aymen;
  - el registro de sesiones con las pruebas ejecutadas y sus resultados;
  - el estado de la spec F3-04 pasa a «Aprobada».
- [x] **Step 4: Informe por bloque** con el formato de §13 del encargo: Resultado, Implementación, Pruebas, Seguridad, Pendiente y Siguiente paso.
