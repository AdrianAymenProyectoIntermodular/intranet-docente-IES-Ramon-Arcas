import { ApiError, apiFetch, query } from './api'
import type {
  Notificacion,
  NotificacionPaginated,
  SuscripcionPush,
  SuscripcionPushPayload,
} from './types'

export function fetchNotificaciones(
  params: { leida?: boolean; page?: number; limit?: number } = {},
): Promise<NotificacionPaginated> {
  return apiFetch<NotificacionPaginated>(`/api/v1/notificaciones${query(params)}`)
}

export function patchNotificacion(id: string, leida: boolean): Promise<Notificacion> {
  return apiFetch<Notificacion>(`/api/v1/notificaciones/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ leida }),
  })
}

export function crearSuscripcion(body: SuscripcionPushPayload): Promise<SuscripcionPush> {
  return apiFetch<SuscripcionPush>('/api/v1/notificaciones/suscripciones', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

/** Borra la suscripción; si ya no existe (404) se considera borrada. */
export async function borrarSuscripcion(id: string): Promise<void> {
  try {
    await apiFetch<void>(`/api/v1/notificaciones/suscripciones/${encodeURIComponent(id)}`, { method: 'DELETE' })
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return
    throw e
  }
}

/** El backend de notificaciones aún no existe (404/405): se trata como «servicio no disponible». */
export function esServicioNoDisponible(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 404 || e.status === 405)
}
