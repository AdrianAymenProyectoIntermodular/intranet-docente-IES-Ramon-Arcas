import type { ReactNode } from 'react'
import { Badge } from '../../components/ui/Badge'
import { ESTADO_GUARDIA } from '../../lib/labels'
import type { Guardia } from '../../services/types'

/** Una guardia: fila en escritorio, tarjeta en móvil (mismo marcado, la CSS decide). */
export function GuardiaItem({
  guardia,
  esMia,
  acciones,
}: {
  guardia: Guardia
  esMia: boolean
  acciones?: ReactNode
}) {
  const estado = ESTADO_GUARDIA[guardia.estado]
  const clase = [guardia.grupo, guardia.asignatura, guardia.aula].filter(Boolean).join(' · ')
  const cubreOtro = guardia.cubre_id !== guardia.asignado_id
  return (
    <li className={['guardia-item', esMia && 'is-mia'].filter(Boolean).join(' ')}>
      <div className="guardia-main">
        <p className="guardia-clase">{clase || 'Clase sin datos'}</p>
        <p className="subtle">Ausente: {guardia.ausente_nombre ?? guardia.ausente_id}</p>
        {guardia.asignado_id && (
          <p className="subtle">Le corresponde: {guardia.asignado_nombre ?? guardia.asignado_id}</p>
        )}
        {cubreOtro && guardia.cubre_id && (
          <p className="subtle">La cubre: {guardia.cubre_nombre ?? guardia.cubre_id}</p>
        )}
        {esMia && <p className="guardia-mia">Te toca cubrirla</p>}
      </div>
      <div className="guardia-side">
        <Badge tone={estado.tone}>{estado.label}</Badge>
        {acciones && <div className="guardia-acciones">{acciones}</div>}
      </div>
    </li>
  )
}
