import { apiFetch, query } from './api'
import type {
  DatosPersonales,
  Horario,
  HorarioPutPayload,
  Paginated,
  Role,
  UsuarioCreatePayload,
  UsuarioDirectorio,
  UsuarioEstado,
  UsuarioMePatchPayload,
  UsuarioPatchPayload,
  UsuarioPublic,
} from './types'

export function fetchMiHorario(): Promise<Horario> {
  return apiFetch<Horario>('/api/v1/usuarios/me/horario')
}

export function fetchMiPerfil(): Promise<UsuarioPublic> {
  return apiFetch<UsuarioPublic>('/api/v1/usuarios/me')
}

export function patchMiPerfil(payload: UsuarioMePatchPayload): Promise<UsuarioPublic> {
  return apiFetch<UsuarioPublic>('/api/v1/usuarios/me', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function exportarMisDatos(): Promise<DatosPersonales> {
  return apiFetch<DatosPersonales>('/api/v1/usuarios/me/datos')
}

export function listUsuarios(params: {
  page?: number
  limit?: number
  departamento?: string
  estado?: UsuarioEstado | ''
  rol?: Role | ''
} = {}): Promise<Paginated<UsuarioPublic>> {
  return apiFetch<Paginated<UsuarioPublic>>(`/api/v1/usuarios${query(params)}`)
}

export function fetchHorarioUsuario(id: string): Promise<Horario> {
  return apiFetch<Horario>(`/api/v1/usuarios/${id}/horario`)
}

export function putHorarioUsuario(id: string, payload: HorarioPutPayload): Promise<Horario> {
  return apiFetch<Horario>(`/api/v1/usuarios/${id}/horario`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

/** Todos los usuarios activos (páginas de 50 hasta completar el total). */
export async function listUsuariosActivos(): Promise<UsuarioPublic[]> {
  const todos: UsuarioPublic[] = []
  for (let page = 1; page <= 100; page++) {
    const r = await listUsuarios({ estado: 'activo', page, limit: 50 })
    todos.push(...r.items)
    if (r.items.length === 0 || todos.length >= r.total) break
  }
  return todos.sort((a, b) => a.name.localeCompare(b.name, 'es'))
}

export function createUsuario(payload: UsuarioCreatePayload): Promise<UsuarioPublic> {
  return apiFetch<UsuarioPublic>('/api/v1/usuarios', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function patchUsuario(id: string, payload: UsuarioPatchPayload): Promise<UsuarioPublic> {
  return apiFetch<UsuarioPublic>(`/api/v1/usuarios/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function putRoles(id: string, roles: Role[]): Promise<UsuarioPublic> {
  return apiFetch<UsuarioPublic>(`/api/v1/usuarios/${id}/roles`, {
    method: 'PUT',
    body: JSON.stringify({ roles }),
  })
}

/** Fase 3 (Aymen, F3-05 RF-3b): personal activo con id, nombre y departamento, para cualquier cuenta activa. */
export function listDirectorio(): Promise<UsuarioDirectorio[]> {
  return apiFetch<UsuarioDirectorio[]>('/api/v1/usuarios/directorio')
}
