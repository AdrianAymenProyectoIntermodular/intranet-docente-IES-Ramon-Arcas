/** Versión del texto informativo de Perfil (spec F4-02 §6). */
export const VERSION_INFORMACION = '2026-12-17'

const MSG_NO_COMPLETADA = 'No se ha completado la conexión con Google Calendar'
const ESPERA_GIS_MS = 10_000

type Opciones = {
  clientId: string
  ambitos: string[]
  state: string
  forzarConsentimiento?: boolean
}

/** Espera a que Google Identity Services esté cargado (el script se carga en index.html). */
function esperarGoogle(): Promise<NonNullable<Window['google']>> {
  return new Promise((resolve, reject) => {
    if (window.google) {
      resolve(window.google)
      return
    }
    const inicio = Date.now()
    const timer = window.setInterval(() => {
      if (window.google) {
        window.clearInterval(timer)
        resolve(window.google)
      } else if (Date.now() - inicio > ESPERA_GIS_MS) {
        window.clearInterval(timer)
        reject(new Error(MSG_NO_COMPLETADA))
      }
    }, 200)
  })
}

/**
 * Abre la ventana de Google (flujo de código) y devuelve el `code`.
 * Comprueba que el `state` devuelto coincide con el enviado (CSRF en cliente).
 */
export async function pedirCodigoGoogle({
  clientId,
  ambitos,
  state,
  forzarConsentimiento = false,
}: Opciones): Promise<string> {
  const google = await esperarGoogle()
  return new Promise<string>((resolve, reject) => {
    const cliente = google.accounts.oauth2.initCodeClient({
      client_id: clientId,
      scope: ambitos.join(' '),
      ux_mode: 'popup',
      state,
      include_granted_scopes: true,
      select_account: true,
      prompt: forzarConsentimiento ? 'consent' : undefined,
      callback: (response) => {
        if (response.error || !response.code || response.state !== state) {
          reject(new Error(MSG_NO_COMPLETADA))
          return
        }
        resolve(response.code)
      },
      error_callback: () => reject(new Error(MSG_NO_COMPLETADA)),
    })
    cliente.requestCode()
  })
}
