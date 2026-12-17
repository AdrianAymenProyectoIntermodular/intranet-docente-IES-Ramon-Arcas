import { apiFetch } from './api'
import type { GoogleCalendarAutorizacion, GoogleCalendarEstado } from './types'

const BASE = '/api/v1/integraciones/google-calendar'

export function fetchEstadoGoogleCalendar(): Promise<GoogleCalendarEstado> {
  return apiFetch<GoogleCalendarEstado>(BASE)
}

export function iniciarAutorizacionGoogleCalendar(version_informacion: string): Promise<GoogleCalendarAutorizacion> {
  return apiFetch<GoogleCalendarAutorizacion>(`${BASE}/autorizacion`, {
    method: 'POST',
    body: JSON.stringify({ informacion_aceptada: true, version_informacion }),
  })
}

export function conectarGoogleCalendar(code: string, state: string): Promise<GoogleCalendarEstado> {
  return apiFetch<GoogleCalendarEstado>(BASE, {
    method: 'POST',
    body: JSON.stringify({ code, state }),
  })
}

export function desconectarGoogleCalendar(): Promise<void> {
  return apiFetch<void>(BASE, { method: 'DELETE' })
}
