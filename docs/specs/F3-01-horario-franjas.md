# F3-01 — Horario real editable y franjas del centro

| Campo | Valor |
|---|---|
| Tarea | I3-02 (y la parte de horario/franjas de I3-01) |
| Responsable | Adrián |
| Estado de la spec | Aprobada (16-12-2026) |
| Requisitos de origen | Memoria §5.4.1 (horario semanal con reducciones), §5.4.2 (guardias por hueco horario), §8.1 (parámetros fuera del código); `AGENTS.md` («sin datos simulados») |

## 1. Problema

- El horario de cada docente solo se puede leer. No existe forma de crearlo ni de editarlo salvo el seed de desarrollo.
- Si un usuario no tiene horario, `usuario_service.get_horario` devuelve `DEFAULT_HORARIO_DIAS`, un horario ficticio de DWES/DWEC. Además las altas manuales y por OAuth guardan ese mismo horario ficticio. Un docente real nuevo ve clases que no tiene y el resto de módulos (guardias, convivencia, Calendar) no pueden razonar sobre datos reales.
- No hay definición de **franjas horarias del centro**. La memoria habla de «hueco horario concreto», y el contrato de guardias y ausencias identifica los huecos con un `franja: string`, pero nada define qué franjas existen.

## 2. Objetivo funcional

1. Administración define las franjas horarias del centro (configurables, no fijas en el código).
2. Administración asigna a cada docente su horario semanal real referenciando esas franjas.
3. Ningún usuario recibe un horario inventado: sin horario asignado, el horario está vacío.

## 3. Requisitos

### Funcionales

- **RF-1** `GET /api/v1/franjas`: cualquier usuario activo obtiene la lista de franjas ordenada por `inicio`. Si no hay ninguna configurada devuelve `[]`.
- **RF-2** `PUT /api/v1/franjas` (solo `admin`): sustituye la lista completa de franjas.
- **RF-3** `PUT /api/v1/usuarios/{id}/horario` (solo `admin`): sustituye el horario semanal completo del usuario. Cada bloque referencia una franja por su `id`; el servidor rellena `inicio` y `fin` desde la franja.
- **RF-4** `GET /api/v1/usuarios/me/horario` y `GET /api/v1/usuarios/{id}/horario` mantienen su contrato y permisos actuales; solo cambia que **no hay fallback**: sin horario → `dias` vacío.
- **RF-5** Las altas (`create_manual`, `create_from_google`) guardan `horario: {}`. Se elimina `DEFAULT_HORARIO_DIAS`.
- **RF-6** Las dos escrituras quedan en la auditoría con `antes` y `despues` (`franjas.put`, `usuarios.put_horario`) usando `auditoria_service.record_required` (503 si no se puede auditar, como el resto de mutaciones).
- **RF-7** El seed de demostración configura las franjas a partir de su constante `FRANJAS` (ids `"1"`…`"6"` en orden) y genera horarios cuyos bloques incluyen el `franja` correspondiente.

### No funcionales

- **RNF-1** Lógica en servicios (`services/franja_service.py`, `services/usuario_service.py`); routers finos.
- **RNF-2** Validación con Pydantic + validaciones de dominio en el servicio; errores `{detail}`.
- **RNF-3** Compatibilidad: los bloques ya guardados sin `franja` (datos antiguos del seed) se siguen devolviendo con `franja: null`. La PWA actual (`HorarioPage`, `InicioPage`, `DiaTimeline`) debe seguir funcionando sin cambios de comportamiento.

## 4. Contratos

### Modelos (Pydantic, `app/models/franja.py` y `app/models/usuario.py`)

```
Franja            { id: str, inicio: "HH:MM", fin: "HH:MM" }
FranjasPut        { franjas: list[Franja] }
BloqueHorario     { inicio, fin, tipo, asignatura?, grupo?, aula?, franja?: str | None }   # se añade `franja`
BloqueHorarioIn   { franja: str, tipo: "clase" | "guardia" | "reduccion", asignatura?: str, grupo?: str, aula?: str }
HorarioPut        { dias: dict[str, list[BloqueHorarioIn]] }
Horario           { usuario_id, dias }   # sin cambios de forma
```

### Persistencia

- Franjas: colección existente `configuracion`, documento `{"_id": "franjas", "franjas": [...], "actualizado_en", "actualizado_por_id"}` (mismo patrón que `_id: "dashboard"` en `dashboard_service`).
- Horario: campo existente `usuarios.horario` = `{ "lunes": [BloqueHorario…], …, "viernes": [...] }`. Tras un `PUT` se guardan siempre las cinco claves (las no enviadas como `[]`).

### Endpoints

| Método | Ruta | Roles | Respuestas |
|---|---|---|---|
| GET | `/api/v1/franjas` | activo | 200 `list[Franja]` · 401 · 403 (pendiente) |
| PUT | `/api/v1/franjas` | `admin` | 200 `list[Franja]` · 401 · 403 · 409 · 422 |
| PUT | `/api/v1/usuarios/{id}/horario` | `admin` | 200 `Horario` · 401 · 403 · 404 · 409 · 422 |

## 5. Reglas de validación, casos límite y errores

**Franjas (`PUT /franjas`)**
- 1 a 12 franjas; lista vacía → 422.
- `id`: 1–10 caracteres `[A-Za-z0-9_-]`; ids repetidos → 422.
- `inicio`/`fin`: formato `HH:MM` 00:00–23:59 (`"8:15"`, `"24:00"`, `"08:60"` → 422); `inicio < fin`, si no → 422.
- Sin solapes: ordenadas por `inicio`, cada `fin` ≤ `inicio` de la siguiente; solape → 422.
- **Integridad con horarios existentes → 409:** si algún usuario tiene bloques con un `franja` que en la nueva lista no existe o cambia de `inicio`/`fin`, se rechaza indicando los ids afectados. Primero hay que cambiar esos horarios.
- Respuesta ordenada por `inicio`.

**Horario (`PUT /usuarios/{id}/horario`)**
- `id` inexistente o no válido → 404.
- Sin franjas configuradas → 409 «Configura primero las franjas del centro».
- Claves de `dias` permitidas: `lunes`, `martes`, `miercoles`, `jueves`, `viernes` (sin tilde, como hoy); otra clave → 422.
- `franja` inexistente → 422. La misma franja dos veces en un día → 422.
- `tipo = clase` exige `asignatura` y `grupo` no vacíos; en todos los tipos los textos se recortan y tienen máximo 60 caracteres → 422 si se superan.
- `dias` vacío (`{}`) es válido: deja el horario vacío.
- El usuario puede estar en cualquier estado (se permite preparar el horario de una cuenta pendiente).
- Bloques de cada día devueltos ordenados por `inicio`.

## 6. Seguridad

- Escrituras solo `admin` mediante `require_roles("admin")`; lecturas con las reglas actuales (admin o el propio usuario para horarios de terceros).
- Nunca se confía en `inicio`/`fin` enviados por el cliente: el modelo de entrada no los acepta (se ignoran campos extra o se rechazan; el modelo `BloqueHorarioIn` no los define).
- Auditoría obligatoria de las dos mutaciones.

## 7. Criterios de aceptación

- **CA-1** Un usuario recién creado (manual u OAuth) tiene `GET …/horario` → `dias == {}`.
- **CA-2** `PUT /franjas` con datos válidos devuelve la lista ordenada y queda auditado con `antes`/`despues`.
- **CA-3** Todas las reglas de §5 devuelven el código indicado.
- **CA-4** `PUT /usuarios/{id}/horario` guarda bloques con `inicio`/`fin` de la franja y `franja` relleno, normaliza los cinco días y queda auditado.
- **CA-5** `docente` → 403 en ambos `PUT`; sin token → 401.
- **CA-6** El seed (`python -m scripts.seed_demo`) sigue funcionando y deja franjas + horarios coherentes.
- **CA-7** Toda la suite de pytest existente sigue en verde; `npm run lint` y `npm run build` del frontend en verde.
- **CA-8** OpenAPI y `docs/api-contract.md` documentan los tres endpoints y el campo `franja`.

## 8. Pruebas (`backend/tests/test_horario_franjas.py`)

`test_franjas_vacias_devuelve_lista_vacia` · `test_put_franjas_admin_ordena_y_audita` · `test_put_franjas_docente_403` · `test_put_franjas_sin_token_401` · `test_put_franjas_lista_vacia_422` · `test_put_franjas_ids_duplicados_422` · `test_put_franjas_hora_invalida_422` (parametrizado: `"8:15"`, `"24:00"`, `"08:60"`) · `test_put_franjas_inicio_no_menor_que_fin_422` · `test_put_franjas_solapadas_422` · `test_put_franjas_conflicto_con_horario_existente_409` · `test_usuario_nuevo_tiene_horario_vacio` · `test_put_horario_rellena_horas_y_normaliza_dias` · `test_put_horario_audita_antes_despues` · `test_put_horario_sin_franjas_409` · `test_put_horario_franja_inexistente_422` · `test_put_horario_dia_invalido_422` · `test_put_horario_franja_repetida_422` · `test_put_horario_clase_sin_grupo_422` · `test_put_horario_docente_403` · `test_put_horario_usuario_inexistente_404` · `test_put_horario_vacio_valido`.

## 9. Diseño técnico

**Enfoque:** las franjas son configuración del centro (documento en `configuracion`); el horario sigue embebido en el usuario. Los bloques referencian la franja por `id` y guardan una copia de `inicio`/`fin` para no romper a la PWA ni a los consumidores actuales.

| Archivo | Cambio |
|---|---|
| `app/models/franja.py` (nuevo) | `Franja`, `FranjasPut` con validadores de formato |
| `app/models/usuario.py` | `BloqueHorario.franja`, `BloqueHorarioIn`, `HorarioPut`; eliminar `DEFAULT_HORARIO_DIAS` |
| `app/services/franja_service.py` (nuevo) | `listar(db) -> list[Franja]`, `por_id(db) -> dict[str, Franja]`, `reemplazar(db, franjas, actor) -> tuple[list[Franja], list[Franja]]` (antes, después) con validación de solapes e integridad (409) |
| `app/services/usuario_service.py` | `get_horario` sin fallback; altas con `horario: {}`; `put_horario(db, user_id, payload) -> tuple[Horario, Horario]` |
| `app/api/franjas.py` (nuevo) | `GET` y `PUT /franjas` |
| `app/api/usuarios.py` | `PUT /{id}/horario` + auditoría |
| `app/main.py` | registrar router `franjas` |
| `scripts/seed_demo.py` | sembrar documento de franjas e incluir `franja` en los bloques |
| `openapi/openapi.yaml`, `docs/api-contract.md` | endpoints, esquemas y campo `franja` |
| `frontend/src/services/types.ts` | `franja?: string \| null` en `BloqueHorario` (sin más cambios de UI en esta etapa) |
| `tests/test_horario_franjas.py` (nuevo) | §8 |

**Orden:** modelos → `franja_service` + tests de franjas → `put_horario` + tests → quitar fallback y ajustar tests existentes que lo asumieran → seed → OpenAPI/docs → tipos del front → suite completa.

**Etapas:**
- **Etapa 1 (16-12-2026):** todo lo anterior (backend, contrato, seed, tipos).
- **Etapa 2 (siguiente sesión):** editor en la PWA (Administración → Usuarios: franjas del centro y horario por docente, con rejilla día × franja). Se especificará como ampliación de esta spec antes de programarla. I3-02 no pasa a `COMPLETADA` hasta terminar la etapa 2.

**Fuera de alcance:** notificación de «cambio de horario» (I4-01), comparador de horarios (X-1), importación masiva.

## 10. Decisiones tomadas durante la implementación (16-12-2026)

- `BloqueHorarioIn` rechaza campos desconocidos (`extra="forbid"`): enviar `inicio`/`fin` → 422. De las dos opciones que permitía §6 se elige la más estricta.
- La comprobación de integridad del `PUT /franjas` (409) solo considera bloques guardados **con** `franja`; los bloques antiguos sin `franja` no bloquean.
- El seed sobrescribe el documento `configuracion/franjas` de la base de datos en la que se ejecuta (RF-7).

## 11. Etapa 2 — Editor de horarios en la PWA (ampliación aprobada el 17-12-2026)

Entrevista de requisitos con Adrián el 17-12-2026. Los ids `D-n` son los de la sección de decisiones de [F3-04](F3-04-convivencia.md#12-registro-de-decisiones-17-12-2026), que comparte numeración con esta ampliación.

### 11.1 Cambios de requisitos sobre la etapa 1

| Regla de la etapa 1 | Nueva regla | Decisión |
|---|---|---|
| Franja = `{id, inicio, fin}` | Se añade `tipo: "lectiva" \| "recreo"` (por defecto `lectiva`; los documentos guardados sin `tipo` se leen como `lectiva`) | D-22 |
| Cambiar `inicio`/`fin` de una franja usada → 409 | **Se propaga en cascada**: mismo `id` con horas nuevas → el servidor actualiza `inicio`/`fin` de todos los bloques que la usan, en la misma operación y auditado. El 409 queda solo para **eliminar** una franja en uso o **pasarla a `recreo`** si algún bloque que no es `guardia` la usa | D-23 |
| `PUT /usuarios/{id}/horario` solo `admin` | `admin` **y `jefatura`**. `PUT /franjas` sigue siendo solo `admin` | D-24 |
| `GET /usuarios/{id}/horario`: admin o el propio | admin, **jefatura** o el propio | D-24 |
| `GET /usuarios` solo `admin` | `admin` y **`jefatura` (solo lectura)**; las escrituras de usuarios siguen siendo solo de admin | D-27 |
| `PUT` de horario sin control de concurrencia | Control de versión optimista: `Horario.version` (entero) en la respuesta; `HorarioPut.version` **obligatorio**; si no coincide con el guardado → 409 «Otra persona ha cambiado este horario; recarga» | D-25 |
| Bloque de guardia sin más datos | Los bloques `guardia` llevan `destino: "ordinaria" \| "convivencia"` (por defecto `ordinaria`; los guardados sin `destino` se leen como `ordinaria`) | D-1 |

### 11.2 Nuevas reglas de validación del horario (`PUT /usuarios/{id}/horario`)

- `destino` solo se admite con `tipo = "guardia"`; con otro tipo → 422.
- En una franja `recreo` solo se admiten bloques `tipo = "guardia"` con `destino` `ordinaria`; la zona (p. ej. «Planta baja») va en `aula`. Clase o reducción en recreo → 422; `destino = "convivencia"` en recreo → 422 (D-22).
- **Unicidad de la guardia de convivencia (D-2):** como máximo un docente en todo el centro con `guardia`+`convivencia` en cada `(día, franja)`. Si otro usuario ya la tiene → 409 «La guardia del aula de convivencia del {día} en la franja {id} ya la tiene {nombre}».
- `version` distinta de la guardada → 409 (antes que cualquier otra comprobación de datos).

### 11.3 Efecto sobre guardias (F3-02)

- `guardia_service.disponibles()` **excluye** los bloques `destino = "convivencia"`: el docente de guardia de convivencia no entra en el reparto de guardias ordinarias de ese hueco (D-1).
- Las franjas `recreo` nunca generan guardias (no hay bloques `clase` en ellas). La página `/guardias` no muestra franjas `recreo` (D-22).
- La ausencia de un docente con guardia de recreo no se gestiona en el sistema: **PENDIENTE DE DECISIÓN** (D-22).

### 11.4 Contratos

```
Franja           { id, inicio, fin, tipo: "lectiva" | "recreo" = "lectiva" }
BloqueHorario    { inicio, fin, tipo, asignatura?, grupo?, aula?, franja?, destino?: "ordinaria" | "convivencia" }
BloqueHorarioIn  { franja, tipo, asignatura?, grupo?, aula?, destino?: "ordinaria" | "convivencia" }   # extra="forbid"
HorarioPut       { version: int, dias: dict[str, list[BloqueHorarioIn]] }
Horario          { usuario_id, version: int, dias }
```

Persistencia: `usuarios.horario_version` (entero; ausente = 0), incrementado con `$inc` en la misma actualización condicional que guarda el horario. Auditoría de `franjas.put` añade `detalle.propagadas: [ids]`.

| Método | Ruta | Roles | Respuestas nuevas |
|---|---|---|---|
| GET | `/api/v1/usuarios` | `admin`, `jefatura` | — |
| GET | `/api/v1/usuarios/{id}/horario` | `admin`, `jefatura`, propio | `version` en la respuesta |
| PUT | `/api/v1/usuarios/{id}/horario` | `admin`, `jefatura` | 409 versión / convivencia ocupada · 422 reglas §11.2 |
| PUT | `/api/v1/franjas` | `admin` | 200 con cascada · 409 solo eliminar/pasar a recreo una franja en uso |

### 11.5 Interfaz (D-26, D-28)

- Página nueva **Administración → Horarios** (`/admin/horarios`), visible para `admin` y `jefatura`:
  - Pestaña **Horario por docente**: selector de usuario activo (`GET /usuarios?estado=activo`, paginado) y rejilla.
  - Pestaña **Franjas del centro**: solo `admin`. Tabla editable `id` (solo escribible al crear la fila; la PWA sugiere el siguiente número o `R1`, `R2`… para recreos), `inicio`, `fin`, `tipo`; un único «Guardar» envía `PUT /franjas`.
- Desde Usuarios, admin tiene un acceso «Horario» por fila que abre `/admin/horarios?usuario=<id>`.
- **Rejilla en escritorio:** columnas lunes–viernes, filas por franja ordenadas por `inicio`, recreos sombreados. Clic en celda → formulario: `tipo`, `asignatura`, `grupo`, `aula`, `destino` (solo si `guardia` y franja lectiva) y «Vaciar».
- **Móvil:** pestañas por día con la lista de franjas.
- **Guardado explícito:** «Guardar» envía un único `PUT` con la `version` cargada; aviso al salir con cambios sin guardar. Los 409/422 del servidor se muestran con su `detail`. El cliente no replica reglas: solo desactiva campos que no aplican.
- «Mi horario», «Tu día» (`DiaTimeline`) e Inicio muestran los recreos y etiquetan «Guardia · Aula de convivencia» (enlace a `/convivencia`).
- Fuera de alcance: copiar días, plantillas, importación.

### 11.6 Criterios de aceptación de la etapa 2

- **CA-9** `PUT /franjas` que cambia las horas de una franja en uso responde 200 y deja `inicio`/`fin` actualizados en todos los horarios que la usan; auditado con `propagadas`.
- **CA-10** Eliminar una franja en uso o pasarla a `recreo` con clases → 409 con los ids.
- **CA-11** Todas las reglas de §11.2 devuelven el código indicado.
- **CA-12** Dos `PUT` de horario con la misma `version`: el primero 200, el segundo 409; el horario guardado es el del primero.
- **CA-13** `jefatura` → 200 en `GET /usuarios`, `GET/PUT /usuarios/{id}/horario`; 403 en `PUT /franjas`, `POST /usuarios`, `PATCH /usuarios/{id}`. `docente` → 403 en el horario ajeno.
- **CA-14** Un docente con guardia de convivencia en `(lunes, 3)` nunca aparece en `disponibles(lunes, 3)`.
- **CA-15** La página Horarios permite a admin y jefatura crear y editar el horario completo de un docente en escritorio y móvil; admin edita las franjas; jefatura no ve la pestaña de franjas. `npm run lint` y `npm run build` en verde; comprobación manual documentada (no hay Vitest: M-4).

### 11.7 Pruebas nuevas (`backend/tests/test_horario_franjas.py`)

`test_put_franjas_cambio_hora_propaga_a_horarios` · `test_put_franjas_eliminar_en_uso_409` · `test_put_franjas_pasar_a_recreo_con_clase_409` · `test_franja_sin_tipo_se_lee_lectiva` · `test_put_horario_destino_sin_guardia_422` · `test_put_horario_clase_en_recreo_422` · `test_put_horario_convivencia_en_recreo_422` · `test_put_horario_guardia_recreo_valida` · `test_put_horario_convivencia_ocupada_409` · `test_put_horario_convivencia_mismo_usuario_se_puede_reguardar` · `test_put_horario_version_obsoleta_409` · `test_put_horario_sin_version_422` · `test_permisos_jefatura_horarios_y_usuarios` · `test_bloque_guardia_sin_destino_se_lee_ordinaria`. En `tests/test_guardias.py`: `test_guardia_convivencia_no_esta_disponible`. Se adaptan los tests existentes de §8 para enviar `version` y se sustituye `test_put_franjas_conflicto_con_horario_existente_409` por los dos tests de 409 anteriores.

### 11.8 Riesgo aceptado

La unicidad de la guardia de convivencia (D-2) se comprueba leyendo antes de escribir: dos `PUT` simultáneos sobre **usuarios distintos** podrían dejar dos titulares en el mismo hueco. El impacto es acotado (ambos tendrían acceso legítimo a la misma aula) y las personas que editan horarios son pocas. Se documenta en lugar de introducir una colección de bloqueo.
