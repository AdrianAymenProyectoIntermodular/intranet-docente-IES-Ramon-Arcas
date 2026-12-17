// Service worker de la intranet (F4-01). JavaScript plano, sin imports.
// Solo cachea el shell de la app; nunca la API ni peticiones con Authorization.

// Subir la versión de CACHE a mano cuando cambien sw.js, iconos, logos o el manifest.
const CACHE = 'intranet-shell-v3'
const PRECACHE = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-512-maskable.png',
  '/sol.png',
  '/logoIES3.png',
]
const DESTINO_POR_DEFECTO = '/notificaciones'

// Solo rutas relativas del propio origen: empiezan por «/» y no por «//».
// Se resuelve con el parser de URL (trata «\», tabuladores y saltos como el navegador)
// y se exige que el origen resultante sea el propio.
function destinoSeguro(url, origen) {
  if (typeof url !== 'string' || !url.startsWith('/')) return DESTINO_POR_DEFECTO
  try {
    const base = origen || self.location.origin
    const u = new URL(url, base)
    const ruta = u.pathname + u.search + u.hash
    // Tras quitar «.»/«..», la ruta no puede empezar por «//» (sería protocol-relative).
    if (u.origin === base && !ruta.startsWith('//')) return ruta
  } catch {
    // URL no válida: destino por defecto
  }
  return DESTINO_POR_DEFECTO
}

function leerPayload(texto) {
  const porDefecto = {
    id: undefined,
    titulo: 'Intranet docente',
    mensaje: 'Tienes una notificación nueva',
    url: DESTINO_POR_DEFECTO,
  }
  let datos
  try {
    datos = JSON.parse(texto)
  } catch {
    return porDefecto
  }
  if (!datos || typeof datos !== 'object' || typeof datos.titulo !== 'string' || !datos.titulo) {
    return porDefecto
  }
  return {
    id: typeof datos.id === 'string' ? datos.id : undefined,
    titulo: datos.titulo,
    mensaje: typeof datos.mensaje === 'string' ? datos.mensaje : '',
    url: destinoSeguro(datos.url),
  }
}

function esRutaCacheable(ruta) {
  return (
    ruta.startsWith('/assets/') ||
    ruta.startsWith('/icons/') ||
    ruta === '/manifest.webmanifest'
  )
}

// Mejor esfuerzo: cachea los /assets/ hasheados que referencia el index.html actual,
// para que la primera visita ya funcione sin conexión. Un fallo aquí no rompe la instalación.
async function precachearAssets(cache) {
  try {
    const res = await fetch('/index.html', { cache: 'no-cache' })
    if (!res.ok) return
    const html = await res.text()
    const urls = new Set()
    for (const m of html.matchAll(/(?:src|href)=["'](\/assets\/[^"'?#\s]+)["']/g)) urls.add(m[1])
    await Promise.all([...urls].map((u) => cache.add(u).catch(() => {})))
  } catch {
    // sin red o HTML inesperado: se cacheará en uso (cache-first)
  }
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(PRECACHE).then(() => precachearAssets(cache)))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((nombres) =>
        Promise.all(nombres.filter((n) => n !== CACHE).map((n) => caches.delete(n))),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET' || request.headers.has('Authorization')) return

  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).then(
        (res) => {
          const tipo = res.headers.get('content-type') || ''
          if (res.ok && tipo.includes('text/html')) {
            // Mantiene el respaldo sin conexión al día en cada navegación con red.
            const copia = res.clone()
            event.waitUntil(
              caches
                .open(CACHE)
                .then((cache) => cache.put('/index.html', copia))
                .catch(() => {}),
            )
          }
          return res
        },
        () => caches.match('/index.html', { ignoreVary: true }).then((r) => r || Response.error()),
      ),
    )
    return
  }

  if (esRutaCacheable(url.pathname)) {
    event.respondWith(
      // ignoreVary: el servidor puede responder con «Vary: Origin» y Vite pide CSS/JS con
      // crossorigin; sin esto un asset cacheado no se encontraría sin conexión.
      caches.match(request, { ignoreVary: true }).then(
        (cacheada) =>
          cacheada ||
          fetch(request).then((respuesta) => {
            if (respuesta.ok) {
              const copia = respuesta.clone()
              event.waitUntil(
                caches
                  .open(CACHE)
                  .then((cache) => cache.put(request, copia))
                  .catch(() => {}),
              )
            }
            return respuesta
          }),
      ),
    )
  }
  // Cualquier otra petición: sin respondWith, pasa directa a la red.
})

self.addEventListener('push', (event) => {
  const texto = event.data ? event.data.text() : ''
  const { id, titulo, mensaje, url } = leerPayload(texto)
  const opciones = {
    body: mensaje,
    icon: '/icons/icon-192.png',
    badge: '/icons/icon-192.png',
    data: { url },
  }
  if (id) opciones.tag = id
  event.waitUntil(
    Promise.all([
      self.registration.showNotification(titulo, opciones),
      self.clients
        .matchAll({ type: 'window', includeUncontrolled: true })
        .then((ventanas) =>
          ventanas.forEach((v) => v.postMessage({ tipo: 'notificacion-recibida' })),
        ),
    ]),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const destino = destinoSeguro(event.notification.data && event.notification.data.url)
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((ventanas) => {
      const abierta = ventanas.find((v) => new URL(v.url).origin === self.location.origin)
      if (abierta) {
        return abierta
          .focus()
          .then((v) => (v && v.navigate ? v.navigate(destino) : undefined))
          .catch(() => self.clients.openWindow(destino))
      }
      return self.clients.openWindow(destino)
    }),
  )
})
