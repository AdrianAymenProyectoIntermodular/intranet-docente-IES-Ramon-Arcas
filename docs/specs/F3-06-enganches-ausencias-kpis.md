# F3-06 — Enganches de guardias con ausencias y comisiones, y KPIs 4 y 9

**Estado:** Aprobada (18-12-2026, por delegación de Adrián) · **Tareas:** G-1, G-2, G-7, G-8 de [F3-05 §9.3](F3-05-ausencias-comisiones.md) e I3-14b · **Responsable:** Adrián
**Depende de:** el contrato de datos de [F3-05 §6](F3-05-ausencias-comisiones.md) (colecciones `ausencias` y `comisiones`). No depende del código de Aymen: todo se prueba con documentos insertados en los tests.

## 1. Problema

Las guardias, la exportación RGPD y el panel de Dirección ya leen la colección `ausencias`, pero con supuestos anteriores a F3-05: cuentan ausencias anuladas, no ven las comisiones, la exportación busca por un campo que no existe (`usuario_id`), «Ausencias hoy» usa el día en UTC y no hay forma de retirar las guardias de una ausencia anulada. Los KPIs 4 y 9 del enunciado (§5.11) no existen.

## 2. Objetivo

Dejar hecha toda la parte de Adrián que cruza con ausencias y comisiones, para que, cuando Aymen entregue I3-03 e I3-12, sus datos aparezcan en guardias, RGPD y panel sin más cambios.

## 3. Requisitos funcionales

- **RF-1 (G-1)** `ausencias_consulta.ausentes_en(db, fecha, franja)` mantiene su firma y devuelve los docentes ausentes por **ausencias o comisiones** con `estado != "anulada"` que cubren `(fecha, franja)` (rango inclusivo; `franjas` vacía, nula o inexistente = día completo). Admite `excluir_ids` (ids de expediente que no se cuentan), solo para G-2.
- **RF-2 (G-2)** `guardia_service.retirar_guardias_de(db, ausente_id, fecha_inicio, fecha_fin, franjas, *, excluir_expediente_id=None) -> int`:
  1. Candidatas: guardias de `ausente_id` con `fecha` en el rango y, si `franjas` no está vacía, con `franja` en ella.
  2. Se descartan las candidatas en las que el docente sigue ausente por **otro** expediente no anulado (`ausentes_en` excluyendo `excluir_expediente_id`): esa guardia sigue haciendo falta.
  3. Si alguna candidata restante está `cubierta` → **409** «Ya hay guardias realizadas para esta ausencia» y no se borra nada.
  4. Se borran las restantes en estado `pendiente` o `asignada` (el filtro de borrado incluye el estado: una guardia que pase a `cubierta` en paralelo nunca se borra). Devuelve cuántas se borraron.
  5. Si una guardia borrada tenía eventos de Google Calendar, se encola su borrado (RF-3) antes de borrar la guardia.
  Uso previsto por Aymen (RF-7 de F3-05): llamarla **antes** de marcar el expediente como `anulada`, pasando su id en `excluir_expediente_id`; si lanza 409, la anulación no sigue.
- **RF-3** La cola de Calendar admite «eventos huérfanos»: al encolar una guardia que se va a borrar se guarda `huerfanos = {usuario_id: id_evento}`; si al procesarla la guardia ya no existe, el trabajador borra esos eventos de los Calendar conectados. Un fallo temporal se reintenta igual que hoy.
- **RF-4 (G-7)** `GET /usuarios/me/datos` devuelve las ausencias del usuario por `docente_id` (id, tipo, estado, fecha_inicio, fecha_fin, franjas) y un campo nuevo `comisiones` (id, estado, fecha_inicio, fecha_fin, franjas, organismo, lugar). Nunca el contenido del justificante ni del PDF.
- **RF-5 (G-8)** `ausencias_hoy` de `GET /dashboard/kpis` = número de **docentes distintos** con alguna ausencia o comisión no anulada que incluya hoy, con «hoy» en `Europe/Madrid`.
- **RF-6 (KPI 4)** `GET /dashboard/ausencias?curso_escolar=AAAA/AAAA` (por defecto, el curso actual en `Europe/Madrid`), roles `directiva` y `admin` (dependencia `Direccion`), solo agregados (sin nombres ni ids, F3-05 D-11):
  - `curso_escolar`, `total` (no anuladas con `fecha_inicio` en el curso), `anuladas`, `docentes_distintos`;
  - `por_tipo`: `[{tipo, total}]` para `generica`, `administrativa`, `extraescolar` (siempre las tres, con 0);
  - `por_mes`: `[{mes: "AAAA-MM", total}]` por mes de `fecha_inicio`, ordenado;
  - `guardias`: `{generadas, cubiertas, porcentaje_cubiertas}` de las guardias con `fecha` en el curso.
- **RF-7 (KPI 9)** `GET /dashboard/comisiones?curso_escolar=…`, mismos roles: `curso_escolar`, `total`, `anuladas`, `docentes_distintos`, `por_estado` (`[{estado, total}]` para `registrada`, `pendiente_firma`, `firmada`, siempre con 0) y `por_mes`.
- **RF-8** PWA: en Dirección, las tarjetas «Ausencias del profesorado» (KPI 4) y «Comisiones de servicio» (KPI 9) pasan de «pendiente» a mostrar estos datos, con el mismo patrón visual que el KPI 8. Si no hay datos: «Sin ausencias registradas en este curso» / «Sin comisiones en este curso».

## 4. Decisión PD-4 (cálculo de los KPIs 4 y 9)

Se aprueba la propuesta de [F3-04 §11](F3-04-convivencia.md) con dos simplificaciones: no se calculan «franjas lectivas perdidas» (equivalen a las guardias generadas, que ya se cuentan) y el estado de las ausencias no se desglosa en el KPI 4 (la promoción perezosa de F3-05 §4 lo haría depender del código de Aymen). Aymen puede proponer cambios con un PR a esta spec.

## 5. Contratos

- OpenAPI: `GET /api/v1/dashboard/ausencias` (`DashboardAusencias`), `GET /api/v1/dashboard/comisiones` (`DashboardComisiones`), campo `comisiones` en `UsuarioDatosPersonales`.
- Funciones para Aymen: `guardia_service.retirar_guardias_de` (RF-2). `ausentes_en` no cambia de firma.

## 6. Seguridad y RGPD

KPIs solo agregados y solo `directiva`/`admin`; 403 al resto. La exportación solo devuelve datos del propio usuario. Los eventos de Calendar no llevan nombres (F4-02 RF-13).

## 7. Diseño técnico

| Archivo | Cambio |
|---|---|
| `services/ausencias_consulta.py` | consulta sobre `ausencias` y `comisiones`, filtro `estado != anulada`, `excluir_ids` |
| `services/guardia_service.py` | `retirar_guardias_de` |
| `services/google_calendar_service.py` | `encolar_guardia(..., huerfanos=None)`; `reconciliar_guardia` borra los huérfanos si la guardia ya no existe |
| `services/usuario_service.py`, `models/usuario.py` | exportación por `docente_id` + `comisiones` |
| `services/dashboard_service.py`, `models/dashboard.py`, `api/dashboard.py` | `ausencias_hoy`, `get_ausencias`, `get_comisiones` |
| `frontend/src/pages/DireccionPage.tsx` (+ servicios y tipos) | tarjetas KPI 4 y 9 |
| `openapi/openapi.yaml`, `docs/api-contract.md` | contratos de §5 |
| `tests/test_enganches_ausencias.py`, `tests/test_dashboard_ausencias.py` | pruebas de §8 |

Sin dependencias nuevas.

## 8. Criterios de aceptación y pruebas

1. Ausencia `anulada` → no genera guardia; comisión no anulada → sí; los tests de guardias existentes siguen en verde.
2. `retirar_guardias_de`: borra `pendiente`/`asignada` del rango y franjas; 409 sin borrar nada si hay una `cubierta`; conserva las guardias de días en los que otra ausencia sigue vigente; devuelve el número borrado.
3. Guardia con evento de Calendar retirada → el pendiente lleva `huerfanos` y, procesado con la API de Google simulada, se borra el evento.
4. Exportación: devuelve las ausencias por `docente_id` y las comisiones del usuario, no las de otros.
5. `ausencias_hoy`: cuenta docentes distintos, excluye anuladas, incluye comisiones, usa el día de Madrid.
6. KPI 4 y 9: totales, por tipo/estado con ceros, por mes, anuladas aparte, filtro de curso; 403 para `docente`.
7. Lint y build del frontend sin errores; OpenAPI carga con PyYAML.

## 9. Registro

| Fecha | Cambio |
|---|---|
| 18-12-2026 | Spec redactada y aprobada (plan de cierre de la Entrega 3). G-4 (Calendar de ausencias, Fase 4) queda para después de I3-03. |
