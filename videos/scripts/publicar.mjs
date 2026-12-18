// Publica los vídeos renderizados en la PWA: copia out/<id>.mp4 a frontend/public/videos/ y extrae su portada
// (el rótulo de entrada a los 1,8 s: sol y título del módulo) como <id>.jpg de 1280×720.
//
// Uso: node scripts/publicar.mjs <id> [<id> ...]   (o "todos")
import { execFileSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { GUIONES } from '../guiones.mjs'

const OUT = new URL('../out/', import.meta.url)
const DESTINO = new URL('../../frontend/public/videos/', import.meta.url)
const pedidos = process.argv.slice(2)
const lista = pedidos.includes('todos') ? GUIONES.filter((g) => !g.bloqueado) : GUIONES.filter((g) => pedidos.includes(g.id))
if (!lista.length) {
  console.error('Indica ids de guiones.mjs o "todos"')
  process.exit(1)
}
mkdirSync(DESTINO, { recursive: true })
for (const { id } of lista) {
  const mp4 = new URL(`${id}.mp4`, OUT)
  if (!existsSync(mp4)) throw new Error(`Falta out/${id}.mp4: renderízalo antes`)
  copyFileSync(mp4, new URL(`${id}.mp4`, DESTINO))
  execFileSync(
    'npx',
    ['remotion', 'ffmpeg', '-y', '-loglevel', 'error', '-ss', '1.8', '-i', fileURLToPath(mp4), '-frames:v', '1', '-vf', 'scale=1280:720', '-q:v', '4', fileURLToPath(new URL(`${id}.jpg`, DESTINO))],
    { cwd: new URL('../', import.meta.url), stdio: 'inherit', shell: true },
  )
  console.log(`✓ ${id}`)
}
