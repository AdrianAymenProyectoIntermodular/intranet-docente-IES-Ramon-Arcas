# F3-03 — PWA de guardias

| Campo | Valor |
|---|---|
| Tarea | I3-09 |
| Responsable | Adrián |
| Estado de la spec | Aprobada por Adrián (16-12-2026) |
| Depende de | [F3-02](F3-02-guardias.md) (API de guardias) · [F3-01](F3-01-horario-franjas.md) (franjas) |
| Plan | [2026-12-16-I3-09-pwa-guardias](../plans/2026-12-16-I3-09-pwa-guardias.md) |
| Requisitos de origen | Memoria §5.4.2 (guardias), §5.12 (escritorio y móvil), matriz de `docs/roles-and-permissions.md` («Consultar guardias: todos»; «Asignar / modificar guardias: admin, jefatura») |

## 1. Problema

El backend de guardias (F3-02) está hecho, pero la PWA muestra el módulo «Guardias» como «En desarrollo». Ni jefatura puede asignar guardias ni un docente puede saber qué guardia le toca sin usar la API a mano. Además, para cambiar quién cubre una guardia, jefatura necesita saber qué docentes están disponibles en ese hueco, y ningún endpoint lo dice (jefatura no puede listar usuarios).

## 2. Objetivo funcional

1. Cualquier docente consulta el cuadrante de guardias de un día lectivo y ve destacadas las que le toca cubrir.
2. Jefatura y administración asignan las guardias del día, cambian quién cubre una guardia eligiendo entre los disponibles (con su contador) y la marcan como cubierta.
3. En la portada, «Tu día» muestra las guardias de hoy que cubre el usuario.

## 3. Decisiones de partida (Adrián, 16-12-2026)

- **D1** Sin tests automáticos de frontend en esta tarea: Vitest lo monta Aymen en M-4. Verificación del front con lint, build y comprobación manual (§9). La lógica pura vive en `lib/guardias.ts` para probarla cuando exista Vitest.
- **D2** Nuevo `GET /api/v1/guardias/{id}/disponibles` con el contador de cada docente en el hueco.
- **D3** Un docente sin jefatura ve el cuadrante completo en solo lectura, con sus guardias destacadas.
- **D4** En fin de semana la pantalla salta al lunes siguiente; el backend no cambia (sigue respondiendo 422).
- **D5** La asignación la lanza jefatura con un botón; no hay ejecución programada.
- **D6** «Marcar como cubierta» es irreversible y pide confirmación.

## 4. Requisitos

### 4.1 Funcionales — backend

- **RF-B1** `GET /api/v1/guardias/{id}/disponibles` (solo `jefatura`, `admin`) devuelve `list[DocenteDisponible]` con `id`, `name` y `realizadas` (guardias cubiertas por ese docente en el hueco `(dia_semana, franja)` de la guardia; sin contador = 0).
- **RF-B2** La lista son los docentes que F3-02 considera disponibles para esa guardia, calculados **excluyendo la propia guardia**: quien la cubre ahora aparece en la lista.
- **RF-B3** Orden: `realizadas` ascendente y, a igualdad, `name` ascendente.
- **RF-B4** Id no válido o inexistente → 404. Guardia `cubierta` → 409. Es una lectura: no se audita.

### 4.2 Funcionales — PWA

- **RF-F1** Nueva página `/guardias`, accesible a cualquier cuenta activa. El módulo «Guardias» de la navegación pasa a disponible.
- **RF-F2** Fecha inicial: hoy, o el lunes siguiente si hoy es sábado o domingo. Navegación «Día anterior», «Día siguiente» (saltan fines de semana), «Hoy» y selector de fecha; una fecha de fin de semana elegida en el selector se corrige al lunes siguiente.
- **RF-F3** Las guardias se agrupan por franja, en el orden de las franjas del centro; solo aparecen las franjas que tienen guardias. Una guardia cuya franja ya no existe en la configuración se muestra al final bajo «Franja {id}», sin horas.
- **RF-F4** Cada guardia muestra: grupo, asignatura y aula de la clase; «Ausente: {nombre}»; «Le corresponde: {nombre}»; «La cubre: {nombre}» solo si quien cubre no es quien le corresponde; y su estado («Sin cubrir», «Asignada», «Cubierta»). Si la cubre el usuario, se destaca con el texto «Te toca cubrirla».
- **RF-F5** Solo para `jefatura`/`admin`:
  - Botón «Asignar guardias del día». Al terminar, el cuadrante se sustituye por la respuesta y un aviso resume «N asignadas, M sin cubrir».
  - En cada guardia no cubierta, «Cambiar quién la cubre» abre un diálogo con los disponibles como opciones «{nombre} · {n} guardias en este hueco», en el orden de la API. Sin disponibles: «No hay más docentes disponibles en esta franja».
  - En cada guardia asignada, «Marcar como cubierta» pide confirmación: «Se sumará una guardia realizada a {nombre} en este hueco. No se puede deshacer.»
- **RF-F6** En la portada, «Tu día» lista las guardias de hoy que cubre el usuario: «{inicio} · Cubres a {grupo} ({asignatura}) en {aula}», con un enlace «Ver cuadrante» a `/guardias`. En fin de semana no se pide nada. Si la petición falla, la lista no aparece y el resto de la portada funciona.
- **RF-F7** La auditoría muestra con texto legible las acciones nuevas: `guardias.asignar` «Asignó guardias», `guardias.patch` «Modificó una guardia», `franjas.put` «Cambió las franjas del centro», `usuarios.put_horario` «Cambió un horario».

### 4.3 No funcionales

- **RNF-1** Sin datos simulados: todo sale de la API.
- **RNF-2** Solo se reutilizan componentes, hooks y tokens existentes; sin dependencias nuevas.
- **RNF-3** Escritorio y móvil (desde 375 px). En móvil cada guardia es una tarjeta.
- **RNF-4** Accesibilidad: controles con nombre accesible, foco visible, todo operable con teclado, `prefers-reduced-motion` respetado.
- **RNF-5** Las fechas viajan a la API como `YYYY-MM-DD` del calendario local (`isoLocal`), nunca con `toISOString` (pasaría a UTC y podría cambiar de día).
- **RNF-6** Mientras una acción está en curso su botón queda ocupado; no se envía dos veces.

## 5. Contratos

### Backend (añadido a F3-02)

```
DocenteDisponible { id: str, name: str, realizadas: int }
GET /api/v1/guardias/{id}/disponibles → 200 list[DocenteDisponible] · 401 · 403 · 404 · 409
```

Servicio: `guardia_service.disponibles_detalle(db, guardia_id: str) -> list[DocenteDisponible]`, sobre `disponibles(..., excluir_guardia_id=…)`, los contadores del hueco y `nombres.nombres_de`.

### PWA

| Pieza | Contrato |
|---|---|
| Tipos (`services/types.ts`) | `Franja`, `GuardiaEstado`, `Guardia`, `GuardiaPatchPayload`, `DocenteDisponible` con los campos de la API |
| Servicios (`services/modulos.ts`) | `listFranjas()`, `listGuardias(fecha, franja?)`, `asignarGuardias(fecha, franja?)`, `patchGuardia(id, payload)`, `listDisponiblesGuardia(id)` |
| Lógica pura (`lib/guardias.ts`) | `fechaLectiva`, `moverDiaLectivo`, `agruparPorFranja`, `esMia`, `resumenAsignacion` |
| Etiquetas (`lib/labels.ts`) | `ESTADO_GUARDIA` (`pendiente` «Sin cubrir» `aviso`, `asignada` «Asignada» `info`, `cubierta` «Cubierta» `ok`) y las acciones de auditoría de RF-F7 |

Las firmas exactas están en la Tarea 3 del plan.

## 6. Casos límite y errores

| Caso | Comportamiento esperado |
|---|---|
| Marcar cubierta dos veces a la vez (doble clic, dos pestañas o dos jefaturas) | La segunda recibe 409: aviso «Esta guardia ya estaba cubierta» y recarga del cuadrante |
| El docente elegido deja de estar disponible antes de confirmar | El `PATCH` devuelve 422: aviso con el mensaje del servidor y recarga del cuadrante y de los disponibles |
| Guardia de una franja que ya no existe | Visible al final bajo «Franja {id}», sin horas (RF-F3) |
| Día sin guardias | «No hay guardias para este día»; jefatura conserva el botón de asignar |
| Centro sin franjas configuradas | «El centro aún no tiene franjas configuradas» |
| Sesión caducada o red caída durante una acción | Aviso con el mensaje de error; el botón vuelve a estar disponible y la acción no se da por hecha |
| Error al cargar el cuadrante | Estado de error con «Reintentar» |
| Fecha de fin de semana | Nunca se envía a la API (RF-F2, RF-F6) |
| Docente sin jefatura | No ve ningún botón de acción (y el backend respondería 403 igualmente) |

## 7. Seguridad

- La autorización la decide el backend; la PWA solo oculta acciones con la capacidad existente `guardias.asignar`.
- El endpoint nuevo solo expone nombre y contador de docentes del claustro (dato no sensible), y solo a jefatura/admin.
- No se muestran motivos de ausencia (la API no los envía).

## 8. Criterios de aceptación

- **CA-1** El endpoint de disponibles cumple RF-B1 a RF-B4 (tests de §9).
- **CA-2** Un docente sin jefatura abre `/guardias`, ve el cuadrante del día con sus guardias destacadas y ningún botón de acción.
- **CA-3** Jefatura asigna las guardias del día y el aviso cuadra con el cuadrante.
- **CA-4** Jefatura cambia quién cubre eligiendo entre los disponibles ordenados por contador; aparece «La cubre» y «Le corresponde» no cambia.
- **CA-5** Jefatura marca una guardia como cubierta tras confirmar; después no quedan acciones sobre ella.
- **CA-6** Todos los casos de §6 se comportan como se indica.
- **CA-7** En fin de semana la página abre el lunes y la portada no pide guardias.
- **CA-8** «Tu día» muestra las guardias de hoy del usuario.
- **CA-9** Suite de pytest en verde; `npm run lint` sin errores y `npm run build` correcto; OpenAPI y `api-contract.md` actualizados.

## 9. Pruebas

**Backend** (`backend/tests/test_guardias.py`): `test_disponibles_ordenados_por_contador_y_nombre`, `test_disponibles_incluye_al_que_cubre_y_excluye_ausentes_y_ocupados`, `test_disponibles_guardia_cubierta_409`, `test_disponibles_id_inexistente_404`, `test_disponibles_permisos`.

**Frontend:** `npm run lint`, `npm run build` y la comprobación manual de la Tarea 7 del plan (escritorio y 375 px), que cubre CA-2 a CA-8 y cada fila de §6. Tests automáticos de la PWA pendientes de M-4 (Aymen).

## 10. Diseño técnico

El diseño, los archivos afectados y el orden están en el plan enlazado arriba (Tareas 2 a 7). Resumen: un endpoint de lectura en el router de guardias; tipos y servicios en los ficheros existentes del front; lógica pura en `lib/guardias.ts`; página en `pages/guardias/` (`GuardiasPage`, `GuardiaItem`, `CubrirGuardiaModal`); cambios mínimos en `App.tsx`, `navigation.ts`, `onboarding.ts`, `labels.ts`, `InicioPage.tsx` y `styles/pages.css`.

**Fuera de alcance:** guardias del aula de convivencia (I3-10), notificación de guardia asignada (I4-01), Calendar (I4-05), editor de horarios (I3-02 etapa 2).

## 11. Decisiones tomadas durante la implementación (16-12-2026)

- **Orden de disponibles:** a igualdad de contador se ordena por nombre **sin tener en cuenta tildes ni mayúsculas** («Álvaro» antes que «Zoe»); test `test_disponibles_orden_alfabetico_ignora_tildes`.
- **Quien cubre ahora** aparece en la lista con « (la cubre ahora)» y no se puede confirmar a esa misma persona (sería un cambio vacío que la auditoría registraría).
- **«Asignar guardias del día»** está deshabilitado mientras carga el cuadrante y oculto si la página está en error: una carga antigua podía pisar el resultado de la asignación.
- Mientras carga un día se muestra el esqueleto, nunca los datos del día anterior con acciones activas; una respuesta tardía nunca escribe en la lista de otro día.
- **Lector de pantalla:** en lugar de releer todo el cuadrante, una línea de estado oculta anuncia «{N} guardias el {fecha}».
- «Tu día» carga también las franjas para mostrar la hora; omite los campos nulos («una clase» si no hay grupo) y muestra mis guardias asignadas y cubiertas.
- Avisos extra tras éxito («Guardia marcada como cubierta», «Guardia reasignada»), coherentes con el resto de la app.
- **Pendiente (aparcado):** el diálogo «Cambiar quién cubre» se puede cerrar con Esc, el fondo o la X mientras se envía; si luego llega la respuesta tarde, puede cerrar un diálogo reabierto. No corrompe datos. Arreglarlo exige una prop nueva en el componente compartido `Modal.tsx` (fuera del alcance de I3-09).
