import type { BloqueHorario, Franja, Horario } from '../services/types'
import { minutos } from './format'
import { DIAS_SEMANA } from './labels'

export function bloquesDelDia(horario: Horario | null, dia: string | null): BloqueHorario[] {
  if (!horario || !dia) return []
  return [...(horario.dias[dia] ?? [])].sort((a, b) => minutos(a.inicio) - minutos(b.inicio))
}

/** Rango horario común de la semana (para alinear la rejilla), con márgenes de 15 min. */
export function rangoSemana(horario: Horario | null): { inicio: number; fin: number } {
  let ini = Infinity
  let fin = -Infinity
  for (const d of DIAS_SEMANA) {
    for (const b of horario?.dias[d.key] ?? []) {
      ini = Math.min(ini, minutos(b.inicio))
      fin = Math.max(fin, minutos(b.fin))
    }
  }
  if (!Number.isFinite(ini)) return { inicio: 8 * 60, fin: 14 * 60 + 30 }
  return { inicio: Math.floor(ini / 15) * 15, fin: Math.ceil(fin / 15) * 15 }
}

/** Siguiente día lectivo con bloques a partir de mañana. */
export function siguienteDiaConClase(
  horario: Horario | null,
  desde = new Date(),
): { fecha: Date; dia: string; bloques: BloqueHorario[] } | null {
  const claves = [null, 'lunes', 'martes', 'miercoles', 'jueves', 'viernes', null]
  for (let i = 1; i <= 7; i++) {
    const f = new Date(desde)
    f.setDate(f.getDate() + i)
    const dia = claves[f.getDay()]
    const bloques = bloquesDelDia(horario, dia)
    if (dia && bloques.length) return { fecha: f, dia, bloques }
  }
  return null
}

export function resumenSemana(horario: Horario | null) {
  let clases = 0
  let guardias = 0
  let reducciones = 0
  for (const d of DIAS_SEMANA) {
    for (const b of horario?.dias[d.key] ?? []) {
      if (b.tipo === 'clase') clases++
      else if (b.tipo === 'guardia') guardias++
      else if (b.tipo === 'reduccion') reducciones++
    }
  }
  return { clases, guardias, reducciones }
}

export function describirBloque(b: BloqueHorario): string {
  if (b.tipo === 'recreo') return 'Recreo'
  if (b.tipo === 'guardia') return b.destino === 'convivencia' ? 'Guardia · Aula de convivencia' : 'Guardia'
  if (b.tipo === 'reduccion') return b.asignatura ? `Reducción: ${b.asignatura}` : 'Reducción horaria'
  return b.asignatura ?? 'Clase'
}

/** Franjas de recreo (las que no son `recreo` son lectivas, también las guardadas sin tipo). */
export function esFranjaRecreo(f: Franja | undefined): boolean {
  return f?.tipo === 'recreo'
}

/**
 * Añade a los bloques del día los recreos del centro que quedan dentro de la jornada y no
 * tienen ya un bloque propio (p. ej. una guardia de recreo), como bloques de tipo `recreo`.
 */
export function conRecreos(bloques: BloqueHorario[], franjas: readonly Franja[]): BloqueHorario[] {
  if (bloques.length === 0) return bloques
  const ini = Math.min(...bloques.map((b) => minutos(b.inicio)))
  const fin = Math.max(...bloques.map((b) => minutos(b.fin)))
  const conBloque = new Set(bloques.map((b) => b.franja).filter(Boolean))
  const extra: BloqueHorario[] = franjas
    .filter(
      (f) =>
        esFranjaRecreo(f) &&
        !conBloque.has(f.id) &&
        minutos(f.inicio) >= ini &&
        minutos(f.fin) <= fin &&
        !bloques.some((b) => minutos(b.inicio) < minutos(f.fin) && minutos(b.fin) > minutos(f.inicio)),
    )
    .map((f) => ({ inicio: f.inicio, fin: f.fin, tipo: 'recreo', franja: f.id }))
  return [...bloques, ...extra].sort((a, b) => minutos(a.inicio) - minutos(b.inicio))
}
