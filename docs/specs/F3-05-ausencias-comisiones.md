# F3-05 — Ausencias, justificante, PDF, firma manuscrita y comisiones de servicio (contrato y diseño)

| Campo | Valor |
|---|---|
| Tareas | I3-01 (parte de ausencias, comisiones, PDF y firma), y como contrato de I3-03, I3-04, I3-05, I3-06, I3-07, I3-12 e I3-13 |
| Redacta | Adrián (17-12-2026), tal como se acordó en el mensaje de reparto |
| Implementa | **Aymen** (I3-03…I3-07, I3-12, I3-13). Adrián solo implementa los enganches de su dominio (§9.3) |
| Estado de la spec | **Aprobada** (18-12-2026, revisión de Aymen): las decisiones D-1…D-11 de §11 se aceptan sin cambios (PD-5 cerrada). Cualquier cambio posterior se hace primero aquí y en `openapi.yaml` |
| Depende de | [F3-01](F3-01-horario-franjas.md) (franjas) · [F3-02 §4.3](F3-02-guardias.md) (esquema mínimo que leen las guardias) · [F4-02](F4-02-oauth-completo-calendar.md) RF-16 (fase B de Calendar) · M-3 (rate limit de subidas) |
| Requisitos de origen | Memoria §5.4.3 (tipos de ausencia), §5.5 (flujo único de ausencias y firma), §5.6.3 (comisiones de servicio), §5.9.1 (auditoría), §5.9.3 (RGPD), §5.11 KPIs 4 y 9 |

## 1. Problema

El contrato de ausencias publicado en la Fase 1 solo tiene alta, detalle, justificante, PDF y firma. No define el listado, quién ve qué, cuándo cambia de estado una ausencia, las ausencias por horas, la extraescolar con varios participantes, la anulación ni las comisiones de servicio. Sin ese contrato Aymen no puede empezar I3-03 y las piezas que dependen de las ausencias (guardias con datos reales, Calendar fase B, KPIs 4 y 9, notificaciones) no tienen a qué engancharse.

## 2. Objetivo

Fijar, antes de programar, el modelo de datos, la máquina de estados única, la API completa de `/ausencias` y `/comisiones`, el servicio de PDF y la validación de la firma manuscrita, de forma que:

- el docente registre su ausencia (día completo o por horas), suba el justificante si es genérica, descargue el PDF autocompletado y lo firme con el dedo o el ratón;
- jefatura y admin vean todas las ausencias y comisiones y puedan registrar o anular en nombre de un docente;
- las comisiones de servicio reutilicen la misma máquina de estados, el mismo PDF y la misma firma;
- las guardias sigan funcionando sin cambios en su algoritmo.

## 3. Definiciones

- **Expediente:** una ausencia o una comisión de servicio. Comparten la máquina de estados (§4), el PDF (§6) y la firma (§7).
- **Franjas afectadas:** `franjas` del expediente. Vacía = día completo (todas las franjas del día). Contrato heredado de F3-02 §4.3; no se cambia.
- **Inicio del expediente:** `fecha_inicio` a la hora `inicio` de la primera franja afectada (día completo: la primera franja del centro), en `Europe/Madrid`.
- **Fin del expediente:** `fecha_fin` a la hora `fin` de la última franja afectada (día completo: la última franja del centro), en `Europe/Madrid`. Es el momento a partir del cual se puede subir el justificante (memoria §5.4.3: «una vez transcurrida la guardia»).
- **Reloj:** `ahora` siempre en `Europe/Madrid` con `zoneinfo`, inyectable en los servicios para los tests (mismo criterio que F3-02 y F3-04).
- **Dueño:** el docente titular del expediente (`docente_id`). Es propiedad, no rol.
- **Gestores:** usuarios con rol `jefatura` o `admin`.

## 4. Máquina de estados única

Estados (`AusenciaEstado`, se reutiliza para comisiones): `registrada`, `pendiente_justificante`, `pendiente_firma`, `firmada`, `anulada` (**nuevo**, §11 D-3).

```
                         (genérica, al pasar el fin)
           ┌─────────────────────────────────────────► pendiente_justificante
           │                                                 │ subir justificante
 alta ──► registrada                                         ▼
           │  (administrativa, extraescolar, comisión:    pendiente_firma ──firmar──► firmada
           │   en el mismo alta)                              ▲
           └──────────────────────────────────────────────────┘
 registrada / pendiente_justificante / pendiente_firma ──anular──► anulada   (con las reglas de RF-7)
```

| Desde | Evento | Hacia | Quién / cuándo |
|---|---|---|---|
| — | alta | `registrada` | servidor |
| `registrada` | automático en el alta | `pendiente_firma` | administrativa, extraescolar y comisión (no llevan justificante) |
| `registrada` | automático al pasar el **fin** | `pendiente_justificante` | solo genérica |
| `pendiente_justificante` | `POST …/justificante` | `pendiente_firma` | dueño |
| `pendiente_firma` | `POST …/firma` | `firmada` | dueño |
| `registrada`, `pendiente_justificante`, `pendiente_firma` | `POST …/anulacion` | `anulada` | RF-7 |
| `firmada`, `anulada` | cualquiera | — | **409** (estados finales) |

- Cualquier acción no prevista en la tabla para el estado actual → **409** con un `detail` que diga el estado actual y qué falta (p. ej. «La ausencia está en pendiente_justificante: sube el justificante antes de firmar»).
- **Promoción perezosa:** el paso `registrada → pendiente_justificante` no necesita tarea programada. Antes de devolver o modificar un expediente, el servicio aplica `avanzar(doc, ahora, franjas_centro)` y, si cambia, lo guarda con una actualización condicional (`{_id, estado: "registrada"}`) para que dos peticiones simultáneas no lo apliquen dos veces. El listado aplica la misma función a cada elemento. Una ausencia genérica registrada a posteriori (fin ya pasado) nace directamente en `pendiente_justificante`.
- La tabla de transiciones vive en **un único módulo** (`services/flujo_firma.py`) que usan ausencias y comisiones. `avanzar` y `exigir_transicion` son funciones puras, testeables sin BD.

## 5. Requisitos

### 5.1 Funcionales — ausencias (I3-03, I3-04)

- **RF-1 Alta.** `POST /ausencias` con `tipo`, `fecha_inicio`, `fecha_fin`, `franjas` (opcional) y `motivo` (opcional salvo §RF-4). Validaciones (422 salvo indicación):
  - `fecha_inicio ≤ fecha_fin`; como mucho **31 días naturales** de rango (§11 D-6); el rango debe contener al menos un día de lunes a viernes.
  - Las fechas pueden ser pasadas (registro a posteriori) hasta **30 días** atrás; más antiguas → 422.
  - `franjas` no vacía ⇒ `fecha_inicio == fecha_fin` («por horas» es dentro de un día). Cada id debe existir en `GET /franjas`; ids repetidos → 422.
  - `motivo` ≤ 500 caracteres; `actividad` ≤ 120.
  - **Solape → 409:** el docente ya tiene una ausencia o comisión **no anulada** que coincide en algún día y franja (día completo coincide con todo).
- **RF-2 Registro en nombre de otro.** `docente_id` en el cuerpo solo lo pueden usar los gestores (para un docente `activo`; si no existe o no está activo → 422). Un docente que manda un `docente_id` distinto del suyo → **403**. Se guarda `registrada_por_id`.
- **RF-3 Extraescolar.** Con `tipo = extraescolar` son obligatorios `actividad` y `participantes` (ids de usuarios `activos`, sin repetir, máx. 40). El creador se añade siempre como participante. El servidor crea **una ausencia por participante** con el mismo `actividad_id` (generado) y los mismos datos, y devuelve 201 con la del creador (o la del `docente_id` indicado por un gestor). Es **todo o nada**: si algún participante no existe, no está activo o tiene un solape, no se crea ninguna y se responde 422 o 409 con los nombres afectados en `detail`. Cada participante firma su propia ausencia (memoria §5.4.3: «queda marcado automáticamente como ausente»).
- **RF-3b Directorio del personal (añadido el 18-12-2026, D-12).** Para que la PWA pueda ofrecer los participantes de RF-3 a cualquier docente (`GET /usuarios` es solo de `admin` / `jefatura`), `GET /usuarios/directorio` devuelve a cualquier cuenta activa el personal en estado `activo`, ordenado por nombre, solo con `{id, name, departamento}`: sin email, DNI, teléfono, roles ni horario (minimización). Sin paginar. No se audita (no expone más de lo que ya muestran los `*_nombre` de otras respuestas).
- **RF-4 Justificante (I3-04).** `POST /ausencias/{id}/justificante` (multipart `archivo` + `motivo`):
  - Solo el dueño (403 al resto, también a gestores: el documento es del docente).
  - Solo `tipo = generica` y estado `pendiente_justificante`; antes del fin o en otro estado → 409 («Podrás subir el justificante a partir del …» cuando aún no ha pasado el fin).
  - `motivo` obligatorio si la ausencia no lo tenía (memoria: «justificar el motivo»); si se envía, sustituye al anterior.
  - Validación idéntica a los adjuntos de tickets, reutilizando `adjunto_service.detectar_formato`, `FORMATOS` y `nombre_seguro`: PDF/JPG/PNG, ≤ 5 MB (413), vacío (422), formato real distinto de extensión o MIME (415). Rate limit compartido con las subidas (M-3, 429).
  - Se guarda en GridFS (bucket `justificantes`) con metadatos `ausencia_id`, `docente_id`; respuesta 200 con la `Ausencia` ya en `pendiente_firma`.
  - Un solo justificante por ausencia; no se puede reemplazar (al subirlo, el estado avanza y la acción deja de ser válida → 409).
- **RF-5 Descarga del justificante.** `GET /ausencias/{id}/justificante`: dueño y gestores; 404 si no hay. Cabeceras `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`. **Cada descarga por alguien que no es el dueño se audita** (puede contener datos de salud, §8).
- **RF-6 Listado.** `GET /ausencias` paginado `{items, page, limit, total}`, orden `fecha_inicio` descendente:
  - `alcance=propias` (por defecto): las del usuario.
  - `alcance=todas`: solo gestores (403 al resto); admite `docente_id`.
  - Filtros: `tipo`, `estado`, `desde`, `hasta` (solapan el rango del expediente), `actividad_id`. `desde > hasta` → 422.
- **RF-7 Anulación.** `POST /ausencias/{id}/anulacion` con `motivo` opcional (≤ 300):
  - El **dueño** solo puede anular antes del **inicio** (se equivocó o ya no se ausenta); después, solo un gestor. Así nadie anula una ausencia ya ocurrida para no justificarla.
  - Los **gestores** pueden anular cualquier expediente no final.
  - Si alguna guardia generada por esta ausencia ya está `cubierta` → 409 («ya hay guardias realizadas»). Si no, se retiran las guardias `pendiente`/`asignada` que generó, mediante el enganche de §9.3 (G-2).
  - En una extraescolar, anular una ausencia solo afecta a ese participante. Un gestor puede anular la actividad entera con `POST /ausencias/{id}/anulacion?actividad=true` (mismas reglas para cada una; todo o nada).
- **RF-8 Detalle.** `GET /ausencias/{id}`: dueño y gestores; el resto → 403; id mal formado o inexistente → 404.
- **RF-9 Consulta para guardias.** `ausencia_service.ausencias_en_franja(db, fecha: date, franja: str) -> list[dict]` devuelve las ausencias **y comisiones** no anuladas que cubren `(fecha, franja)`. Es la función que prometía el reparto; las guardias siguen leyendo con su adaptador `ausencias_consulta.ausentes_en` (ver G-1).

### 5.2 Funcionales — comisiones de servicio (I3-12)

- **RF-10 Alta.** `POST /comisiones` con `motivo` (obligatorio, ≤ 500: formación o reunión), `organismo` (obligatorio, ≤ 200; la PWA propone «Consejería de Educación y Formación Profesional»), `lugar` (obligatorio, ≤ 200), `fecha_inicio`, `fecha_fin`, `franjas` y `observaciones` (≤ 500). Mismas validaciones de fechas, franjas y solape que RF-1, también contra ausencias. Nace `registrada` y pasa a `pendiente_firma` en el mismo alta (no lleva justificante).
- **RF-11 Resto de la API.** Igual que ausencias: `GET /comisiones` (RF-6, sin `tipo` ni `actividad_id`), `GET /comisiones/{id}` (RF-8), `POST /comisiones/{id}/anulacion` (RF-7), `GET /comisiones/{id}/pdf` (RF-12), `POST /comisiones/{id}/firma` (RF-13). Registro en nombre de otro como RF-2.
- **Ausente a efectos de guardias:** una comisión no anulada deja al docente fuera del centro en sus franjas, así que **genera guardias** igual que una ausencia (G-1).

### 5.3 Funcionales — PDF (I3-05)

- **RF-12 PDF.** `GET /ausencias/{id}/pdf` y `GET /comisiones/{id}/pdf`: dueño y gestores.
  - Sin firmar: se genera al vuelo, sin guardarlo, con `pdf_service.generar_pdf(expediente, docente, franjas_centro, firma=None) -> bytes`.
  - Firmado: se devuelve el PDF firmado guardado (§RF-13), byte a byte el mismo (su `sha256` coincide con `documento_sha256`).
  - `anulada` → 409 (no hay documento válido).
  - Cabeceras: `Content-Type: application/pdf`, `Content-Disposition: inline; filename="ausencia-<id>.pdf"` (o `comision-<id>.pdf`), `Cache-Control: no-store`.
- **Contenido** (A4, una página salvo extraescolares largas):
  1. Cabecera: nombre del centro (`CENTRO_NOMBRE` en `.env`, por defecto «IES Ramón Arcas Meca (Lorca)») y título: «Comunicación de ausencia del profesorado» o «Solicitud de comisión de servicio».
  2. Datos del docente **autocompletados** (memoria §5.5.3): nombre y email de la cuenta (vienen de Google al iniciar sesión por OAuth; si se dio de alta a mano, los del perfil), DNI, teléfono y departamento del perfil (`PATCH /usuarios/me`).
  3. Datos del expediente: tipo, fechas, «día completo» o las franjas con su hora (`08:15–09:10`), motivo; extraescolar: actividad y número de participantes; comisión: organismo, lugar y observaciones; genérica: «Justificante aportado: <nombre del archivo> (<fecha>)».
  4. Pie: identificador del expediente, fecha y hora de generación y recuadro de firma («Pendiente de firma» o la imagen con «Firmado en pantalla el dd/mm/aaaa a las hh:mm»).
- Librería: **ReportLab** (sin dependencias del sistema en la imagen Docker) y **Pillow** para la imagen de la firma (§11 D-8). Texto con fuente que admita tildes y «ñ» (las Type 1 base de ReportLab sirven con codificación WinAnsi; si no, registrar DejaVu Sans).
- **Determinismo para tests:** `generar_pdf` recibe `ahora` y fija `invariant=1` en el canvas para que el mismo expediente con el mismo `ahora` produzca los mismos bytes.

### 5.4 Funcionales — firma manuscrita (I3-06)

- **RF-13 Firma.** `POST /ausencias/{id}/firma` y `POST /comisiones/{id}/firma` con `FirmaRequest {proveedor, firma_base64}`:
  - Solo el dueño (403 también a gestores: nadie firma por otro).
  - Estado `pendiente_firma`; si no → 409.
  - **Perfil incompleto → 409:** sin `dni` no se puede firmar («Completa tu DNI en Mi perfil antes de firmar»). El teléfono es opcional.
  - `proveedor = autofirma` → **501** («La firma con AutoFirma no está disponible; usa la firma manuscrita»). Memoria §5.5: AutoFirma es «mejor esfuerzo» y no impide la evaluación.
  - Validación de `firma_base64` (todas → 422 con mensaje claro):
    - admite el prefijo opcional `data:image/png;base64,` o `data:image/jpeg;base64,`; el resto debe ser base64 válido;
    - decodificado ≤ **512 KB**;
    - Pillow la abre y `verify()` no falla; formato real PNG o JPEG (no se confía en el prefijo);
    - dimensiones entre **100×40** y **2000×1000** px;
    - **no vacía:** al menos el **0,5 %** de los píxeles son trazo (opacos y más oscuros que el fondo), para rechazar un lienzo en blanco.
  - Se normaliza a PNG RGBA (sin metadatos), se genera el PDF definitivo con `generar_pdf(..., firma=png)`, se guarda en GridFS (bucket `documentos`) y se rellenan `firmada = true`, `firma_proveedor = manuscrita`, `firmada_en`, `documento_sha256`. Estado `firmada`.
  - La imagen de la firma **no** se guarda aparte: solo vive dentro del PDF firmado (minimización, §8).

### 5.5 Funcionales — PWA (I3-07, I3-13)

- **RF-14 Pantallas.** Entrada «Ausencias» en la navegación (hoy `disponible: false` en `lib/navigation.ts`) con: formulario de alta (tipo, día completo o franjas, motivo, actividad y participantes si es extraescolar), «Mis ausencias» con filtros, detalle con la línea de estados y la acción que toca en cada momento (subir justificante, ver PDF, firmar, anular) y vista de gestores (`alcance=todas`). Lo mismo para «Comisiones de servicio».
- **RF-15 `SignaturePad`.** Componente reutilizable en `components/SignaturePad.tsx`: `<canvas>` con Pointer Events (dedo, lápiz y ratón; `touch-action: none` para que no haga scroll al firmar), botón «Borrar», botón «Firmar» deshabilitado mientras esté vacío, exporta PNG con `canvas.toDataURL("image/png")`. Ajusta el tamaño al contenedor y a `devicePixelRatio`. Accesible: etiqueta, foco visible y botones accesibles por teclado; como no se puede trazar con teclado, muestra un texto que lo indica (la firma manuscrita exige un puntero).
- **RF-16 Mensajes.** Los `detail` del backend se muestran tal cual (ya están en castellano).

### 5.6 No funcionales

- **RNF-1** Routers finos (`api/ausencias.py`, `api/comisiones.py`); lógica en `services/`. Errores `{detail}`.
- **RNF-2** Funciones puras testeables sin BD: `flujo_firma.avanzar`, `flujo_firma.exigir_transicion`, `flujo_firma.inicio_y_fin`, `firma_service.validar_firma`, `pdf_service.generar_pdf`.
- **RNF-3** Índices: `ausencias(docente_id, fecha_inicio)`, `ausencias(estado)`, `ausencias(actividad_id)`, `ausencias(fecha_inicio, fecha_fin)`; los mismos (sin `actividad_id`) en `comisiones`. Se crean en `ensure_indexes` al arrancar, como el resto de servicios.
- **RNF-4** Dependencias nuevas en `requirements.txt` con versión fijada: `reportlab`, `pillow`.
- **RNF-5** Los tipos de Mongo que leen las guardias **no cambian** (F3-02 §4.3): `docente_id` `str`, `fecha_inicio`/`fecha_fin` `str` `YYYY-MM-DD`, `franjas` `list[str]`.

## 6. Modelo de datos (MongoDB)

### 6.1 Colección `ausencias`

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | |
| `docente_id` | str | dueño (F3-02 §4.3) |
| `tipo` | str | `generica` · `administrativa` · `extraescolar` |
| `estado` | str | §4 |
| `fecha_inicio`, `fecha_fin` | str `YYYY-MM-DD` | rango inclusivo (F3-02 §4.3) |
| `franjas` | list[str] | vacía = día completo (F3-02 §4.3) |
| `motivo` | str \| null | |
| `actividad`, `actividad_id` | str \| null | solo extraescolar; `actividad_id` agrupa a los participantes |
| `registrada_por_id` | str | quien hizo el alta (el dueño o un gestor) |
| `justificante` | objeto \| null | `{archivo_id, nombre, mime, tamano, subido_en}` (GridFS `justificantes`) |
| `firmada` | bool | `estado == "firmada"`; se mantiene por compatibilidad con el contrato de la Fase 1 |
| `firma_proveedor` | str \| null | `manuscrita` |
| `firmada_en` | datetime \| null | UTC |
| `documento_id`, `documento_sha256` | str \| null | PDF firmado en GridFS `documentos` |
| `anulada_en`, `anulada_por_id`, `motivo_anulacion` | | solo si `anulada` |
| `creado_en`, `actualizado_en` | datetime | UTC |

### 6.2 Colección `comisiones`

Igual que `ausencias` sin `tipo`, `actividad*` ni `justificante`, y con `organismo`, `lugar` y `observaciones`. Usa los mismos nombres y tipos para `docente_id`, `fecha_inicio`, `fecha_fin` y `franjas` para que el adaptador de guardias la lea igual.

### 6.3 GridFS

- `justificantes`: metadatos `ausencia_id`, `docente_id`, `nombre`, `mime`.
- `documentos`: PDF firmados; metadatos `tipo_expediente` (`ausencia` · `comision`), `expediente_id`, `docente_id`, `sha256`.

## 7. Contrato API

Fuente canónica: `openapi/openapi.yaml` (etiquetas `Ausencias` y `Comisiones`). Resumen:

| Método | Ruta | Quién | Cuerpo | Respuestas |
|---|---|---|---|---|
| POST | `/api/v1/ausencias` | activo (gestor para `docente_id` ajeno) | `AusenciaCreate` | 201 `Ausencia` + `Location` · 401 · 403 · 409 solape · 422 |
| GET | `/api/v1/ausencias` | activo (`alcance=todas`: gestor) | query | 200 `AusenciaPaginated` · 401 · 403 · 422 |
| GET | `/api/v1/ausencias/{id}` | dueño, gestor | — | 200 `Ausencia` · 401 · 403 · 404 |
| POST | `/api/v1/ausencias/{id}/anulacion` | RF-7 | `AnulacionRequest` | 200 `Ausencia` · 401 · 403 · 404 · 409 |
| POST | `/api/v1/ausencias/{id}/justificante` | dueño | multipart `archivo`, `motivo` | 200 `Ausencia` · 401 · 403 · 404 · 409 · 413 · 415 · 422 · 429 |
| GET | `/api/v1/ausencias/{id}/justificante` | dueño, gestor | — | 200 binario · 401 · 403 · 404 |
| GET | `/api/v1/ausencias/{id}/pdf` | dueño, gestor | — | 200 PDF · 401 · 403 · 404 · 409 |
| POST | `/api/v1/ausencias/{id}/firma` | dueño | `FirmaRequest` | 200 `Ausencia` · 401 · 403 · 404 · 409 · 422 · 501 |
| GET | `/api/v1/usuarios/directorio` | activo | — | 200 `UsuarioDirectorio[]` · 401 · 403 (RF-3b) |
| POST | `/api/v1/comisiones` | activo (gestor para `docente_id` ajeno) | `ComisionCreate` | 201 `Comision` + `Location` · 401 · 403 · 409 · 422 |
| GET | `/api/v1/comisiones` | activo (`alcance=todas`: gestor) | query | 200 `ComisionPaginated` · 401 · 403 · 422 |
| GET | `/api/v1/comisiones/{id}` | dueño, gestor | — | 200 `Comision` · 401 · 403 · 404 |
| POST | `/api/v1/comisiones/{id}/anulacion` | RF-7 | `AnulacionRequest` | 200 `Comision` · 401 · 403 · 404 · 409 |
| GET | `/api/v1/comisiones/{id}/pdf` | dueño, gestor | — | 200 PDF · 401 · 403 · 404 · 409 |
| POST | `/api/v1/comisiones/{id}/firma` | dueño | `FirmaRequest` | 200 `Comision` · 401 · 403 · 404 · 409 · 422 · 501 |

Las respuestas incluyen, de solo lectura, `docente_nombre`, `registrada_por_nombre` y `anulada_por_nombre` (norma de nombres de `api-contract.md`), e `inicio_en` / `fin_en` (date-time con zona) para que la PWA diga desde cuándo se puede subir el justificante sin recalcularlo.

**Cambios respecto al contrato de la Fase 1** (no había implementación, así que no rompen nada): `justificante_url` se sustituye por el objeto `justificante` y el endpoint de descarga; `POST …/justificante` devuelve la `Ausencia` (antes `DetailMessage`) y añade 409/413/415/429; `GET …/pdf` y `GET …/{id}` admiten gestores; se añaden el listado, la anulación, el estado `anulada`, el 501 de AutoFirma y todo `/comisiones`.

## 8. Seguridad y RGPD

- **Datos de salud:** un justificante médico es una categoría especial de datos (RGPD art. 9). Solo lo ven el dueño y los gestores; `directiva` no (solo agregados en KPIs); cada descarga por alguien que no es el dueño se audita (`ausencias.justificante.leer`).
- **Auditoría** con `auditoria_service.record_required` (si no se puede auditar → 503 y no se hace el cambio): `ausencias.crear` (una entrada por participante en extraescolar), `ausencias.anular`, `ausencias.justificante`, `ausencias.firmar`, `ausencias.justificante.leer` (solo terceros) y los equivalentes `comisiones.*`. Sin el contenido de archivos ni la imagen de la firma en la auditoría.
- **Subidas:** validación por bytes mágicos, tamaño acotado antes de leer entero (`read(MAX + 1)`), nombre saneado, rate limit (M-3), `nosniff` al descargar.
- **Firma:** decodificación acotada; Pillow con `Image.MAX_IMAGE_PIXELS` bajo para evitar bombas de descompresión; nunca se ejecuta ni se guarda el base64 tal cual.
- **Permisos por propiedad** (`roles-and-permissions.md`): un docente no puede ver, anular ni firmar expedientes ajenos (403); los ids de otro docente en el listado solo con `alcance=todas`.
- **Conservación:** plazo de justificantes, PDF firmados y auditoría → **PD-3** (ya abierto). Hasta decidirlo no se borra nada automáticamente.

## 9. Diseño técnico

### 9.1 Archivos (Aymen)

| Archivo | Contenido |
|---|---|
| `backend/app/models/ausencia.py` | `AusenciaTipo`, `AusenciaEstado`, `AusenciaCreate`, `Ausencia`, `AusenciaPaginated`, `AnulacionRequest`, `FirmaProveedor`, `FirmaRequest`, `JustificanteMeta` |
| `backend/app/models/comision.py` | `ComisionCreate`, `Comision`, `ComisionPaginated` |
| `backend/app/services/flujo_firma.py` | tabla de transiciones, `avanzar`, `exigir_transicion`, `inicio_y_fin`, `solapa` (puras) |
| `backend/app/services/ausencia_service.py` | alta (incluida extraescolar), listado, detalle, anulación, justificante, `ausencias_en_franja`, `ensure_indexes`, `_tras_cambio` (§9.3) |
| `backend/app/services/comision_service.py` | lo mismo para comisiones, reutilizando `flujo_firma`, `pdf_service` y `firma_service` |
| `backend/app/services/pdf_service.py` | `generar_pdf(expediente, docente, franjas, *, ahora, firma=None) -> bytes` |
| `backend/app/services/firma_service.py` | `validar_firma(base64) -> bytes` (PNG normalizado) y `firmar(db, coleccion, doc, docente, png, ahora)` |
| `backend/app/api/ausencias.py`, `backend/app/api/comisiones.py` | routers finos; registro en `main.py` (solo su bloque) |
| `backend/tests/test_flujo_firma.py`, `test_ausencias.py`, `test_justificante.py`, `test_pdf.py`, `test_firma.py`, `test_comisiones.py` | §10 |
| `frontend/src/pages/ausencias/*`, `frontend/src/pages/comisiones/*`, `frontend/src/components/SignaturePad.tsx` | RF-14, RF-15 |
| `frontend/src/services/types.ts`, `services/modulos.ts`, `lib/navigation.ts`, `App.tsx` | solo su bloque |
| `scripts/seed_demo.py` | bloque de ausencias y comisiones de demostración (I3-15) |

### 9.2 Reutilización

- Validación de archivos: importar `detectar_formato`, `FORMATOS` y `nombre_seguro` de `adjunto_service` (no duplicar). Si hace falta, extraerlos a un módulo común en un commit aparte sin cambiar su comportamiento (los tests de adjuntos deben seguir en verde).
- Rate limit: `limitar_por_usuario` con `rate_limit_adjuntos` / `rate_limit_adjuntos_ventana_s` (mismo contador que las subidas de tickets).
- Franjas: `franja_service` para validar ids y calcular inicio y fin.

### 9.3 Enganches con otros módulos

Para no tocar el código del otro, cada enganche tiene dueño:

| Id | Enganche | Implementa | Cuándo |
|---|---|---|---|
| G-1 | `ausencias_consulta.ausentes_en` excluye `estado == "anulada"` y lee también `comisiones` (mismo esquema) | Adrián | cuando Aymen abra el PR de I3-03 (es un filtro y una segunda consulta; sin cambiar la firma) |
| G-2 | `guardia_service.retirar_guardias_de(db, ausente_id, fecha_inicio, fecha_fin, franjas) -> int`: borra las guardias `pendiente`/`asignada` de ese docente y rango (y encola el borrado del evento de Calendar de quien la cubría); lanza 409 si alguna está `cubierta`. La llama la anulación (RF-7) | Adrián (la función) · Aymen (la llamada) | antes de que Aymen programe RF-7; mientras tanto Aymen puede usar un doble de prueba |
| G-3 | `ausencia_service._tras_cambio(db, doc, evento)` con `evento ∈ {creada, anulada, pendiente_justificante, firmada}`: un único punto desde el que se llaman las integraciones | Aymen | en I3-03 (al principio solo no hace nada) |
| G-4 | Google Calendar fase B: dentro de `_tras_cambio`, `google_calendar_service.encolar_ausencia(db, id)` al crear y al anular (ausencias y comisiones no anuladas = «aprobadas» en F4-02) | Adrián | I4-05 fase B, tras I3-03 |
| G-5 | Notificaciones (I4-01): aviso al participante de una extraescolar y al docente al que un gestor le registra o anula una ausencia; recordatorio al pasar a `pendiente_justificante` | Aymen | I4-01 |
| G-6 | KPIs 4 y 9 (`GET /dashboard/ausencias`, `GET /dashboard/comisiones`) | Adrián | I3-14b, tras decidir PD-4 |
| G-7 | Exportación RGPD (`GET /usuarios/me/datos`): hoy busca ausencias por `usuario_id`, que no existe en este esquema; debe buscar por `docente_id` y añadir las comisiones | Adrián | con G-1 |
| G-8 | Cifra «Ausencias hoy» de `GET /dashboard/kpis`: excluir `anulada`, contar docentes distintos (ausencias y comisiones) y calcular «hoy» en `Europe/Madrid` (hoy usa UTC) | Adrián | con G-1 |

### 9.4 Orden recomendado (Aymen)

1. `flujo_firma` + modelos + tests puros.
2. I3-03: alta, listado, detalle, anulación (con doble de G-2), extraescolar, índices, auditoría. Adrián hace G-1 y G-2 en paralelo.
3. I3-04: justificante.
4. I3-05: `pdf_service` + `GET …/pdf`.
5. I3-06: `firma_service` + `POST …/firma`.
6. I3-12: comisiones (debería ser casi todo reutilización).
7. I3-07 / I3-13: PWA y `SignaturePad`.
8. Seed y documentación (`api-contract.md` ya está al día con este contrato; solo cambia si cambia la spec).

## 10. Criterios de aceptación y pruebas

Pytest contra Mongo de test, con reloj inyectado. Cada criterio, al menos un test.

- **CA-1 Estados (puro):** cada fila de la tabla de §4 se cumple y cualquier otra combinación estado × acción lanza 409. Genérica creada antes del fin → `registrada`; con el reloj pasado el fin → `pendiente_justificante` al leerla. Administrativa, extraescolar y comisión nacen en `pendiente_firma`.
- **CA-2 Alta:** 201 con `Location`; validaciones de RF-1 → 422; solape con ausencia o comisión no anulada → 409; con una anulada → 201.
- **CA-3 Extraescolar:** crea una ausencia por participante (incluido el creador) con el mismo `actividad_id`; un participante con solape → 409 y **ninguna** creada.
- **CA-4 Permisos:** docente → 403 en ausencias ajenas (detalle, PDF, justificante, firma, anulación tras el inicio) y en `alcance=todas`; gestor → 200 en detalle, PDF, listado y descarga de justificante; gestor → 403 en firmar o subir justificante ajeno; sin token → 401.
- **CA-5 Justificante:** antes del fin → 409; en administrativa → 409; > 5 MB → 413; formato falso (PNG renombrado a `.pdf`) → 415; correcto → 200 y `pendiente_firma`; segundo intento → 409; descarga por gestor auditada.
- **CA-6 PDF:** `application/pdf` que empieza por `%PDF-`; contiene nombre, DNI y tipo del docente (extraer el texto con `pypdf` solo en tests, o comprobar los bytes del flujo sin comprimir con `pageCompression=0`); mismo expediente y mismo `ahora` → mismos bytes; anulada → 409.
- **CA-7 Firma:** sin DNI en el perfil → 409; base64 inválido, no imagen, GIF, demasiado grande, demasiado pequeña o lienzo vacío → 422; `autofirma` → 501; PNG válido → 200, `firmada`, `documento_sha256` igual al SHA-256 de lo que devuelve después `GET …/pdf`; segunda firma → 409.
- **CA-8 Anulación:** dueño antes del inicio → 200; dueño después → 403; gestor después → 200; con guardia `cubierta` → 409; las guardias `pendiente`/`asignada` desaparecen (con G-2).
- **CA-9 Guardias:** con G-1 hecho, una ausencia anulada ya no genera guardia y una comisión sí; los tests de `test_guardias.py` siguen en verde sin cambios.
- **CA-10 Auditoría:** cada mutación de §8 deja su entrada; si la auditoría falla → 503 y el expediente no cambia.
- **CA-11 PWA (manual, escritorio y móvil):** flujo completo de una genérica (alta → justificante → PDF → firma con el dedo en móvil y con el ratón en escritorio) y de una comisión; `SignaturePad` no hace scroll al firmar en móvil; lint y build en verde.
- **CA-12 Contrato:** `openapi.yaml` válido y `api-contract.md` coherentes con esta spec.

## 11. Decisiones (aprobadas por Aymen el 18-12-2026)

| Id | Tema | Propuesta | Por qué | Alternativa descartada |
|---|---|---|---|---|
| D-1 | Cuándo pasa una genérica a `pendiente_justificante` | Al pasar el fin, con promoción perezosa al leerla | La memoria dice «una vez transcurrida la guardia»; sin cron ni colas | Tarea periódica (más piezas que desplegar) |
| D-2 | `registrada` en tipos sin justificante | Pasan a `pendiente_firma` en el mismo alta | Máquina única (memoria §5.5) sin estados muertos | Que esperen al fin para firmar (sin base en la memoria) |
| D-3 | Anulación | Nuevo estado final `anulada`; dueño solo antes del inicio, gestores siempre que no esté firmada; 409 con guardias ya cubiertas | Errores de alta reales; las guardias y Calendar necesitan saber que ya no está ausente; evita anular para no justificar | Borrar el documento (se pierde la traza) |
| D-4 | Registro por jefatura en nombre de otro | Sí, con `docente_id` y `registrada_por_id` | Caso real: el docente avisa por teléfono de que está enfermo | Solo el propio docente |
| D-5 | Extraescolar | Una ausencia por participante, todo o nada, mismo `actividad_id` | Memoria: «quedan marcados automáticamente»; cada uno firma lo suyo | Una ausencia con varios dueños (rompe el esquema que leen las guardias) |
| D-6 | Límites de fechas | Rango ≤ 31 días; hasta 30 días atrás; por horas solo en un día | Una baja larga no se gestiona con este módulo; evita errores de fecha | Sin límites |
| D-7 | Comisión y guardias | La comisión genera guardias como una ausencia | El docente no está en el centro | Crear además una ausencia (dos firmas para lo mismo) |
| D-8 | PDF y firma | ReportLab + Pillow; el PDF se regenera con la firma en vez de editar el anterior; se guarda solo el PDF firmado y su SHA-256 | Sin dependencias de sistema; más simple que modificar un PDF; integridad comprobable | WeasyPrint (dependencias de sistema), pypdf para fusionar |
| D-9 | AutoFirma | 501 documentado en esta fase | Memoria: mejor esfuerzo | Integrar ya AutoFirma (depende del equipo del usuario) |
| D-10 | Aprobación de comisiones por dirección | **Fuera de alcance**: la memoria solo pide formulario, PDF y firma | No inventar requisitos | Estado `aprobada` (PENDIENTE DE DECISIÓN si el profesorado lo pide) |
| D-11 | `directiva` y justificantes | No ve expedientes individuales, solo KPIs | Datos de salud (RGPD art. 9), igual que en convivencia | Que directiva lo vea todo |
| D-12 | Elegir participantes de una extraescolar sin ser gestor | `GET /usuarios/directorio` con solo `id`, `name` y `departamento` del personal activo, para cualquier cuenta activa (RF-3b) | RF-3 deja que cualquier docente cree la extraescolar, pero no había forma de conocer los ids de los compañeros | Que solo los gestores elijan participantes (el docente tendría que pedírselo a jefatura) |

## 12. Registro

| Fecha | Cambio |
|---|---|
| 17-12-2026 | Borrador redactado por Adrián (I3-01, parte de ausencias y comisiones) y publicado en `openapi.yaml` y `api-contract.md`. Pendiente de revisión de Aymen. |
| 18-12-2026 | G-1, G-2, G-6, G-7 y G-8 implementados por Adrián en [F3-06](F3-06-enganches-ausencias-kpis.md). `retirar_guardias_de` admite además `excluir_expediente_id` (llamarla antes de marcar `anulada`, con el id del expediente). |
| 18-12-2026 | Revisión de Aymen: spec **aprobada** sin cambios de contrato; D-1…D-11 aceptadas (PD-5 cerrada). Empieza I3-03. |
| 18-12-2026 | Al programar la PWA (I3-07), Aymen añade RF-3b y D-12: `GET /usuarios/directorio` para elegir participantes (cambio de contrato propuesto a Adrián con su PR a la spec, antes del código). |
