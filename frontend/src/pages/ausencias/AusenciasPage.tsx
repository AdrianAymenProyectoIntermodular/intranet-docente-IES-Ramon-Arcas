import { CalendarX2, Plus } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useUser } from '../../auth/auth-context'
import { PageHeader } from '../../components/layout/PageHeader'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { DataTable, Pagination, type Column } from '../../components/ui/DataTable'
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Select } from '../../components/ui/Field'
import { Tabs } from '../../components/ui/Tabs'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { useNombre } from '../../hooks/useNombre'
import { esGestor, ESTADO_EXPEDIENTE, ESTADOS_FILTRO, fechasTexto, horarioTexto, TIPO_AUSENCIA } from '../../lib/expedientes'
import { getAusencia, listAusencias, listFranjas } from '../../services/modulos'
import type { Ausencia, AusenciaTipo, ExpedienteEstado } from '../../services/types'
import { listDirectorio } from '../../services/usuarios'
import { AccionesAusencia } from './AccionesAusencia'
import { AusenciaDetalle } from './AusenciaDetalle'
import { NuevaAusenciaModal } from './NuevaAusenciaModal'

type Alcance = 'propias' | 'todas'
const POR_PAGINA = 20

/**
 * Ausencias del profesorado (F3-05 RF-14): las propias y, para jefatura y administración, las de
 * todo el claustro. El detalle se abre en un panel lateral con `?ausencia=<id>`.
 */
export function AusenciasPage() {
  const user = useUser()
  const toast = useToast()
  const nombre = useNombre()
  const gestor = esGestor(user.roles)
  const [params, setParams] = useSearchParams()
  const [page, setPage] = useState(1)

  const alcance: Alcance = gestor && params.get('alcance') === 'todas' ? 'todas' : 'propias'
  const estado = (params.get('estado') ?? '') as ExpedienteEstado | ''
  const tipo = (params.get('tipo') ?? '') as AusenciaTipo | ''
  const docente = alcance === 'todas' ? (params.get('docente') ?? '') : ''
  const ausenciaId = params.get('ausencia')
  const nueva = params.get('nueva') === '1'

  const franjas = useApi(listFranjas)
  const directorio = useApi(() => (gestor ? listDirectorio() : Promise.resolve([])), [gestor])
  const lista = useApi(
    () => listAusencias({ alcance, estado, tipo, docente_id: docente || undefined, page, limit: POR_PAGINA }),
    [alcance, estado, tipo, docente, page],
  )

  const setParam = (cambios: Record<string, string | null>, replace = true) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        for (const [k, v] of Object.entries(cambios)) {
          if (v === null || v === '') next.delete(k)
          else next.set(k, v)
        }
        return next
      },
      { replace },
    )
  }
  const filtrar = (cambios: Record<string, string | null>) => {
    setPage(1)
    setParam(cambios)
  }

  // El detalle se pide por id: lo recién creado o un enlace directo puede no estar en esta página.
  const detalle = useApi(() => (ausenciaId ? getAusencia(ausenciaId) : Promise.resolve(null)), [ausenciaId])

  const items = lista.data?.items ?? []
  const seleccionada =
    (detalle.data?.id === ausenciaId ? detalle.data : null) ?? items.find((a) => a.id === ausenciaId) ?? null
  const actualizar = (a: Ausencia) => {
    detalle.setData(a)
    if (lista.data) lista.setData({ ...lista.data, items: lista.data.items.map((x) => (x.id === a.id ? a : x)) })
  }

  const columns: Column<Ausencia>[] = [
    {
      key: 'fechas',
      header: 'Fechas',
      render: (a) => (
        <span className="cell-main">
          <span className="cell-title">{fechasTexto(a)}</span>
          <span className="subtle cell-sub">{horarioTexto(a.franjas, franjas.data)}</span>
        </span>
      ),
    },
    {
      key: 'tipo',
      header: 'Tipo',
      render: (a) => (
        <span className="cell-main">
          <span>{TIPO_AUSENCIA[a.tipo].label}</span>
          {a.actividad && <span className="subtle cell-sub">{a.actividad}</span>}
        </span>
      ),
    },
    ...(alcance === 'todas'
      ? [
          {
            key: 'docente',
            header: 'Docente',
            render: (a: Ausencia) => nombre(a.docente_id, a.docente_nombre),
          },
        ]
      : []),
    {
      key: 'estado',
      header: 'Estado',
      render: (a) => (
        <Badge tone={ESTADO_EXPEDIENTE[a.estado].tone} dot>
          {ESTADO_EXPEDIENTE[a.estado].label}
        </Badge>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Ausencias"
        description="Comunica tus ausencias, sube el justificante cuando toque y firma el documento en pantalla."
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setParam({ nueva: '1' }, false)}>
            Comunicar ausencia
          </Button>
        }
      />

      {gestor && (
        <Tabs<Alcance>
          label="Qué ausencias ver"
          value={alcance}
          onChange={(v) => filtrar({ alcance: v === 'todas' ? 'todas' : null, docente: null })}
          items={[
            { value: 'propias', label: 'Mis ausencias' },
            { value: 'todas', label: 'Todo el profesorado' },
          ]}
        />
      )}

      <div className="toolbar">
        <Select
          aria-label="Filtrar por estado"
          className="select-inline"
          value={estado}
          onChange={(e) => filtrar({ estado: e.target.value })}
        >
          <option value="">Todos los estados</option>
          {ESTADOS_FILTRO.map((s) => (
            <option key={s} value={s}>
              {ESTADO_EXPEDIENTE[s].label}
            </option>
          ))}
        </Select>
        <Select aria-label="Filtrar por tipo" className="select-inline" value={tipo} onChange={(e) => filtrar({ tipo: e.target.value })}>
          <option value="">Todos los tipos</option>
          {(Object.keys(TIPO_AUSENCIA) as AusenciaTipo[]).map((t) => (
            <option key={t} value={t}>
              {TIPO_AUSENCIA[t].label}
            </option>
          ))}
        </Select>
        {alcance === 'todas' && (
          <Select
            aria-label="Filtrar por docente"
            className="select-inline"
            value={docente}
            onChange={(e) => filtrar({ docente: e.target.value })}
          >
            <option value="">Todo el profesorado</option>
            {(directorio.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        )}
      </div>

      {lista.loading && !lista.data ? (
        <Skeleton lines={6} height={20} />
      ) : lista.error ? (
        <ErrorState message={lista.error} onRetry={() => void lista.reload()} />
      ) : (
        <div className="panel panel-flush">
          <DataTable
            rows={items}
            columns={columns}
            rowKey={(a) => a.id}
            caption="Ausencias"
            onRowClick={(a) => setParam({ ausencia: a.id }, false)}
            empty={
              <EmptyState
                icon={CalendarX2}
                title={estado || tipo || docente ? 'Ninguna ausencia coincide con los filtros' : 'No hay ausencias registradas'}
                action={
                  <Button icon={Plus} onClick={() => setParam({ nueva: '1' }, false)}>
                    Comunicar ausencia
                  </Button>
                }
              >
                {estado || tipo || docente
                  ? 'Cambia el estado, el tipo o el docente.'
                  : 'Cuando comuniques una ausencia aparecerá aquí con lo que falte por hacer.'}
              </EmptyState>
            }
          />
          {lista.data && lista.data.total > POR_PAGINA && (
            <div className="panel-pad">
              <Pagination page={lista.data.page} limit={lista.data.limit} total={lista.data.total} onChange={setPage} />
            </div>
          )}
        </div>
      )}

      <AusenciaDetalle
        ausencia={seleccionada}
        franjas={franjas.data}
        onClose={() => setParam({ ausencia: null })}
        acciones={(a) => <AccionesAusencia ausencia={a} onUpdated={actualizar} />}
      />

      {nueva && (
        <NuevaAusenciaModal
          onClose={() => setParam({ nueva: null })}
          onCreated={(a) => {
            toast.ok('Ausencia registrada')
            detalle.setData(a)
            setPage(1)
            void lista.reload()
            setParam({ nueva: null, ausencia: a.id }, false)
          }}
        />
      )}
    </>
  )
}
