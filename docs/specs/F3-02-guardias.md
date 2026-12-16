# F3-02 — Guardias: asignación por rondas (backend)

| Campo | Valor |
|---|---|
| Tarea | I3-08 (y la parte de guardias de I3-01) |
| Responsable | Adrián |
| Estado de la spec | Aprobada (16-12-2026) |
| Depende de | [F3-01](F3-01-horario-franjas.md) (franjas y horario real) · contrato de ausencias (§4.3, implementación de Aymen en I3-03) |
| Requisitos de origen | Memoria §5.4.2 (regla literal), §5.13 (pytest sobre el algoritmo), contrato `openapi.yaml` `/guardias*`, `docs/api-contract.md` §Guardias |

## 1. Problema

La memoria califica las guardias como «uno de los módulos con mayor complejidad de negocio» y exige una regla de asignación exacta y probada con pytest. Hoy solo existe el contrato OpenAPI; no hay modelo, servicio, endpoints ni tests.

## 2. Objetivo funcional

Cuando un docente con clase en una franja está ausente, se genera una **guardia** para esa franja. Jefatura ejecuta la asignación y el sistema elige, entre los docentes **disponibles en ese hueco**, a quien menos guardias ha realizado en ese mismo hueco semanal, sorteando los empates. Si el asignado no puede, jefatura indica quién la cubre. Al marcarla cubierta, suma una guardia realizada a quien la cubrió.

## 3. Definiciones

- **Franja:** id de `GET /franjas` (F3-01).
- **Hueco horario concreto** (para contadores): par `(dia_semana, franja)`, p. ej. `("lunes", "3")`. Es el hueco que «coincide» semana tras semana (memoria §5.4.2.6).
- **Guardia:** necesidad de cubrir la clase de un docente ausente en `(fecha, franja)`.
- **Docente disponible en `(fecha, franja)`:** usuario `activo` con un bloque `tipo = "guardia"` y `franja = <franja>` en su horario de ese día de la semana, que **no** está ausente en esa fecha y franja y que **no** está ya asignado ni cubriendo otra guardia de la misma fecha y franja.
- **Contador:** guardias realizadas (`cubierta`) por un docente en un hueco `(dia_semana, franja)`.

## 4. Requisitos

### 4.1 Funcionales

- **RF-1 Generación de guardias.** Para una fecha (y opcionalmente una franja), por cada docente ausente en `(fecha, franja)` que tenga en su horario un bloque `tipo = "clase"` en esa franja de ese día, existe una guardia `(fecha, franja, ausente_id)` con `grupo`, `aula` y `asignatura` copiados del bloque. Un ausente sin clase en esa franja no genera guardia. La generación es **idempotente**: nunca duplica ni modifica guardias existentes.
- **RF-2 Regla de asignación** (literal de la memoria):
  1. En un hueco puede haber varias guardias y varios disponibles.
  2. Se elige por **menor contador del hueco concreto** `(dia_semana, franja)`; quien no tiene contador cuenta 0.
  3. Empate → **sorteo aleatorio** entre los empatados.
  4. Solo se compara entre los **disponibles de ese hueco**, nunca contra todo el claustro.
  5. Si hay N guardias pendientes, se eligen hasta N docentes distintos; si hay menos disponibles, las guardias sobrantes quedan `pendiente`.
  6. Al asignar: `asignado_id = cubre_id = elegido`, `estado = "asignada"`.
- **RF-3 Sustitución.** Jefatura puede cambiar `cubre_id` a otro docente disponible del hueco aunque tenga más guardias realizadas. `asignado_id` no cambia (memoria: el modelo distingue «asignado» de «quien realiza»). Sobre una guardia `pendiente` (sin asignado) se puede fijar `cubre_id` directamente: pasa a `asignada` con `asignado_id = null`.
- **RF-4 Realización.** Marcar `estado = "cubierta"` (exige `cubre_id`) suma 1 al contador de `cubre_id` en el hueco `(dia_semana, franja)`. El contador de `asignado_id`, si es distinto, no cambia. Así, en rondas siguientes el docente que no pudo asistir vuelve a tener prioridad hasta igualarse (memoria §5.4.2.5–6), sin lógica extra.
- **RF-5 Inmutabilidad.** Una guardia `cubierta` no admite más cambios (409). El incremento del contador ocurre una sola vez aunque lleguen dos peticiones a la vez.
- **RF-6 Consulta.** Cualquier usuario activo consulta el cuadrante de una fecha (por defecto, hoy en `Europe/Madrid`), opcionalmente filtrado por franja, con los nombres resueltos.
- **RF-7 Auditoría.** `guardias.asignar` y `guardias.patch` (con `antes`/`despues`) mediante `auditoria_service.record_required`.

### 4.2 No funcionales

- **RNF-1** El algoritmo de selección es una **función pura** testeable sin BD, con el generador aleatorio inyectado.
- **RNF-2** Routers finos; servicio en `services/guardia_service.py`.
- **RNF-3** Fechas de calendario sin hora (no hay problemas de zona horaria salvo «hoy», que se calcula en `Europe/Madrid`; añadir `tzdata` a `requirements.txt` para que `zoneinfo` funcione en Windows y en la imagen slim).
- **RNF-4** Consultas acotadas a una fecha; índices en `guardias(fecha, franja, ausente_id)` (único) y `contadores_guardia(docente_id, dia_semana, franja)` (único).

### 4.3 Contrato con el módulo de ausencias (I3-03, Aymen) — **pendiente de su revisión**

Las guardias **solo leen** ausencias a través de un adaptador propio:

```
app/services/ausencias_consulta.py
async def ausentes_en(db, fecha: date, franja: str) -> set[str]   # ids de docente
```

Lee la colección `ausencias` con este esquema mínimo, que coincide con el esquema `Ausencia` ya publicado en `openapi.yaml`:

| Campo | Tipo en Mongo | Significado |
|---|---|---|
| `docente_id` | `str` (ObjectId en texto) | docente ausente |
| `fecha_inicio`, `fecha_fin` | `str` ISO `YYYY-MM-DD` | rango inclusivo |
| `franjas` | `list[str]` de ids de franja | vacía o ausente = día completo |

Un docente está ausente en `(fecha, franja)` si `fecha_inicio ≤ fecha ≤ fecha_fin` y (`franjas` vacía/ausente o contiene `franja`). El estado de la ausencia no se tiene en cuenta (el contrato no define anulación). Cuando Aymen implemente I3-03 debe guardar esos campos con esos tipos; si prefiere mover la función a su `ausencia_service`, debe conservar la firma. Hasta entonces, los tests insertan documentos de ausencia directamente.

## 5. Contrato API

Actualiza el OpenAPI existente (mismas rutas y nombres):

| Método | Ruta | Roles | Cuerpo | Respuestas |
|---|---|---|---|---|
| GET | `/api/v1/guardias?fecha=&franja=` | activo | — | 200 `list[Guardia]` · 401 · 403 · 422 (fecha inválida) |
| POST | `/api/v1/guardias/asignar` | `jefatura`, `admin` | `GuardiaAsignarRequest` | 200 `list[Guardia]` · 401 · 403 · 422 |
| PATCH | `/api/v1/guardias/{id}` | `jefatura`, `admin` | `GuardiaPatch` | 200 `Guardia` · 401 · 403 · 404 · 409 · 422 |

**Cambios sobre el contrato publicado:**
- `GuardiaAsignarRequest.fecha` pasa a **obligatoria** (`franja` sigue opcional = todas las franjas configuradas). Cuerpo ausente → 422.
- `POST /guardias/asignar` devuelve **todas** las guardias de esa fecha (y franja, si se indicó) tras la ejecución, incluidas las que siguen `pendiente` por falta de disponibles; así la PWA ve el cuadrante completo.
- `Guardia` añade campos de solo lectura: `asignatura`, `grupo`, `aula` (nullable) y `ausente_nombre`, `asignado_nombre`, `cubre_nombre` (convención `*_nombre` de `api-contract.md`).
- Roles: se admite `admin` además de `jefatura`, coherente con `docs/roles-and-permissions.md` («Asignar / modificar guardias: admin sí, jefatura sí»).

```
Guardia { id, fecha: date, franja: str, estado: "pendiente" | "asignada" | "cubierta",
          ausente_id, ausente_nombre, asignado_id?, asignado_nombre?, cubre_id?, cubre_nombre?,
          asignatura?, grupo?, aula? }
GuardiaAsignarRequest { fecha: date, franja?: str }
GuardiaPatch { cubre_id?: str, estado?: "cubierta" }   # al menos uno
```

**Persistencia:**
- `guardias`: `{ fecha: "YYYY-MM-DD", dia_semana, franja, ausente_id, asignado_id, cubre_id, estado, asignatura, grupo, aula, creado_en, actualizado_en }`.
- `contadores_guardia`: `{ docente_id, dia_semana, franja, realizadas: int }`.

## 6. Casos límite y errores

| Caso | Resultado |
|---|---|
| `fecha` en sábado o domingo (GET, POST) | 422 |
| `franja` que no existe en la configuración (GET, POST) | 422 |
| No hay franjas configuradas y se pide asignar sin `franja` | 200 con `[]` |
| Ejecutar `asignar` dos veces | No duplica guardias ni reasigna las `asignada`; asigna las que sigan `pendiente` si ahora hay disponibles |
| Ausente sin clase en esa franja | no genera guardia |
| Docente con guardia en su horario pero ausente ese día | no está disponible |
| Docente `pendiente` o `inactivo` | no está disponible |
| Menos disponibles que guardias | las sobrantes quedan `pendiente`, sin error |
| `PATCH` con `id` no válido o inexistente | 404 |
| `PATCH` sobre guardia `cubierta` | 409 |
| `PATCH` con cuerpo vacío | 422 |
| `PATCH` con `cubre_id` no disponible en ese hueco (sin bloque de guardia, ausente, inactivo, ya cubre otra guardia del mismo hueco, id inexistente) | 422 |
| `PATCH estado = "cubierta"` sin `cubre_id` en la guardia ni en el cuerpo | 422 |
| `PATCH estado` distinto de `"cubierta"` | 422 |
| `PATCH` con `cubre_id` y `estado = "cubierta"` a la vez | se aplica el cambio de `cubre_id` y después se marca cubierta (contador para el nuevo `cubre_id`) |
| Dos `PATCH estado = "cubierta"` simultáneos | uno 200 y el otro 409; el contador sube una vez (actualización condicional `estado != "cubierta"`) |

## 7. Seguridad

- Mutaciones solo `jefatura`/`admin` (`require_roles`). Consulta para cualquier cuenta activa (la memoria: «Consultar guardias: todos los roles»).
- La identidad del actor sale del JWT/Mongo, nunca del cuerpo.
- Solo se exponen nombres del personal (dato no sensible, como en `services/nombres.py`); no se exponen motivos de ausencia.
- Auditoría obligatoria de las mutaciones (503 si falla).

## 8. Criterios de aceptación

- **CA-1** Ejemplo literal de la memoria: hueco `lunes/3`, A con 3 y B con 5 realizadas, ambos disponibles. Una guardia → asignada a A. Jefatura cambia `cubre_id` a B y la marca cubierta → B = 6, A = 3, `asignado_id = A`, `cubre_id = B`. En los tres lunes siguientes, con una guardia cada lunes que se marca cubierta por el asignado, se asigna a A (4, 5, 6). Al quinto lunes, con A = B = 6, la elección depende del sorteo: con generadores sembrados se obtiene A con una semilla y B con otra.
- **CA-2** El contador de otro hueco (p. ej. `martes/3` o `lunes/4`) no influye en `lunes/3`.
- **CA-3** Un docente del claustro sin guardia en ese hueco nunca es elegido aunque tenga contador 0.
- **CA-4** Todos los casos de §6 devuelven lo indicado.
- **CA-5** `docente` → 403 en `POST /asignar` y `PATCH`; sin token → 401; `GET` → 200 para cualquier activo.
- **CA-6** Las mutaciones quedan auditadas.
- **CA-7** Suite completa de pytest en verde; OpenAPI y `api-contract.md` actualizados; `tests/test_api.py`/contrato no se rompen.

## 9. Pruebas

**Unitarias del algoritmo** (`tests/test_guardias_algoritmo.py`, sin BD):
`test_elige_menor_contador` · `test_sin_contador_cuenta_cero` · `test_empate_depende_de_la_semilla` (encuentra semillas que dan cada resultado) · `test_no_repite_docente` · `test_devuelve_menos_si_faltan_candidatos` · `test_n_cero_devuelve_vacio` · `test_candidatos_duplicados_se_cuentan_una_vez`.

**API** (`tests/test_guardias.py`, Mongo/Redis reales, BD `_test`):
`test_ejemplo_memoria_rondas` (CA-1) · `test_contador_es_por_hueco_concreto` (CA-2) · `test_solo_disponibles_del_hueco` (CA-3) · `test_ausente_sin_clase_no_genera_guardia` · `test_asignar_es_idempotente` · `test_faltan_disponibles_queda_pendiente` · `test_ausente_no_esta_disponible` · `test_docente_inactivo_no_disponible` · `test_fin_de_semana_422` · `test_franja_inexistente_422` · `test_asignar_sin_fecha_422` · `test_patch_cubre_no_disponible_422` · `test_patch_cubierta_incrementa_solo_cubre` · `test_patch_sobre_cubierta_409` · `test_patch_vacio_422` · `test_patch_estado_no_cubierta_422` · `test_patch_cubierta_sin_cubre_422` · `test_patch_pendiente_con_cubre_pasa_a_asignada` · `test_patch_id_inexistente_404` · `test_permisos_guardias` (403/401/200) · `test_listado_incluye_nombres_y_datos_de_clase` · `test_mutaciones_auditadas`.

## 10. Diseño técnico

**Selección (función pura)** en `app/services/guardia_algoritmo.py`:

```
def elegir_docentes(candidatos: Sequence[str], contadores: Mapping[str, int], n: int, rng: random.Random) -> list[str]
```
Quita duplicados conservando el orden, baraja con `rng.shuffle` y ordena de forma **estable** por `contadores.get(id, 0)`; devuelve los `n` primeros (o menos). Barajar y después ordenar de forma estable implementa «menor contador, empates al azar».

**Servicio** `app/services/guardia_service.py`:
- `rng: random.Random` a nivel de módulo (los tests lo sustituyen con `monkeypatch` por uno sembrado).
- `dia_semana(fecha) -> str` (`lunes`…`viernes`; fin de semana → `HTTPException 422`).
- `ensure_indexes(db)`.
- `generar(db, fecha, franjas) -> None` (RF-1, upsert con `$setOnInsert`).
- `disponibles(db, fecha, franja) -> list[str]`.
- `asignar(db, fecha, franja | None) -> list[Guardia]`.
- `listar(db, fecha, franja | None) -> list[Guardia]` (orden: `inicio` de la franja y `creado_en`).
- `patch(db, guardia_id, payload) -> tuple[Guardia, Guardia]` (antes, después); el incremento con `find_one_and_update({"_id": …, "estado": {"$ne": "cubierta"}}, …)` y `$inc` con `upsert` en `contadores_guardia`.
- Nombres con `services/nombres.con_nombres`.

**Adaptador** `app/services/ausencias_consulta.py` según §4.3.

**Router** `app/api/guardias.py`; registrar en `app/main.py` (router + `ensure_indexes` en `lifespan`).

**Modelos** `app/models/guardia.py`.

| Archivo | Cambio |
|---|---|
| `app/models/guardia.py` | nuevo |
| `app/services/guardia_algoritmo.py` | nuevo |
| `app/services/guardia_service.py` | nuevo |
| `app/services/ausencias_consulta.py` | nuevo |
| `app/api/guardias.py` | nuevo |
| `app/main.py` | router + índices |
| `requirements.txt` | `tzdata` |
| `openapi/openapi.yaml`, `docs/api-contract.md` | cambios de §5 |
| `docs/architecture.md` | fila de Fase 3: runtime de guardias en curso |
| `tests/test_guardias_algoritmo.py`, `tests/test_guardias.py` | §9 |

**Orden:** algoritmo + tests unitarios → modelos → adaptador de ausencias → generación + disponibles → asignar → patch → listado → router y registro → OpenAPI/docs → suite completa.

**Fuera de alcance (otras tareas):** PWA de guardias (I3-09), guardias con destino aula de convivencia (I3-10, ampliará este modelo con `destino`), notificación de guardia asignada (I4-01), Calendar (I4-05), anulación de ausencias.

## 11. Decisiones tomadas durante la implementación (16-12-2026)

- `GET /guardias` **sin `fecha` en fin de semana → 422**, porque la regla de §6 se aplica también al «hoy» por defecto. La PWA (I3-09) debe enviar siempre una fecha lectiva explícita; revisar esta decisión al especificar I3-09.
- **Ocupación en el hueco:** un docente que figura como `asignado_id` **o** `cubre_id` de otra guardia de la misma fecha y franja no está disponible. Un asignado sustituido (no puede asistir) sigue sin estar disponible para otra guardia de ese hueco. En `PATCH` se excluye la propia guardia.
- La auditoría de `guardias.asignar` guarda el resumen del cuadrante `antes` (previo a generar) y `despues` (`id`, `franja`, `estado`, `asignado_id`, `cubre_id`).
- En el OpenAPI, `Guardia.ausente_id` pasa a obligatorio y no nulo (toda guardia nace de una ausencia); `GuardiaPatch.estado` solo admite `cubierta`.
- **Riesgo aceptado:** sin transacciones, si el proceso cae entre marcar `cubierta` y sumar el contador, ese incremento se pierde. No se duplica nunca (actualización condicional). Valorar una transacción de Mongo si se despliega en réplica.
- Tests añadidos además de los de §9: `test_patch_cubierta_concurrente_incrementa_una_vez`, `test_sin_franjas_configuradas_asignar_devuelve_vacio`, `test_listado_sin_fecha_usa_hoy_en_madrid`, `test_listado_ordenado_por_franja_y_creacion`, `test_ausentes_en_respeta_rango_y_franjas`.
