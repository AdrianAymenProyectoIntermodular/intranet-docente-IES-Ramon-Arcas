# Contrato API — Intranet Docente

Fuente canónica machine-readable: [openapi/openapi.yaml](../openapi/openapi.yaml).

Prefijo funcional: **`/api/v1`**.  
Health: sin prefijo de versión (`/health`, `/health/ready`).

Autenticación por defecto: header `Authorization: Bearer <access_token>`, salvo endpoints públicos y refresh (cookie).

## Convenciones de respuesta (norma del repo)

Alineadas a los apuntes del profesorado (FastAPI + diseño REST):

| Caso | Formato |
|------|--------|
| Error | `{"detail": "..."}` o lista de errores de validación 422 |
| Listados paginados | `{ "items": [...], "page": 1, "limit": 10, "total": N }` |
| Listados filtrados (excepción) | Array JSON directo — ver [Excepciones de paginación](#excepciones-de-paginación) |
| Detalle / recurso | Objeto JSON del recurso |
| POST creado | `201` + cuerpo del recurso + cabecera `Location: /api/v1/.../{id}` |
| Mutación OK | Recurso actualizado (sin wrapper `{code, msg}`) |

Códigos habituales: `200`, `201`, `204`, `400`, `401`, `403`, `404`, `409`, `422`, `429`, `503`.

Paginación (cuando aplica): `page` (default 1), `limit` (default 10, máx. 50).

Identificadores: `string` (ObjectId de MongoDB en hex). El cliente **nunca** envía el `id` en el alta; lo asigna el servidor.

Nombres del personal: junto a cada referencia a una cuenta (`solicitante_id`, `asignado_id`, `autor_id`, `tutor_id`) la respuesta incluye `*_nombre`, resuelto por el servidor y de solo lectura. Evita que el cliente tenga que consultar `/usuarios/{id}` (reservado a admin o al propio usuario).

### Excepciones de paginación

Estos listados devuelven un **array** (no el wrapper paginado), porque se consultan por filtro acotado:

| Endpoint | Motivo |
|----------|--------|
| `GET /api/v1/anuncios` | Feed del tablón (vigentes, segmentados) |
| `GET /api/v1/tickets` | Cola filtrada por `tipo` / `estado`, solo con las solicitudes visibles para el usuario |
| `GET /api/v1/guardias` | Cuadrante por `fecha` / `franja` |
| `POST /api/v1/guardias/asignar` | Resultado de la ejecución (array de `Guardia`) |
| `GET /api/v1/guardias/{id}/disponibles` | Docentes disponibles con su contador para esa guardia |
| `GET /api/v1/alumnos` | Selector acotado (máx. 50) por `grupo` / `q` |
| `GET /api/v1/convivencia/derivaciones` | Listado por `vigencia` (`hoy`, `proximas`, `historico`) y `alumno_id` |
| `GET /api/v1/convivencia/sustituciones`, `/cuadrante`, `/aula/mis-franjas` | Consulta por día (o del día actual) |
| `GET /api/v1/emplazamientos` | Diseños de una clase (máx. 100) |

Usuarios, retrasos, notificaciones y auditoría sí usan `{ items, page, limit, total }`.

## Auth

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| POST | `/api/v1/auth/google` | Público | — | Body `{ "id_token" }` → access JWT + cookie HttpOnly refresh |
| POST | `/api/v1/auth/refresh` | Cookie refresh | — | Renueva access; no usa Bearer |
| POST | `/api/v1/auth/logout` | Auth | — | Invalida refresh en Redis y borra cookie |
| GET | `/api/v1/auth/me` | Auth | — | Usuario autenticado, roles y estado |

- Access token: header Bearer.
- Refresh token: cookie HttpOnly `refresh_token` (path `/api/v1/auth`), almacenada en Redis.
- Sin restricción de dominio Google. Alta OAuth deja al usuario en estado `pendiente` hasta aprobación admin.

## Usuarios

| Método | Endpoint | Auth | Roles / regla | Descripción |
|--------|----------|------|---------------|-------------|
| GET | `/api/v1/usuarios` | Auth | `admin`, `jefatura` (solo lectura) | Listado paginado (`?departamento=&estado=&rol=&page=&limit=`); para `jefatura`, `dni` y `telefono` se devuelven a `null` |
| POST | `/api/v1/usuarios` | Auth | `admin` | Alta manual; `201` + `Location` |
| GET | `/api/v1/usuarios/me` | Auth | — | Perfil propio |
| PATCH | `/api/v1/usuarios/me` | Auth | — | Rectificar datos propios (RGPD): `name`, `dni`, `telefono` |
| GET | `/api/v1/usuarios/me/datos` | Auth | — | Exportar datos personales propios (RGPD) |
| GET | `/api/v1/usuarios/me/horario` | Auth | — | Horario semanal propio |
| GET | `/api/v1/usuarios/directorio` | Auth | — (cuenta activa) | Personal activo ordenado por nombre, solo `{id, name, departamento}` (sin email, DNI ni teléfono): para elegir participantes de una extraescolar ([F3-05](specs/F3-05-ausencias-comisiones.md) RF-3b) |
| GET | `/api/v1/usuarios/{id}` | Auth | `admin` o propio | Detalle |
| GET | `/api/v1/usuarios/{id}/horario` | Auth | `admin`, `jefatura` o propio | Horario de un docente con su `version` (sin horario asignado: `dias` vacío, nunca un horario inventado) |
| PUT | `/api/v1/usuarios/{id}/horario` | Auth | `admin`, `jefatura` | Sustituir el horario semanal con `{version, dias}`; cada bloque referencia una `franja` del centro y el servidor rellena `inicio`/`fin`. `404`, `409` (sin franjas, `version` obsoleta o guardia de convivencia ocupada), `422` |
| PATCH | `/api/v1/usuarios/{id}` | Auth | `admin` | Parcial (aprobar, roles, departamento…) |
| PUT | `/api/v1/usuarios/{id}/roles` | Auth | `admin` | Sustituir lista de roles; `409` si se elimina el último admin |

## Anuncios

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/anuncios` | Auth | — | Feed segmentado por ámbito (general / departamento) y, con `?curso=`, por curso (array) |
| POST | `/api/v1/anuncios` | Auth | `admin`, `directiva` | Publicar; `201` + `Location` |
| PATCH | `/api/v1/anuncios/{id}/fijar` | Auth | `admin` | Fijar / desfijar |

## Franjas horarias

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/franjas` | Auth | — | Franjas del centro ordenadas por `inicio` (`[]` si no hay) → array de `Franja` `{id, inicio, fin, tipo}` (`tipo`: `lectiva` por defecto \| `recreo`) |
| PUT | `/api/v1/franjas` | Auth | `admin` | Sustituye la lista completa (1-12 franjas, `HH:MM`, sin solapes). Cambiar las horas de una franja en uso se **propaga en cascada** a los horarios (auditoría `detalle.propagadas`); `409` solo al eliminar una franja en uso o pasarla a `recreo` si algún bloque que no es `guardia` la usa; `422` |

`BloqueHorario` incluye `franja` (id de la franja; `null` en bloques antiguos) y `destino` (`ordinaria` | `convivencia`, solo en guardias; las antiguas sin `destino` se leen `ordinaria`). `PUT /usuarios/{id}/horario` recibe `{version, dias: {lunes: [{franja, tipo, asignatura?, grupo?, aula?, destino?}], …}}`; `version` es obligatoria (entero ≥ 0, la de `Horario.version`) y si no coincide con la guardada → `409` «Otra persona ha cambiado este horario; recarga». Solo `lunes`…`viernes` (sin tilde), `clase` exige `asignatura` y `grupo` (máx. 60 caracteres) y una franja no puede repetirse en un día. `destino` solo con `tipo = guardia` (`422` si no); en una franja `recreo` solo se admiten guardias ordinarias (la zona va en `aula`; clase, reducción o convivencia → `422`); como máximo un docente por `(día, franja)` con guardia de convivencia (`409` con el nombre de quien la tiene). Las guardias de convivencia no entran en el reparto de guardias ordinarias. Especificación: [F3-01](specs/F3-01-horario-franjas.md).

## Guardias

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/guardias` | Auth | — | Cuadrante (`?fecha=&franja=`; sin `fecha`, hoy en Europe/Madrid) → array. `422` si fecha en fin de semana o franja inexistente |
| POST | `/api/v1/guardias/asignar` | Auth | `jefatura`, `admin` | Cuerpo `{fecha, franja?}` (`fecha` obligatoria). Genera y asigna por rondas; devuelve todas las guardias de la fecha (incluidas las `pendiente`) → array de `Guardia` |
| GET | `/api/v1/guardias/{id}/disponibles` | Auth | `jefatura`, `admin` | Docentes que pueden cubrir la guardia → array de `DocenteDisponible` `{id, name, realizadas}` (contador en el hueco de la guardia), ordenado por `realizadas` y `name`; incluye a quien la cubre ahora. `404`, `409` (ya `cubierta`). Lectura, sin auditoría |
| PATCH | `/api/v1/guardias/{id}` | Auth | `jefatura`, `admin` | `{cubre_id?, estado?: "cubierta"}` (al menos uno) → `Guardia`. `404`, `409` (ya `cubierta`), `422` |

`Guardia` añade campos de solo lectura `asignatura`, `grupo`, `aula` (copiados de la clase del ausente) y `ausente_nombre`, `asignado_nombre`, `cubre_nombre`. Especificación: [F3-02](specs/F3-02-guardias.md).

### Modelo y regla de asignación

Cada `Guardia` distingue:

| Campo | Significado |
|-------|-------------|
| `asignado_id` | Docente al que corresponde la guardia por ronda/contador |
| `cubre_id` | Docente que finalmente realiza la guardia |
| `ausente_id` | Docente cuya ausencia genera el hueco |

Regla (cerrada; implementada en `services/guardia_service.py` + `guardia_algoritmo.py`):

1. En cada hueco puede haber más de un docente disponible.
2. Contador de guardias realizadas **por docente y por hueco horario concreto**.
3. Empate en contador entre disponibles del hueco → selección aleatoria.
4. La comparación del contador es solo entre disponibles de ese hueco, nunca contra todo el claustro.
5. Si el `asignado_id` no puede asistir, otro disponible cubre (`cubre_id`); en rondas siguientes se prioriza a quien tenga menos.
6. `asignado_id` y `cubre_id` pueden diferir.

## Ausencias

Especificación: [F3-05](specs/F3-05-ausencias-comisiones.md) (borrador, pendiente de revisión de Aymen). «Gestores» = `jefatura` y `admin`.

| Método | Endpoint | Auth | Roles / propiedad | Descripción |
|--------|----------|------|-------------------|-------------|
| POST | `/api/v1/ausencias` | Auth | — (gestores para `docente_id` ajeno) | Alta (día completo o por franjas de un día); extraescolar con `actividad` y `participantes` crea una por participante (todo o nada). `201` + `Ausencia` + `Location`. `403`, `409` (solape con ausencia o comisión no anulada), `422` |
| GET | `/api/v1/ausencias` | Auth | `alcance=todas`: gestores | Paginado `{items, page, limit, total}`; filtros `alcance`, `docente_id`, `tipo`, `estado`, `desde`, `hasta`, `actividad_id` |
| GET | `/api/v1/ausencias/{id}` | Auth | dueño / gestores | Detalle |
| POST | `/api/v1/ausencias/{id}/anulacion` | Auth | dueño antes del inicio / gestores | `{motivo?}` → `Ausencia` `anulada`; `?actividad=true` (gestores) anula toda la actividad. `409` si es final o hay guardias `cubierta` |
| POST | `/api/v1/ausencias/{id}/justificante` | Auth | dueño | Multipart `archivo` (PDF/JPG/PNG ≤ 5 MB) + `motivo`; solo genérica en `pendiente_justificante` (tras el fin). → `Ausencia`. `409`, `413`, `415`, `422`, `429` |
| GET | `/api/v1/ausencias/{id}/justificante` | Auth | dueño / gestores | Descarga; auditada si no es el dueño |
| GET | `/api/v1/ausencias/{id}/pdf` | Auth | dueño / gestores | PDF autocompletado (al vuelo) o el firmado guardado. `409` si `anulada` |
| POST | `/api/v1/ausencias/{id}/firma` | Auth | dueño | `FirmaRequest` → `Ausencia` `firmada`. `409` (estado, perfil sin DNI), `422` (imagen), `501` (`autofirma`) |

### Máquina de estados (única para ausencias y comisiones)

`registrada` → `pendiente_justificante` (solo genérica, al pasar el fin; se aplica al leerla) → `pendiente_firma` (al subir el justificante) → `firmada`. Administrativa, extraescolar y comisión pasan de `registrada` a `pendiente_firma` en el mismo alta. Cualquier estado no final → `anulada`. `firmada` y `anulada` son finales; transición no válida → `409`.

### Firma (decisión cerrada)

| Campo | Valor |
|-------|--------|
| `proveedor` | `manuscrita` (objetivo garantizado) o `autofirma` (mejor esfuerzo; `501` en esta fase) |
| `firma_base64` | PNG/JPEG en base64 (prefijo data-URL opcional), ≤ 512 KB, 100×40–2000×1000 px, con trazo |

El PDF se regenera con la firma incrustada (ReportLab + Pillow) y se guarda; `documento_sha256` permite comprobar que no ha cambiado. AutoFirma depende de certificado e instalación en el equipo del usuario; no bloquea la evaluación si la vía manuscrita funciona.

### Contrato con las guardias

Las guardias leen `ausencias` y `comisiones` no anuladas con el esquema de [F3-02 §4.3](specs/F3-02-guardias.md) (`docente_id`, `fecha_inicio`, `fecha_fin`, `franjas`). Una comisión de servicio genera guardias igual que una ausencia.

## Comisiones de servicio

Mismo flujo que las ausencias sin justificante ([F3-05](specs/F3-05-ausencias-comisiones.md) RF-10, RF-11).

| Método | Endpoint | Auth | Roles / propiedad | Descripción |
|--------|----------|------|-------------------|-------------|
| POST | `/api/v1/comisiones` | Auth | — (gestores para `docente_id` ajeno) | `{motivo, organismo, lugar, fecha_inicio, fecha_fin, franjas?, observaciones?}` → `201` + `Comision` (`pendiente_firma`) + `Location`. `409` solape, `422` |
| GET | `/api/v1/comisiones` | Auth | `alcance=todas`: gestores | Paginado; filtros `alcance`, `docente_id`, `estado`, `desde`, `hasta` |
| GET | `/api/v1/comisiones/{id}` | Auth | dueño / gestores | Detalle |
| POST | `/api/v1/comisiones/{id}/anulacion` | Auth | dueño antes del inicio / gestores | → `Comision` `anulada` |
| GET | `/api/v1/comisiones/{id}/pdf` | Auth | dueño / gestores | PDF (al vuelo o firmado) |
| POST | `/api/v1/comisiones/{id}/firma` | Auth | dueño | `FirmaRequest` → `Comision` `firmada` |

## Tickets

| Método | Endpoint | Auth | Roles / propiedad | Descripción |
|--------|----------|------|-------------------|-------------|
| GET | `/api/v1/tickets` | Auth | visibilidad (ver abajo) | Listado (`?tipo=&estado=`) → array, filtrado por visibilidad |
| POST | `/api/v1/tickets` | Auth | — | Creación; `201` + `Location` |
| PATCH | `/api/v1/tickets/{id}` | Auth | `admin` / `responsable_ticket` con competencia en el tipo | Transición de estado y asignación |
| POST | `/api/v1/tickets/{id}/borrador` | Auth | solicitante, asignado, `admin` | Regenerar borrador de publicación RRSS |
| POST | `/api/v1/tickets/{id}/adjuntos` | Auth | solicitante, asignado, `admin` | Subir archivo (multipart `archivo`); `201` + `Location` |
| GET | `/api/v1/tickets/{id}/adjuntos/{adjunto_id}` | Auth | visibilidad | Descargar adjunto |
| DELETE | `/api/v1/tickets/{id}/adjuntos/{adjunto_id}` | Auth | quien lo subió, `admin` | Borrar adjunto (`204`) |
| GET | `/api/v1/tickets/{id}/comentarios` | Auth | visibilidad | Hilo de comentarios |
| POST | `/api/v1/tickets/{id}/comentarios` | Auth | solicitante, asignado, `responsable_ticket` con competencia, `admin` | Nuevo comentario; `201` + `Location` |

### Máquina de estados de tickets

```
abierto → en_proceso → resuelto → cerrado
```

- Solo se aceptan transiciones válidas.
- Transición inválida → `422` con `{"detail": "..."}`.

### Datos por tipo (`datos`)

Campo flexible validado según `tipo` (memoria, apartado 5.7). Campos no previstos → `422`.

| Tipo | Campos |
|------|--------|
| `rmi` | `aula`, `dispositivos` |
| `compras` | `articulos`, `precio_total` (≥ 0), `requiere_presupuesto` (bool) |
| `rrss` | `departamento` |
| `otro` | sin datos |

### Borrador de publicaciones RRSS

- Los tickets `rrss` tienen `borrador` (`estado`: `pendiente` → `listo` | `error`, `texto`, `proveedor`). Se genera en segundo plano al crear y se puede regenerar.
- El proveedor se elige con `IA_PROVEEDOR` en `backend/.env`. Por defecto es `prompt` ([IA-1](specs/IA-1-prompt-rrss.md)): `texto` es un **prompt** que el administrador de RRSS copia en una IA (el centro no conecta ningún proveedor). La alternativa `plantilla` es un generador sin IA que ordena lo escrito por el docente sin inventar datos. La interfaz lo identifica como plantilla.
- Conectar un modelo real: nuevo módulo en `app/services/ia/` que cumpla `GeneradorBorrador`, registrarlo en `PROVEEDORES` y configurar `IA_PROVEEDOR`, `IA_API_KEY`, `IA_MODELO`. El contrato no cambia.
- Nada se publica automáticamente en redes.

### Límite de peticiones (rate limit)

Ventana fija en Redis. Al superarlo: `429`, cuerpo `{"detail": "Demasiadas peticiones. Inténtalo de nuevo en N s."}` y cabecera `Retry-After: N` (segundos restantes de la ventana, mínimo 1). Si Redis falla, la petición pasa (se registra un aviso).

| Endpoint | Clave | Límite | Ventana | Ajustes |
|----------|-------|--------|---------|---------|
| `POST /api/v1/auth/google` | IP de la conexión (`X-Forwarded-For` se ignora) | 60 | 300 s | `RATE_LIMIT_LOGIN`, `RATE_LIMIT_LOGIN_VENTANA_S` |
| `POST /api/v1/tickets/{id}/adjuntos` | Usuario autenticado | 20 | 600 s | `RATE_LIMIT_ADJUNTOS`, `RATE_LIMIT_ADJUNTOS_VENTANA_S` |

`RATE_LIMIT_ACTIVO=false` lo desactiva (la suite de tests lo hace por defecto).

### Adjuntos

- Almacenados en GridFS (MongoDB); el ticket guarda sus metadatos en `adjuntos`.
- Máximo **5 MB** por archivo (`413`) y **10** por solicitud (`409`).
- Se comprueban extensión, MIME declarado y bytes mágicos (`415` si no cuadran): `rrss` y `rmi` → JPG/PNG/WEBP; `compras` → PDF/JPG/PNG; `otro` → PDF/JPG/PNG/WEBP.
- Auditoría: `tickets.adjunto_create`, `tickets.adjunto_delete`.

### Asignación por tipo (competencias)

- Cada usuario tiene `competencias`: los tipos de solicitud que gestiona (`rmi`, `compras`, `rrss`, `otro`). Solo cuentan si tiene el rol `responsable_ticket`; las edita `admin` con `PATCH /usuarios/{id}` (auditado).
- Al crear un ticket se asigna automáticamente al responsable activo con competencia en su tipo y **menos solicitudes abiertas** (empate: orden alfabético). Sin responsables del tipo, queda sin asignar.
- Gestionan: `admin` siempre; un `responsable_ticket` solo tickets de su competencia que tenga asignados o estén libres.
- Reasignar a otra persona es de `admin`; el destino debe ser responsable activo con la competencia (si no, `422`).

### Visibilidad de solicitudes

- `admin` y `directiva` ven todas las solicitudes (gestión global y cuadro de mando).
- El resto ve las que ha pedido (`solicitante_id`) y las que tiene asignadas (`asignado_id`); un `responsable_ticket` ve además **todas** las de los tipos de su competencia.
- Se aplica al listado (`GET /tickets`, combinado con `?tipo=&estado=`), a los comentarios y a la descarga de adjuntos (`403` si no es visible). Implementación: `ticket_service.filtro_visibilidad` / `puede_ver_ticket`.

## FEM (Formación en Empresas Murcia)

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/fem/alumnos` | Auth | `tutor`, `admin` | Alumnado asignado |
| PATCH | `/api/v1/fem/alumnos/{id}/horas` | Auth | `tutor`, `admin` | Actualizar horas cursadas |
| GET | `/api/v1/fem/empresas` | Auth | `tutor`, `admin`, `directiva` | Empresas con ubicación (`?municipio=&ciclo=&activa=`) → array |
| POST | `/api/v1/fem/empresas` | Auth | `admin` | Alta (geocodifica la dirección); `201` + `Location` |
| PATCH | `/api/v1/fem/empresas/{id}` | Auth | `admin` | Modificar (re-geocodifica si cambia la dirección) |
| POST | `/api/v1/fem/empresas/{id}/geocodificar` | Auth | `admin` | Reintentar ubicación |

- Geocodificación con Nominatim (OpenStreetMap): máx. 1 petición/s, User-Agent de la aplicación, solo la dirección de la empresa. `GEOCODIFICACION_ACTIVA=false` la desactiva.
- `FemAlumno` incluye `empresa_id` y `ciclo`.

## Dashboard

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/dashboard/kpis` | Auth | `directiva`, `admin` | Indicadores del centro |
| GET | `/api/v1/dashboard/fem` | Auth | `directiva`, `admin` | KPI 5 (empresas activas por municipio y ciclo) y KPI 6 (horas sobre las previstas) |
| GET | `/api/v1/dashboard/retrasos` | Auth | `directiva`, `admin` | KPI 3 (retrasos por grupo y módulo; alumnado sobre el umbral). `?curso_escolar=` (por defecto, el actual) |
| GET | `/api/v1/dashboard/convivencia` | Auth | `directiva`, `admin` | KPI 8 (uso del aula de convivencia: derivaciones, franjas previstas, asistencia, por grupo y por mes, franjas sin docente). Solo agregados, sin nombres ni ids de alumnos. `?curso_escolar=` (por defecto, el actual) |
| GET | `/api/v1/dashboard/ausencias` | Auth | `directiva`, `admin` | KPI 4 ([F3-06](specs/F3-06-enganches-ausencias-kpis.md) RF-6): ausencias del curso por tipo y mes, anuladas aparte, docentes distintos y guardias generadas/cubiertas. Solo agregados. `?curso_escolar=` |
| GET | `/api/v1/dashboard/comisiones` | Auth | `directiva`, `admin` | KPI 9 (F3-06 RF-7): comisiones del curso por estado y mes, anuladas aparte y docentes distintos. Solo agregados. `?curso_escolar=` |
| GET | `/api/v1/dashboard/configuracion` | Auth | `directiva`, `admin` | Umbral de tasa alta de retrasos |
| PUT | `/api/v1/dashboard/configuracion` | Auth | `directiva`, `admin` | Cambiar el umbral (`1`–`100`); auditado con antes/después |
| GET | `/api/v1/dashboard/rrss` | Auth | `directiva`, `admin` | KPI 7 (publicaciones RRSS por departamento y % publicado: `resuelto` o `cerrado`) |

## Retrasos

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| POST | `/api/v1/retrasos` | Auth | `docente`, `admin` | Registrar retraso; `201` + `Location` |
| GET | `/api/v1/retrasos/{id}` | Auth | `docente`, `admin` | Detalle |
| GET | `/api/v1/alumnos/{id}/retrasos` | Auth | `docente`, `admin` | Histórico paginado (`?curso_escolar=&page=&limit=`) |
| GET | `/api/v1/alumnos` | Auth | `docente`, `jefatura`, `admin` | Selector de alumnado (`?grupo=&q=`), array acotado a 50. `jefatura` lo necesita para derivar alumnos al aula de convivencia (D-20 de F3-04) |

- `curso_escolar` lo calcula el servidor (septiembre–agosto, p. ej. `2026/2027`); `grupo` se copia del alumno.
- Auditoría: `retrasos.create` en cada alta y `retrasos.consulta_historico` en **cada** consulta del histórico (datos de menores; 503 si no se puede registrar).
- Sin estadísticas agregadas para el docente: solo el Dashboard directivo.
- `Alumno` expone únicamente `id`, `nombre`, `grupo`, `curso`.

## Convivencia (aula de convivencia)

Contrato definido e implementado según [F3-04](specs/F3-04-convivencia.md) (I3-01, I3-10, I3-11). Todos los endpoints exigen JWT. Entradas con `extra="forbid"` (campos desconocidos como `estado` o `creado_por_id` → `422`). Las operaciones auditadas con registro obligatorio (`record_required`) responden `503` si no se puede auditar, y no devuelven datos.

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/convivencia/derivaciones` | Auth | `jefatura`, `admin` | Array de `Derivacion`; `?vigencia=hoy\|proximas\|historico` (por defecto `hoy`; `historico` = todas, incluidas anuladas y finalizadas) y `?alumno_id=` |
| POST | `/api/v1/convivencia/derivaciones` | Auth | `jefatura`, `admin` | Body `DerivacionCreate`; `201` + `Location`; `409` si solapa con otra derivación activa del alumno (con el id) |
| GET | `/api/v1/convivencia/derivaciones/{id}` | Auth | `jefatura`, `admin` | `DerivacionDetalle` (con asistencias) |
| PATCH | `/api/v1/convivencia/derivaciones/{id}` | Auth | `jefatura`, `admin` | Body `DerivacionPatch` (al menos un campo); solo si `activa` y no finalizada (`409`) |
| POST | `/api/v1/convivencia/derivaciones/{id}/anulacion` | Auth | `jefatura`, `admin` | Body `{motivo_anulacion}` (1–300); `409` si ya anulada o finalizada. Nunca se borra |
| GET | `/api/v1/convivencia/sustituciones` | Auth | `jefatura`, `admin` | Array de `Sustitucion` de `?fecha=` (por defecto hoy) |
| PUT | `/api/v1/convivencia/sustituciones/{fecha}/{franja}` | Auth | `jefatura`, `admin` | Body `{usuario_id}`; nombra o cambia el sustituto; `422` si fecha pasada o fin de semana, franja inexistente o `recreo`, o usuario no `activo` |
| DELETE | `/api/v1/convivencia/sustituciones/{fecha}/{franja}` | Auth | `jefatura`, `admin` | `204`; `404` si no existe |
| GET | `/api/v1/convivencia/cuadrante` | Auth | `jefatura`, `admin` | Array de `FranjaConvivencia` (una por franja lectiva) de `?fecha=` (por defecto hoy) |
| GET | `/api/v1/convivencia/aula` | Auth | responsable de la franja actual | `AulaActual`; sin parámetros; `403` sin acceso; `503` si falla la auditoría |
| PUT | `/api/v1/convivencia/aula/asistencias/{derivacion_id}` | Auth | responsable de la franja actual | Body `{asistio}`; `AlumnoAula`; `404` si la derivación no está vigente en la franja actual |
| GET | `/api/v1/convivencia/aula/mis-franjas` | Auth | cualquier usuario activo | Array de `MiFranjaConvivencia` de hoy (solo franjas que no han terminado: en curso o futuras); sin datos de alumnos |

**Schemas** (detalle y `required` en OpenAPI):

- `Derivacion`: `id`, `alumno_id`, `alumno_nombre`*, `grupo`*, `fecha_inicio`, `fecha_fin`, `franjas` (ids `lectiva`; vacía = día completo), `motivo` (1–500), `trabajo` (1–2000), `estado` (`activa` \| `anulada`), `finalizada`* (`fecha_fin < hoy`), `motivo_anulacion` (nullable), `creado_por_id`, `creado_por_nombre`* (nullable), `creado_en`, `actualizado_en`. (* solo lectura, resuelto por el servidor.)
- `DerivacionDetalle`: `Derivacion` + `asistencias[]` `{fecha, franja, asistio, marcado_por_nombre?}`.
- `DerivacionCreate`: `alumno_id`, `fecha_inicio`, `fecha_fin`, `franjas = []`, `motivo`, `trabajo`. `DerivacionPatch`: los mismos salvo `alumno_id`, todos opcionales. `DerivacionAnulacion`: `motivo_anulacion`.
- `Sustitucion`: `fecha`, `franja`, `usuario_id`, `usuario_nombre`*, `creado_por_id`. `SustitucionPut`: `usuario_id`.
- `AlumnoAula`: `derivacion_id`, `alumno_nombre`, `grupo`, `trabajo`, `asistio` (`true` \| `false` \| `null` sin marcar). **Nunca** `motivo` ni `alumno_id`.
- `AulaActual`: `fecha`, `franja` (`Franja`), `via` (`titular` \| `sustituto`), `alumnos[]`. `FranjaConvivencia`: `franja`, `responsable_id`/`responsable_nombre`/`via` (nulos = «sin docente»), `titular_ausente`, `alumnos[]`. `MiFranjaConvivencia`: `franja`, `via`. `AsistenciaPut`: `asistio`.
- `DashboardConvivencia`: `curso_escolar`, `derivaciones`, `alumnos_distintos`, `franjas_previstas`, `asistencias` `{asistio, no_asistio, sin_marcar}`, `por_grupo[]`, `por_mes[]` (`mes` `YYYY-MM`), `franjas_sin_docente`.

**Reglas**

- Hora del centro: `Europe/Madrid` (`zoneinfo`). `inicio` inclusivo y `fin` exclusivo; solo franjas `lectiva` de lunes a viernes.
- Responsable de `(fecha, franja)`: el sustituto nombrado o, si no hay, el titular (bloque `guardia` con `destino = convivencia` en su horario) que no esté ausente. Con sustituto, el titular pierde el acceso. No es un rol: es una regla de propiedad calculada en el servidor.
- `GET /aula` y `PUT /aula/asistencias/{derivacion_id}` no aceptan usuario, fecha ni franja: salen del JWT y del reloj del servidor. Una `derivacion_id` no vigente en la franja actual → `404` (no se revela si existe).
- Un alumno no puede tener dos derivaciones `activa` solapadas en una misma `(fecha, franja)` (`409`).
- Auditoría (`recurso_tipo = "convivencia"`): consultas y mutaciones con `record_required` (`503` si no se puede registrar); `aula_denegado` con `record`. El `detalle` de las mutaciones lleva ids y nombres de campos, **sin** los textos de `motivo`, `trabajo` ni `motivo_anulacion`.
- Retención de datos (RGPD): **PENDIENTE DE DECISIÓN** (D-19).

## Emplazamientos (aula)

| Método | Endpoint | Auth | Roles / regla | Descripción |
|--------|----------|------|---------------|-------------|
| GET | `/api/v1/emplazamientos` | Auth | `docente`, `admin` | Diseños de una clase (`?grupo=&modulo=`) → array |
| POST | `/api/v1/emplazamientos` | Auth | `docente`, `admin` | Crear diseño; `201` + `Location` |
| GET | `/api/v1/emplazamientos/{id}` | Auth | `docente`, `admin` | Detalle |
| PUT | `/api/v1/emplazamientos/{id}` | Auth | autor o `admin` | Sustituir diseño |
| DELETE | `/api/v1/emplazamientos/{id}` | Auth | autor o `admin` | Borrar (`204`) |

- Rejilla de hasta 10×10; `puestos` son los pupitres (las celdas sin puesto son pasillo), cada uno con `alumno_id` y `equipo` opcionales.
- `distribucion`: `filas`, `parejas`, `grupos`, `u`, `personalizada` (orientativa para la interfaz).
- `422` si un puesto queda fuera de la rejilla, se repite posición o alumno, o algún alumno no pertenece al grupo.

## Notificaciones

| Método | Endpoint | Auth | Roles / regla | Descripción |
|--------|----------|------|---------------|-------------|
| GET | `/api/v1/notificaciones` | Auth | solo propias | Bandeja paginada (`?leida=&page=&limit=`) + `no_leidas` |
| PATCH | `/api/v1/notificaciones/{id}` | Auth | destinatario | Marcar leída / no leída |
| POST | `/api/v1/notificaciones/suscripciones` | Auth | — | Registrar Web Push (`201` o `200` si ya existía) |
| DELETE | `/api/v1/notificaciones/suscripciones/{id}` | Auth | dueño | Eliminar suscripción (`204`) |

Las notificaciones **no se crean desde la API**: las generan los servicios ante eventos de negocio.

### Payload del Web Push (contrato para I4-01)

El backend cifra y envía (VAPID) un JSON UTF-8 de máx. 3 KB que consume el service worker de la PWA ([F4-01 §5.3](specs/F4-01-pwa-push-bandeja.md)):

```json
{ "id": "<id de la notificación>", "tipo": "guardia_asignada", "titulo": "…", "mensaje": "…", "url": "/guardias" }
```

- `url` se calcula con la tabla de destinos de F4-01 §5.2 y es siempre una ruta relativa interna (el service worker descarta URLs externas, `//host` y `\`, y abre `/notificaciones`).
- Sin datos personales de terceros en `mensaje` (el aviso puede verse en la pantalla bloqueada).
- I4-01 debe borrar la suscripción cuando el servicio push responda `404` o `410` (suscripción caducada o revocada).
- La clave VAPID pública se entrega al front como variable de build `VITE_VAPID_PUBLIC_KEY`. **PD-F4-1:** PENDIENTE DE DECISIÓN si se expone por API (`GET /notificaciones/vapid`); se decide con Aymen en I4-01.
- **PD-F4-2:** PENDIENTE DE DECISIÓN con Aymen en I4-01. Si `POST /notificaciones/suscripciones` recibe un `endpoint` que ya está registrado a nombre de **otro** usuario (equipo compartido en el que se borraron los datos del sitio sin cerrar sesión), propuesta del front: el backend reasigna la suscripción al usuario autenticado (o borra la antigua y crea una nueva) y nunca sigue enviando avisos del usuario anterior a ese dispositivo.

## Integraciones — Google Calendar

Conexión voluntaria y por usuario con su Google Calendar ([F4-02](specs/F4-02-oauth-completo-calendar.md)). Cualquier rol con cuenta activa; solo actúan sobre el propio usuario.

| Método | Endpoint | Auth | Descripción | Códigos |
|--------|----------|------|-------------|---------|
| GET | `/api/v1/integraciones/google-calendar` | Auth | Estado: `no-configurado`, `desconectado`, `conectado` o `error` (con `motivo`) | `200` |
| POST | `/api/v1/integraciones/google-calendar/autorizacion` | Auth | Body `{ informacion_aceptada: true, version_informacion }` → `{ client_id, ambitos, state }` | `200`, `409` no configurado, `422` sin aceptar |
| POST | `/api/v1/integraciones/google-calendar` | Auth | Body `{ code, state }`; conecta y devuelve el estado. Rate limit por usuario (`RATE_LIMIT_GCAL`) | `200`, `400` state inválido, `409` ya conectado, `422` cuenta distinta / sin ámbito / sin `refresh_token`, `429`, `502` Google no responde |
| DELETE | `/api/v1/integraciones/google-calendar` | Auth | Desconecta, revoca y borra credenciales (idempotente; conserva el calendario y los eventos) | `204` |

- `GoogleCalendarEstado`: `{ estado, motivo?, email?, conectado_en?, calendario_nombre? }`.
- **Los tokens (`refresh_token`, `access_token`) nunca se devuelven** en ninguna respuesta, ni en la exportación «Descargar mis datos» (que solo incluye `google_calendar: { conectado, conectado_en }`).
- Auditoría: `google.calendar.conectar`, `google.calendar.desconectar`, `google.calendar.sincronizacion_fallida`.
- Un administrador que desactiva a un usuario (`PATCH /usuarios/{id}` → `inactivo`) provoca su desconexión (mejor esfuerzo).

## Auditoría

| Método | Endpoint | Auth | Roles | Descripción |
|--------|----------|------|-------|-------------|
| GET | `/api/v1/auditoria` | Auth | `admin`, `directiva` | Registro paginado (solo lectura) |

Filtros: `usuario_id`, `accion`, `recurso_tipo`, `recurso_id`, `desde`, `hasta` (ISO 8601), `page`, `limit` (default 10). Intervalo inválido (`desde` > `hasta`) → 422.

Acciones runtime por módulo:

| Módulo | Acciones |
|--------|----------|
| Auth | `auth.login_google`, `auth.login_failed`, `auth.logout` |
| Usuarios | `usuarios.create`, `usuarios.patch`, `usuarios.put_roles`, `usuarios.put_horario` |
| Anuncios | `anuncios.create`, `anuncios.fijar` |
| Franjas | `franjas.put` |
| Guardias | `guardias.asignar`, `guardias.patch` |
| Tickets | `tickets.create`, `tickets.patch`, `tickets.comentario_create`, `tickets.borrador_regenerar`, `tickets.adjunto_create`, `tickets.adjunto_delete` |
| Retrasos | `retrasos.create`, `retrasos.consulta_historico` |
| Emplazamientos | `emplazamientos.create`, `emplazamientos.update`, `emplazamientos.delete` |
| FEM | `fem.horas_patch`, `fem.empresa_create`, `fem.empresa_patch`, `fem.empresa_geocodificar` |
| Convivencia | `convivencia.listar`, `convivencia.crear`, `convivencia.detalle`, `convivencia.editar`, `convivencia.anular`, `convivencia.sustitucion_put`, `convivencia.sustitucion_delete`, `convivencia.cuadrante`, `convivencia.aula_consultar`, `convivencia.aula_denegado`, `convivencia.asistencia` |
| Dashboard | `dashboard.configuracion_put` |
| Integraciones | `google.calendar.conectar`, `google.calendar.desconectar`, `google.calendar.sincronizacion_fallida` |

En `usuarios.patch` / `usuarios.put_roles` y `tickets.patch` el `detalle` incluye `antes` y `despues`; en `fem.horas_patch`, las horas antes y después.
Las mutaciones exigen persistir la traza (503 si falla Mongo); login/logout y la geocodificación usan best-effort con log.

## Health

| Método | Endpoint | Auth | Descripción |
|--------|----------|------|-------------|
| GET | `/health` | Público | Liveness (proceso vivo) |
| GET | `/health/ready` | Público | Readiness (Mongo, Redis) |

## Decisiones cerradas

- `POST /auth/google`: body `{ "id_token": "..." }`; sin whitelist de dominio.
- Refresh token: cookie HttpOnly (no body JSON).
- Errores y mutaciones: norma FastAPI / recurso (sin `{code, msg}`).
- Guardias: `asignado_id` vs `cubre_id` + regla de rondas (arriba).
- Firma: `FirmaRequest` con `proveedor` (`manuscrita` \| `autofirma`) + `firma_base64`.
- Perfil PDF: `UsuarioMePatch` admite `name`, `dni`, `telefono`.

## Fuera de este contrato (fases posteriores)

Módulos de la memoria del proyecto **sin endpoints** en este OpenAPI (se definirán al abordar su fase):

| Módulo memoria | Notas |
|----------------|-------|
| Comparador de horarios | Intersección de huecos libres entre docentes |
| Repositorio documental | Docs por departamento / proyecto |
| Reserva de espacios y recursos | Con detección de solapamientos |
| Onboarding / primeros pasos | Guía de bienvenida (contenido, no solo `pendiente→activo`) |
| Google Calendar | Sincronización de horarios/ausencias |

## Pendiente de decisión (módulos posteriores)

- Librerías concretas de email y Web Push (VAPID). PDF y firma: ReportLab + Pillow, propuesta en [F3-05](specs/F3-05-ausencias-comisiones.md) D-8.
- Si el autor puede corregir o borrar un retraso mal registrado, y en qué plazo.
- Preferencias de canal de notificación y plazo de conservación de notificaciones/auditoría.
- Fuente canónica de alumnado: **resuelto parcialmente** — la intranet tiene su propia colección `alumnos` (retrasos). FEM sigue usando `fem_alumnos`; **PENDIENTE DE DECISIÓN** si se unifican y de dónde se importa el alumnado (altas hoy solo vía seed de desarrollo).
