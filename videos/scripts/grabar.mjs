// Graba la intranet escena a escena para un vídeo de la guía de primeros pasos.
//
// Uso: node scripts/grabar.mjs <id> [<id> ...]   (o "todos")
//
// - Reinicia la BD aislada de vídeos (intranet_videos) con seed_demo antes de cada vídeo.
// - Captura fotogramas nítidos con el screencast de Chromium a 1920×1080; la interfaz se amplía con `zoom: 1.5`
//   para que se vea como en una pantalla de 1280×720 (el screencast ignora deviceScaleFactor).
// - Cada escena dura lo que su locución (public/voz/<id>/voz.json); sin voz, se estima por caracteres.
// - Registra clics, movimientos y zonas de foco para que Remotion añada cursor, zooms y subtítulos.
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { chromium } from 'playwright'
import { GUIONES } from '../guiones.mjs'
import { abrirSesion, mongoVideos } from './sesion.mjs'

const BASE = 'http://localhost:5174'
const ZOOM = 1.5
const PUBLIC = new URL('../public/', import.meta.url)
const RAIZ = new URL('../../', import.meta.url)

function reiniciarDatos(preparar) {
  mongoVideos('db.dropDatabase()')
  execFileSync(
    'docker',
    ['exec', 'intranet-videos-backend', 'python', '-m', 'scripts.seed_demo', '--admin-email', 'laura.martinez@demo.intranet'],
    { cwd: RAIZ, stdio: 'ignore' },
  )
  if (preparar) mongoVideos(typeof preparar === 'function' ? preparar() : preparar)
}

function duraciones(id, escenas) {
  const f = new URL(`voz/${id}/voz.json`, PUBLIC)
  if (existsSync(f)) return JSON.parse(readFileSync(f, 'utf8')).escenas.map((e) => e.duracion * 1000)
  return escenas.map((e) => e.texto.length * 68) // ensayo sin voz
}

async function grabar(guion) {
  const { id } = guion
  console.log(`▶ ${id}`)
  reiniciarDatos(guion.preparar)
  const dir = new URL(`grabaciones/${id}/`, PUBLIC)
  rmSync(dir, { recursive: true, force: true })
  mkdirSync(dir, { recursive: true })

  const browser = await chromium.launch({ args: ['--lang=es-ES'] })
  const ctx = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    locale: 'es-ES',
    timezoneId: 'Europe/Madrid',
    serviceWorkers: 'block',
  })
  await ctx.addCookies([abrirSesion()])
  const page = await ctx.newPage()
  // Primera carga fuera de cámara: la grabación empieza ya en la pantalla del módulo.
  await page.goto(BASE + guion.ruta)
  await page.waitForLoadState('networkidle')
  const estilo = `html{zoom:${ZOOM}} *{caret-color:transparent} ::-webkit-scrollbar{width:0;height:0}`
  await page.addInitScript((css) => {
    document.addEventListener('DOMContentLoaded', () => {
      const s = document.createElement('style')
      s.textContent = css
      document.head.append(s)
    })
  }, estilo)
  await page.reload()
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(800)

  const cdp = await ctx.newCDPSession(page)
  const fotogramas = []
  let n = 0
  // metadata.timestamp es hora de pared (s): se alinea con Date.now() de este proceso.
  const inicio = Date.now()
  const ahora = () => Date.now() - inicio
  cdp.on('Page.screencastFrame', async ({ data, metadata, sessionId }) => {
    const ms = Math.max(0, metadata.timestamp * 1000 - inicio)
    const nombre = `f${String(++n).padStart(5, '0')}.jpg`
    writeFileSync(new URL(nombre, dir), Buffer.from(data, 'base64'))
    fotogramas.push({ t: Math.round(ms), f: nombre })
    await cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {})
  })
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: 1920, maxHeight: 1080 })
  // Fuerza un primer fotograma (el screencast solo emite cuando algo se repinta).
  await page.evaluate(() => {
    document.body.style.outline = '1px solid transparent'
  })
  await page.waitForTimeout(400)

  const eventos = []
  let raton = { x: 960, y: 600 }
  const caja = async (loc) => {
    await loc.scrollIntoViewIfNeeded().catch(() => {})
    const b = await loc.boundingBox()
    if (!b) throw new Error(`Elemento sin caja: ${loc}`)
    return b
  }
  const aVideo = (b) => ({ x: b.x, y: b.y, w: b.width, h: b.height })
  const moverA = async (x, y) => {
    const desde = raton
    const t = ahora()
    const pasos = 24
    for (let i = 1; i <= pasos; i++) {
      const k = i / pasos
      const e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2
      await page.mouse.move(desde.x + (x - desde.x) * e, desde.y + (y - desde.y) * e)
      await page.waitForTimeout(16)
    }
    raton = { x, y }
    eventos.push({ tipo: 'mover', t, fin: ahora(), desde, hasta: { x, y } })
  }

  const h = {
    page,
    pausa: (ms) => page.waitForTimeout(ms),
    /** Zoom suave hacia un elemento durante `ms` (por defecto, hasta el siguiente foco o fin de escena). */
    foco: async (loc, { zoom = 1.6, ms } = {}) => {
      const b = await caja(loc)
      eventos.push({ tipo: 'foco', t: ahora(), caja: aVideo(b), zoom, ms })
    },
    soltar: () => eventos.push({ tipo: 'soltar', t: ahora() }),
    apuntar: async (loc) => {
      const b = await caja(loc)
      await moverA(b.x + b.width / 2, b.y + b.height / 2)
    },
    clic: async (loc, { zoom } = {}) => {
      const b = await caja(loc)
      if (zoom) eventos.push({ tipo: 'foco', t: ahora(), caja: aVideo(b), zoom })
      await moverA(b.x + b.width / 2, b.y + b.height / 2)
      eventos.push({ tipo: 'clic', t: ahora(), x: b.x + b.width / 2, y: b.y + b.height / 2 })
      // Con `zoom` en <html>, Playwright a veces no da por «estable» un botón al pie de un diálogo con scroll:
      // si el clic normal no entra en 1,5 s, se lanza el clic del DOM sobre el mismo elemento.
      await loc.click({ timeout: 1500 }).catch(() => loc.evaluate((el) => el.click()))
      await page.waitForTimeout(350)
    },
    escribir: async (loc, texto, { zoom } = {}) => {
      await h.clic(loc, { zoom })
      await loc.pressSequentially(texto, { delay: 32 })
    },
    fecha: async (loc, iso, { zoom } = {}) => {
      await h.clic(loc, { zoom })
      await loc.fill(iso)
    },
    elegir: async (loc, valor, { zoom } = {}) => {
      await h.clic(loc, { zoom })
      await loc.selectOption(valor)
    },
    desplazar: async (dy) => {
      const pasos = 20
      for (let i = 0; i < pasos; i++) {
        await page.mouse.wheel(0, dy / pasos)
        await page.waitForTimeout(20)
      }
      await page.waitForTimeout(300)
    },
  }

  const durs = duraciones(id, guion.escenas)
  const escenas = []
  for (const [i, escena] of guion.escenas.entries()) {
    const ini = ahora()
    try {
      if (escena.accion) await escena.accion(h)
    } catch (e) {
      await page.screenshot({ path: `capturas/error-${id}.png` })
      console.log(`  ✗ escena ${i + 1}: ${e.message.split('\n')[0]}`)
      console.log((await page.locator('body').ariaSnapshot()).split('\n').filter((l) => !l.includes('option "')).slice(-25).join('\n'))
      await browser.close()
      throw e
    }
    const resto = ini + durs[i] + 300 - ahora()
    if (resto > 0) await page.waitForTimeout(resto)
    escenas.push({ inicio: ini, fin: ahora() })
    console.log(`  escena ${i + 1}: ${((ahora() - ini) / 1000).toFixed(1)} s (voz ${(durs[i] / 1000).toFixed(1)} s)`)
  }
  await page.waitForTimeout(300)
  await cdp.send('Page.stopScreencast')
  await browser.close()

  const datos = { id, ancho: 1920, alto: 1080, duracion: ahora(), escenas, eventos, fotogramas }
  writeFileSync(new URL('grabacion.json', dir), JSON.stringify(datos))
  console.log(`  ${fotogramas.length} fotogramas, ${(datos.duracion / 1000).toFixed(1)} s`)
}

const pedidos = process.argv.slice(2)
const lista = pedidos.includes('todos') ? GUIONES.filter((g) => !g.bloqueado) : GUIONES.filter((g) => pedidos.includes(g.id))
if (!lista.length) {
  console.error('Indica ids de guiones.mjs o "todos"')
  process.exit(1)
}
for (const g of lista) await grabar(g)
