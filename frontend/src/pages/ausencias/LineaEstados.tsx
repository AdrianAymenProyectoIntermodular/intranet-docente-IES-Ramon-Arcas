import { Check } from 'lucide-react'
import { ESTADO_EXPEDIENTE, pasosExpediente } from '../../lib/expedientes'
import type { AusenciaTipo, ExpedienteEstado } from '../../services/types'

/**
 * Línea de estados de un expediente (ausencia o comisión). `tipo` null = comisión. Una anulada
 * muestra los pasos sin marcar: el aviso de anulación lo pinta el detalle.
 */
export function LineaEstados({ estado, tipo }: { estado: ExpedienteEstado; tipo: AusenciaTipo | null }) {
  const pasos = pasosExpediente(tipo)
  const actual = pasos.indexOf(estado)
  return (
    <ol className="stepper" aria-label="Estado del expediente">
      {pasos.map((paso, i) => {
        const hecho = estado !== 'anulada' && (i < actual || estado === 'firmada')
        const esActual = i === actual && estado !== 'firmada'
        return (
          <li
            key={paso}
            className={['step', hecho && 'is-done', esActual && 'is-current'].filter(Boolean).join(' ')}
            aria-current={esActual ? 'step' : undefined}
          >
            <span className="step-dot" aria-hidden>
              {hecho && <Check size={12} />}
            </span>
            <span className="step-label">{ESTADO_EXPEDIENTE[paso].label}</span>
          </li>
        )
      })}
    </ol>
  )
}
