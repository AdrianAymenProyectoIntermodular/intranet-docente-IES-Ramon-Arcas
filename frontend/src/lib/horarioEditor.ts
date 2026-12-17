/**
 * Lógica pura del editor de horarios (sin React): convierte el horario del servidor en la
 * carga útil del PUT aplicando los cambios locales. No replica reglas de negocio; solo
 * normaliza textos y descarta lo que el contrato no admite (inicio/fin, destino fuera de guardia).
 */
import type {
  BloqueHorario,
  BloqueHorarioIn,
  BloqueTipo,
  DestinoGuardia,
  Franja,
  Horario,
  HorarioPutPayload,
} from '../services/types'
import { DIAS_SEMANA } from './labels'

/** Contenido editable de una celda (día × franja). */
export type BloqueEdit = {
  tipo: BloqueTipo
  asignatura: string
  grupo: string
  aula: string
  destino: DestinoGuardia
}

/** Cambios locales: clave `dia|franja`; `null` = celda vaciada. */
export type Cambios = Record<string, BloqueEdit | null>

export const claveCelda = (dia: string, franja: string) => `${dia}|${franja}`

export function esRecreo(f: Franja | undefined): boolean {
  return f?.tipo === 'recreo'
}

/** Franjas ordenadas por hora de inicio. */
export function franjasOrdenadas(franjas: readonly Franja[]): Franja[] {
  return [...franjas].sort((a, b) => a.inicio.localeCompare(b.inicio))
}

const norm = (v: string | null | undefined) => (v ?? '').trim()

function esTipo(t: string): t is BloqueTipo {
  return t === 'clase' || t === 'guardia' || t === 'reduccion'
}

/** Bloque del servidor → contenido editable de su celda. */
export function aEdicion(b: BloqueHorario): BloqueEdit {
  return {
    tipo: esTipo(b.tipo) ? b.tipo : 'clase',
    asignatura: norm(b.asignatura),
    grupo: norm(b.grupo),
    aula: norm(b.aula),
    destino: b.destino === 'convivencia' ? 'convivencia' : 'ordinaria',
  }
}

/**
 * Franja de un bloque: la indicada o, en bloques antiguos sin `franja`, la que tenga
 * exactamente sus mismas horas. `null` si no se puede asociar.
 */
export function franjaDeBloque(b: BloqueHorario, franjas: readonly Franja[]): string | null {
  if (b.franja) return b.franja
  return franjas.find((f) => f.inicio === b.inicio && f.fin === b.fin)?.id ?? null
}

/** Mapa base `dia|franja` → edición, y bloques que no se pueden asociar a una franja. */
export function mapaBase(
  horario: Horario,
  franjas: readonly Franja[],
): { celdas: Map<string, BloqueEdit>; sinFranja: BloqueHorario[] } {
  const celdas = new Map<string, BloqueEdit>()
  const sinFranja: BloqueHorario[] = []
  for (const d of DIAS_SEMANA) {
    for (const b of horario.dias[d.key] ?? []) {
      const f = franjaDeBloque(b, franjas)
      if (f === null) sinFranja.push(b)
      else celdas.set(claveCelda(d.key, f), aEdicion(b))
    }
  }
  return { celdas, sinFranja }
}

export function iguales(a: BloqueEdit | null | undefined, b: BloqueEdit | null | undefined): boolean {
  if (!a || !b) return !a && !b
  return (
    a.tipo === b.tipo &&
    a.asignatura === b.asignatura &&
    a.grupo === b.grupo &&
    a.aula === b.aula &&
    (a.tipo !== 'guardia' || a.destino === b.destino)
  )
}

/** Celda efectiva: el cambio local si existe; si no, la del servidor. */
export function celdaEfectiva(
  base: Map<string, BloqueEdit>,
  cambios: Cambios,
  clave: string,
): BloqueEdit | null {
  return clave in cambios ? cambios[clave] : (base.get(clave) ?? null)
}

/** Registra un cambio; si deja la celda igual que la del servidor, lo elimina. */
export function aplicarCambio(
  base: Map<string, BloqueEdit>,
  cambios: Cambios,
  clave: string,
  valor: BloqueEdit | null,
): Cambios {
  const { [clave]: _anterior, ...resto } = cambios
  void _anterior
  return iguales(valor, base.get(clave)) ? resto : { ...resto, [clave]: valor }
}

/** Días (claves) con alguna celda modificada. */
export function diasConCambios(cambios: Cambios): string[] {
  const dias = new Set(Object.keys(cambios).map((k) => k.split('|')[0]))
  return DIAS_SEMANA.map((d) => d.key).filter((k) => dias.has(k))
}

function bloqueIn(franja: string, e: BloqueEdit, recreo: boolean): BloqueHorarioIn {
  const out: BloqueHorarioIn = { franja, tipo: e.tipo }
  if (norm(e.asignatura)) out.asignatura = norm(e.asignatura)
  if (norm(e.grupo)) out.grupo = norm(e.grupo)
  if (norm(e.aula)) out.aula = norm(e.aula)
  if (e.tipo === 'guardia' && !recreo) out.destino = e.destino
  return out
}

/**
 * Carga útil del PUT: el horario completo (el servidor lo sustituye) con los cambios aplicados.
 * Los bloques antiguos sin franja asociable no se pueden enviar y quedan fuera.
 */
export function aPayload(
  horario: Horario,
  franjas: readonly Franja[],
  cambios: Cambios,
): HorarioPutPayload {
  const { celdas } = mapaBase(horario, franjas)
  const ordenadas = franjasOrdenadas(franjas)
  const porId = new Map(franjas.map((f) => [f.id, f]))
  const dias: Record<string, BloqueHorarioIn[]> = {}
  for (const d of DIAS_SEMANA) {
    const lista: BloqueHorarioIn[] = []
    const ids = new Set<string>(ordenadas.map((f) => f.id))
    // Franjas ya desaparecidas del centro pero presentes en el horario: se envían tal cual
    // y el servidor decide (no se descartan en silencio).
    for (const k of celdas.keys()) {
      const [dia, f] = k.split('|')
      if (dia === d.key) ids.add(f)
    }
    for (const id of ids) {
      const e = celdaEfectiva(celdas, cambios, claveCelda(d.key, id))
      if (e) lista.push(bloqueIn(id, e, esRecreo(porId.get(id))))
    }
    dias[d.key] = lista
  }
  return { version: horario.version, dias }
}

/**
 * Siguiente id sugerido para una franja nueva: número libre más alto + 1 para lectivas
 * y `R1`, `R2`… para recreos.
 */
export function siguienteIdFranja(franjas: readonly Franja[], tipo: 'lectiva' | 'recreo'): string {
  const usados = new Set(franjas.map((f) => f.id))
  const prefijo = tipo === 'recreo' ? 'R' : ''
  const patron = new RegExp(`^${prefijo}(\\d+)$`)
  let max = 0
  for (const f of franjas) {
    const m = patron.exec(f.id)
    if (m) max = Math.max(max, Number(m[1]))
  }
  let n = max + 1
  while (usados.has(`${prefijo}${n}`)) n++
  return `${prefijo}${n}`
}
