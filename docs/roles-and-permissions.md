# Roles y permisos

## Roles oficiales

Un usuario puede tener **uno o varios** roles.

| Rol | Descripción |
|-----|-------------|
| `admin` | Gestión completa del sistema: usuarios, configuración, administración |
| `directiva` | Anuncios, dashboard KPIs, visión directiva |
| `jefatura` | Asignación y modificación de guardias, edición de horarios docentes y gestión del aula de convivencia |
| `docente` | Uso cotidiano: anuncios, ausencias, tickets, información propia |
| `tutor` | Alumnado FEM asignado al docente |
| `responsable_ticket` | Gestión de los tickets de los tipos en los que tiene competencia (RMI, compras, RRSS…) |

**No inventar nombres de roles distintos** a los de esta lista.

## Propiedad (no es rol)

Algunas comprobaciones son de **propiedad**, no de rol:

| Regla | Significado |
|-------|-------------|
| Autor de un diseño de aula | Solo quien lo creó (o `admin`) puede modificarlo o borrarlo |
| Responsable de la franja actual del aula de convivencia | Es el sustituto nombrado para esa `(fecha, franja)` o, si no hay, el titular (guardia `destino = convivencia` en su horario) que no esté ausente; se evalúa en el servidor con el reloj de `Europe/Madrid` (`/convivencia/aula…`). No es un rol |
| Dueño de ausencia o comisión | El usuario autenticado es el titular (`docente_id`) de esa ausencia o comisión (`/ausencias/{id}/…`, `/comisiones/{id}/…`). Solo el dueño sube el justificante y firma; puede anular solo antes del inicio ([F3-05](specs/F3-05-ausencias-comisiones.md) RF-7) |
| Asignado a ticket | El usuario es el responsable asignado del ticket |
| Competencia en el tipo | El `responsable_ticket` tiene ese tipo en `competencias` (dato del usuario, no rol). Ejemplos de la memoria: responsable de RMI → `rmi`; secretaría → `compras`; administrador de RRSS → `rrss` |

Ejemplo: `GET /ausencias/{id}/pdf` requiere autenticación **y** ser el dueño o tener rol `jefatura` / `admin`. `directiva` no ve expedientes individuales (los justificantes pueden contener datos de salud); solo los KPIs 4 y 9.

## Matriz resumida (rol × capacidad)

| Capacidad | admin | directiva | jefatura | docente | tutor | responsable_ticket |
|-----------|:-----:|:---------:|:--------:|:-------:|:-----:|:------------------:|
| Listar usuarios | sí | — | leer | — | — | — |
| Directorio del personal activo (`GET /usuarios/directorio`: id, nombre y departamento) | sí | sí | sí | sí | sí | sí |
| Gestionar usuarios (alta, edición, roles) | sí | — | — | — | — | — |
| Editar horarios docentes (`PUT /usuarios/{id}/horario`) | sí | — | sí | — | — | — |
| Ver horario ajeno | sí | — | sí | — | — | — |
| Configurar franjas del centro (`PUT /franjas`) | sí | — | — | — | — | — |
| Rectificar / exportar datos propios (RGPD) | sí* | sí* | sí* | sí* | sí* | sí* |
| Ver / publicar anuncios | sí | sí | leer | leer | leer | leer |
| Fijar anuncios | sí | — | — | — | — | — |
| Consultar guardias | sí | sí | sí | sí | sí | sí |
| Asignar / modificar guardias | sí | — | sí | — | — | — |
| Registrar ausencias propias | sí | sí | sí | sí | sí | sí |
| Ver detalle / justificante / PDF / firma (propias) | sí* | sí* | sí* | sí* | sí* | sí* |
| Ver todas las ausencias y comisiones, su PDF y justificante; registrar o anular en nombre de otro (`alcance=todas`, `docente_id`) | sí | — | sí | — | — | — |
| Firmar o subir justificante de un expediente ajeno | — | — | — | — | — | — |
| Solicitar / firmar comisiones de servicio propias | sí* | sí* | sí* | sí* | sí* | sí* |
| Crear tickets | sí | sí | sí | sí | sí | sí |
| Ver tickets | todos | todos | propios‡ | propios‡ | propios‡ | propios‡ + su competencia |
| Transicionar estado de ticket | sí | — | — | — | — | sí (asignados) |
| Comentarios en ticket | sí | sí† | sí† | sí† | sí† | sí† (+ su competencia) |
| FEM alumnos / horas | sí | — | — | — | sí | — |
| Dashboard KPIs | sí | sí | — | — | — | — |
| Registrar / consultar retrasos | sí | — | — | sí | — | — |
| Buscar alumnado (`GET /alumnos`) | sí | — | sí | sí | — | — |
| Gestionar derivaciones, sustituciones y cuadrante de convivencia (`/convivencia/derivaciones`, `/sustituciones`, `/cuadrante`) | sí | — | sí | — | — | — |
| Ver el aula de convivencia y marcar asistencia (`/convivencia/aula…`) | § | § | § | § | § | § |
| Dashboard KPI 8 — convivencia (`GET /dashboard/convivencia`) | sí | sí | — | — | — | — |
| Diseñar emplazamiento en el aula | sí | — | — | sí | — | — |
| Bandeja / suscripciones notificaciones | sí* | sí* | sí* | sí* | sí* | sí* |
| Conectar / desconectar su propio Google Calendar (`/integraciones/google-calendar`) | sí* | sí* | sí* | sí* | sí* | sí* |
| Consultar auditoría | sí | sí | — | — | — | — |
| `GET /auth/me` | sí | sí | sí | sí | sí | sí |

† Involucrados: solicitante o asignado. `directiva` puede leer todos los hilos; para escribir debe ser involucrada.

‡ Propios: los que ha pedido o tiene asignados.

§ No depende del rol: cualquier usuario activo que sea responsable de la franja actual (titular de la guardia de convivencia no ausente, o sustituto nombrado). `GET /convivencia/aula/mis-franjas` está abierto a cualquier usuario activo y no devuelve datos de alumnos. `directiva` solo ve agregados (KPI 8), nunca el detalle de las derivaciones.

\* Sobre recursos de los que es dueño, salvo que un rol superior tenga permiso administrativo explícito (por definir al implementar).

## Convención en el contrato API

En tablas y OpenAPI:

- `Auth` = cualquier usuario autenticado con JWT válido.
- Roles concretos = además del JWT, el backend comprueba el rol (o la propiedad).

## Autorización

- Nunca autorizar solo con datos enviados por el cliente.
- Identidad y roles se obtienen del contexto de autenticación (JWT / sesión Redis asociado).
- Transiciones de tickets inválidas deben rechazarse en servicio de dominio (no aceptar estados inventados).
