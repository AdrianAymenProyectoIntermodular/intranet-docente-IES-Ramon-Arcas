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
