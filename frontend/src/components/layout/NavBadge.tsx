import { useNoLeidas } from '../../hooks/useNoLeidas'
import { textoContador } from '../../lib/notificaciones'

/** Insignia de no leídas del módulo Notificaciones; no pinta nada si no hay o no está disponible. */
export function NavBadge({ moduloId, className }: { moduloId: string; className?: string }) {
  if (moduloId !== 'notificaciones') return null
  return <Insignia className={className} />
}

function Insignia({ className }: { className?: string }) {
  const { noLeidas } = useNoLeidas()
  if (noLeidas === null || noLeidas <= 0) return null
  return (
    <span className={['nav-badge', className].filter(Boolean).join(' ')}>
      <span aria-hidden>{textoContador(noLeidas)}</span>
      <span className="sr-only">{`${noLeidas} notificaciones sin leer`}</span>
    </span>
  )
}
