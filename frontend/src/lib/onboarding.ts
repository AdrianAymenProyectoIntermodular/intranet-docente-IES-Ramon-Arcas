/**
 * Vídeos cortos sugeridos para la guía de primeros pasos (memoria 5.10).
 * Cada módulo tiene un resumen de lo que enseña su vídeo (guiones completos y forma de regenerarlos en
 * docs/specs/M-16-videos-onboarding.md y videos/). Los vídeos publicados se reproducen dentro de la guía.
 */
export type VideoSugerido = {
  /** Duración orientativa del vídeo. */
  duracion: string
  /** Qué debe enseñar, en una frase. */
  guion: string
  /** Vídeo servido por la propia PWA (`public/videos/`); vacío mientras no exista. */
  url?: string
  /** Portada del vídeo (rótulo con el título del módulo). */
  portada?: string
}

/** Vídeo y portada publicados en `public/videos/` por `videos/scripts/publicar.mjs`. */
const publicado = (id: string) => ({ url: `/videos/${id}.mp4`, portada: `/videos/${id}.jpg` })

export const VIDEOS_MODULO: Record<string, VideoSugerido> = {
  anuncios: {
    duracion: '42 s',
    guion: 'Leer el tablón, distinguir destacados, filtrar por departamento, curso o palabra y, si eres dirección, publicar un anuncio con caducidad.',
    ...publicado('anuncios'),
  },
  notificaciones: {
    duracion: '1 min',
    guion: 'Revisar los avisos que te afectan, ver los no leídos y activar las notificaciones en tu dispositivo.',
  },
  rrss: {
    duracion: '41 s',
    guion: 'Pedir la difusión de una actividad: título, descripción, departamento y fotos; ver cómo le llega al equipo de redes y seguir su estado.',
    ...publicado('rrss'),
  },
  retrasos: {
    duracion: '33 s',
    guion: 'Registrar el retraso de un alumno (fecha, hora y módulo) y consultar su histórico del curso.',
    ...publicado('retrasos'),
  },
  emplazamiento: {
    duracion: '38 s',
    guion: 'Elegir grupo y módulo, crear un diseño de aula con su distribución, sentar al alumnado y guardar varias versiones.',
    ...publicado('emplazamiento'),
  },
  convivencia: {
    duracion: '48 s',
    guion: 'Derivar a un alumno con motivo y trabajo, consultar el cuadrante del día, nombrar sustitutos y pasar lista en el aula.',
    ...publicado('convivencia'),
  },
  horario: {
    duracion: '30 s',
    guion: 'Consultar el horario semanal: clases, guardias y horas de reducción, y lo que te toca hoy.',
    ...publicado('horario'),
  },
  guardias: {
    duracion: '40 s',
    guion: 'Consultar el cuadrante de guardias del día y, si eres jefatura, asignarlas, cambiar quién cubre y marcarlas como cubiertas.',
    ...publicado('guardias'),
  },
  solicitudes: {
    duracion: '46 s',
    guion: 'Abrir una incidencia o una compra, seguir su estado, leer el historial, comentar y filtrar la lista.',
    ...publicado('solicitudes'),
  },
  fem: {
    duracion: '36 s',
    guion: 'Ver el alumnado en prácticas, actualizar sus horas sobre las 500 previstas, filtrar y localizar las empresas en el mapa.',
    ...publicado('fem'),
  },
  direccion: {
    duracion: '40 s',
    guion: 'Leer los indicadores del centro y ajustar el umbral de retrasos que marca una tasa alta.',
    ...publicado('direccion'),
  },
  auditoria: {
    duracion: '30 s',
    guion: 'Filtrar las acciones por tipo, recurso o fechas y ver el detalle de cada cambio.',
    ...publicado('auditoria'),
  },
  usuarios: {
    duracion: '36 s',
    guion: 'Aprobar cuentas pendientes, editar roles y competencias, dar de alta usuarios y filtrar el claustro.',
    ...publicado('usuarios'),
  },
  'horarios-admin': {
    duracion: '33 s',
    guion: 'Crear y editar el horario semanal de un docente y definir las franjas del centro.',
    ...publicado('horarios-admin'),
  },
  privacidad: {
    duracion: '26 s',
    guion: 'Revisar y rectificar tus datos personales y descargar una copia de ellos.',
    ...publicado('privacidad'),
  },
}
