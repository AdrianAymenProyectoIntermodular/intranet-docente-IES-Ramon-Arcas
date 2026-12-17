import type { Franja } from '../../services/types'

export function etiquetaFranja(f: Franja): string {
  return `Franja ${f.id} · ${f.inicio}–${f.fin}`
}

/** Solo las franjas lectivas admiten convivencia (las antiguas sin `tipo` cuentan como lectivas). */
export function soloLectivas(franjas: readonly Franja[]): Franja[] {
  return franjas.filter((f) => (f.tipo ?? 'lectiva') === 'lectiva')
}
