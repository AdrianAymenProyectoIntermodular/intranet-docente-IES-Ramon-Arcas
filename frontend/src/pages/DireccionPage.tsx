import { CircleCheck, CircleDashed, CircleDot, RefreshCw } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { ConvivenciaPanel } from './direccion/ConvivenciaPanel'
import { AusenciasPanel, ComisionesPanel } from './direccion/ExpedientesPanel'
import { RetrasosPanel } from './direccion/RetrasosPanel'
import { PageHeader } from '../components/layout/PageHeader'
import { Button } from '../components/ui/Button'
import { ErrorState, ProgressBar, Skeleton } from '../components/ui/Feedback'
import { Panel } from '../components/ui/Panel'
import { useApi } from '../hooks/useApi'
import { TIPO_TICKET } from '../lib/labels'
import { fetchDashboardFem, fetchDashboardRrss, fetchKpis, listTickets } from '../services/modulos'
import type { DashboardRrss, Ticket, TicketTipo } from '../services/types'

type EstadoKpi = 'disponible' | 'parcial' | 'pendiente'

const ESTADO_KPI: Record<EstadoKpi, { label: string; icon: LucideIcon }> = {
  disponible: { label: 'Disponible', icon: CircleCheck },
  parcial: { label: 'Parcial', icon: CircleDot },
  pendiente: { label: 'Pendiente de datos', icon: CircleDashed },
}

/** Los 9 indicadores de la memoria (apartado 5.11) y qué datos reales existen hoy. */
const INDICADORES: { nombre: string; estado: EstadoKpi; nota: string }[] = [
  { nombre: 'Tasa de abandono por curso', estado: 'pendiente', nota: 'Requiere matrícula del alumnado.' },
  { nombre: 'Rendimiento académico por grupo', estado: 'pendiente', nota: 'Requiere calificaciones.' },
  {
    nombre: 'Retrasos por grupo y alumnado sobre el umbral',
    estado: 'disponible',
    nota: 'Umbral de tasa alta configurable por dirección en el propio panel.',
  },
  {
    nombre: 'Ausencias del profesorado',
    estado: 'parcial',
    nota: 'Por tipo y mes, y guardias cubiertas. Se llena cuando se registran ausencias (Fase 3).',
  },
  {
    nombre: 'Empresas FEM activas por municipio y ciclo',
    estado: 'disponible',
    nota: 'Sobre las empresas colaboradoras registradas.',
  },
  { nombre: 'Horas FEM cursadas sobre 500', estado: 'disponible', nota: 'Con todo el alumnado FEM registrado.' },
  {
    nombre: 'Publicaciones RRSS por departamento y porcentaje publicado',
    estado: 'disponible',
    nota: 'Publicada = solicitud resuelta o cerrada por el administrador de RRSS.',
  },
  {
    nombre: 'Uso del aula de convivencia',
    estado: 'disponible',
    nota: 'Derivaciones, franjas previstas, asistencia y franjas sin docente por curso escolar (solo agregados).',
  },
  {
    nombre: 'Comisiones de servicio gestionadas',
    estado: 'parcial',
    nota: 'Por estado y mes. Se llena cuando se registran comisiones (Fase 3).',
  },
]

export function DireccionPage() {
  const kpis = useApi(fetchKpis)
  const tickets = useApi(() => listTickets())
  const fem = useApi(fetchDashboardFem)
  const rrss = useApi(fetchDashboardRrss)
  const [recarga, setRecarga] = useState(0)

  const recargar = () => {
    void kpis.reload()
    void tickets.reload()
    void fem.reload()
    void rrss.reload()
    setRecarga((n) => n + 1)
  }

  return (
    <>
      <PageHeader
        title="Indicadores del centro"
        description="Datos reales disponibles hoy. Los indicadores sin fuente de datos se marcan como pendientes."
        actions={
          <Button icon={RefreshCw} onClick={recargar} loading={kpis.loading}>
            Actualizar
          </Button>
        }
      />

      {kpis.error ? (
        <ErrorState message={kpis.error} onRetry={() => void kpis.reload()} />
      ) : (
        <dl className="cifras cifras-grandes">
          <Cifra label="Solicitudes abiertas" valor={kpis.data?.tickets_abiertos} nota="Pendientes o en curso" />
          <Cifra label="Docentes activos" valor={kpis.data?.docentes_activos} nota="Cuentas con acceso" />
          <Cifra label="Alumnado FEM en prácticas" valor={kpis.data?.alumnos_fem_activos} nota="Todos los ciclos" />
          <Cifra label="Ausencias hoy" valor={kpis.data?.ausencias_hoy} nota="Docentes fuera hoy (ausencias y comisiones)" />
        </dl>
      )}

      <div className="grid-2">
        <Panel title="Solicitudes por tipo" description="Total registrado y cuántas siguen abiertas">
          {tickets.loading ? (
            <Skeleton lines={4} />
          ) : tickets.error ? (
            <ErrorState message={tickets.error} onRetry={() => void tickets.reload()} />
          ) : (
            <BarrasTipo tickets={tickets.data ?? []} />
          )}
        </Panel>

        <Panel title="Seguimiento" description="Indicadores calculados con datos actuales">
          <div className="stack">
            {rrss.loading ? (
              <Skeleton lines={2} />
            ) : rrss.error ? (
              <ErrorState message={rrss.error} onRetry={() => void rrss.reload()} />
            ) : (
              rrss.data && <RrssResumen datos={rrss.data} />
            )}
            {fem.loading ? (
              <Skeleton lines={2} />
            ) : fem.error ? (
              <ErrorState message={fem.error} onRetry={() => void fem.reload()} />
            ) : fem.data && fem.data.horas.previstas > 0 ? (
              <div className="indicador">
                <div className="row-between">
                  <span>Horas FEM cursadas sobre las previstas</span>
                  <strong className="num">{Math.round(fem.data.horas.porcentaje)}%</strong>
                </div>
                <ProgressBar value={fem.data.horas.cursadas} max={fem.data.horas.previstas} label="Horas FEM cursadas" />
                <p className="subtle num">
                  {Math.round(fem.data.horas.cursadas).toLocaleString('es-ES')} de{' '}
                  {fem.data.horas.previstas.toLocaleString('es-ES')} horas ({fem.data.horas.alumnos} alumnos)
                </p>
              </div>
            ) : (
              <p className="subtle">No hay alumnado FEM registrado.</p>
            )}
          </div>
        </Panel>
      </div>

      <RetrasosPanel recarga={recarga} />

      <ConvivenciaPanel recarga={recarga} />

      <AusenciasPanel recarga={recarga} />

      <ComisionesPanel recarga={recarga} />

      <Panel
        title="Empresas FEM activas"
        description={
          fem.data
            ? `${fem.data.empresas_activas} de ${fem.data.empresas_total} empresas registradas (${fem.data.porcentaje_activas}%)`
            : 'Porcentaje de empresas activas sobre las registradas'
        }
      >
        {fem.loading ? (
          <Skeleton lines={5} />
        ) : fem.error ? (
          <ErrorState message={fem.error} onRetry={() => void fem.reload()} />
        ) : fem.data && fem.data.empresas_total > 0 ? (
          <div className="grid-2">
            <BarrasProporcion
              titulo="Por municipio"
              etiqueta="activas"
              filas={fem.data.por_municipio.map((f) => ({ ...f, parte: f.activas }))}
            />
            <BarrasProporcion
              titulo="Por ciclo formativo"
              etiqueta="activas"
              filas={fem.data.por_ciclo.map((f) => ({ ...f, parte: f.activas }))}
            />
          </div>
        ) : (
          <p className="subtle">No hay empresas colaboradoras registradas.</p>
        )}
      </Panel>

      <Panel
        title="Publicaciones en RRSS por departamento"
        description={
          rrss.data
            ? `${rrss.data.publicadas} de ${rrss.data.total} solicitudes publicadas (${rrss.data.porcentaje}%)`
            : 'Porcentaje de solicitudes de publicación efectivamente publicadas'
        }
      >
        {rrss.loading ? (
          <Skeleton lines={4} />
        ) : rrss.error ? (
          <ErrorState message={rrss.error} onRetry={() => void rrss.reload()} />
        ) : rrss.data && rrss.data.total > 0 ? (
          <BarrasProporcion
            titulo="Publicadas sobre solicitadas"
            etiqueta="publicadas"
            filas={rrss.data.por_departamento.map((f) => ({ ...f, parte: f.publicadas }))}
          />
        ) : (
          <p className="subtle">Todavía no hay solicitudes de publicación.</p>
        )}
      </Panel>

      <Panel title="Indicadores de la memoria del proyecto" description="Estado de cada indicador exigido al cuadro de mando">
        <ul className="indicadores">
          {INDICADORES.map((k) => {
            const e = ESTADO_KPI[k.estado]
            const Icon = e.icon
            return (
              <li key={k.nombre} className={`indicador-item kpi-${k.estado}`}>
                <Icon size={18} aria-hidden className="indicador-icon" />
                <span className="grow">
                  <span className="indicador-nombre">{k.nombre}</span>
                  <span className="subtle">{k.nota}</span>
                </span>
                <span className="indicador-estado">{e.label}</span>
              </li>
            )
          })}
        </ul>
      </Panel>
    </>
  )
}

function Cifra({ label, valor, nota }: { label: string; valor: number | null | undefined; nota: string }) {
  return (
    <div className={valor === null ? 'cifra-sin-datos' : undefined}>
      <dt>{label}</dt>
      <dd className="num">{valor === undefined ? <span className="skeleton skeleton-inline" /> : valor === null ? '—' : valor}</dd>
      <p className="subtle">{nota}</p>
    </div>
  )
}

type FilaProporcion = { nombre: string; total: number; parte: number; porcentaje: number }

/** Porcentaje de una parte sobre el total por grupo; el valor va rotulado (no depende del color). */
function BarrasProporcion({ titulo, etiqueta, filas }: { titulo: string; etiqueta: string; filas: FilaProporcion[] }) {
  return (
    <div className="stack-sm">
      <h3 className="barras-titulo">{titulo}</h3>
      <ul className="barras" aria-label={`${titulo} (${etiqueta})`}>
        {filas.map((f) => (
          <li key={f.nombre} className="barra-fila">
            <span className="barra-label">{f.nombre}</span>
            <span className="barra-pista" title={`${f.nombre}: ${f.parte} de ${f.total} ${etiqueta}`}>
              <span className="barra" style={{ width: `${f.porcentaje}%` }} />
            </span>
            <span className="barra-valor num">
              {Math.round(f.porcentaje)}%<span className="subtle"> ({f.parte}/{f.total})</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Barras horizontales de una sola serie; valor rotulado, sin depender del color. */
function BarrasTipo({ tickets }: { tickets: Ticket[] }) {
  const tipos: TicketTipo[] = ['rmi', 'compras', 'rrss', 'otro']
  const filas = tipos.map((t) => {
    const delTipo = tickets.filter((x) => x.tipo === t)
    return {
      tipo: t,
      total: delTipo.length,
      abiertas: delTipo.filter((x) => x.estado === 'abierto' || x.estado === 'en_proceso').length,
    }
  })
  const max = Math.max(1, ...filas.map((f) => f.total))
  return (
    <>
      <ul className="barras" aria-label="Solicitudes por tipo">
        {filas.map((f) => (
          <li key={f.tipo} className="barra-fila">
            <span className="barra-label">{TIPO_TICKET[f.tipo].label}</span>
            <span className="barra-pista" title={`${TIPO_TICKET[f.tipo].label}: ${f.total} en total, ${f.abiertas} abiertas`}>
              <span className="barra" style={{ width: `${(f.total / max) * 100}%` }} />
            </span>
            <span className="barra-valor num">
              {f.total}
              <span className="subtle"> ({f.abiertas} abiertas)</span>
            </span>
          </li>
        ))}
      </ul>
      <table className="sr-only">
        <caption>Solicitudes por tipo</caption>
        <thead>
          <tr>
            <th>Tipo</th>
            <th>Total</th>
            <th>Abiertas</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((f) => (
            <tr key={f.tipo}>
              <td>{TIPO_TICKET[f.tipo].label}</td>
              <td>{f.total}</td>
              <td>{f.abiertas}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

function RrssResumen({ datos }: { datos: DashboardRrss }) {
  return (
    <div className="indicador">
      <div className="row-between">
        <span>Publicaciones RRSS publicadas</span>
        <strong className="num">{Math.round(datos.porcentaje)}%</strong>
      </div>
      <ProgressBar value={datos.publicadas} max={Math.max(1, datos.total)} label="Publicaciones RRSS publicadas" />
      <p className="subtle num">
        {datos.publicadas} de {datos.total} solicitudes de publicación
      </p>
    </div>
  )
}
