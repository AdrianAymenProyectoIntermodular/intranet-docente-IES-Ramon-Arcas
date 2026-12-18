import { Ban } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '../../components/ui/Badge'
import { Notice } from '../../components/ui/Feedback'
import { Modal } from '../../components/ui/Modal'
import { useNombre } from '../../hooks/useNombre'
import { ESTADO_EXPEDIENTE, fechasTexto, horarioTexto, momentoTexto, TIPO_AUSENCIA } from '../../lib/expedientes'
import { formatFechaHora } from '../../lib/format'
import type { Ausencia, ExpedienteBase, Franja } from '../../services/types'
import { LineaEstados } from './LineaEstados'

/** Datos comunes de un expediente (ausencia o comisión) en la cuadrícula del detalle. */
export function DatosExpediente({
  expediente: e,
  franjas,
  children,
}: {
  expediente: ExpedienteBase
  franjas: Franja[] | null
  children?: ReactNode
}) {
  const nombre = useNombre()
  return (
    <dl className="meta-grid">
      <div>
        <dt>Docente</dt>
        <dd>{nombre(e.docente_id, e.docente_nombre)}</dd>
      </div>
      <div>
        <dt>Estado</dt>
        <dd>
          <Badge tone={ESTADO_EXPEDIENTE[e.estado].tone} dot>
            {ESTADO_EXPEDIENTE[e.estado].label}
          </Badge>
        </dd>
      </div>
      <div>
        <dt>Fechas</dt>
        <dd>{fechasTexto(e)}</dd>
      </div>
      <div>
        <dt>Horario</dt>
        <dd>{horarioTexto(e.franjas, franjas)}</dd>
      </div>
      {children}
      {e.registrada_por_id !== e.docente_id && (
        <div>
          <dt>Registrada por</dt>
          <dd>{nombre(e.registrada_por_id, e.registrada_por_nombre)}</dd>
        </div>
      )}
      <div>
        <dt>Registrada</dt>
        <dd>{formatFechaHora(e.creado_en)}</dd>
      </div>
      {e.firmada_en && (
        <div>
          <dt>Firmada</dt>
          <dd>{momentoTexto(e.firmada_en)}</dd>
        </div>
      )}
      <div className="meta-wide">
        <dt>Motivo</dt>
        <dd>{e.motivo ?? <span className="subtle">Sin indicar</span>}</dd>
      </div>
    </dl>
  )
}

export function AvisoAnulada({ expediente: e }: { expediente: ExpedienteBase }) {
  const nombre = useNombre()
  if (e.estado !== 'anulada') return null
  return (
    <Notice tone="aviso" icon={Ban}>
      Anulada el {momentoTexto(e.anulada_en)} por {nombre(e.anulada_por_id, e.anulada_por_nombre)}.
      {e.motivo_anulacion && <> Motivo: {e.motivo_anulacion}</>}
    </Notice>
  )
}

/** Panel lateral con el detalle de una ausencia; `acciones` lo pinta según el estado y quién mira. */
export function AusenciaDetalle({
  ausencia,
  franjas,
  onClose,
  acciones,
}: {
  ausencia: Ausencia | null
  franjas: Franja[] | null
  onClose: () => void
  acciones?: (a: Ausencia) => ReactNode
}) {
  return (
    <Modal
      open={ausencia !== null}
      onClose={onClose}
      variant="drawer"
      title={ausencia ? `Ausencia ${TIPO_AUSENCIA[ausencia.tipo].label.toLowerCase()}` : 'Ausencia'}
      description={ausencia ? fechasTexto(ausencia) : undefined}
    >
      {ausencia && (
        <div className="stack detalle" key={ausencia.id}>
          <LineaEstados estado={ausencia.estado} tipo={ausencia.tipo} />
          <AvisoAnulada expediente={ausencia} />
          <DatosExpediente expediente={ausencia} franjas={franjas}>
            <div>
              <dt>Tipo</dt>
              <dd>{TIPO_AUSENCIA[ausencia.tipo].label}</dd>
            </div>
            {ausencia.actividad && (
              <div>
                <dt>Actividad</dt>
                <dd>{ausencia.actividad}</dd>
              </div>
            )}
          </DatosExpediente>
          {acciones?.(ausencia)}
        </div>
      )}
    </Modal>
  )
}
