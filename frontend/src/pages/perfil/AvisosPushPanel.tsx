import { Bell, BellOff } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useUser } from '../../auth/auth-context'
import { Button } from '../../components/ui/Button'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import { activarPush, desactivarPush, estadoPush, faltaClaveVapid, pushSoloEnProduccion, type EstadoPush } from '../../lib/push'
import { errorMessage } from '../../services/api'
import { esServicioNoDisponible } from '../../services/notificaciones'

const MSG_NO_DISPONIBLE = 'Los avisos se activarán cuando el servidor de notificaciones esté disponible'

export function AvisosPushPanel() {
  const toast = useToast()
  const usuario = useUser()
  const [estado, setEstado] = useState<EstadoPush | null>(null)
  const [ocupado, setOcupado] = useState(false)
  const [aviso, setAviso] = useState<string | null>(null)

  const cargar = useCallback(async () => setEstado(await estadoPush()), [])

  useEffect(() => {
    void cargar()
  }, [cargar])

  const activar = async () => {
    setOcupado(true)
    setAviso(null)
    try {
      const nuevo = await activarPush(usuario.id)
      setEstado(nuevo)
      if (nuevo === 'activo') toast.ok('Avisos activados en este dispositivo')
    } catch (err) {
      if (esServicioNoDisponible(err)) setAviso(MSG_NO_DISPONIBLE)
      else toast.error(errorMessage(err))
      await cargar()
    } finally {
      setOcupado(false)
    }
  }

  const desactivar = async () => {
    setOcupado(true)
    setAviso(null)
    try {
      await desactivarPush()
      toast.ok('Avisos desactivados en este dispositivo')
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      await cargar()
      setOcupado(false)
    }
  }

  return (
    <Panel
      title="Avisos en este dispositivo"
      description="Recibe notificaciones del navegador cuando haya novedades, aunque la intranet esté cerrada."
    >
      <div className="stack" aria-live="polite">
        {estado === null && <p className="subtle">Comprobando el estado de los avisos…</p>}
        {estado === 'no-soportado' && (
          <p className="subtle">
            {pushSoloEnProduccion()
              ? 'Los avisos push solo funcionan con la versión compilada (npm run build y npm run preview).'
              : faltaClaveVapid()
                ? 'Los avisos push no están configurados en este servidor'
                : 'Este navegador no admite avisos push'}
          </p>
        )}
        {estado === 'bloqueado' && (
          <p className="subtle">
            Has bloqueado las notificaciones para este sitio. Para activarlas, permite las notificaciones en la
            configuración del sitio (icono del candado junto a la dirección) y recarga la página.
          </p>
        )}
        {estado === 'inactivo' && <p className="subtle">Los avisos están desactivados en este dispositivo.</p>}
        {estado === 'activo' && <p className="subtle">Los avisos están activados en este dispositivo.</p>}
        {aviso && <p className="subtle">{aviso}</p>}
        {estado === 'inactivo' && (
          <div>
            <Button variant="primary" icon={Bell} onClick={() => void activar()} loading={ocupado}>
              {ocupado ? 'Activando…' : 'Activar avisos'}
            </Button>
          </div>
        )}
        {estado === 'activo' && (
          <div>
            <Button icon={BellOff} onClick={() => void desactivar()} loading={ocupado}>
              {ocupado ? 'Desactivando…' : 'Desactivar avisos'}
            </Button>
          </div>
        )}
      </div>
    </Panel>
  )
}
