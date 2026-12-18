/**
 * Ausencias y comisiones de servicio (F3-05): etiquetas, pasos de la máquina de estados y reglas
 * que solo deciden qué se MUESTRA. El backend vuelve a comprobarlo todo y sus `detail` se enseñan tal cual.
 */
import type { BadgeTone } from '../components/ui/Badge'
import type { AusenciaTipo, ExpedienteBase, ExpedienteEstado, Franja } from '../services/types'
import { formatFecha, parseApiDate } from './format'
import { MAX_BYTES } from './adjuntos'

export const ESTADO_EXPEDIENTE: Record<ExpedienteEstado, { label: string; tone: BadgeTone }> = {
  registrada: { label: 'Registrada', tone: 'info' },
  pendiente_justificante: { label: 'Falta el justificante', tone: 'aviso' },
  pendiente_firma: { label: 'Pendiente de firma', tone: 'sol' },
  firmada: { label: 'Firmada', tone: 'ok' },
  anulada: { label: 'Anulada', tone: 'neutro' },
}

export const ESTADOS_FILTRO: ExpedienteEstado[] = [
  'registrada',
  'pendiente_justificante',
  'pendiente_firma',
  'firmada',
  'anulada',
]

export const TIPO_AUSENCIA: Record<AusenciaTipo, { label: string; ayuda: string }> = {
  generica: {
    label: 'Genérica',
    ayuda: 'Enfermedad, cita médica u otro motivo: al terminar tendrás que subir el justificante.',
  },
  administrativa: {
    label: 'Administrativa',
    ayuda: 'Asuntos propios u otros permisos sin justificante: se firma directamente.',
  },
  extraescolar: {
    label: 'Extraescolar',
    ayuda: 'Actividad fuera del centro: se registra una ausencia para cada docente que participa.',
  },
}

export const GESTORES = ['jefatura', 'admin']

export function esGestor(roles: readonly string[]): boolean {
  return GESTORES.some((r) => roles.includes(r))
}

/** Pasos de la línea de estados: las genéricas pasan por el justificante; el resto, no (D-2). */
export function pasosExpediente(tipo: AusenciaTipo | null): ExpedienteEstado[] {
  return tipo === 'generica'
    ? ['registrada', 'pendiente_justificante', 'pendiente_firma', 'firmada']
    : ['registrada', 'pendiente_firma', 'firmada']
}

export function fechasTexto(e: Pick<ExpedienteBase, 'fecha_inicio' | 'fecha_fin'>): string {
  return e.fecha_inicio === e.fecha_fin
    ? formatFecha(e.fecha_inicio)
    : `Del ${formatFecha(e.fecha_inicio)} al ${formatFecha(e.fecha_fin)}`
}

/** «Día completo» o las franjas con su hora, ordenadas («08:15–09:10, 09:10–10:05»). */
export function horarioTexto(ids: string[], franjas: Franja[] | null): string {
  if (ids.length === 0) return 'Día completo'
  const porId = new Map((franjas ?? []).map((f) => [f.id, f]))
  return [...ids]
    .sort((a, b) => (porId.get(a)?.inicio ?? a).localeCompare(porId.get(b)?.inicio ?? b))
    .map((id) => {
      const f = porId.get(id)
      return f ? `${f.inicio}–${f.fin}` : id
    })
    .join(', ')
}

/** Fecha y hora con día de la semana («lunes, 11 ene, 10:05»). */
export function momentoTexto(value: string | null | undefined): string {
  const d = parseApiDate(value)
  if (!d) return '—'
  return new Intl.DateTimeFormat('es-ES', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(d)
}

/** El dueño puede anular antes del inicio; los gestores, mientras no sea final (RF-7). */
export function puedeAnular(e: ExpedienteBase, userId: string, roles: readonly string[], ahora = new Date()): boolean {
  if (e.estado === 'firmada' || e.estado === 'anulada') return false
  if (esGestor(roles)) return true
  const inicio = parseApiDate(e.inicio_en)
  return e.docente_id === userId && inicio !== null && ahora < inicio
}

export const FORMATOS_JUSTIFICANTE = {
  accept: 'application/pdf,image/jpeg,image/png',
  exts: ['.pdf', '.jpg', '.jpeg', '.png'],
  texto: 'PDF, JPG o PNG',
}

/** Comprobación previa en el cliente (el backend mira además los bytes reales). */
export function validarJustificante(archivo: File): string | null {
  const nombre = archivo.name.toLowerCase()
  if (!FORMATOS_JUSTIFICANTE.exts.some((e) => nombre.endsWith(e)))
    return `Formato no admitido: el justificante tiene que ser ${FORMATOS_JUSTIFICANTE.texto}.`
  if (archivo.size > MAX_BYTES) return 'El archivo supera los 5 MB.'
  if (archivo.size === 0) return 'El archivo está vacío.'
  return null
}

/**
 * Abre en una pestaña nueva un PDF o una imagen que hay que descargar con el Bearer (un enlace no
 * puede enviarlo). La pestaña se abre en el mismo clic, antes de esperar a la red, para que el
 * bloqueador de ventanas emergentes no la corte; si aun así no se abre, se descarga el archivo.
 */
export async function abrirDescarga(obtener: () => Promise<Blob>, nombre: string): Promise<void> {
  const pestana = window.open('', '_blank')
  try {
    const url = URL.createObjectURL(await obtener())
    if (pestana) {
      pestana.location.href = url
    } else {
      const enlace = document.createElement('a')
      enlace.href = url
      enlace.download = nombre
      enlace.click()
    }
    // La pestaña ya ha leído el blob; se libera al rato.
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch (err) {
    pestana?.close()
    throw err
  }
}

/* Fechas y franjas de un alta (ausencias y comisiones) */

export type ValorFechas = { desde: string; hasta: string; porHoras: boolean; franjas: string[] }

/** Valida en el cliente lo mismo que el formulario muestra; el backend vuelve a comprobarlo (RF-1). */
export function erroresFechas(v: ValorFechas): { fechas?: string; franjas?: string } {
  if (!v.desde || (!v.porHoras && !v.hasta)) return { fechas: 'Indica las fechas.' }
  if (!v.porHoras && v.hasta < v.desde) return { fechas: 'La fecha de fin no puede ser anterior a la de inicio.' }
  if (v.porHoras && v.franjas.length === 0) return { franjas: 'Marca al menos una franja.' }
  return {}
}

/** Petición: con franjas, `fecha_fin` = `fecha_inicio` (por horas es dentro de un día). */
export function fechasPayload(v: ValorFechas): { fecha_inicio: string; fecha_fin: string; franjas: string[] } {
  return { fecha_inicio: v.desde, fecha_fin: v.porHoras ? v.desde : v.hasta, franjas: v.porHoras ? v.franjas : [] }
}
