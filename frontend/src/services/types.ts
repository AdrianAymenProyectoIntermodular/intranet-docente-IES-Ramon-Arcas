/** Tipos de la API (alineados con openapi/openapi.yaml). */

export type Role = 'admin' | 'directiva' | 'jefatura' | 'docente' | 'tutor' | 'responsable_ticket'
export type UsuarioEstado = 'pendiente' | 'activo' | 'inactivo'

export type UsuarioPublic = {
  id: string
  name: string
  email: string
  departamento: string
  roles: Role[]
  estado: UsuarioEstado
  origen_alta?: 'manual' | 'oauth' | null
  dni?: string | null
  telefono?: string | null
  /** Tipos de solicitud que gestiona (solo con el rol responsable_ticket). */
  competencias?: TicketTipo[]
}

export type UsuarioMe = UsuarioPublic & { permisos?: string[] }

export type Paginated<T> = {
  items: T[]
  page: number
  limit: number
  total: number
}

export type UsuarioCreatePayload = {
  name: string
  email: string
  departamento: string
  roles: Role[]
  estado: UsuarioEstado
}

export type UsuarioPatchPayload = {
  name?: string
  departamento?: string
  estado?: UsuarioEstado
  competencias?: TicketTipo[]
}

export type UsuarioMePatchPayload = {
  name?: string | null
  dni?: string | null
  telefono?: string | null
}

export type BloqueTipo = 'clase' | 'guardia' | 'reduccion'

export type BloqueHorario = {
  inicio: string
  fin: string
  tipo: BloqueTipo | string
  asignatura?: string | null
  grupo?: string | null
  aula?: string | null
  franja?: string | null
  /** Solo en guardias: `convivencia` = guardia del aula de convivencia (por defecto `ordinaria`). */
  destino?: DestinoGuardia | null
}

export type DestinoGuardia = 'ordinaria' | 'convivencia'

export type Horario = {
  usuario_id: string
  /** Versión para el control de concurrencia optimista del PUT. */
  version: number
  dias: Record<string, BloqueHorario[]>
}

/** Bloque de entrada del PUT: el servidor fija inicio/fin desde la franja. */
export type BloqueHorarioIn = {
  franja: string
  tipo: BloqueTipo
  asignatura?: string
  grupo?: string
  aula?: string
  destino?: DestinoGuardia
}

export type HorarioPutPayload = {
  version: number
  dias: Record<string, BloqueHorarioIn[]>
}

export type Anuncio = {
  id: string
  titulo: string
  cuerpo: string
  departamento: string | null
  curso?: string | null
  fijado: boolean
  expira_en: string | null
  creado_en: string | null
  autor_id?: string | null
  autor_nombre?: string | null
}

export type AnuncioCreatePayload = {
  titulo: string
  cuerpo: string
  departamento?: string | null
  curso?: string | null
  expira_en?: string | null
}

export type TicketTipo = 'rmi' | 'rrss' | 'compras' | 'otro'
export type TicketEstado = 'abierto' | 'en_proceso' | 'resuelto' | 'cerrado'

export type Ticket = {
  id: string
  tipo: TicketTipo
  estado: TicketEstado
  titulo: string
  descripcion: string | null
  solicitante_id: string
  asignado_id: string | null
  creado_en: string | null
  /** Datos propios del tipo (ver TicketDatos*). */
  datos?: TicketDatos
  adjuntos?: AdjuntoMeta[]
  borrador?: BorradorRrss | null
  solicitante_nombre?: string | null
  asignado_nombre?: string | null
}

export type AdjuntoMeta = {
  id: string
  nombre: string
  tipo_mime: string
  tamano: number
  subido_por_id: string
  subido_en: string
}

export type BorradorRrss = {
  estado: 'pendiente' | 'listo' | 'error'
  texto?: string | null
  /** "prompt" = prompt para pegar en una IA (por defecto, IA-1); "plantilla" = texto ordenado sin IA */
  proveedor?: string | null
  modelo?: string | null
  generado_en?: string | null
  error?: string | null
}

export type TicketDatosRmi = { aula: string; dispositivos: string }
export type TicketDatosCompras = { articulos: string; precio_total: number; requiere_presupuesto: boolean }
export type TicketDatosRrss = { departamento: string }
export type TicketDatos = Partial<TicketDatosRmi & TicketDatosCompras & TicketDatosRrss> & Record<string, unknown>

export type TicketCreatePayload = {
  tipo: TicketTipo
  titulo: string
  descripcion?: string | null
  datos?: TicketDatosRmi | TicketDatosCompras | TicketDatosRrss | Record<string, never>
}

export type TicketPatchPayload = {
  estado?: TicketEstado
  asignado_id?: string | null
}

export type Comentario = {
  id: string
  autor_id: string
  cuerpo: string
  creado_en: string
  ticket_id?: string | null
  autor_nombre?: string | null
}

export type FemEstado = 'pendiente' | 'activo' | 'finalizado'

export type FemAlumno = {
  id: string
  nombre: string
  empresa: string | null
  empresa_id?: string | null
  ciclo?: string | null
  estado: FemEstado | null
  horas_cursadas: number
  horas_totales: number
  tutor_id: string | null
  tutor_nombre?: string | null
}

export type DashboardKpis = {
  ausencias_hoy: number
  guardias_pendientes: number
  tickets_abiertos: number
  docentes_activos: number
  alumnos_fem_activos: number
}

export type ProporcionActivas = { nombre: string; total: number; activas: number; porcentaje: number }

export type PublicacionesDepartamento = {
  nombre: string
  total: number
  publicadas: number
  porcentaje: number
}

export type DashboardRrss = {
  total: number
  publicadas: number
  porcentaje: number
  por_departamento: PublicacionesDepartamento[]
}

export type ConfiguracionDashboard = {
  umbral_retrasos: number
  actualizado_en?: string | null
  actualizado_por_nombre?: string | null
}

export type DashboardRetrasos = {
  curso_escolar: string
  umbral: number
  total: number
  por_grupo: { grupo: string; retrasos: number; alumnos_con_retrasos: number; alumnos_sobre_umbral: number }[]
  por_modulo: { modulo: string; retrasos: number }[]
  alumnado_sobre_umbral: { alumno_id: string; nombre: string; grupo: string; retrasos: number }[]
}

export type DashboardFem = {
  empresas_total: number
  empresas_activas: number
  porcentaje_activas: number
  por_municipio: ProporcionActivas[]
  por_ciclo: ProporcionActivas[]
  horas: { alumnos: number; cursadas: number; previstas: number; porcentaje: number }
}

export type RegistroAuditoria = {
  id: string
  usuario_id: string
  usuario_nombre: string | null
  accion: string
  recurso_tipo: string
  recurso_id: string | null
  fecha: string
  detalle: Record<string, unknown> | null
}

export type Alumno = {
  id: string
  nombre: string
  grupo: string
  curso: string
}

export type Retraso = {
  id: string
  alumno_id: string
  fecha: string
  hora: string
  modulo: string
  grupo?: string | null
  curso_escolar: string
  registrado_por_id: string
  creado_en?: string | null
}

export type RetrasoCreatePayload = {
  alumno_id: string
  fecha: string
  hora: string
  modulo: string
}

export type DatosPersonales = {
  usuario: UsuarioPublic
  exportado_en: string
  ausencias: unknown[]
  tickets: unknown[]
  suscripciones_push: unknown[]
}

export type Distribucion = 'filas' | 'parejas' | 'grupos' | 'u' | 'personalizada'

export type Puesto = {
  fila: number
  columna: number
  alumno_id: string | null
  equipo: string | null
}

export type EmplazamientoPayload = {
  nombre: string
  grupo: string
  modulo: string
  distribucion: Distribucion
  filas: number
  columnas: number
  puestos: Puesto[]
}

export type Emplazamiento = EmplazamientoPayload & {
  id: string
  autor_id: string
  autor_nombre?: string | null
  creado_en?: string | null
  actualizado_en?: string | null
}

export type FemEmpresaPayload = {
  nombre: string
  direccion: string
  municipio: string
  ciclos: string[]
  activa: boolean
}

export type FemEmpresa = FemEmpresaPayload & {
  id: string
  lat: number | null
  lon: number | null
  geocodificada: boolean
  /** Alumnado en prácticas ahora */
  alumnos: number
}

/* Guardias y franjas */
export type FranjaTipo = 'lectiva' | 'recreo'
export type Franja = { id: string; inicio: string; fin: string; tipo?: FranjaTipo }
export type GuardiaEstado = 'pendiente' | 'asignada' | 'cubierta'
export type Guardia = {
  id: string
  fecha: string
  franja: string
  estado: GuardiaEstado
  ausente_id: string
  ausente_nombre?: string | null
  asignado_id: string | null
  asignado_nombre?: string | null
  cubre_id: string | null
  cubre_nombre?: string | null
  asignatura: string | null
  grupo: string | null
  aula: string | null
}
export type GuardiaPatchPayload = { cubre_id?: string; estado?: 'cubierta' }
export type DocenteDisponible = { id: string; name: string; realizadas: number }

/* Aula de convivencia (F3-04) */
export type DerivacionVigencia = 'hoy' | 'proximas' | 'historico'
export type DerivacionEstado = 'activa' | 'anulada'
export type ViaConvivencia = 'titular' | 'sustituto'

export type Derivacion = {
  id: string
  alumno_id: string
  alumno_nombre: string
  grupo: string
  fecha_inicio: string
  fecha_fin: string
  /** Ids de franja lectiva; vacía = día completo. */
  franjas: string[]
  motivo: string
  trabajo: string
  estado: DerivacionEstado
  finalizada: boolean
  motivo_anulacion?: string | null
  creado_por_id: string
  creado_por_nombre?: string | null
  creado_en: string
  actualizado_en: string
}

export type DerivacionAsistencia = {
  fecha: string
  franja: string
  asistio: boolean
  marcado_por_nombre?: string | null
}

export type DerivacionDetalle = Derivacion & { asistencias: DerivacionAsistencia[] }

export type DerivacionCreatePayload = {
  alumno_id: string
  fecha_inicio: string
  fecha_fin: string
  franjas: string[]
  motivo: string
  trabajo: string
}

export type DerivacionPatchPayload = Partial<Omit<DerivacionCreatePayload, 'alumno_id'>>

export type Sustitucion = {
  fecha: string
  franja: string
  usuario_id: string
  usuario_nombre?: string | null
  creado_por_id: string
}

export type AlumnoAula = {
  derivacion_id: string
  alumno_nombre: string
  grupo: string
  trabajo: string
  asistio: boolean | null
}

export type AulaActual = {
  fecha: string
  franja: Franja
  via: ViaConvivencia
  alumnos: AlumnoAula[]
}

export type FranjaConvivencia = {
  franja: Franja
  responsable_id?: string | null
  responsable_nombre?: string | null
  via?: ViaConvivencia | null
  titular_ausente: boolean
  alumnos: AlumnoAula[]
}

export type MiFranjaConvivencia = { franja: Franja; via: ViaConvivencia }

export type DashboardConvivencia = {
  curso_escolar: string
  derivaciones: number
  alumnos_distintos: number
  franjas_previstas: number
  asistencias: {
    asistio: number
    no_asistio: number
    sin_marcar: number
  }
  por_grupo: { grupo: string; derivaciones: number; franjas_previstas: number }[]
  por_mes: { mes: string; derivaciones: number; franjas_previstas: number }[]
  franjas_sin_docente: number
}

export type TotalPorClave = { clave: string; total: number }
export type TotalPorMes = { mes: string; total: number }

/** KPI 4 (F3-06 RF-6): solo agregados. */
export type DashboardAusencias = {
  curso_escolar: string
  total: number
  anuladas: number
  docentes_distintos: number
  por_tipo: TotalPorClave[]
  por_mes: TotalPorMes[]
  guardias: { generadas: number; cubiertas: number; porcentaje_cubiertas: number }
}

/** KPI 9 (F3-06 RF-7): solo agregados. */
export type DashboardComisiones = {
  curso_escolar: string
  total: number
  anuladas: number
  docentes_distintos: number
  por_estado: TotalPorClave[]
  por_mes: TotalPorMes[]
}

// --- Notificaciones (contrato OpenAPI /api/v1/notificaciones) ---

export type NotificacionTipo = 'anuncio_destacado' | 'guardia_asignada' | 'horario_modificado' | 'ticket_estado'

export type Notificacion = {
  id: string
  tipo: NotificacionTipo
  titulo: string
  mensaje?: string
  recurso_tipo: string | null
  recurso_id: string | null
  leida: boolean
  creada_en: string
}

export type NotificacionPaginated = {
  items: Notificacion[]
  page: number
  limit: number
  total: number
  no_leidas: number
}

export type SuscripcionPush = {
  id: string
  dispositivo: string | null
  creada_en: string
}

export type SuscripcionPushPayload = {
  endpoint: string
  keys: { p256dh: string; auth: string }
  dispositivo?: string
}

export type GoogleCalendarEstado = {
  estado: 'no-configurado' | 'desconectado' | 'conectado' | 'error'
  motivo?: 'autorizacion-revocada' | 'credenciales-no-disponibles'
  email?: string
  conectado_en?: string
  calendario_nombre?: string
}

export type GoogleCalendarAutorizacion = {
  client_id: string
  ambitos: string[]
  state: string
}

/* Fase 3 (Aymen): ausencias y comisiones de servicio (F3-05, openapi: Ausencia*, ExpedienteBase…) */

export type AusenciaTipo = 'generica' | 'administrativa' | 'extraescolar'
/** Máquina de estados única de ausencias y comisiones (F3-05 §4). */
export type ExpedienteEstado = 'registrada' | 'pendiente_justificante' | 'pendiente_firma' | 'firmada' | 'anulada'
export type FirmaProveedor = 'manuscrita' | 'autofirma'

export type JustificanteMeta = {
  nombre: string
  mime: string
  tamano: number
  subido_en: string
}

export type ExpedienteBase = {
  id: string
  docente_id: string
  docente_nombre: string
  estado: ExpedienteEstado
  fecha_inicio: string
  fecha_fin: string
  /** Ids de franja; vacía = día completo. */
  franjas: string[]
  /** Inicio y fin reales (Europe/Madrid): desde `fin_en` se puede subir el justificante. */
  inicio_en: string
  fin_en: string
  motivo: string | null
  registrada_por_id: string
  registrada_por_nombre: string | null
  firmada: boolean
  firma_proveedor: FirmaProveedor | null
  firmada_en: string | null
  documento_sha256: string | null
  anulada_en: string | null
  anulada_por_id: string | null
  anulada_por_nombre: string | null
  motivo_anulacion: string | null
  creado_en: string
  actualizado_en: string | null
}

export type Ausencia = ExpedienteBase & {
  tipo: AusenciaTipo
  actividad: string | null
  actividad_id: string | null
  justificante: JustificanteMeta | null
}

export type AusenciaCreatePayload = {
  tipo: AusenciaTipo
  docente_id?: string
  fecha_inicio: string
  fecha_fin: string
  franjas?: string[]
  motivo?: string
  actividad?: string
  participantes?: string[]
}

export type ExpedienteFiltros = {
  alcance?: 'propias' | 'todas'
  docente_id?: string
  estado?: ExpedienteEstado | ''
  desde?: string
  hasta?: string
  page?: number
  limit?: number
}

export type FirmaPayload = { proveedor: FirmaProveedor; firma_base64: string }

export type Comision = ExpedienteBase & {
  organismo: string
  lugar: string
  observaciones: string | null
}

export type ComisionCreatePayload = {
  docente_id?: string
  fecha_inicio: string
  fecha_fin: string
  franjas?: string[]
  motivo: string
  organismo: string
  lugar: string
  observaciones?: string
}

/** Personal activo con datos mínimos (GET /usuarios/directorio, F3-05 RF-3b). */
export type UsuarioDirectorio = { id: string; name: string; departamento: string }
