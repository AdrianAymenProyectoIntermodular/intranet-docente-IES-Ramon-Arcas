# F3-04 — Aula de convivencia (contrato, backend, PWA) y KPI 8

| Campo | Valor |
|---|---|
| Tareas | I3-01 (parte de convivencia), I3-10 (backend), I3-11 (PWA), I3-14a (KPI 8) |
| Responsable | Adrián |
| Estado de la spec | Aprobada (17-12-2026) |
| Depende de | [F3-01 §11](F3-01-horario-franjas.md#11-etapa-2--editor-de-horarios-en-la-pwa-ampliación-aprobada-el-17-12-2026) (`destino` en el horario y unicidad de la guardia de convivencia) · [F3-02](F3-02-guardias.md) (`ausentes_en`, zona horaria) |
| Requisitos de origen | Memoria §5.3.3 (aula de convivencia), §5.4.2 (guardia con destino específico), §5.9.1 (auditoría), §5.9.3 (trazabilidad de accesos a datos de menores), §5.11 KPI 8 |

## 1. Problema

La memoria exige que jefatura derive alumnos al aula de convivencia con motivo y trabajo, y que el docente con la guardia de ese aula vea a esos alumnos **solo durante su hora**. No existe modelo, contrato, backend ni interfaz, y el KPI 8 («Uso del aula de convivencia») figura como pendiente en el panel de Dirección.

## 2. Definiciones

- **Franja actual:** con `ahora` convertido a `Europe/Madrid` mediante `zoneinfo` (nunca sumando horas a mano), la franja `lectiva` con `inicio ≤ HH:MM < fin` en un día de lunes a viernes. Fuera de franja lectiva (recreo, antes, después, fin de semana) no hay franja actual.
- **Titular** de `(fecha, franja)`: usuario `activo` con bloque `tipo = "guardia"`, `destino = "convivencia"` en esa franja de ese día de la semana (como mucho uno, F3-01 §11.2).
- **Sustituto** de `(fecha, franja)`: usuario `activo` nombrado por jefatura para esa fecha y franja (como mucho uno).
- **Responsable** de `(fecha, franja)`: el sustituto, si existe; si no, el titular **no ausente** (`ausentes_en`). Si no hay ninguno, la franja está «sin docente».
- **Derivación vigente en `(fecha, franja)`:** `estado = "activa"`, `fecha_inicio ≤ fecha ≤ fecha_fin` y (`franjas` vacía o contiene `franja`).
- **Derivación finalizada:** `fecha_fin < hoy` (no se guarda; se calcula).

## 3. Requisitos funcionales

### Derivaciones (jefatura, admin)

- **RF-1 Alta.** `alumno_id`, `fecha_inicio`, `fecha_fin`, `franjas` (ids de franjas `lectiva`; vacía = día completo), `motivo`, `trabajo`. `fecha_inicio ≥ hoy` (D-12).
- **RF-2 Solapes.** Un alumno no puede tener dos derivaciones `activa` vigentes en una misma `(fecha, franja)` → 409 con el id de la que choca (D-8). Se comprueba también al editar.
- **RF-3 Edición** de `motivo`, `trabajo`, `fecha_inicio`, `fecha_fin`, `franjas` solo si está `activa` y no finalizada (409 si no). Una `fecha_inicio` que cambia debe ser ≥ hoy; `fecha_fin ≥ hoy` (D-12).
- **RF-4 Anulación** con `motivo_anulacion` obligatorio; solo si está `activa` y no finalizada (409 si no). Nunca se borra (D-10).
- **RF-5 Consulta** del listado (`vigencia`: `hoy`, `proximas`, `historico`) y del detalle con sus asistencias. Incluye el motivo.

### Sustituciones (jefatura, admin)

- **RF-6** Nombrar, cambiar o quitar el sustituto de una `(fecha, franja)` lectiva, con `fecha ≥ hoy` y día lectivo. Cualquier usuario `activo` (D-4). Con sustituto, el titular pierde el acceso en esa franja (D-5). Se puede nombrar aunque no haya titular.

### Aula (responsable de la franja actual)

- **RF-7** `GET /convivencia/aula` devuelve la franja actual, la vía (`titular`/`sustituto`) y las derivaciones vigentes con **nombre, grupo, trabajo y asistencia marcada**, sin motivo (D-13). Sin acceso → 403.
- **RF-8** Marcar asistencia (`asistio: true|false`) de una derivación vigente en la franja actual; marcar dos veces corrige el valor (D-14).
- **RF-9** `GET /convivencia/aula/mis-franjas`: las franjas de hoy en las que el usuario será (o es) responsable, sin datos de alumnos, para el mensaje «fuera de franja».

### Cuadrante del día (jefatura, admin)

- **RF-10** `GET /convivencia/cuadrante?fecha=`: por cada franja lectiva, responsable (o «sin docente»), vía, derivaciones vigentes y asistencia.

### KPI 8 (directiva, admin) — I3-14a

- **RF-11** `GET /dashboard/convivencia?curso_escolar=` (por defecto, el actual) devuelve, **sin nombres ni ids de alumnos** (D-11, D-30):
  - `derivaciones` (no anuladas con `fecha_inicio` en el curso), `alumnos_distintos`;
  - `franjas_previstas`: pares (alumno, día lectivo L–V, franja) cubiertos por derivaciones no anuladas dentro del curso;
  - `asistencias`: `asistio`, `no_asistio`, `sin_marcar` (franjas previstas ya terminadas sin marca);
  - `por_grupo` y `por_mes` (`YYYY-MM`) con `derivaciones` y `franjas_previstas`;
  - `franjas_sin_docente`: pares `(fecha, franja)` ya terminados con al menos una derivación vigente y sin responsable.

## 4. Requisitos no funcionales y de seguridad

- **RNF-1** Routers finos; lógica en `services/convivencia_service.py` (derivaciones, sustituciones, asistencias, cuadrante), `services/convivencia_acceso.py` (reloj y regla de acceso, sin escrituras) y `dashboard_service.get_convivencia`.
- **RNF-2** **Reloj inyectable:** `convivencia_acceso.ahora() -> datetime` (aware, UTC). Los tests lo sustituyen con `monkeypatch`. Toda decisión horaria convierte con `astimezone(ZoneInfo("Europe/Madrid"))`.
- **RNF-3 Sin parámetros de identidad ni franja en el aula:** `GET /aula` y `PUT /aula/asistencias/{id}` no aceptan usuario, fecha ni franja; salen del JWT y del reloj. Una `derivacion_id` que no esté vigente en la franja actual → 404 (no se revela si existe).
- **RNF-4 Minimización:** el docente nunca recibe `motivo`, `alumno_id` interno de otras franjas ni datos de otras derivaciones; `directiva` solo agregados.
- **RNF-5 Auditoría** (D-15…D-18), todas con `recurso_tipo = "convivencia"`:

| Acción | Función | `detalle` |
|---|---|---|
| `convivencia.aula_consultar` | `record_required` | `fecha`, `franja`, `via`, `derivacion_ids` |
| `convivencia.aula_denegado` | `record` | `fecha`, `franja` (o `null`), `motivo`: `fuera_de_franja` \| `sin_acceso` |
| `convivencia.listar`, `convivencia.detalle`, `convivencia.cuadrante` | `record_required` | filtros y `derivacion_ids` devueltos |
| `convivencia.crear`, `convivencia.editar`, `convivencia.anular` | `record_required` | `alumno_id`, `campos` modificados (nombres, **sin texto** de `motivo`, `trabajo` ni `motivo_anulacion`), fechas y franjas |
| `convivencia.sustitucion_put`, `convivencia.sustitucion_delete` | `record_required` | `fecha`, `franja`, `usuario_id` antes/después |
| `convivencia.asistencia` | `record_required` | `derivacion_id`, `fecha`, `franja`, `asistio` |

- **RNF-6** La auditoría no tiene endpoints de escritura (comprobado: solo `GET /auditoria`); se mantiene así.
- **RNF-7** Validación Pydantic con `extra="forbid"` en las entradas (evita asignación masiva de `estado`, `creado_por_id`…); textos recortados; `motivo` 1–500, `trabajo` 1–2000, `motivo_anulacion` 1–300 caracteres.
- **RNF-8** La PWA muestra los textos como texto (React escapa); prohibido `dangerouslySetInnerHTML`. No se guarda nada de convivencia en `localStorage`.
- **RNF-9** Retención de derivaciones, asistencias y auditoría: **PENDIENTE DE DECISIÓN** (RGPD, D-19).

## 5. Contrato API (prefijo `/api/v1`)

| Método | Ruta | Roles | Cuerpo | Respuestas |
|---|---|---|---|---|
| GET | `/convivencia/derivaciones?vigencia=hoy\|proximas\|historico&alumno_id=` | `jefatura`, `admin` | — | 200 `list[Derivacion]` · 401 · 403 · 422 · 503 |
| POST | `/convivencia/derivaciones` | `jefatura`, `admin` | `DerivacionCreate` | 201 `Derivacion` · 401 · 403 · 409 · 422 · 503 |
| GET | `/convivencia/derivaciones/{id}` | `jefatura`, `admin` | — | 200 `DerivacionDetalle` · 401 · 403 · 404 · 503 |
| PATCH | `/convivencia/derivaciones/{id}` | `jefatura`, `admin` | `DerivacionPatch` | 200 `Derivacion` · 401 · 403 · 404 · 409 · 422 · 503 |
| POST | `/convivencia/derivaciones/{id}/anulacion` | `jefatura`, `admin` | `DerivacionAnulacion` | 200 `Derivacion` · 401 · 403 · 404 · 409 · 422 · 503 |
| GET | `/convivencia/sustituciones?fecha=` | `jefatura`, `admin` | — | 200 `list[Sustitucion]` · 422 |
| PUT | `/convivencia/sustituciones/{fecha}/{franja}` | `jefatura`, `admin` | `SustitucionPut` | 200 `Sustitucion` · 401 · 403 · 422 · 503 |
| DELETE | `/convivencia/sustituciones/{fecha}/{franja}` | `jefatura`, `admin` | — | 204 · 401 · 403 · 404 · 503 |
| GET | `/convivencia/cuadrante?fecha=` | `jefatura`, `admin` | — | 200 `list[FranjaConvivencia]` · 422 · 503 |
| GET | `/convivencia/aula` | activo con acceso ahora | — | 200 `AulaActual` · 401 · 403 · 503 |
| PUT | `/convivencia/aula/asistencias/{derivacion_id}` | activo con acceso ahora | `AsistenciaPut` | 200 `AlumnoAula` · 401 · 403 · 404 · 422 · 503 |
| GET | `/convivencia/aula/mis-franjas` | activo | — | 200 `list[MiFranjaConvivencia]` |
| GET | `/dashboard/convivencia?curso_escolar=` | `directiva`, `admin` | — | 200 `DashboardConvivencia` · 422 |
| GET | `/alumnos` (cambio) | `docente`, **`jefatura`**, `admin` | — | sin cambios de forma (D-20) |

```
Derivacion           { id, alumno_id, alumno_nombre, grupo, fecha_inicio: date, fecha_fin: date,
                       franjas: list[str], motivo, trabajo, estado: "activa" | "anulada",
                       finalizada: bool, motivo_anulacion?, creado_por_id, creado_por_nombre?,
                       creado_en, actualizado_en }
DerivacionDetalle    Derivacion + { asistencias: list[{ fecha, franja, asistio, marcado_por_nombre? }] }
DerivacionCreate     { alumno_id, fecha_inicio, fecha_fin, franjas: list[str] = [], motivo, trabajo }   # extra=forbid
DerivacionPatch      { fecha_inicio?, fecha_fin?, franjas?, motivo?, trabajo? }   # al menos uno; extra=forbid
DerivacionAnulacion  { motivo_anulacion }
Sustitucion          { fecha, franja, usuario_id, usuario_nombre?, creado_por_id }
SustitucionPut       { usuario_id }
AlumnoAula           { derivacion_id, alumno_nombre, grupo, trabajo, asistio: bool | null }
AulaActual           { fecha, franja: Franja, via: "titular" | "sustituto", alumnos: list[AlumnoAula] }
FranjaConvivencia    { franja: Franja, responsable_id?, responsable_nombre?, via?: "titular" | "sustituto",
                       titular_ausente: bool, alumnos: list[AlumnoAula] }
MiFranjaConvivencia  { franja: Franja, via: "titular" | "sustituto" }
AsistenciaPut        { asistio: bool }
DashboardConvivencia { curso_escolar, derivaciones, alumnos_distintos, franjas_previstas,
                       asistencias: { asistio, no_asistio, sin_marcar },
                       por_grupo: list[{ grupo, derivaciones, franjas_previstas }],
                       por_mes: list[{ mes, derivaciones, franjas_previstas }],
                       franjas_sin_docente }
```

**Persistencia**

- `convivencia_derivaciones`: `{ alumno_id, fecha_inicio: "YYYY-MM-DD", fecha_fin, franjas, motivo, trabajo, estado, motivo_anulacion, creado_por_id, creado_en, actualizado_en, anulado_por_id, anulado_en }`. Índices `(alumno_id, estado)` y `(estado, fecha_inicio, fecha_fin)`.
- `convivencia_sustituciones`: `{ fecha, franja, usuario_id, creado_por_id, creado_en }`, único `(fecha, franja)`.
- `convivencia_asistencias`: `{ derivacion_id, alumno_id, fecha, franja, asistio, marcado_por_id, marcado_en }`, único `(derivacion_id, fecha, franja)`; escritura con upsert.
- **Serialización de solapes (sin transacciones):** campo `alumnos.convivencia_version` (ausente = 0). Alta/edición: leer `v`; comprobar solapes; escribir la derivación; `update_one({_id: alumno, convivencia_version: v | ausente}, {$inc: 1})`. Si no casa, otra operación concurrente tocó a ese alumno: se **deshace** la escritura (borrar la insertada o restaurar `antes`) y se responde 409 «Otra operación sobre este alumno está en curso; reintenta».

## 6. Casos límite y errores

| Caso | Resultado |
|---|---|
| Alta con `fecha_inicio < hoy` | 422 |
| `fecha_fin < fecha_inicio`; franja inexistente o `recreo`; franja repetida | 422 |
| Fecha de alta en fin de semana | se admite si el rango contiene algún día lectivo; rango solo de fin de semana → 422 |
| `alumno_id` inexistente o no válido | 422 |
| Campos extra (`estado`, `creado_por_id`…) en la entrada | 422 |
| Solape con otra derivación activa del mismo alumno | 409 con el id |
| Dos altas simultáneas solapadas del mismo alumno | una 201, la otra 409; queda una sola derivación |
| Editar o anular derivación anulada o finalizada | 409 |
| Derivación anulada | deja de contar en aula, cuadrante, solapes y KPI 8 |
| `GET /aula` a las `inicio` exactas de la franja | acceso (inclusivo) |
| `GET /aula` a las `fin` exactas | sin acceso (exclusivo) → 403 y `aula_denegado` |
| `GET /aula` en recreo, fin de semana o fuera de horario | 403 |
| Titular ausente (sin sustituto) | 403 para el titular; franja «sin docente» en el cuadrante |
| Sustituto nombrado durante la franja | el titular pierde el acceso en la siguiente petición |
| Docente con guardia de convivencia en otra franja | 403 |
| `PUT /aula/asistencias/{id}` con derivación de otra franja, anulada, de otro día o inexistente | 404 |
| Asistencia marcada justo después de terminar la franja | 403 |
| Lunes siguiente a un cambio de hora (29-03-2027 y 26-10-2026): 08:30 Madrid | acceso según hora local (06:30 UTC en verano, 07:30 UTC en invierno) |
| Sustituto `pendiente`/`inactivo`/inexistente; franja `recreo`; `fecha` pasada o fin de semana | 422 |
| `DELETE` sustitución inexistente | 404 |
| Fallo al escribir auditoría obligatoria | 503 y no se devuelven datos |

## 7. Interfaz (I3-11, D-29)

Ruta única `/convivencia`, visible en el menú para cualquier usuario activo (el servidor decide el acceso).

- **Jefatura y admin** — pestañas:
  1. **Derivaciones:** filtro `hoy`/`próximas`/`histórico`; alta (buscador de alumno `GET /alumnos`, fechas, franjas lectivas o «día completo», motivo, trabajo), edición y anulación (pide `motivo_anulacion`). Errores 409/422 con el `detail` del servidor.
  2. **Hoy en el aula:** `GET /cuadrante` de hoy; por franja, responsable (titular/sustituto) o «sin docente» destacado, alumnos y asistencia.
  3. **Sustituciones:** fecha, franja y usuario activo; quitar sustitución.
- **Resto de usuarios** (y jefatura si además es responsable ahora): vista **Aula**: franja actual con hora de fin, lista de alumnos (nombre, grupo, trabajo) y botones **Asistió** / **No asistió**. Sin acceso: «No tienes guardia en el aula de convivencia en este momento» y `mis-franjas` de hoy. Sin actualización automática; un 403 en una acción muestra «Tu franja ha terminado».
- Estados de carga, error con reintento y vacío («No hay alumnos derivados en esta franja»).
- En «Tu día» (Inicio), el bloque «Guardia · Aula de convivencia» enlaza a `/convivencia`.
- **Panel de Dirección (I3-14a):** sección KPI 8 con las cifras de RF-11 y el selector de curso escolar, siguiendo el patrón de `RetrasosPanel`; la tarjeta «Uso del aula de convivencia» pasa a `disponible`.

## 8. Criterios de aceptación

- **CA-1** Un docente con guardia de convivencia en `(lunes, 3)` ve a los alumnos vigentes en `lunes 3` solo entre `inicio` (incluido) y `fin` (excluido), en hora de Madrid, también tras un cambio de hora.
- **CA-2** Ningún otro usuario (docente sin guardia, titular de otra franja, titular ausente, titular desplazado por sustituto) obtiene datos de alumnos por ningún endpoint del aula, aunque manipule ids o añada parámetros.
- **CA-3** La respuesta del aula no contiene `motivo` ni `alumno_id`.
- **CA-4** Todos los casos de §6 devuelven lo indicado.
- **CA-5** Cada consulta y mutación queda auditada según RNF-5; el `detalle` de las mutaciones no contiene los textos de motivo ni trabajo.
- **CA-6** `docente` → 403 en derivaciones, sustituciones y cuadrante; `directiva` → 403 en derivaciones y 200 en el KPI 8; sin token → 401.
- **CA-7** KPI 8 calcula las cifras de un caso de prueba conocido sin exponer nombres ni ids de alumnos.
- **CA-8** OpenAPI y `api-contract.md` documentan §5; la matriz de `roles-and-permissions.md` añade las filas de convivencia y los cambios de D-20/D-24/D-27.
- **CA-9** Suite completa de pytest, `npm run lint` y `npm run build` en verde; comprobación manual de la PWA documentada (sin Vitest: M-4).

## 9. Pruebas

`backend/tests/test_convivencia_derivaciones.py`: `test_crear_derivacion_jefatura` · `test_crear_fecha_pasada_422` · `test_crear_rango_invertido_422` · `test_crear_franja_recreo_422` · `test_crear_alumno_inexistente_422` · `test_crear_campos_extra_422` · `test_solape_mismo_alumno_409` · `test_sin_solape_franjas_distintas_201` · `test_altas_concurrentes_solapadas_una_409` · `test_editar_reaplica_solapes` · `test_editar_finalizada_409` · `test_anular_requiere_motivo_422` · `test_anulada_no_cuenta_en_solapes` · `test_anular_dos_veces_409` · `test_listado_vigencias` · `test_permisos_derivaciones` · `test_mutaciones_auditadas_sin_textos` · `test_lecturas_jefatura_auditadas` · `test_get_alumnos_jefatura_200`.

`backend/tests/test_convivencia_aula.py` (reloj con `monkeypatch`): `test_titular_ve_alumnos_en_su_franja` · `test_respuesta_sin_motivo_ni_alumno_id` · `test_limite_inicio_inclusivo_fin_exclusivo` · `test_recreo_y_fin_de_semana_403` · `test_otro_docente_403` · `test_titular_de_otra_franja_403` · `test_titular_ausente_403` · `test_sustituto_ve_y_titular_pierde_acceso` · `test_sustitucion_sin_titular` · `test_cambio_horario_verano` · `test_cambio_horario_invierno` · `test_asistencia_marca_y_corrige` · `test_asistencia_derivacion_ajena_404` · `test_asistencia_tras_fin_de_franja_403` · `test_parametros_extra_ignorados_no_cambian_identidad` · `test_denegado_auditado` · `test_consulta_auditada_con_ids` · `test_auditoria_falla_503_sin_datos` · `test_sustitucion_validaciones_422` · `test_cuadrante_sin_docente` · `test_mis_franjas`.

`backend/tests/test_dashboard_convivencia.py`: `test_kpi8_cifras_caso_conocido` · `test_kpi8_excluye_anuladas` · `test_kpi8_sin_nombres` · `test_kpi8_permisos` · `test_kpi8_curso_invalido_422`.

## 10. Diseño técnico

| Archivo | Cambio |
|---|---|
| `app/models/convivencia.py` | nuevo: esquemas de §5 |
| `app/services/convivencia_acceso.py` | nuevo: `ahora()`, `franja_actual(db, momento) -> tuple[date, Franja] \| None`, `responsable(db, fecha, franja) -> tuple[str, Literal["titular","sustituto"]] \| None`, `acceso_actual(db, usuario_id) -> AccesoAula \| None` |
| `app/services/convivencia_service.py` | nuevo: derivaciones (crear, editar, anular, listar, detalle, vigentes), sustituciones, asistencias, cuadrante, `mis_franjas`, `ensure_indexes` |
| `app/api/convivencia.py` | nuevo router `/convivencia` + auditoría |
| `app/services/dashboard_service.py`, `app/models/dashboard.py`, `app/api/dashboard.py` | `get_convivencia` y `GET /dashboard/convivencia` |
| `app/api/alumnos.py` | `jefatura` en `GET /alumnos` |
| `app/main.py` | router y `ensure_indexes` |
| `openapi/openapi.yaml`, `docs/api-contract.md`, `docs/roles-and-permissions.md`, `docs/architecture.md` | contrato y matriz |
| `frontend/src/services/convivencia.ts`, `services/types.ts` | cliente y tipos |
| `frontend/src/pages/convivencia/*` | `ConvivenciaPage`, `DerivacionesPanel`, `DerivacionModal`, `CuadrantePanel`, `SustitucionesPanel`, `AulaPanel` |
| `frontend/src/pages/direccion/ConvivenciaPanel.tsx`, `DireccionPage.tsx` | KPI 8 |
| `frontend/src/lib/navigation.ts`, `lib/permissions.ts`, `App.tsx`, `components/DiaTimeline.tsx` | ruta, capacidad `convivencia.gestionar` (`admin`, `jefatura`) y enlace |
| `backend/scripts/seed_demo.py` | una guardia de convivencia por franja lectiva y unas derivaciones de ejemplo |

**Fuera de alcance:** vínculo con partes disciplinarios (D-21), sustituto automático (D-3), personal sin cuenta (D-4), retención (D-19), notificaciones (I4-01), KPIs 4 y 9 (I3-14b).

## 11. KPIs 4 y 9 (I3-14b) — propuesta, PENDIENTE DE DECISIÓN con Aymen

Bloqueados por I3-03 e I3-12. Propuesta para acordar cuando existan sus contratos: **KPI 4** ausencias por tipo y por mes, franjas lectivas perdidas y % de guardias generadas que acabaron `cubierta`; **KPI 9** comisiones por estado y por mes. Mismo patrón: `GET /dashboard/ausencias` y `GET /dashboard/comisiones`, `directiva`/`admin`, filtro `curso_escolar`.

## 12. Registro de decisiones (17-12-2026)

Entrevista Adrián + IA. Las decisiones de horario (D-2, D-22…D-28) se desarrollan en [F3-01 §11](F3-01-horario-franjas.md).

| Id | Requisito | Decisión | Justificación | Descartado | Consecuencia |
|---|---|---|---|---|---|
| D-1 | Dónde vive la guardia de convivencia | `destino` en el bloque de horario `guardia` | Es una guardia fija semanal; no rompe el modelo `Guardia` | `destino` en `Guardia` (sin ausente, rompe invariantes); híbrido con generación automática | I3-02 va antes que I3-10; `disponibles()` excluye convivencia |
| D-2 | Docentes por hueco | Un único titular por `(día, franja)` | Una sola aula | — | 409 al guardar horario |
| D-3 | Titular ausente | Jefatura nombra sustituto puntual | Caso real del centro | Sin sustituto; sustituto automático | Colección `convivencia_sustituciones` |
| D-4 | Quién puede sustituir | Cualquier usuario activo | Personal auxiliar con cuenta | Solo docentes | Sin cuenta no hay acceso |
| D-5 | Regla de acceso | Responsable = sustituto o titular presente; con sustituto el titular pierde acceso | Una sola persona responsable | Ambos con acceso | Ver §2 |
| D-6 | Personal auxiliar en guardias ordinarias | Fuera de la Fase 3 | Toca I3-08 cerrada | — | PENDIENTE DE DECISIÓN en seguimiento |
| D-7 | Alcance temporal | Rango + franjas (vacía = día completo) | Mismo esquema que ausencias | Fecha + franjas | Lógica de vigencia común |
| D-8 | Solapes del mismo alumno | 409 | Evita duplicados con trabajos distintos | Permitirlos | Serialización por alumno |
| D-9 | Estados | `activa`, `anulada`; finalizada calculada | Sin procesos programados | Estado `finalizada` guardado | — |
| D-10 | Borrado | Nunca; anulación con motivo | Datos de menores, auditoría, KPI 8 | Borrado físico | — |
| D-11 | Permisos | Tabla de §5; directiva solo agregados | Minimización | Directiva con detalle | — |
| D-12 | Fechas pasadas | `fecha_inicio ≥ hoy`; edición solo activa y no finalizada | Evita alterar el registro | Altas retroactivas | 422/409 |
| D-13 | Qué ve el docente | Nombre, grupo y trabajo; sin motivo | No lo necesita para actuar | Ver el motivo | `AlumnoAula` sin motivo |
| D-14 | Registro del docente | Asistencia por franja | KPI 8 mide uso real | Solo lectura; observaciones libres | `convivencia_asistencias` |
| D-15 | Auditar consulta | `record_required` con ids | Trazabilidad §5.9.3 | — | 503 sin datos |
| D-16 | Intentos denegados | 403 + `record` | Detectar intentos | No auditar | — |
| D-17 | Lecturas de jefatura | `record_required` | Trazabilidad | — | — |
| D-18 | Detalle de mutaciones | Ids y campos, sin textos | Directiva lee la auditoría | `antes`/`despues` completos | Excepción a la convención |
| D-19 | Retención | PENDIENTE DE DECISIÓN (RGPD) | Cuestión legal del centro | — | Sin TTL |
| D-20 | Buscador de alumnos | `jefatura` en `GET /alumnos` | Jefatura sin rol docente | — | Cambio de contrato |
| D-21 | Partes disciplinarios | Fuera de alcance | No existe sistema origen | Campo `referencia_parte` | — |
| D-29 | Pantallas | §7 | — | Ocultar menú | — |
| D-30 | KPI 8 | RF-11 | Mide uso previsto y real | — | — |
| D-31 | I3-14 | I3-14a (KPI 8) ya; I3-14b (KPIs 4 y 9) bloqueada | Dependencias de Aymen | Esperar a todo | §11 |

## 13. Decisiones tomadas durante la implementación

### Limitaciones conocidas del KPI 8 (RF-11)

- **Ausencia de calendario de festivos:** los días lectivos del curso se calculan filtrando de lunes a viernes. Los días festivos o no lectivos dentro de un rango de derivación se cuentan como días lectivos mientras no exista un calendario escolar en la intranet.
- **Cálculo de responsable sin histórico de horarios:** `franjas_sin_docente` determina el responsable de cada `(fecha, franja)` pasada utilizando el horario actual de `usuarios` junto con `convivencia_sustituciones` y `ausentes_en`, porque la colección `usuarios` no almacena histórico de versiones de horarios anteriores.

### Controles de seguridad verificados (revisión `23bc5b6..HEAD`)

- **Identidad y acceso horizontal:** `GET /convivencia/aula` y `PUT /convivencia/aula/asistencias/{derivacion_id}` toman `actor.id` exclusivamente del JWT/Mongo (`CurrentActiveUser`) y el instante actual del reloj del servidor (`convivencia_acceso.ahora()`), ignorando cualquier parámetro extra de usuario, fecha o franja. Una `derivacion_id` que no esté vigente en la franja actual devuelve `404`.
- **Zona horaria del centro:** toda comparación horaria usa `astimezone(ZoneInfo("Europe/Madrid"))` (`ZONA_CENTRO`), sin aritmética manual de horas (`test_cambio_horario_verano`, `test_cambio_horario_invierno`).
- **Minimización de datos:** `AlumnoAula` excluye `motivo` y `alumno_id`; `GET /usuarios` anula `dni` y `telefono` cuando el actor es `jefatura` sin rol `admin`; `GET /dashboard/convivencia` devuelve solo agregados numéricos (`directiva` y `admin`), verificado con `test_kpi8_sin_nombres`.
- **Auditoría sin textos sensibles:** las lecturas y mutaciones de convivencia usan `auditoria_service.record_required` (`503` si falla, sin devolver datos) y los accesos denegados al aula usan `auditoria_service.record`. El `detalle` de las mutaciones registra identificadores y nombres de campos modificados, nunca textos de `motivo`, `trabajo` ni `motivo_anulacion`.
- **Validación de entradas y PWA:** los modelos de entrada usan `ConfigDict(extra="forbid")` con longitudes máximas acotadas. La PWA no utiliza `dangerouslySetInnerHTML` ni almacena datos de convivencia en `localStorage`.

### Riesgos aceptados

- **Concurrencia en unicidad de guardia de convivencia (`put_horario`):** se comprueba por lectura previa antes de escribir en usuarios distintos (aceptado en [F3-01 §11.8](F3-01-horario-franjas.md#118-riesgo-aceptado)).
- **Retención RGPD (`PD-3`, D-19):** el plazo de conservación o purgado de derivaciones, asistencias y registros de auditoría sigue **PENDIENTE DE DECISIÓN** con el centro.
- **Detalles menores de interfaz diferidos:** `SustitucionesPanel` fija `min=hoy` en el selector de fecha (para consultar días pasados está el Cuadrante); `HorariosPage` no bloquea la navegación interna por el menú lateral porque el router es `BrowserRouter` (sí avisa al cerrar/recargar pestaña con `beforeunload` y al cambiar de docente).
