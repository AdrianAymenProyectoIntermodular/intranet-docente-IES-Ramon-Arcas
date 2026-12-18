// Renderiza los vídeos con Remotion a out/<id>.mp4 (1920×1080, 30 fps, H.264 + AAC).
//
// Uso: node scripts/render.mjs <id> [<id> ...]   (o "todos")
// Requiere public/grabaciones/<id>/ (npm run grabar) y public/voz/<id>/ (npm run voz).
import { execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { GUIONES } from '../guiones.mjs'

const pedidos = process.argv.slice(2)
const lista = pedidos.includes('todos') ? GUIONES.filter((g) => !g.bloqueado) : GUIONES.filter((g) => pedidos.includes(g.id))
if (!lista.length) {
  console.error('Indica ids de guiones.mjs o "todos"')
  process.exit(1)
}
mkdirSync(new URL('../out/', import.meta.url), { recursive: true })
for (const { id } of lista) {
  console.log(`▶ ${id}`)
  // Las props van en un archivo: las comillas de un JSON en línea no sobreviven al shell de Windows.
  writeFileSync(new URL(`../out/props-${id}.json`, import.meta.url), JSON.stringify({ id }))
  execFileSync(
    'npx',
    ['remotion', 'render', 'src/index.ts', 'Reel', `out/${id}.mp4`, `--props=out/props-${id}.json`, '--crf=23', '--log=error'],
    { cwd: new URL('../', import.meta.url), stdio: 'inherit', shell: true },
  )
}
