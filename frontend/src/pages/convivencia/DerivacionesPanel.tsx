import { DoorOpen, Plus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/Feedback'
import { Panel } from '../../components/ui/Panel'
import { Tabs, type TabItem } from '../../components/ui/Tabs'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { formatFecha } from '../../lib/format'
import { listDerivaciones } from '../../services/convivencia'
import { listFranjas } from '../../services/modulos'
import type { Derivacion, DerivacionVigencia } from '../../services/types'
import { AnularDerivacionModal, DerivacionModal } from './DerivacionModal'
import { etiquetaFranja, soloLectivas } from './utils'

const VIGENCIAS: TabItem<DerivacionVigencia>[] = [
  { value: 'hoy', label: 'Hoy' },
  { value: 'proximas', label: 'Próximas' },
  { value: 'historico', label: 'Histórico' },
]

const VACIO: Record<DerivacionVigencia, string> = {
  hoy: 'No hay derivaciones vigentes hoy',
  proximas: 'No hay derivaciones próximas',
  historico: 'Todavía no hay derivaciones',
}

function EstadoBadge({ d }: { d: Derivacion }) {
  if (d.estado === 'anulada') return <Badge tone="error">Anulada</Badge>
  if (d.finalizada) return <Badge>Finalizada</Badge>
  return <Badge tone="ok">Activa</Badge>
}

/** Listado de derivaciones con alta, edición y anulación (solo jefatura y admin). */
export function DerivacionesPanel() {
  const toast = useToast()
  const [vigencia, setVigencia] = useState<DerivacionVigencia>('hoy')
  const [nueva, setNueva] = useState(false)
  const [editar, setEditar] = useState<Derivacion | null>(null)
  const [anular, setAnular] = useState<Derivacion | null>(null)

  const derivaciones = useApi(() => listDerivaciones({ vigencia }), [vigencia])
  const franjas = useApi(listFranjas)
  const lectivas = useMemo(() => soloLectivas(franjas.data ?? []), [franjas.data])
  const franjaPorId = useMemo(() => new Map(lectivas.map((f) => [f.id, f])), [lectivas])

  const alGuardar = (mensaje: string) => {
    setNueva(false)
    setEditar(null)
    setAnular(null)
    toast.ok(mensaje)
    void derivaciones.reload()
  }

  return (
    <Panel
      title="Derivaciones"
      actions={
        <Button
          size="sm"
          variant="primary"
          icon={Plus}
          onClick={() => setNueva(true)}
          disabled={franjas.loading && !franjas.data}
        >
          Nueva derivación
        </Button>
      }
    >
      <div className="stack">
        <Tabs items={VIGENCIAS} value={vigencia} onChange={setVigencia} label="Vigencia de las derivaciones" />
        {franjas.error && <ErrorState message={franjas.error} onRetry={() => void franjas.reload()} />}
        {derivaciones.loading ? (
          <Skeleton lines={4} />
        ) : derivaciones.error ? (
          <ErrorState message={derivaciones.error} onRetry={() => void derivaciones.reload()} />
        ) : (derivaciones.data ?? []).length === 0 ? (
          <EmptyState icon={DoorOpen} title={VACIO[vigencia]} compact />
        ) : (
          <ul className="conv-lista">
            {(derivaciones.data ?? []).map((d) => {
              const modificable = d.estado === 'activa' && !d.finalizada
              return (
                <li key={d.id} className="conv-derivacion">
                  <div className="row-between">
                    <span>
                      <strong>{d.alumno_nombre}</strong> <span className="subtle">{d.grupo}</span>
                    </span>
                    <EstadoBadge d={d} />
                  </div>
                  <p className="muted">
                    {formatFecha(d.fecha_inicio)}
                    {d.fecha_fin !== d.fecha_inicio && ` – ${formatFecha(d.fecha_fin)}`}
                    {' · '}
                    {d.franjas.length === 0
                      ? 'Día completo'
                      : d.franjas
                          .map((fid) => {
                            const f = franjaPorId.get(fid)
                            return f ? etiquetaFranja(f) : `Franja ${fid}`
                          })
                          .join(' · ')}
                  </p>
                  <p>
                    <span className="subtle">Motivo: </span>
                    {d.motivo}
                  </p>
                  <p>
                    <span className="subtle">Trabajo: </span>
                    {d.trabajo}
                  </p>
                  {d.estado === 'anulada' && d.motivo_anulacion && (
                    <p className="text-error">
                      <span className="subtle">Anulada: </span>
                      {d.motivo_anulacion}
                    </p>
                  )}
                  {modificable && (
                    <div className="row">
                      <Button size="sm" onClick={() => setEditar(d)}>
                        Editar
                      </Button>
                      <Button size="sm" variant="danger" onClick={() => setAnular(d)}>
                        Anular
                      </Button>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>

      {nueva && (
        <DerivacionModal
          derivacion={null}
          franjas={lectivas}
          onClose={() => setNueva(false)}
          onGuardada={() => alGuardar('Derivación creada')}
        />
      )}
      {editar && (
        <DerivacionModal
          derivacion={editar}
          franjas={lectivas}
          onClose={() => setEditar(null)}
          onGuardada={() => alGuardar('Derivación actualizada')}
        />
      )}
      {anular && (
        <AnularDerivacionModal
          derivacion={anular}
          onClose={() => setAnular(null)}
          onAnulada={() => alGuardar('Derivación anulada')}
        />
      )}
    </Panel>
  )
}
