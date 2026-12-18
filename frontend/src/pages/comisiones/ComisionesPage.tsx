import { Briefcase, Plus } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useUser } from '../../auth/auth-context'
import { PageHeader } from '../../components/layout/PageHeader'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { DataTable, Pagination, type Column } from '../../components/ui/DataTable'
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Select } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import { Tabs } from '../../components/ui/Tabs'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { useNombre } from '../../hooks/useNombre'
import { esGestor, ESTADO_EXPEDIENTE, ESTADOS_FILTRO, fechasTexto, horarioTexto } from '../../lib/expedientes'
import {
  anularComision,
  descargarPdfComision,
  firmarComision,
  getComision,
  listComisiones,
  listFranjas,
} from '../../services/modulos'
import type { Comision, ExpedienteEstado, Franja } from '../../services/types'
import { listDirectorio } from '../../services/usuarios'
import { AnularExpediente, BotonPdf, FirmaExpediente, type OperacionesExpediente } from '../ausencias/AccionesAusencia'
import { AvisoAnulada, DatosExpediente } from '../ausencias/AusenciaDetalle'
import { LineaEstados } from '../ausencias/LineaEstados'
import { NuevaComisionModal } from './NuevaComisionModal'

type Alcance = 'propias' | 'todas'
const POR_PAGINA = 20

const OPS_COMISION: OperacionesExpediente<Comision> = {
  sujeto: 'comision',
  pdf: descargarPdfComision,
  firmar: (id, firma) => firmarComision(id, { proveedor: 'manuscrita', firma_base64: firma }),
  anular: (id, motivo) => anularComision(id, motivo),
}

function ComisionDetalle({
  comision: c,
  franjas,
  onClose,
  onUpdated,
}: {
  comision: Comision | null
  franjas: Franja[] | null
  onClose: () => void
  onUpdated: (c: Comision) => void
}) {
  return (
    <Modal open={c !== null} onClose={onClose} variant="drawer" title="Comisión de servicio" description={c ? fechasTexto(c) : undefined}>
      {c && (
        <div className="stack detalle" key={c.id}>
          <LineaEstados estado={c.estado} tipo={null} />
          <AvisoAnulada expediente={c} />
          <DatosExpediente expediente={c} franjas={franjas}>
            <div>
              <dt>Organismo</dt>
              <dd>{c.organismo}</dd>
            </div>
            <div>
              <dt>Lugar</dt>
              <dd>{c.lugar}</dd>
            </div>
            {c.observaciones && (
              <div className="meta-wide">
                <dt>Observaciones</dt>
                <dd>{c.observaciones}</dd>
              </div>
            )}
          </DatosExpediente>
          <FirmaExpediente expediente={c} ops={OPS_COMISION} onUpdated={onUpdated} />
          <div className="expediente-botones">
            <BotonPdf expediente={c} ops={OPS_COMISION} />
            <AnularExpediente expediente={c} ops={OPS_COMISION} onUpdated={onUpdated} />
          </div>
        </div>
      )}
    </Modal>
  )
}

/** Comisiones de servicio (F3-05 RF-14): mismas pantallas que las ausencias, sin justificante. */
export function ComisionesPage() {
  const user = useUser()
  const toast = useToast()
  const nombre = useNombre()
  const gestor = esGestor(user.roles)
  const [params, setParams] = useSearchParams()
  const [page, setPage] = useState(1)

  const alcance: Alcance = gestor && params.get('alcance') === 'todas' ? 'todas' : 'propias'
  const estado = (params.get('estado') ?? '') as ExpedienteEstado | ''
  const docente = alcance === 'todas' ? (params.get('docente') ?? '') : ''
  const comisionId = params.get('comision')
  const nueva = params.get('nueva') === '1'

  const franjas = useApi(listFranjas)
  const directorio = useApi(() => (gestor ? listDirectorio() : Promise.resolve([])), [gestor])
  const lista = useApi(
    () => listComisiones({ alcance, estado, docente_id: docente || undefined, page, limit: POR_PAGINA }),
    [alcance, estado, docente, page],
  )
  const detalle = useApi(() => (comisionId ? getComision(comisionId) : Promise.resolve(null)), [comisionId])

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

  const items = lista.data?.items ?? []
  const seleccionada =
    (detalle.data?.id === comisionId ? detalle.data : null) ?? items.find((c) => c.id === comisionId) ?? null
  const actualizar = (c: Comision) => {
    detalle.setData(c)
    if (lista.data) lista.setData({ ...lista.data, items: lista.data.items.map((x) => (x.id === c.id ? c : x)) })
  }

  const columns: Column<Comision>[] = [
    {
      key: 'fechas',
      header: 'Fechas',
      render: (c) => (
        <span className="cell-main">
          <span className="cell-title">{fechasTexto(c)}</span>
          <span className="subtle cell-sub">{horarioTexto(c.franjas, franjas.data)}</span>
        </span>
      ),
    },
    {
      key: 'motivo',
      header: 'Motivo',
      render: (c) => (
        <span className="cell-main">
          <span>{c.motivo}</span>
          <span className="subtle cell-sub">{c.lugar}</span>
        </span>
      ),
    },
    ...(alcance === 'todas'
      ? [{ key: 'docente', header: 'Docente', render: (c: Comision) => nombre(c.docente_id, c.docente_nombre) }]
      : []),
    {
      key: 'estado',
      header: 'Estado',
      render: (c) => (
        <Badge tone={ESTADO_EXPEDIENTE[c.estado].tone} dot>
          {ESTADO_EXPEDIENTE[c.estado].label}
        </Badge>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Comisiones de servicio"
        description="Solicita el permiso para formaciones o reuniones fuera del centro y firma el documento en pantalla."
        actions={
          <Button variant="primary" icon={Plus} onClick={() => setParam({ nueva: '1' }, false)}>
            Solicitar comisión
          </Button>
        }
      />

      {gestor && (
        <Tabs<Alcance>
          label="Qué comisiones ver"
          value={alcance}
          onChange={(v) => filtrar({ alcance: v === 'todas' ? 'todas' : null, docente: null })}
          items={[
            { value: 'propias', label: 'Mis comisiones' },
            { value: 'todas', label: 'Todo el profesorado' },
          ]}
        />
      )}

      <div className="toolbar">
        <Select aria-label="Filtrar por estado" className="select-inline" value={estado} onChange={(e) => filtrar({ estado: e.target.value })}>
          <option value="">Todos los estados</option>
          {ESTADOS_FILTRO.filter((s) => s !== 'pendiente_justificante').map((s) => (
            <option key={s} value={s}>
              {ESTADO_EXPEDIENTE[s].label}
            </option>
          ))}
        </Select>
        {alcance === 'todas' && (
          <Select aria-label="Filtrar por docente" className="select-inline" value={docente} onChange={(e) => filtrar({ docente: e.target.value })}>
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
            rowKey={(c) => c.id}
            caption="Comisiones de servicio"
            onRowClick={(c) => setParam({ comision: c.id }, false)}
            empty={
              <EmptyState
                icon={Briefcase}
                title={estado || docente ? 'Ninguna comisión coincide con los filtros' : 'No hay comisiones registradas'}
                action={
                  <Button icon={Plus} onClick={() => setParam({ nueva: '1' }, false)}>
                    Solicitar comisión
                  </Button>
                }
              >
                {estado || docente ? 'Cambia el estado o el docente.' : 'Cuando solicites una comisión de servicio aparecerá aquí.'}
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

      <ComisionDetalle
        comision={seleccionada}
        franjas={franjas.data}
        onClose={() => setParam({ comision: null })}
        onUpdated={actualizar}
      />

      {nueva && (
        <NuevaComisionModal
          onClose={() => setParam({ nueva: null })}
          onCreated={(c) => {
            toast.ok('Comisión registrada')
            detalle.setData(c)
            setPage(1)
            void lista.reload()
            setParam({ nueva: null, comision: c.id }, false)
          }}
        />
      )}
    </>
  )
}
