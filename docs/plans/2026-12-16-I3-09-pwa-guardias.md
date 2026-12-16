# I3-09 — PWA de guardias: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que cualquier docente vea el cuadrante de guardias de un día lectivo y sus propias guardias en «Tu día», y que jefatura asigne, sustituya y marque guardias como cubiertas desde la PWA.

**Architecture:** una página nueva `/guardias` que consume la API de F3-02 ya existente, más un único endpoint nuevo de solo lectura (`GET /guardias/{id}/disponibles`) para que jefatura elija quién cubre. La lógica de fechas y agrupación vive en funciones puras de `lib/guardias.ts`, separadas de los componentes, para poder probarlas cuando exista Vitest.

**Tech Stack:** FastAPI + Motor + pytest (backend) · React 19 + TypeScript + Vite + react-router 8 + lucide-react, sin librerías nuevas (frontend).

**Spec:** `docs/specs/F3-03-pwa-guardias.md` (se redacta en la Tarea 1 a partir de las «Decisiones cerradas» de este plan) · depende de `docs/specs/F3-02-guardias.md` y `docs/specs/F3-01-horario-franjas.md`.

**Responsable:** Adrián · **Rama:** `Adrian-pwa-guardias`, creada sobre `Adrian-fase3-horario-guardias` (PR #11 sin mergear). El PR de esta rama se abre contra `main` cuando se haya mergeado el #11; hasta entonces, contra `Adrian-fase3-horario-guardias`.

## Decisiones cerradas (Adrián, 16-12-2026)

| # | Decisión | Consecuencia |
|---|---|---|
| D1 | **Sin tests de frontend en esta tarea.** Montar Vitest es la M-4 de Aymen | Verificación del front: `npm run lint`, `npm run build` y una lista de comprobación manual (Tarea 7). Las funciones de `lib/guardias.ts` quedan listas para testearse cuando exista Vitest; se anota en el seguimiento |
| D2 | Nuevo `GET /api/v1/guardias/{id}/disponibles` **con contadores** | Devuelve `id`, `name` y `realizadas` en ese hueco; solo `jefatura`/`admin` |
| D3 | Un docente sin jefatura ve **el cuadrante completo en solo lectura**, con sus guardias destacadas | Coincide con la matriz de roles («Consultar guardias: todos») y con el backend actual |
| D4 | **Fin de semana: la pantalla salta al lunes** | El front siempre envía una fecha lectiva; el backend no cambia (sigue devolviendo 422 en sábado o domingo) |
| D5 | La asignación **la lanza jefatura con un botón**; no hay ejecución automática programada | Sin cron ni tareas en segundo plano |
| D6 | Marcar «cubierta» es **irreversible** (409 después, F3-02) | La acción pide confirmación con un texto que lo dice |

## Global Constraints

- Contrato y reglas de F3-02 intactos: roles `jefatura`/`admin` para mutar; estados `pendiente` · `asignada` · `cubierta`; `PATCH` solo acepta `cubre_id` y/o `estado: "cubierta"`.
- Routers finos, lógica en `services/`; errores `{detail}`; `openapi/openapi.yaml` y `docs/api-contract.md` en el mismo cambio que el endpoint (AGENTS.md §4 y §6).
- Sin datos simulados en la PWA: todo sale de la API (`docs/architecture.md`).
- `lib/permissions.ts` solo decide qué se muestra; usar la capacidad existente `guardias.asignar` (`admin`, `jefatura`).
- Reutilizar `useApi`, `PageHeader`, `Panel`, `Badge`, `Button`, `Modal`, `ConfirmDialog`, `useToast`, `EmptyState`/`ErrorState`/`Skeleton`, `isoLocal`, `formatFechaLarga`; no crear estilos de marca paralelos (tokens en `styles/tokens.css`).
- Escritorio con navegación lateral y móvil con barra inferior y tarjetas (memoria §5.12): la página debe leerse en 375 px de ancho.
- Accesibilidad: controles con nombre accesible, foco visible, todo operable con teclado, `prefers-reduced-motion` respetado.
- No hacer commits ni push sin que Adrián lo pida (CLAUDE.md).

## Review Focus

Casos que la spec implica y que ningún test automático del front cubrirá (D1). Cada uno tiene su comprobación en la Tarea 7:

1. **Doble clic o dos jefaturas a la vez al marcar «cubierta»:** el segundo intento recibe 409. La pantalla debe avisar («ya estaba cubierta») y recargar, nunca quedarse con datos viejos ni romperse.
2. **El docente elegido deja de estar disponible** entre que se abre el selector y se confirma (otra jefatura lo asigna antes): el `PATCH` devuelve 422. Aviso claro y recarga de la lista de disponibles.
3. **Guardia de una franja que ya no existe en la configuración** (se cambiaron las franjas después de generarla): debe mostrarse igualmente, al final, con su id y sin horas, no desaparecer.
4. **Día sin franjas configuradas o sin guardias:** estado vacío con texto útil (y, para jefatura, el botón de asignar sigue disponible), no una pantalla en blanco.
5. **Sesión que expira o red caída durante una acción:** el error de `apiFetch` llega como toast y el botón vuelve a estar disponible; la acción no se da por hecha.

---

## Estructura de archivos

| Archivo | Responsabilidad | Tarea |
|---|---|---|
| `docs/specs/F3-03-pwa-guardias.md` (nuevo) | Spec SDD de la pantalla y del endpoint nuevo | 1 |
| `backend/app/models/guardia.py` | + `DocenteDisponible` | 2 |
| `backend/app/services/guardia_service.py` | + `disponibles_detalle()` | 2 |
| `backend/app/api/guardias.py` | + `GET /guardias/{id}/disponibles` | 2 |
| `backend/tests/test_guardias.py` | tests del endpoint nuevo | 2 |
| `openapi/openapi.yaml`, `docs/api-contract.md` | endpoint y esquema `DocenteDisponible` | 2 |
| `frontend/src/services/types.ts` | `Franja`, `Guardia`, `GuardiaEstado`, `GuardiaPatchPayload`, `DocenteDisponible` | 3 |
| `frontend/src/services/modulos.ts` | `listFranjas`, `listGuardias`, `asignarGuardias`, `patchGuardia`, `listDisponiblesGuardia` | 3 |
| `frontend/src/lib/guardias.ts` (nuevo) | funciones puras: fechas lectivas, agrupación por franja, «es mía» | 3 |
| `frontend/src/lib/labels.ts` | `ESTADO_GUARDIA` y etiquetas de auditoría nuevas | 3 |
| `frontend/src/pages/guardias/GuardiasPage.tsx` (nuevo) | página: navegación por días, cuadrante por franja, acciones | 4, 5 |
| `frontend/src/pages/guardias/GuardiaItem.tsx` (nuevo) | una guardia (fila en escritorio, tarjeta en móvil) | 4 |
| `frontend/src/pages/guardias/CubrirGuardiaModal.tsx` (nuevo) | selector de docente disponible con contadores | 5 |
| `frontend/src/App.tsx`, `frontend/src/lib/navigation.ts`, `frontend/src/lib/onboarding.ts` | ruta, `disponible: true`, vídeo sugerido | 4 |
| `frontend/src/styles/pages.css` | estilos de la página con tokens existentes | 4 |
| `frontend/src/pages/InicioPage.tsx` | «Tu día»: mis guardias de hoy | 6 |
| `docs/seguimiento.md`, `proyects/SEGUIMIENTO.md` | estado y pruebas | 7 |

---

### Task 1: Spec SDD `F3-03-pwa-guardias.md` (Opus)

**Files:**
- Create: `docs/specs/F3-03-pwa-guardias.md`
- Modify: `docs/seguimiento.md` (I3-09 → `EN CURSO`, enlace a la spec)

**Interfaces:**
- Produces: la fuente de verdad de las Tareas 2–7. Debe fijar, como mínimo, todo lo de «Decisiones cerradas», los contratos de las Tareas 2 y 3, los textos de los estados vacíos y de error, los criterios de aceptación (CA-x) y la lista de comprobación manual.

- [ ] **Paso 1:** redactar la spec con la plantilla del proyecto (problema, objetivo, RF/RNF, comportamiento por rol, casos límite y errores, seguridad, contratos, criterios de aceptación, pruebas y diseño técnico), copiando las decisiones D1–D6.
- [ ] **Paso 2:** incluir en «Casos límite» los cinco puntos del Review Focus con el comportamiento esperado.
- [ ] **Paso 3:** revisión de Adrián. La implementación no empieza sin su visto bueno.

### Task 2: Backend — `GET /api/v1/guardias/{id}/disponibles`

**Files:**
- Modify: `backend/app/models/guardia.py`, `backend/app/services/guardia_service.py`, `backend/app/api/guardias.py`, `openapi/openapi.yaml`, `docs/api-contract.md`
- Test: `backend/tests/test_guardias.py`

**Interfaces:**
- Consumes (ya existen): `guardia_service.disponibles(db, fecha, franja, *, excluir_guardia_id) -> list[str]`, `guardia_service._contadores(db, dia, franja, docentes) -> dict[str, int]`, `nombres.nombres_de(db, ids) -> dict[str, str]`, `require_roles("jefatura", "admin")`.
- Produces: `class DocenteDisponible(BaseModel): id: str; name: str; realizadas: int` · `async def disponibles_detalle(db, guardia_id: str) -> list[DocenteDisponible]` · ruta `GET /api/v1/guardias/{id}/disponibles` → `200 list[DocenteDisponible]`.

Reglas: lista ordenada por `realizadas` ascendente y después por `name`; se calcula con `excluir_guardia_id` = la propia guardia (su `cubre_id` actual aparece en la lista); id no válido o inexistente → 404; guardia `cubierta` → 409; es una lectura, **no se audita**.

- [ ] **Paso 1: escribir los tests que fallan** en `backend/tests/test_guardias.py`, reutilizando los helpers del archivo (`_jefatura`, `_con_guardia`, `_con_clase`, `_ausencia`, `_contador`, `_asignar`):

```python
async def test_disponibles_ordenados_por_contador_y_nombre(client, monkeypatch):
    # B=2, A=0, C=2 en lunes/3 → orden: A(0), B(2), C(2)
    assert [d["name"] for d in res.json()] == ["Docente A", "Docente B", "Docente C"]
    assert [d["realizadas"] for d in res.json()] == [0, 2, 2]

async def test_disponibles_incluye_al_que_cubre_y_excluye_ausentes_y_ocupados(client, monkeypatch):
    # quien cubre esta guardia aparece; un ausente ese día y quien cubre otra guardia del mismo hueco, no
    assert cubre_actual in ids and ausente not in ids and ocupado_otra not in ids

async def test_disponibles_guardia_cubierta_409(client, monkeypatch):
    assert res.status_code == 409

async def test_disponibles_id_inexistente_404(client, monkeypatch):
    assert (await client.get("/api/v1/guardias/000000000000000000000000/disponibles", headers=jefa)).status_code == 404
    assert (await client.get("/api/v1/guardias/no-es-un-id/disponibles", headers=jefa)).status_code == 404

async def test_disponibles_permisos(client, monkeypatch):
    # docente → 403, sin token → 401, admin → 200
```

- [ ] **Paso 2:** `cd backend && .venv/Scripts/python -m pytest -q tests/test_guardias.py -k disponibles` → FAIL (404 de ruta inexistente).
- [ ] **Paso 3:** implementar `DocenteDisponible`, `disponibles_detalle` (lee la guardia; 404/409; llama a `disponibles` con `excluir_guardia_id`; une contadores y nombres; ordena) y la ruta en `app/api/guardias.py`.
- [ ] **Paso 4:** mismo comando → PASS; después la suite completa `.venv/Scripts/python -m pytest -q` → todo en verde (133 + 5).
- [ ] **Paso 5:** documentar el endpoint y el esquema en `openapi/openapi.yaml` y `docs/api-contract.md`; comprobar `yaml.safe_load` del OpenAPI.

### Task 3: Frontend — tipos, servicios, funciones puras y etiquetas

**Files:**
- Modify: `frontend/src/services/types.ts`, `frontend/src/services/modulos.ts`, `frontend/src/lib/labels.ts`
- Create: `frontend/src/lib/guardias.ts`

**Interfaces:**
- Consumes: `apiFetch`, `query` (`services/api.ts`); `isoLocal` (`lib/format.ts`); `BadgeTone` (`components/ui/Badge.tsx`).
- Produces:

```ts
// services/types.ts
export type Franja = { id: string; inicio: string; fin: string }
export type GuardiaEstado = 'pendiente' | 'asignada' | 'cubierta'
export type Guardia = {
  id: string; fecha: string; franja: string; estado: GuardiaEstado
  ausente_id: string; ausente_nombre?: string | null
  asignado_id: string | null; asignado_nombre?: string | null
  cubre_id: string | null; cubre_nombre?: string | null
  asignatura: string | null; grupo: string | null; aula: string | null
}
export type GuardiaPatchPayload = { cubre_id?: string; estado?: 'cubierta' }
export type DocenteDisponible = { id: string; name: string; realizadas: number }

// services/modulos.ts
listFranjas(): Promise<Franja[]>                                  // GET /api/v1/franjas
listGuardias(fecha: string, franja?: string): Promise<Guardia[]>  // GET /api/v1/guardias?fecha=&franja=
asignarGuardias(fecha: string, franja?: string): Promise<Guardia[]> // POST /api/v1/guardias/asignar
patchGuardia(id: string, payload: GuardiaPatchPayload): Promise<Guardia>
listDisponiblesGuardia(id: string): Promise<DocenteDisponible[]>  // GET /api/v1/guardias/{id}/disponibles

// lib/guardias.ts (puras, sin React)
fechaLectiva(d: Date): Date                    // sábado → lunes siguiente (+2), domingo → lunes (+1); entre semana, la misma fecha
moverDiaLectivo(d: Date, delta: 1 | -1): Date  // salta sábados y domingos
type GrupoFranja = { franja: Franja | null; franjaId: string; guardias: Guardia[] }
agruparPorFranja(guardias: Guardia[], franjas: Franja[]): GrupoFranja[]
  // orden por inicio de la franja; solo franjas con guardias; las de franja desconocida al final con franja: null (Review Focus 3)
esMia(g: Guardia, usuarioId: string): boolean  // g.cubre_id === usuarioId
resumenAsignacion(guardias: Guardia[]): { asignadas: number; sinCubrir: number } // para el toast de jefatura

// lib/labels.ts
ESTADO_GUARDIA: Record<GuardiaEstado, { label: string; tone: BadgeTone }>
  // pendiente → 'Sin cubrir' / 'aviso' · asignada → 'Asignada' / 'info' · cubierta → 'Cubierta' / 'ok'
ACCION_AUDITORIA += 'guardias.asignar': 'Asignó guardias', 'guardias.patch': 'Modificó una guardia',
                    'franjas.put': 'Cambió las franjas del centro', 'usuarios.put_horario': 'Cambió un horario'
```

- [ ] **Paso 1:** añadir tipos, servicios, `lib/guardias.ts` y etiquetas con las firmas de arriba. Los servicios usan `toISOString`/`isoLocal` solo en la página; aquí reciben ya la fecha en texto `YYYY-MM-DD`.
- [ ] **Paso 2:** `cd frontend && npm run lint && npm run build` → sin errores.

### Task 4: Página `/guardias` — cuadrante en solo lectura

**Files:**
- Create: `frontend/src/pages/guardias/GuardiasPage.tsx`, `frontend/src/pages/guardias/GuardiaItem.tsx`
- Modify: `frontend/src/App.tsx`, `frontend/src/lib/navigation.ts`, `frontend/src/lib/onboarding.ts`, `frontend/src/styles/pages.css`

**Interfaces:**
- Consumes: Tarea 3 completa; `useUser()` (`auth/auth-context`); `puede(user.roles, 'guardias.asignar')`.
- Produces: `export function GuardiasPage()`; `export function GuardiaItem(props: { guardia: Guardia; esMia: boolean; acciones?: ReactNode })`; ruta `/guardias` para cualquier cuenta activa (sin `RequireRole`, D3).

Comportamiento:
- Estado de fecha inicial `fechaLectiva(new Date())` (D4). Cabecera con `formatFechaLarga`, botones «Día anterior» / «Día siguiente» (`moverDiaLectivo`), «Hoy» y un `<input type="date">`; si se elige sábado o domingo se corrige con `fechaLectiva`.
- Datos: `useApi(() => listGuardias(isoLocal(fecha)), [isoLocal(fecha)])` y `useApi(listFranjas)`; agrupar con `agruparPorFranja`.
- Cada grupo es un `Panel` titulado «Franja {id} · {inicio}–{fin}» (o «Franja {id}» si es desconocida). Cada `GuardiaItem` muestra: grupo, asignatura y aula de la clase; «Ausente: {ausente_nombre}»; «Le corresponde: {asignado_nombre}» y, si `cubre_id !== asignado_id`, «La cubre: {cubre_nombre}»; `Badge` de `ESTADO_GUARDIA`. Si `esMia`, clase de resaltado y texto «Te toca cubrirla».
- Estados: `Skeleton` al cargar; `ErrorState` con reintento; `EmptyState` «No hay guardias para este día» (y, si no hay franjas, «El centro aún no tiene franjas configuradas»).
- `navigation.ts`: el módulo `guardias` pasa a `disponible: true` (sale de `MODULOS_EN_DESARROLLO`). `onboarding.ts`: entrada `guardias` con duración y guion.

- [ ] **Paso 1:** implementar `GuardiaItem` y `GuardiasPage` (sin acciones de jefatura todavía), ruta, navegación y onboarding.
- [ ] **Paso 2:** `npm run lint && npm run build` → sin errores.

### Task 5: Acciones de jefatura

**Files:**
- Create: `frontend/src/pages/guardias/CubrirGuardiaModal.tsx`
- Modify: `frontend/src/pages/guardias/GuardiasPage.tsx`

**Interfaces:**
- Consumes: `asignarGuardias`, `patchGuardia`, `listDisponiblesGuardia`, `resumenAsignacion`; `ConfirmDialog`, `Modal`, `useToast`, `ApiError` (`services/api.ts`, campo `status`).
- Produces: `export function CubrirGuardiaModal(props: { guardia: Guardia | null; onClose: () => void; onCambiada: (g: Guardia) => void })`.

Comportamiento (solo si `puede(user.roles, 'guardias.asignar')`):
- Botón principal en la cabecera «Asignar guardias del día» → `asignarGuardias(fecha)`; sustituye los datos con la respuesta (`setData`) y muestra un toast con `resumenAsignacion` («3 asignadas, 1 sin cubrir»).
- En cada guardia no `cubierta`: «Cambiar quién la cubre» abre `CubrirGuardiaModal`, que carga `listDisponiblesGuardia(id)` y muestra una lista de opciones (radio) «{name} · {realizadas} guardias en este hueco», ordenada como la devuelve la API; con lista vacía, «No hay más docentes disponibles en esta franja». Confirmar → `patchGuardia(id, { cubre_id })` → `onCambiada`.
- En cada guardia `asignada`: «Marcar como cubierta» → `ConfirmDialog` con el texto «Se sumará una guardia realizada a {cubre_nombre} en este hueco. No se puede deshacer.» → `patchGuardia(id, { estado: 'cubierta' })`.
- Errores: 409 → toast «Esta guardia ya estaba cubierta» y `reload()`; 422 → toast con el `detail` del servidor, `reload()` de la página y de los disponibles; cualquier otro → toast con `errorMessage(err)`. Los botones quedan ocupados mientras dura la petición (Review Focus 1, 2 y 5).

- [ ] **Paso 1:** implementar `CubrirGuardiaModal` y las acciones en `GuardiasPage`.
- [ ] **Paso 2:** `npm run lint && npm run build` → sin errores.

### Task 6: «Tu día» — mis guardias de hoy

**Files:**
- Modify: `frontend/src/pages/InicioPage.tsx`

**Interfaces:**
- Consumes: `listGuardias`, `esMia`, `isoLocal`, `claveDia`.
- Produces: en `TuDia`, una lista bajo la línea de tiempo con las guardias de hoy que cubre el usuario: «{inicio} · Cubres a {grupo} ({asignatura}) en {aula}», con enlace «Ver cuadrante» a `/guardias`.

Reglas: solo se pide `listGuardias` si `claveDia(hoy)` no es `null` (no hay petición en fin de semana, D4); si la petición falla, la lista no se muestra y el resto de «Tu día» sigue funcionando (un fallo de guardias no rompe la portada); sin guardias, no se muestra nada.

- [ ] **Paso 1:** implementar en `InicioPage.tsx` (componente interno `MisGuardiasHoy`).
- [ ] **Paso 2:** `npm run lint && npm run build` → sin errores.

### Task 7: Verificación y seguimiento

**Files:**
- Modify: `docs/specs/F3-03-pwa-guardias.md` (decisiones de implementación, si las hay), `docs/seguimiento.md`, `proyects/SEGUIMIENTO.md`

- [ ] **Paso 1:** `backend: .venv/Scripts/python -m pytest -q` → todo en verde · `frontend: npm run lint && npm run build` → sin errores.
- [ ] **Paso 2: comprobación manual** con el seed (`python -m scripts.seed_demo --admin-email <tu correo>`, que configura franjas y horarios) y Adrián con sesión iniciada en `http://localhost:5173`. Sin ausencias en el seed, se crean dos a mano en la BD de desarrollo (`ausencias` con el esquema de F3-02 §4.3) para un día lectivo. Comprobar en escritorio y en móvil (375 px):
  1. Como jefatura/admin: «Asignar guardias del día» crea y asigna; el toast cuadra con el cuadrante.
  2. «Cambiar quién la cubre» lista disponibles con contadores en orden ascendente; al elegir otro, aparece «La cubre: …» y «Le corresponde» no cambia.
  3. «Marcar como cubierta» pide confirmación; tras ella el estado es «Cubierta» y no quedan acciones.
  4. Review Focus 1: abrir la misma guardia en dos pestañas, marcar cubierta en ambas → la segunda avisa y recarga.
  5. Review Focus 2: abrir el selector en una pestaña, asignar ese docente a otra guardia en otra pestaña, confirmar en la primera → aviso y lista recargada.
  6. Review Focus 3: insertar en la BD de desarrollo una guardia con `franja: "9"` (inexistente; `PUT /franjas` no deja quitar franjas que usan los horarios del seed) → aparece al final como «Franja 9».
  7. Review Focus 4: un día sin guardias y con franjas vacías → estados vacíos correctos.
  8. Review Focus 5: parar el backend y lanzar una acción → toast de error y botón disponible.
  9. Como docente: ve el cuadrante sin botones de acción y sus guardias resaltadas; «Tu día» muestra la suya.
  10. Navegar a sábado o domingo con el selector → salta al lunes; la portada en fin de semana no hace petición de guardias.
  11. Teclado: todas las acciones se pueden hacer con Tab/Enter/Espacio y el foco es visible.
- [ ] **Paso 3:** registrar las pruebas en `docs/seguimiento.md`: I3-09 → `COMPLETADA` si todo pasa, o `EN CURSO` con lo que falte; anotar que los tests de front quedan pendientes de M-4 (Aymen). Actualizar el tablero maestro.
- [ ] **Paso 4:** commit solo cuando Adrián lo pida.
