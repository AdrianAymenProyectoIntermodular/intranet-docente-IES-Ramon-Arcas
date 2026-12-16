/** Funciones puras de guardias: días lectivos, agrupación por franja y resúmenes. */
import type { Franja, Guardia } from '../services/types'

/** Sábado → lunes siguiente, domingo → lunes; entre semana, la misma fecha (copia, día local). */
export function fechaLectiva(d: Date): Date {
  const r = new Date(d.getTime())
  const dia = r.getDay()
  if (dia === 6) r.setDate(r.getDate() + 2)
  else if (dia === 0) r.setDate(r.getDate() + 1)
  return r
}

/** Avanza o retrocede un día lectivo, saltando sábados y domingos. */
export function moverDiaLectivo(d: Date, delta: 1 | -1): Date {
  const r = new Date(d.getTime())
  do {
    r.setDate(r.getDate() + delta)
  } while (r.getDay() === 0 || r.getDay() === 6)
  return r
}

export type GrupoFranja = { franja: Franja | null; franjaId: string; guardias: Guardia[] }

/** Agrupa por franja (orden por inicio); las franjas desconocidas van al final con franja: null. */
export function agruparPorFranja(guardias: Guardia[], franjas: Franja[]): GrupoFranja[] {
  const ordenadas = [...franjas].sort((a, b) => a.inicio.localeCompare(b.inicio))
  const conocidas = new Set(ordenadas.map((f) => f.id))
  const grupos: GrupoFranja[] = []
  for (const franja of ordenadas) {
    const delGrupo = guardias.filter((g) => g.franja === franja.id)
    if (delGrupo.length > 0) grupos.push({ franja, franjaId: franja.id, guardias: delGrupo })
  }
  const desconocidas = new Map<string, Guardia[]>()
  for (const g of guardias) {
    if (conocidas.has(g.franja)) continue
    const lista = desconocidas.get(g.franja)
    if (lista) lista.push(g)
    else desconocidas.set(g.franja, [g])
  }
  for (const [franjaId, lista] of desconocidas) grupos.push({ franja: null, franjaId, guardias: lista })
  return grupos
}

export function esMia(g: Guardia, usuarioId: string): boolean {
  return g.cubre_id === usuarioId
}

/** Cuenta las guardias asignadas y las que siguen sin cubrir (las cubiertas no cuentan). */
export function resumenAsignacion(guardias: Guardia[]): { asignadas: number; sinCubrir: number } {
  return {
    asignadas: guardias.filter((g) => g.estado === 'asignada').length,
    sinCubrir: guardias.filter((g) => g.estado === 'pendiente').length,
  }
}
