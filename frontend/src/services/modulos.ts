/** Servicios de los módulos de negocio (anuncios, tickets, FEM, dashboard, auditoría, retrasos). */
import { apiBlob, apiFetch, apiUpload, query } from './api'
import type {
  AdjuntoMeta,
  Alumno,
  Anuncio,
  AnuncioCreatePayload,
  Ausencia,
  AusenciaCreatePayload,
  AusenciaTipo,
  Comision,
  ComisionCreatePayload,
  Comentario,
  DashboardAusencias,
  DashboardComisiones,
  DashboardConvivencia,
  DashboardFem,
  DashboardKpis,
  DashboardRrss,
  DashboardRetrasos,
  DocenteDisponible,
  ConfiguracionDashboard,
  Emplazamiento,
  EmplazamientoPayload,
  ExpedienteFiltros,
  FemAlumno,
  FemEstado,
  FirmaPayload,
  FemEmpresa,
  FemEmpresaPayload,
  Franja,
  Guardia,
  GuardiaPatchPayload,
  Paginated,
  RegistroAuditoria,
  Retraso,
  RetrasoCreatePayload,
  Ticket,
  TicketCreatePayload,
  TicketEstado,
  TicketPatchPayload,
  TicketTipo,
} from './types'

/* Anuncios */
export function listAnuncios(departamento?: string): Promise<Anuncio[]> {
  return apiFetch<Anuncio[]>(`/api/v1/anuncios${query({ departamento })}`)
}

export function createAnuncio(payload: AnuncioCreatePayload): Promise<Anuncio> {
  return apiFetch<Anuncio>('/api/v1/anuncios', { method: 'POST', body: JSON.stringify(payload) })
}

export function fijarAnuncio(id: string, fijado: boolean): Promise<Anuncio> {
  return apiFetch<Anuncio>(`/api/v1/anuncios/${id}/fijar`, {
    method: 'PATCH',
    body: JSON.stringify({ fijado }),
  })
}

/* Tickets */
export function listTickets(params: { tipo?: TicketTipo; estado?: TicketEstado } = {}): Promise<Ticket[]> {
  return apiFetch<Ticket[]>(`/api/v1/tickets${query(params)}`)
}

export function createTicket(payload: TicketCreatePayload): Promise<Ticket> {
  return apiFetch<Ticket>('/api/v1/tickets', { method: 'POST', body: JSON.stringify(payload) })
}

export function patchTicket(id: string, payload: TicketPatchPayload): Promise<Ticket> {
  return apiFetch<Ticket>(`/api/v1/tickets/${id}`, { method: 'PATCH', body: JSON.stringify(payload) })
}

export function listComentarios(ticketId: string): Promise<Comentario[]> {
  return apiFetch<Comentario[]>(`/api/v1/tickets/${ticketId}/comentarios`)
}

export function createComentario(ticketId: string, cuerpo: string): Promise<Comentario> {
  return apiFetch<Comentario>(`/api/v1/tickets/${ticketId}/comentarios`, {
    method: 'POST',
    body: JSON.stringify({ cuerpo }),
  })
}

export function regenerarBorrador(ticketId: string): Promise<Ticket> {
  return apiFetch<Ticket>(`/api/v1/tickets/${ticketId}/borrador`, { method: 'POST' })
}

/* Adjuntos de tickets */
export function subirAdjunto(ticketId: string, archivo: File): Promise<AdjuntoMeta> {
  return apiUpload<AdjuntoMeta>(`/api/v1/tickets/${ticketId}/adjuntos`, 'archivo', archivo)
}

export function descargarAdjunto(ticketId: string, adjuntoId: string): Promise<Blob> {
  return apiBlob(`/api/v1/tickets/${ticketId}/adjuntos/${adjuntoId}`)
}

export function borrarAdjunto(ticketId: string, adjuntoId: string): Promise<void> {
  return apiFetch<void>(`/api/v1/tickets/${ticketId}/adjuntos/${adjuntoId}`, { method: 'DELETE' })
}

/* FEM */
export function listFemAlumnos(estado?: FemEstado): Promise<FemAlumno[]> {
  return apiFetch<FemAlumno[]>(`/api/v1/fem/alumnos${query({ estado })}`)
}

export function patchFemHoras(id: string, horas_cursadas: number): Promise<FemAlumno> {
  return apiFetch<FemAlumno>(`/api/v1/fem/alumnos/${id}/horas`, {
    method: 'PATCH',
    body: JSON.stringify({ horas_cursadas }),
  })
}

/* Dashboard */
export function fetchKpis(): Promise<DashboardKpis> {
  return apiFetch<DashboardKpis>('/api/v1/dashboard/kpis')
}

export function fetchDashboardFem(): Promise<DashboardFem> {
  return apiFetch<DashboardFem>('/api/v1/dashboard/fem')
}

export function fetchDashboardRrss(): Promise<DashboardRrss> {
  return apiFetch<DashboardRrss>('/api/v1/dashboard/rrss')
}

export function fetchDashboardRetrasos(): Promise<DashboardRetrasos> {
  return apiFetch<DashboardRetrasos>('/api/v1/dashboard/retrasos')
}

export function getDashboardAusencias(curso_escolar?: string): Promise<DashboardAusencias> {
  return apiFetch<DashboardAusencias>(`/api/v1/dashboard/ausencias${query({ curso_escolar })}`)
}

export function getDashboardComisiones(curso_escolar?: string): Promise<DashboardComisiones> {
  return apiFetch<DashboardComisiones>(`/api/v1/dashboard/comisiones${query({ curso_escolar })}`)
}

export function getDashboardConvivencia(curso_escolar?: string): Promise<DashboardConvivencia> {
  return apiFetch<DashboardConvivencia>(`/api/v1/dashboard/convivencia${query({ curso_escolar })}`)
}

export function fetchConfiguracionDashboard(): Promise<ConfiguracionDashboard> {
  return apiFetch<ConfiguracionDashboard>('/api/v1/dashboard/configuracion')
}

export function putConfiguracionDashboard(umbral_retrasos: number): Promise<ConfiguracionDashboard> {
  return apiFetch<ConfiguracionDashboard>('/api/v1/dashboard/configuracion', {
    method: 'PUT',
    body: JSON.stringify({ umbral_retrasos }),
  })
}

/* Auditoría */
export function listAuditoria(params: {
  page?: number
  limit?: number
  usuario_id?: string
  accion?: string
  recurso_tipo?: string
  desde?: string
  hasta?: string
}): Promise<Paginated<RegistroAuditoria>> {
  return apiFetch<Paginated<RegistroAuditoria>>(`/api/v1/auditoria${query(params)}`)
}

/* Alumnado y retrasos */
export function listAlumnos(params: { grupo?: string; q?: string } = {}): Promise<Alumno[]> {
  return apiFetch<Alumno[]>(`/api/v1/alumnos${query(params)}`)
}

export function createRetraso(payload: RetrasoCreatePayload): Promise<Retraso> {
  return apiFetch<Retraso>('/api/v1/retrasos', { method: 'POST', body: JSON.stringify(payload) })
}

export function listRetrasosAlumno(
  alumnoId: string,
  params: { curso_escolar?: string; page?: number; limit?: number } = {},
): Promise<Paginated<Retraso>> {
  return apiFetch<Paginated<Retraso>>(`/api/v1/alumnos/${alumnoId}/retrasos${query(params)}`)
}

/* Emplazamiento en el aula */
export function listEmplazamientos(params: { grupo?: string; modulo?: string }): Promise<Emplazamiento[]> {
  return apiFetch<Emplazamiento[]>(`/api/v1/emplazamientos${query(params)}`)
}

export function createEmplazamiento(payload: EmplazamientoPayload): Promise<Emplazamiento> {
  return apiFetch<Emplazamiento>('/api/v1/emplazamientos', { method: 'POST', body: JSON.stringify(payload) })
}

export function updateEmplazamiento(id: string, payload: EmplazamientoPayload): Promise<Emplazamiento> {
  return apiFetch<Emplazamiento>(`/api/v1/emplazamientos/${id}`, { method: 'PUT', body: JSON.stringify(payload) })
}

export function deleteEmplazamiento(id: string): Promise<void> {
  return apiFetch<void>(`/api/v1/emplazamientos/${id}`, { method: 'DELETE' })
}

/* Empresas FEM */
export function listFemEmpresas(params: { municipio?: string; ciclo?: string; activa?: boolean } = {}): Promise<FemEmpresa[]> {
  return apiFetch<FemEmpresa[]>(`/api/v1/fem/empresas${query(params)}`)
}

export function createFemEmpresa(payload: FemEmpresaPayload): Promise<FemEmpresa> {
  return apiFetch<FemEmpresa>('/api/v1/fem/empresas', { method: 'POST', body: JSON.stringify(payload) })
}

export function patchFemEmpresa(id: string, payload: Partial<FemEmpresaPayload>): Promise<FemEmpresa> {
  return apiFetch<FemEmpresa>(`/api/v1/fem/empresas/${id}`, { method: 'PATCH', body: JSON.stringify(payload) })
}

export function geocodificarFemEmpresa(id: string): Promise<FemEmpresa> {
  return apiFetch<FemEmpresa>(`/api/v1/fem/empresas/${id}/geocodificar`, { method: 'POST' })
}

/* Guardias (la fecha llega ya como YYYY-MM-DD local) */
export function listFranjas(): Promise<Franja[]> {
  return apiFetch<Franja[]>('/api/v1/franjas')
}

export function putFranjas(franjas: Franja[]): Promise<Franja[]> {
  return apiFetch<Franja[]>('/api/v1/franjas', { method: 'PUT', body: JSON.stringify({ franjas }) })
}

export function listGuardias(fecha: string, franja?: string): Promise<Guardia[]> {
  return apiFetch<Guardia[]>(`/api/v1/guardias${query({ fecha, franja })}`)
}

export function asignarGuardias(fecha: string, franja?: string): Promise<Guardia[]> {
  return apiFetch<Guardia[]>('/api/v1/guardias/asignar', {
    method: 'POST',
    body: JSON.stringify(franja ? { fecha, franja } : { fecha }),
  })
}

export function patchGuardia(id: string, payload: GuardiaPatchPayload): Promise<Guardia> {
  return apiFetch<Guardia>(`/api/v1/guardias/${id}`, { method: 'PATCH', body: JSON.stringify(payload) })
}

export function listDisponiblesGuardia(id: string): Promise<DocenteDisponible[]> {
  return apiFetch<DocenteDisponible[]>(`/api/v1/guardias/${id}/disponibles`)
}


/* Fase 3 (Aymen): ausencias (F3-05) */

export function listAusencias(
  params: ExpedienteFiltros & { tipo?: AusenciaTipo | ''; actividad_id?: string } = {},
): Promise<Paginated<Ausencia>> {
  return apiFetch<Paginated<Ausencia>>(`/api/v1/ausencias${query(params)}`)
}

export function getAusencia(id: string): Promise<Ausencia> {
  return apiFetch<Ausencia>(`/api/v1/ausencias/${id}`)
}

export function createAusencia(payload: AusenciaCreatePayload): Promise<Ausencia> {
  return apiFetch<Ausencia>('/api/v1/ausencias', { method: 'POST', body: JSON.stringify(payload) })
}

export function anularAusencia(id: string, motivo?: string, actividad = false): Promise<Ausencia> {
  return apiFetch<Ausencia>(`/api/v1/ausencias/${id}/anulacion${query({ actividad: actividad || undefined })}`, {
    method: 'POST',
    body: JSON.stringify(motivo ? { motivo } : {}),
  })
}

export function subirJustificante(id: string, archivo: File, motivo?: string): Promise<Ausencia> {
  return apiUpload<Ausencia>(`/api/v1/ausencias/${id}/justificante`, 'archivo', archivo, motivo ? { motivo } : undefined)
}

export function descargarJustificante(id: string): Promise<Blob> {
  return apiBlob(`/api/v1/ausencias/${id}/justificante`)
}

export function descargarPdfAusencia(id: string): Promise<Blob> {
  return apiBlob(`/api/v1/ausencias/${id}/pdf`)
}

export function firmarAusencia(id: string, payload: FirmaPayload): Promise<Ausencia> {
  return apiFetch<Ausencia>(`/api/v1/ausencias/${id}/firma`, { method: 'POST', body: JSON.stringify(payload) })
}


/* Fase 3 (Aymen): comisiones de servicio (F3-05 §5.2) */

export function listComisiones(params: ExpedienteFiltros = {}): Promise<Paginated<Comision>> {
  return apiFetch<Paginated<Comision>>(`/api/v1/comisiones${query(params)}`)
}

export function getComision(id: string): Promise<Comision> {
  return apiFetch<Comision>(`/api/v1/comisiones/${id}`)
}

export function createComision(payload: ComisionCreatePayload): Promise<Comision> {
  return apiFetch<Comision>('/api/v1/comisiones', { method: 'POST', body: JSON.stringify(payload) })
}

export function anularComision(id: string, motivo?: string): Promise<Comision> {
  return apiFetch<Comision>(`/api/v1/comisiones/${id}/anulacion`, {
    method: 'POST',
    body: JSON.stringify(motivo ? { motivo } : {}),
  })
}

export function descargarPdfComision(id: string): Promise<Blob> {
  return apiBlob(`/api/v1/comisiones/${id}/pdf`)
}

export function firmarComision(id: string, payload: FirmaPayload): Promise<Comision> {
  return apiFetch<Comision>(`/api/v1/comisiones/${id}/firma`, { method: 'POST', body: JSON.stringify(payload) })
}
