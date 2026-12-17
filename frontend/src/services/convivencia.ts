/** Servicios del aula de convivencia: una función por operationId del contrato (tag Convivencia). */
import { apiFetch, query } from './api'
import type {
  AlumnoAula,
  AulaActual,
  Derivacion,
  DerivacionCreatePayload,
  DerivacionDetalle,
  DerivacionPatchPayload,
  DerivacionVigencia,
  FranjaConvivencia,
  MiFranjaConvivencia,
  Sustitucion,
} from './types'

const BASE = '/api/v1/convivencia'

export function listDerivaciones(
  params: { vigencia?: DerivacionVigencia; alumno_id?: string } = {},
): Promise<Derivacion[]> {
  return apiFetch<Derivacion[]>(`${BASE}/derivaciones${query(params)}`)
}

export function createDerivacion(payload: DerivacionCreatePayload): Promise<Derivacion> {
  return apiFetch<Derivacion>(`${BASE}/derivaciones`, { method: 'POST', body: JSON.stringify(payload) })
}

export function getDerivacion(id: string): Promise<DerivacionDetalle> {
  return apiFetch<DerivacionDetalle>(`${BASE}/derivaciones/${encodeURIComponent(id)}`)
}

export function patchDerivacion(id: string, payload: DerivacionPatchPayload): Promise<Derivacion> {
  return apiFetch<Derivacion>(`${BASE}/derivaciones/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function anularDerivacion(id: string, motivo_anulacion: string): Promise<Derivacion> {
  return apiFetch<Derivacion>(`${BASE}/derivaciones/${encodeURIComponent(id)}/anulacion`, {
    method: 'POST',
    body: JSON.stringify({ motivo_anulacion }),
  })
}

/** `fecha` en YYYY-MM-DD; sin ella, el servidor usa hoy. */
export function listSustituciones(fecha?: string): Promise<Sustitucion[]> {
  return apiFetch<Sustitucion[]>(`${BASE}/sustituciones${query({ fecha })}`)
}

export function putSustitucion(fecha: string, franja: string, usuario_id: string): Promise<Sustitucion> {
  return apiFetch<Sustitucion>(`${BASE}/sustituciones/${fecha}/${encodeURIComponent(franja)}`, {
    method: 'PUT',
    body: JSON.stringify({ usuario_id }),
  })
}

export function deleteSustitucion(fecha: string, franja: string): Promise<void> {
  return apiFetch<void>(`${BASE}/sustituciones/${fecha}/${encodeURIComponent(franja)}`, { method: 'DELETE' })
}

export function getCuadranteConvivencia(fecha?: string): Promise<FranjaConvivencia[]> {
  return apiFetch<FranjaConvivencia[]>(`${BASE}/cuadrante${query({ fecha })}`)
}

/** Vista del docente (Tarea 8): franja y alumnos de ahora; 403 si no tiene acceso. */
export function getAulaConvivencia(): Promise<AulaActual> {
  return apiFetch<AulaActual>(`${BASE}/aula`)
}

export function putAsistenciaConvivencia(derivacionId: string, asistio: boolean): Promise<AlumnoAula> {
  return apiFetch<AlumnoAula>(`${BASE}/aula/asistencias/${encodeURIComponent(derivacionId)}`, {
    method: 'PUT',
    body: JSON.stringify({ asistio }),
  })
}

export function listMisFranjasConvivencia(): Promise<MiFranjaConvivencia[]> {
  return apiFetch<MiFranjaConvivencia[]>(`${BASE}/aula/mis-franjas`)
}
