// Captura cada ruta para revisar la interfaz antes de escribir los guiones.
import { chromium } from 'playwright'
import { abrirSesion } from './sesion.mjs'
const rutas = process.argv.slice(2)
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1600, height: 900 }, locale: 'es-ES', serviceWorkers: 'block' })
await ctx.addCookies([abrirSesion()])
const page = await ctx.newPage()
for (const r of rutas) {
  await page.goto('http://localhost:5174/' + r)
  await page.waitForTimeout(1800)
  const f = 'capturas/' + (r.replace(/[/?=#]/g, '_') || 'inicio') + '.png'
  await page.screenshot({ path: f, fullPage: true })
  console.log('=== ' + r + '\n' + (await page.locator('main').innerText()).slice(0, 1400))
}
await browser.close()
