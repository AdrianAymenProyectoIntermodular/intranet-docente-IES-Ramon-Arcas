import { CalendarCheck, CalendarX } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { Checkbox } from '../../components/ui/Field'
import { Panel } from '../../components/ui/Panel'
import { useToast } from '../../components/ui/toast-context'
import { formatFecha } from '../../lib/format'
import { pedirCodigoGoogle, VERSION_INFORMACION } from '../../lib/googleCalendar'
import { ApiError, errorMessage } from '../../services/api'
import {
  conectarGoogleCalendar,
  desconectarGoogleCalendar,
  fetchEstadoGoogleCalendar,
  iniciarAutorizacionGoogleCalendar,
} from '../../services/googleCalendar'
import type { GoogleCalendarAutorizacion, GoogleCalendarEstado } from '../../services/types'

const MOTIVOS: Record<NonNullable<GoogleCalendarEstado['motivo']>, string> = {
  'autorizacion-revocada':
    'Has retirado el permiso desde tu cuenta de Google o ha caducado. Vuelve a conectar para seguir sincronizando.',
  'credenciales-no-disponibles': 'Hay que volver a conectar la sincronización.',
}

const NO_CONFIGURADO: GoogleCalendarEstado = { estado: 'no-configurado' }

/** El backend responde 422 pidiendo aceptar los permisos cuando Google no devuelve refresh_token. */
function faltaRefreshToken(err: unknown): boolean {
  return err instanceof ApiError && err.status === 422 && err.message.includes('acepta los permisos')
}

export function GoogleCalendarPanel() {
  const toast = useToast()
  const [estado, setEstado] = useState<GoogleCalendarEstado | null>(null)
  const [ocupado, setOcupado] = useState(false)
  const [mostrarInfo, setMostrarInfo] = useState(false)
  const [leido, setLeido] = useState(false)
  const [desconectando, setDesconectando] = useState(false)
  const [auth, setAuth] = useState<GoogleCalendarAutorizacion | null>(null)
  const [forzar, setForzar] = useState(false)

  const cargar = useCallback(async () => {
    try {
      setEstado(await fetchEstadoGoogleCalendar())
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.status === 405)) setEstado(NO_CONFIGURADO)
      else {
        setEstado((actual) => actual ?? NO_CONFIGURADO)
        toast.error(errorMessage(err))
      }
    }
  }, [toast])

  useEffect(() => {
    void cargar()
    // Solo al montar.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // El `state` se pide al servidor al marcar la casilla, ANTES del clic en «Continuar con Google»:
  // así la ventana de Google se abre directamente desde el clic y el navegador no la bloquea.
  const prepararAutorizacion = async () => {
    setAuth(null)
    try {
      setAuth(await iniciarAutorizacionGoogleCalendar(VERSION_INFORMACION))
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const cambiarLeido = (marcado: boolean) => {
    setLeido(marcado)
    if (marcado) void prepararAutorizacion()
    else setAuth(null)
  }

  const cerrarInfo = () => {
    setMostrarInfo(false)
    setLeido(false)
    setAuth(null)
    setForzar(false)
  }

  const conectar = async () => {
    if (!auth) return
    const actual = auth
    setAuth(null) // el state es de un solo uso
    setOcupado(true)
    try {
      const code = await pedirCodigoGoogle({
        clientId: actual.client_id,
        ambitos: actual.ambitos,
        state: actual.state,
        forzarConsentimiento: forzar,
      })
      const nuevo = await conectarGoogleCalendar(code, actual.state)
      setEstado(nuevo)
      cerrarInfo()
      toast.ok('Google Calendar conectado')
    } catch (err) {
      if (faltaRefreshToken(err)) {
        // Se vuelve a pedir el consentimiento completo en el siguiente clic.
        setForzar(true)
        toast.error('Google no ha concedido el permiso necesario. Pulsa de nuevo «Continuar con Google» y acepta los permisos.')
      } else {
        toast.error(errorMessage(err))
      }
      void prepararAutorizacion()
    } finally {
      setOcupado(false)
    }
  }

  const desconectar = async () => {
    try {
      await desconectarGoogleCalendar()
    } catch (err) {
      toast.error(errorMessage(err))
      throw err
    }
    toast.ok('Google Calendar desconectado')
    await cargar()
  }

  const botonConectar = (etiqueta: string) => (
    <Button variant="primary" icon={CalendarCheck} onClick={() => setMostrarInfo(true)}>
      {etiqueta}
    </Button>
  )

  return (
    <Panel
      title="Google Calendar"
      description="Sincroniza tus guardias con un calendario propio en tu cuenta de Google."
    >
      <div className="stack" aria-live="polite">
        {estado === null && <p className="subtle">Comprobando el estado de la sincronización…</p>}
        {estado?.estado === 'no-configurado' && (
          <p className="subtle">La sincronización con Google Calendar no está configurada en este servidor</p>
        )}

        {estado?.estado === 'desconectado' && !mostrarInfo && (
          <>
            <p className="subtle">La sincronización con Google Calendar está desconectada.</p>
            <div>{botonConectar('Conectar Google Calendar')}</div>
          </>
        )}

        {estado?.estado === 'conectado' && (
          <>
            <p className="subtle">
              Conectado con {estado.email ?? 'tu cuenta de Google'}
              {estado.conectado_en ? ` desde el ${formatFecha(estado.conectado_en)}` : ''}.
            </p>
            <p className="subtle">
              Tus guardias se añaden al calendario “{estado.calendario_nombre ?? 'Intranet IES Ramón Arcas'}”
            </p>
            <div>
              <Button icon={CalendarX} onClick={() => setDesconectando(true)}>
                Desconectar
              </Button>
            </div>
          </>
        )}

        {estado?.estado === 'error' && !mostrarInfo && (
          <>
            <p className="subtle">
              {(estado.motivo && MOTIVOS[estado.motivo]) ?? MOTIVOS['credenciales-no-disponibles']}
            </p>
            <div className="row">
              {botonConectar('Volver a conectar')}
              <Button icon={CalendarX} onClick={() => setDesconectando(true)}>
                Desconectar
              </Button>
            </div>
          </>
        )}

        {mostrarInfo && (estado?.estado === 'desconectado' || estado?.estado === 'error') && (
          <>
            <h3>Sincronizar tus guardias con Google Calendar</h3>
            <ul className="stack">
              <li>
                <strong>Qué hace:</strong> la intranet crea en tu cuenta de Google un calendario llamado «Intranet IES
                Ramón Arcas» y añade en él tus guardias. Solo puede ver y modificar ese calendario, nunca los demás.
              </li>
              <li>
                <strong>Qué datos se usan:</strong> tu cuenta de Google (identificador y correo) y un permiso de acceso
                que se guarda cifrado. En los eventos solo aparecen la franja, la hora y el aula; nunca datos del
                alumnado ni de otros docentes.
              </li>
              <li>
                <strong>Responsable:</strong> el IES Ramón Arcas Meca, como responsable de la intranet.
              </li>
              <li>
                <strong>Cuánto tiempo:</strong> el permiso se guarda mientras tengas la sincronización conectada; al
                desconectar se revoca y se borra. Los eventos ya creados se quedan en tu calendario y puedes borrarlos
                tú.
              </li>
              <li>
                <strong>Es voluntario:</strong> la intranet funciona igual sin conectarla. Puedes desconectarla cuando
                quieras desde aquí o desde la configuración de seguridad de tu cuenta de Google.
              </li>
              <li>
                <strong>Tus derechos:</strong> puedes ejercer los derechos de acceso, rectificación y supresión ante la
                dirección del centro.
              </li>
            </ul>
            <Checkbox
              label="He leído la información sobre el tratamiento de mis datos"
              checked={leido}
              onChange={(e) => cambiarLeido(e.target.checked)}
            />
            <div className="row">
              <Button variant="primary" onClick={() => void conectar()} disabled={!leido || !auth} loading={ocupado}>
                {ocupado ? 'Conectando…' : 'Continuar con Google'}
              </Button>
              <Button variant="ghost" onClick={cerrarInfo} disabled={ocupado}>
                Cancelar
              </Button>
            </div>
          </>
        )}
      </div>

      <ConfirmDialog
        open={desconectando}
        onClose={() => setDesconectando(false)}
        title="Desconectar Google Calendar"
        confirmLabel="Desconectar"
        tone="danger"
        onConfirm={desconectar}
      >
        Se dejará de sincronizar y se revocará el permiso. Los eventos ya creados se quedan en tu calendario.
      </ConfirmDialog>
    </Panel>
  )
}
