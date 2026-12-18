/** Prefijo de las cachés del service worker (`public/sw.js`). */
const PREFIJO_CACHE = 'intranet-shell-'

/**
 * El service worker solo se usa en el build de producción (F4-01 RF-1). En desarrollo guardaría el
 * `index.html` de Vite y, con el servidor parado, la página se quedaría en blanco al recargar.
 */
export function swHabilitado(): boolean {
  return import.meta.env.PROD
}

/** Registra el service worker. Devuelve null si no hay soporte, en desarrollo o si falla; nunca lanza. */
export async function registrarServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!swHabilitado() || typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return null
  try {
    return await navigator.serviceWorker.register('/sw.js', { scope: '/' })
  } catch {
    return null
  }
}

/**
 * Solo desarrollo (F4-01 RF-1b): da de baja los service workers de este origen y borra sus cachés,
 * para que uno registrado en una sesión anterior deje de servir páginas. Nunca lanza.
 */
export async function desactivarServiceWorkerDesarrollo(): Promise<void> {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
  try {
    const registros = await navigator.serviceWorker.getRegistrations()
    await Promise.all(registros.map((r) => r.unregister()))
    if (typeof caches !== 'undefined') {
      const nombres = await caches.keys()
      await Promise.all(nombres.filter((n) => n.startsWith(PREFIJO_CACHE)).map((n) => caches.delete(n)))
    }
  } catch {
    // Mejor esfuerzo: en desarrollo no debe impedir arrancar la aplicación.
  }
}
