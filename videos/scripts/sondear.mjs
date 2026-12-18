// Ayuda para escribir las acciones: abre una ruta, pulsa los botones indicados y vuelca el árbol accesible de <main> o del diálogo.
// Uso: node scripts/sondear.mjs <ruta> ["Texto botón" ...]
import { chromium } from 'playwright'
import { abrirSesion } from './sesion.mjs'
const [ruta, ...botones] = process.argv.slice(2)
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, locale: 'es-ES', serviceWorkers: 'block' })
await ctx.addCookies([abrirSesion()])
const page = await ctx.newPage()
await page.goto('http://localhost:5174/' + ruta)
await page.waitForTimeout(1500)
for (const b of botones) {
  await page.getByRole(b.startsWith('tab:') ? 'tab' : 'button', { name: b.replace(/^tab:/, ''), exact: false }).first().click()
  await page.waitForTimeout(800)
}
const dialogo = page.getByRole('dialog')
const raiz = (await dialogo.count()) ? dialogo.first() : page.locator('main')
console.log(await raiz.ariaSnapshot())
await page.screenshot({ path: 'capturas/sondeo.png' })
await browser.close()
