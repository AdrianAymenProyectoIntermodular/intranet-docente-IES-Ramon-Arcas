import { useCallback, useEffect, useSyncExternalStore } from 'react'
import { esServicioNoDisponible, fetchNotificaciones } from '../services/notificaciones'

/** Evento de ventana que la bandeja despacha tras cambiar el estado leída/no leída. */
export const EVENTO_NOTIFICACIONES = 'intranet:notificaciones-cambiadas'

const INTERVALO_MS = 60_000

// Almacén compartido a nivel de módulo: una sola petición y un solo temporizador
// aunque haya varios consumidores (Sidebar, MobileNav). Solo vive mientras haya alguno montado.
let valor: number | null = null
let disponible = true
let suscriptores = 0
let generacion = 0
let enVuelo = false
let pendiente = false
let temporizador: ReturnType<typeof setInterval> | undefined
const oyentes = new Set<() => void>()

function emitir(nuevo: number | null) {
  if (nuevo === valor) return
  valor = nuevo
  oyentes.forEach((o) => o())
}

async function refrescarAhora(): Promise<void> {
  if (suscriptores === 0) return
  if (enVuelo) {
    pendiente = true
    return
  }
  enVuelo = true
  const gen = generacion
  try {
    const r = await fetchNotificaciones({ leida: false, limit: 1 })
    if (gen !== generacion) return
    disponible = true
    emitir(r.no_leidas)
  } catch (e) {
    if (gen !== generacion) return
    if (esServicioNoDisponible(e)) {
      disponible = false
      emitir(null)
    }
    // Otros errores (red, 5xx): se conserva el último valor conocido.
  } finally {
    if (gen === generacion) {
      enVuelo = false
      if (pendiente) {
        pendiente = false
        void refrescarAhora()
      }
    }
  }
}

function alVolverVisible() {
  if (document.visibilityState === 'visible') void refrescarAhora()
}
function alCambiarEstado() {
  void refrescarAhora()
}
function alMensajeSw(ev: MessageEvent) {
  const datos = ev.data as { tipo?: string } | null
  if (datos?.tipo === 'notificacion-recibida') void refrescarAhora()
}

function arrancar() {
  document.addEventListener('visibilitychange', alVolverVisible)
  window.addEventListener(EVENTO_NOTIFICACIONES, alCambiarEstado)
  if ('serviceWorker' in navigator) navigator.serviceWorker.addEventListener('message', alMensajeSw)
  temporizador = setInterval(() => {
    // Sin sondeo con la pestaña oculta ni contra un servicio que respondió 404/405.
    if (document.visibilityState === 'visible' && disponible) void refrescarAhora()
  }, INTERVALO_MS)
  void refrescarAhora()
}

function parar() {
  document.removeEventListener('visibilitychange', alVolverVisible)
  window.removeEventListener(EVENTO_NOTIFICACIONES, alCambiarEstado)
  if ('serviceWorker' in navigator) navigator.serviceWorker.removeEventListener('message', alMensajeSw)
  if (temporizador !== undefined) clearInterval(temporizador)
  temporizador = undefined
  generacion += 1
  enVuelo = false
  pendiente = false
  disponible = true
  valor = null
}

function suscribir(oyente: () => void) {
  oyentes.add(oyente)
  return () => {
    oyentes.delete(oyente)
  }
}

/** Contador de notificaciones sin leer (`null` = servicio no disponible → sin insignia). */
export function useNoLeidas(): { noLeidas: number | null; refrescar: () => void } {
  const noLeidas = useSyncExternalStore(suscribir, () => valor, () => null)

  useEffect(() => {
    suscriptores += 1
    if (suscriptores === 1) arrancar()
    else void refrescarAhora()
    return () => {
      suscriptores -= 1
      if (suscriptores === 0) parar()
    }
  }, [])

  const refrescar = useCallback(() => {
    void refrescarAhora()
  }, [])

  return { noLeidas, refrescar }
}
