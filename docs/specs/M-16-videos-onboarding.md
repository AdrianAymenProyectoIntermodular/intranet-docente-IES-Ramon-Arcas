# M-16 — Vídeos de la guía de primeros pasos

| Campo | Valor |
|---|---|
| Tarea | M-16 |
| Responsable | Adrián |
| Estado de la spec | Aprobada e implementada (18-12-2026) |
| Depende de | Guía de primeros pasos (`/bienvenida`, `frontend/src/lib/onboarding.ts`) · I4-01 (Aymen) solo para el vídeo de Notificaciones |
| Requisitos de origen | Memoria §5.10 (onboarding con vídeos cortos por módulo) |

## 1. Problema

La guía de primeros pasos lista un vídeo por módulo, pero todos aparecen como «próximamente»: no hay vídeos grabados y tres módulos disponibles (Notificaciones, Aula de convivencia, Horarios de administración) ni siquiera tienen guion.

## 2. Objetivo

Un vídeo corto (≤ 1 min) por módulo disponible que enseñe su uso real, con locución masculina natural en castellano, subtítulos y un montaje cuidado, enlazado desde la guía.

## 3. Requisitos

### Funcionales

- **RF-1** Un vídeo por módulo disponible en la navegación (salvo Inicio y Primeros pasos): 15 guiones; 14 vídeos ahora y Notificaciones cuando exista su backend (§5).
- **RF-2** Cada vídeo graba la intranet real (no maquetas) sobre datos ficticios de `seed_demo`.
- **RF-3** Locución en castellano, voz masculina de ElevenLabs (voz prediseñada **Liam**, modelo `eleven_v4`, `language_code=es`), elegida por Adrián el 18-12-2026 entre cuatro muestras.
- **RF-4** Subtítulos sincronizados palabra a palabra (marcas de tiempo de ElevenLabs), cursor visible, zoom a la zona de cada acción, cabecera con el título del módulo y cierre con la marca del centro.
- **RF-5** Los vídeos se ven **dentro de la intranet**, sin abrir otra pestaña (decisión de Adrián, 18-12-2026): se sirven desde la PWA (`frontend/public/videos/<id>.mp4`, con portada `<id>.jpg`) y la guía los reproduce en un diálogo (`Modal` con `<video controls>`). `VIDEOS_MODULO[id]` lleva `url` y `portada`; sus `guion` resumen lo que enseña cada vídeo.

### No funcionales

- **RNF-1 Presupuesto:** plan gratuito de ElevenLabs (10.000 caracteres/mes). Guiones de ~260–540 caracteres (≈ 5.700 en total); la voz se cachea por escena (huella de texto, voz y ajustes) y no se regenera si el texto no cambia.
- **RNF-2 Aislamiento:** la grabación usa un backend aparte (contenedor `intranet-videos-backend`, puerto 8001, BD `intranet_videos`) y un frontend en el puerto 5174. Nunca toca la BD de desarrollo.
- **RNF-3 Secretos:** `ELEVENLABS_API_KEY` vive en el `.env` de la raíz (ignorado por Git); nunca en código ni en el navegador.
- **RNF-4 Licencia de la voz:** el plan gratuito exige citar a ElevenLabs: el cierre de cada vídeo dice «Voz generada con ElevenLabs» y «Datos de demostración ficticios».
- **RNF-6 Peso:** los 14 MP4 (H.264 CRF 23) suman ~77 MB en el repositorio; se acepta a cambio de no depender de YouTube. El service worker no los cachea (solo `/assets/`, `/icons/` y el manifiesto), así que se descargan bajo demanda y no inflan la instalación de la PWA.
- **RNF-5 Reproducible:** `npm run voz`, `npm run grabar` y `npm run render` regeneran cualquier vídeo.

## 4. Contrato

- Front: `VIDEOS_MODULO` (`frontend/src/lib/onboarding.ts`) pasa a `{ duracion, guion, url?, portada? }`; se añaden las entradas `convivencia`, `horarios-admin` y `notificaciones`, y se ajustan `duracion` y `guion` a los vídeos reales.
- Sin cambios de API ni de BD.
- La sesión de grabación no pasa por Google: crea un refresh opaco en Redis igual que `auth_service.store_refresh` (solo en el entorno local de vídeos).

## 5. Casos límite

- **Notificaciones:** la bandeja muestra «no disponible» hasta I4-01 (Aymen). Guion escrito; voz y vídeo **BLOQUEADOS** hasta entonces (`bloqueado: true` en `guiones.mjs`).
- **Guardias:** el módulo de ausencias es de Aymen; el vídeo inserta ausencias ficticias de hoy en `intranet_videos` (contrato de `ausencias_consulta.py`) y añade dos docentes de guardia en la franja 4 para que «Cambiar quién la cubre» tenga a quién elegir.
- **Convivencia:** la pestaña «Aula» solo funciona durante una franja lectiva; se graba en horario lectivo (el script falla con un mensaje claro si no).
- **Auditoría:** tras reiniciar la BD el registro está vacío; se insertan cinco acciones ficticias.
- **Fechas:** las grabaciones muestran la fecha del día en que se graban.

## 6. Diseño técnico

Carpeta `videos/` (paquete Node independiente, fuera del build de la PWA):

| Archivo | Función |
|---|---|
| `guiones.mjs` | Fuente de verdad: por vídeo, `id`, `titulo`, `ruta`, `preparar` (JS para `intranet_videos`) y escenas `{ texto, accion }` |
| `scripts/voz.mjs` | ElevenLabs `convertWithTimestamps` por escena con `previous_text`/`next_text`; guarda `public/voz/<id>/eN.mp3` y `voz.json` (duración y palabras). `--coste` muestra el gasto sin generar |
| `scripts/grabar.mjs` | Reinicia `intranet_videos` con `seed_demo`, abre sesión, graba con el screencast de Chromium a 1920×1080 (`zoom: 1.5` en `<html>` para ver la interfaz como en 1280×720) y registra clics, movimientos y focos. Cada escena dura lo que su locución |
| `scripts/render.mjs` | Remotion → `out/<id>.mp4` (H.264, 30 fps) |
| `scripts/publicar.mjs` | Copia los MP4 a `frontend/public/videos/` y extrae su portada (rótulo de entrada a los 1,8 s) |
| `src/Reel.tsx` | Intro (sol + título), pantalla con cámara suavizada, cursor y pulsaciones, subtítulos estilo reel, cierre con atribución |
| `scripts/sesion.mjs`, `servir.mjs`, `elevenlabs.mjs` | Sesión de grabación, frontend en 5174 y cliente de ElevenLabs |

Se versionan los guiones, scripts, plantilla y la voz generada (`public/voz/`, para no volver a gastar caracteres). No se versionan grabaciones ni renders (`.gitignore`).

## 7. Guiones

Texto exacto de la locución, escena a escena (fuente: `videos/guiones.mjs`).

### Tablón de anuncios (`anuncios`, 477 caracteres)

1. Todo lo que el centro tiene que contarte está en el tablón de anuncios.
2. Los destacados se quedan arriba, y con estas pestañas separas los avisos generales de los de tu departamento.
3. ¿Buscas algo concreto? Filtra por curso o escribe una palabra, por ejemplo, claustro.
4. Si eres del equipo directivo, pulsa Publicar anuncio: título, texto, a quién va dirigido y, si quieres, hasta qué día se verá.
5. Al caducar, el anuncio desaparece solo. Así el tablón nunca se llena de avisos viejos.

### Publicaciones en redes (`rrss`, 440 caracteres)

1. ¿Habéis hecho una actividad que merece salir en las redes del centro? Pídelo desde Publicaciones.
2. Pulsa Nueva publicación y cuenta qué se hizo, con quién y cuándo. Elige tu departamento y adjunta las fotos.
3. Debajo ves cómo le llegará al equipo de redes. Con tu texto se genera un borrador que ellos revisan antes de publicar: nada sale de forma automática.
4. Después, sigue el estado de tu petición en la lista: pendiente, en curso o finalizada.

### Retrasos (`retrasos`, 353 caracteres)

1. Registrar un retraso te lleva diez segundos.
2. Busca al alumno por su nombre, o filtra por grupo, y selecciónalo.
3. La fecha y la hora ya vienen puestas. Solo falta el módulo, y tu horario te sugiere los tuyos.
4. Pulsa Registrar retraso y listo, queda guardado.
5. Al lado tienes el histórico del alumno en este curso, para ver de un vistazo si llega tarde a menudo.

### Emplazamiento en el aula (`emplazamiento`, 443 caracteres)

1. ¿Cómo se sienta tu alumnado? Diséñalo en Emplazamiento en el aula.
2. Elige el grupo y el módulo. Si das clase a ese grupo, tu horario te lo sugiere.
3. Crea un diseño nuevo y escoge la forma del aula: filas, parejas, grupos de trabajo o en U.
4. Después pulsa un pupitre para sentar a un alumno, o repártelos al azar, y guarda el diseño.
5. Puedes guardar varias distribuciones de la misma clase, por ejemplo, una para exámenes y otra para trabajar en grupo.

### Aula de convivencia (`convivencia`, 535 caracteres)

1. El aula de convivencia se organiza entera desde aquí.
2. Jefatura deriva a un alumno con Nueva derivación: elige al alumno, los días y las franjas, el motivo y el trabajo que tiene que hacer.
3. El motivo solo lo ve jefatura. El profesor del aula ve únicamente el nombre, el grupo y la tarea.
4. En Hoy en el aula tienes el cuadrante del día: quién está de guardia en cada franja y qué alumnos van.
5. Y si falta el profesor de guardia, en Sustituciones nombras a otro para esa franja.
6. Durante su hora, el responsable abre la pestaña Aula y pasa lista.

### Mi horario (`horario`, 316 caracteres)

1. Tu semana, de un vistazo: esto es Mi horario.
2. Cada bloque es una hora: tus clases con el grupo y el aula, las guardias y las horas de reducción.
3. Arriba tienes el resumen: cuántas clases, guardias y reducciones haces a la semana.
4. Y el día de hoy aparece marcado. En Inicio verás siempre lo que te toca hoy, sin buscarlo.

### Guardias (`guardias`, 474 caracteres)

1. Cuando falta un compañero, sus clases se convierten en guardias. Las ves todas en Guardias.
2. Jefatura pulsa Asignar guardias del día. La intranet elige, entre quien está de guardia en esa hora, a quien menos guardias ha hecho en ese hueco. Si hay empate, lo sortea.
3. Si el asignado no puede, jefatura cambia quién la cubre.
4. Y al terminar, se marca como cubierta y se suma al contador del profesor.
5. Con los botones de arriba cambias de día para ver el cuadrante de cualquier fecha.

### Solicitudes (`solicitudes`, 468 caracteres)

1. Una avería en el aula, material para tu departamento o cualquier otra petición: todo va por Solicitudes.
2. Pulsa Nueva solicitud y elige el tipo. Por ejemplo, una incidencia: indica el aula, el equipo y qué le pasa. Puedes adjuntar una foto.
3. La solicitud llega a su responsable, y tú sigues su estado: pendiente, en curso, resuelta y finalizada.
4. Abre cualquiera para ver su historial y escribir comentarios.
5. Usa los filtros para ver solo un tipo, un estado o solo las tuyas.

### Formación en Empresas (`fem`, 390 caracteres)

1. En Formación en Empresas sigues a tu alumnado en prácticas.
2. Arriba tienes el resumen: cuántos están en prácticas, cuántas empresas colaboran y el avance medio.
3. Cada alumno muestra sus horas sobre las quinientas previstas. Para actualizarlas, pulsa Horas, escribe el total y guarda.
4. Filtra por estado o busca por alumno o empresa.
5. Y en la pestaña Mapa localizas todas las empresas colaboradoras.

### Indicadores del centro (`direccion`, 467 caracteres)

1. Indicadores del centro reúne los datos clave para el equipo directivo.
2. Solicitudes abiertas, docentes activos y alumnado en prácticas, siempre con datos reales.
3. Debajo ves cómo van las solicitudes por tipo, las publicaciones en redes y las horas de Formación en Empresas.
4. En retrasos tienes los datos por grupo y por módulo, y el alumnado que supera el umbral. Ese umbral lo ajustas tú: cambia el número y guarda.
5. También verás cómo se está usando el aula de convivencia.

### Auditoría (`auditoria`, 303 caracteres)

1. Auditoría registra las acciones importantes: quién hizo qué y cuándo.
2. Filtra por tipo de acción, por recurso o por fechas para encontrar lo que buscas.
3. Cada fila muestra la fecha, el usuario y la acción. Pulsa Ver para el detalle del cambio.
4. Es solo de lectura: nadie puede modificar ni borrar el registro.

### Usuarios y roles (`usuarios`, 398 caracteres)

1. Desde Usuarios y roles gestionas quién entra en la intranet.
2. Cuando un profesor accede por primera vez, su cuenta queda pendiente. Revísala y pulsa Aprobar.
3. Con Editar le asignas departamento, roles y competencias, como responsable de incidencias o de compras.
4. Si alguien aún no ha entrado, dalo de alta con su correo del centro.
5. Y con los filtros localizas a cualquiera por estado, rol o departamento.

### Horarios del profesorado (`horarios-admin`, 335 caracteres)

1. La administración crea el horario de cada docente desde Horarios.
2. Elige un docente y verás su semana. Pulsa una hora para poner una clase, una guardia o una reducción, con su grupo y su aula.
3. Los cambios no se aplican hasta que pulsas Guardar.
4. En Franjas del centro defines las horas de clase y los recreos, comunes para todo el claustro.

### Privacidad y datos (`privacidad`, 264 caracteres)

1. Tus datos personales están en Mi perfil.
2. Revisa tu nombre, tu DNI y tu teléfono: se usan para rellenar los documentos que generes. Si algo no está bien, corrígelo y guarda.
3. En Privacidad y datos puedes descargar una copia de toda tu información en cualquier momento.

### Notificaciones (`notificaciones`, 299 caracteres, BLOQUEADO)

1. En Notificaciones tienes los avisos que te afectan: anuncios destacados, guardias, cambios de horario y solicitudes.
2. Las no leídas aparecen primero, y el contador del menú te dice cuántas te quedan.
3. Activa los avisos en este dispositivo desde Mi perfil y te llegarán aunque tengas la intranet cerrada.

## 8. Pruebas (criterios de aceptación)

1. `node scripts/voz.mjs --coste` suma ≤ 10.000 caracteres y el saldo del mes lo cubre.
2. `node scripts/grabar.mjs todos` termina sin errores para los 14 guiones no bloqueados.
3. `node scripts/render.mjs todos` produce 14 MP4 de 1920×1080 con audio, de ≤ 60 s cada uno.
4. Revisión visual de cada vídeo: la acción que se ve coincide con lo que dice la voz, los subtítulos van sincronizados y no aparecen datos reales.
5. En `/bienvenida`, «Ver vídeo» abre un diálogo que reproduce el vídeo sin salir de la página; Escape o cerrar lo detiene. `npm run lint` y `npm run build` del frontend en verde.
