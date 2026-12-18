import { registrarServiceWorker, swHabilitado } from './pwa'
import { borrarSuscripcion, crearSuscripcion } from '../services/notificaciones'

export type EstadoPush = 'no-soportado' | 'bloqueado' | 'inactivo' | 'activo'

const CLAVE_SUSCRIPCION = 'intranet.push.suscripcion_id'
const CLAVE_PROPIETARIO = 'intranet.push.suscripcion_usuario'
const MSG_SUSCRIPCION_FALLIDA =
  'Este navegador no ha podido activar los avisos push. Comprueba que el servicio de notificaciones push del navegador está habilitado.'

function clavePublica(): string {
  return (import.meta.env.VITE_VAPID_PUBLIC_KEY ?? '').trim()
}

/** Hay clave VAPID configurada (si no, el panel muestra «no configurados»). */
export function pushConfigurado(): boolean {
  return clavePublica() !== ''
}

function hayApis(): boolean {
  return (
    swHabilitado() &&
    typeof navigator !== 'undefined' &&
    'serviceWorker' in navigator &&
    typeof window !== 'undefined' &&
    'PushManager' in window &&
    'Notification' in window
  )
}

/** Convierte una clave base64url (VAPID) a bytes para `applicationServerKey`. */
export function urlBase64ToUint8Array(b64: string): Uint8Array<ArrayBuffer> {
  const padding = '='.repeat((4 - (b64.length % 4)) % 4)
  const base64 = (b64 + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(base64)
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i)
  return out
}

/** Etiqueta corta «<navegador> en <sistema>» (nunca el user agent completo; ≤ 100 caracteres). */
export function etiquetaDispositivo(ua: string): string {
  if (!ua) return 'Dispositivo desconocido'
  let navegador = 'Navegador'
  if (/Edg(e|A|iOS)?\//.test(ua)) navegador = 'Edge'
  else if (/OPR\/|Opera/.test(ua)) navegador = 'Opera'
  else if (/Firefox\/|FxiOS\//.test(ua)) navegador = 'Firefox'
  else if (/Chrome\/|CriOS\//.test(ua)) navegador = 'Chrome'
  else if (/Safari\//.test(ua)) navegador = 'Safari'

  let sistema = ''
  if (/iPhone|iPad|iPod/.test(ua)) sistema = 'iOS'
  else if (/Android/.test(ua)) sistema = 'Android'
  else if (/Windows/.test(ua)) sistema = 'Windows'
  else if (/Mac OS X|Macintosh/.test(ua)) sistema = 'macOS'
  else if (/CrOS/.test(ua)) sistema = 'ChromeOS'
  else if (/Linux|X11/.test(ua)) sistema = 'Linux'

  return (sistema ? `${navegador} en ${sistema}` : navegador).slice(0, 100)
}

function mismaClave(actual: ArrayBuffer | null | undefined, esperada: Uint8Array): boolean {
  if (!actual) return false
  const a = new Uint8Array(actual)
  return a.length === esperada.length && a.every((b, i) => b === esperada[i])
}

/** Registro actual del SW o null. Nunca usa `ready`, que no se resuelve si no hay SW registrado. */
async function registroActual(): Promise<ServiceWorkerRegistration | null> {
  return (await navigator.serviceWorker.getRegistration()) ?? null
}

async function suscripcionActual(): Promise<PushSubscription | null> {
  const reg = await registroActual()
  return reg ? reg.pushManager.getSubscription() : null
}

/** Servidor de desarrollo: sin service worker no hay avisos push (F4-01 RF-1b). */
export function pushSoloEnProduccion(): boolean {
  return !swHabilitado()
}

/** Falta la clave VAPID en el build (mensaje distinto a «navegador sin soporte»). */
export function faltaClaveVapid(): boolean {
  return !pushConfigurado()
}

/** El navegador dispone de las APIs necesarias. */
export function navegadorSoportaPush(): boolean {
  return hayApis()
}

export async function estadoPush(): Promise<EstadoPush> {
  if (!hayApis() || !pushConfigurado()) return 'no-soportado'
  if (Notification.permission === 'denied') return 'bloqueado'
  try {
    const sub = await suscripcionActual()
    return sub && localStorage.getItem(CLAVE_SUSCRIPCION) ? 'activo' : 'inactivo'
  } catch {
    return 'inactivo'
  }
}

/**
 * Pide permiso, suscribe en el navegador y registra la suscripción en el servidor.
 * Si el servidor falla, deshace la suscripción del navegador y relanza el error.
 */
export async function activarPush(usuarioId: string): Promise<EstadoPush> {
  if (!hayApis() || !pushConfigurado()) return 'no-soportado'
  const permiso = await Notification.requestPermission()
  if (permiso === 'denied') return 'bloqueado'
  if (permiso !== 'granted') return 'inactivo'

  const reg = (await registroActual()) ?? (await registrarServiceWorker())
  if (!reg) throw new Error('No se ha podido registrar el service worker; recarga la página e inténtalo de nuevo.')
  const clave = urlBase64ToUint8Array(clavePublica())
  let existente = await reg.pushManager.getSubscription()
  if (existente && !mismaClave(existente.options?.applicationServerKey, clave)) {
    // Suscripción creada con otra clave VAPID: no sirve, se vuelve a suscribir.
    await existente.unsubscribe().catch(() => false)
    existente = null
  }
  let sub = existente
  if (!sub) {
    try {
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: clave })
    } catch {
      // Servicio push del navegador desactivado o inalcanzable (p. ej. Brave por defecto): el
      // mensaje técnico del navegador (en inglés) no se muestra al usuario.
      throw new Error(MSG_SUSCRIPCION_FALLIDA)
    }
  }
  const json = sub.toJSON()
  const p256dh = json.keys?.p256dh
  const auth = json.keys?.auth
  if (!json.endpoint || !p256dh || !auth) {
    await sub.unsubscribe().catch(() => false)
    throw new Error('El navegador no ha devuelto una suscripción válida.')
  }
  try {
    const creada = await crearSuscripcion({
      endpoint: json.endpoint,
      keys: { p256dh, auth },
      dispositivo: etiquetaDispositivo(navigator.userAgent),
    })
    localStorage.setItem(CLAVE_SUSCRIPCION, creada.id)
    localStorage.setItem(CLAVE_PROPIETARIO, usuarioId)
    return 'activo'
  } catch (e) {
    await sub.unsubscribe().catch(() => false)
    throw e
  }
}

/**
 * Borra la suscripción en servidor y navegador. Sin soporte, sin suscripción y sin id guardado no hace nada.
 * Mejor esfuerzo: si el DELETE falla, la fila en el servidor queda huérfana (el endpoint dejará de ser válido).
 */
export async function desactivarPush(): Promise<void> {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
  const id = localStorage.getItem(CLAVE_SUSCRIPCION)
  let sub: PushSubscription | null = null
  try {
    sub = await suscripcionActual()
  } catch {
    sub = null
  }
  if (!sub && !id) {
    localStorage.removeItem(CLAVE_SUSCRIPCION)
    localStorage.removeItem(CLAVE_PROPIETARIO)
    return
  }
  try {
    if (id) await borrarSuscripcion(id)
  } finally {
    // Aunque el servidor falle, el dispositivo deja de recibir avisos.
    if (sub) await sub.unsubscribe().catch(() => false)
    localStorage.removeItem(CLAVE_SUSCRIPCION)
    localStorage.removeItem(CLAVE_PROPIETARIO)
  }
}

/**
 * Equipo compartido: si la suscripción guardada pertenece a otro usuario (o no se sabe de quién es),
 * se anula en el navegador y se limpian las claves locales. Mejor esfuerzo: nunca lanza.
 */
export async function limpiarSuscripcionAjena(usuarioId: string): Promise<void> {
  try {
    if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
    const id = localStorage.getItem(CLAVE_SUSCRIPCION)
    const propietario = localStorage.getItem(CLAVE_PROPIETARIO)
    if (propietario === usuarioId) return
    if (propietario === null && !id) {
      // Sin datos locales no hay nada que contrastar.
      return
    }
    const reg = await registroActual()
    const sub = reg ? await reg.pushManager.getSubscription() : null
    if (sub) await sub.unsubscribe().catch(() => false)
    localStorage.removeItem(CLAVE_SUSCRIPCION)
    localStorage.removeItem(CLAVE_PROPIETARIO)
  } catch {
    // mejor esfuerzo
  }
}
