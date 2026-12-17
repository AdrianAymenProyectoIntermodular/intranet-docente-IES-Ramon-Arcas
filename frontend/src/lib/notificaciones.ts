import type { Notificacion } from '../services/types'

/** Ruta de destino de una notificación (F4-01 §5.2); `null` = sin navegación. */
const DESTINOS: Record<string, string> = {
  anuncio: '/anuncios',
  guardia: '/guardias',
  horario: '/horario',
  ticket: '/solicitudes',
}

export function rutaDeNotificacion(n: Pick<Notificacion, 'recurso_tipo'>): string | null {
  if (!n.recurso_tipo) return null
  return Object.hasOwn(DESTINOS, n.recurso_tipo) ? DESTINOS[n.recurso_tipo] : null
}

/** Texto del contador de no leídas: '' si 0, '99+' si supera 99. */
export function textoContador(n: number): string {
  if (!(n > 0)) return ''
  return n > 99 ? '99+' : String(Math.floor(n))
}
