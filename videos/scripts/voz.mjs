// Genera la locución de cada escena con ElevenLabs (voz Liam, eleven_v4, castellano) y sus marcas de tiempo.
//
// Uso:
//   node scripts/voz.mjs --coste            → caracteres de cada guion y saldo del mes (no gasta nada)
//   node scripts/voz.mjs <id> [<id> ...]    → genera (o reutiliza) la voz de esos guiones
//   node scripts/voz.mjs todos
//
// Salida: public/voz/<id>/eN.mp3 y public/voz/<id>/voz.json (texto, duración y tiempos por palabra).
// Una escena cuyo texto no ha cambiado no se vuelve a generar: el plan gratuito da 10.000 caracteres al mes.
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { GUIONES } from '../guiones.mjs'
import { elevenlabs } from './elevenlabs.mjs'

export const VOZ = { nombre: 'Liam', id: 'TX3LPaxmHKxFdv7VOQHJ', modelo: 'eleven_v4', idioma: 'es' }
const AJUSTES = { stability: 0.45, similarityBoost: 0.8 }
const PUBLIC = new URL('../public/', import.meta.url)

const huella = (texto) => createHash('sha256').update(JSON.stringify([VOZ, AJUSTES, texto])).digest('hex').slice(0, 16)

/** Agrupa la alineación por caracteres en palabras con su inicio y fin (s). */
function palabras({ characters, characterStartTimesSeconds: ini, characterEndTimesSeconds: fin }) {
  const out = []
  let actual = null
  characters.forEach((c, i) => {
    if (/\s/.test(c)) {
      actual = null
      return
    }
    if (!actual) {
      actual = { w: '', ini: ini[i], fin: fin[i] }
      out.push(actual)
    }
    actual.w += c
    actual.fin = fin[i]
  })
  return out
}

async function generar(guion) {
  const dir = new URL(`voz/${guion.id}/`, PUBLIC)
  mkdirSync(dir, { recursive: true })
  const fjson = new URL('voz.json', dir)
  const previo = existsSync(fjson) ? JSON.parse(readFileSync(fjson, 'utf8')) : { escenas: [] }
  const escenas = []
  let gastados = 0
  for (const [i, { texto }] of guion.escenas.entries()) {
    const archivo = `e${i + 1}.mp3`
    const h = huella(texto)
    const ya = previo.escenas.find((e) => e.huella === h && e.archivo === archivo)
    if (ya && existsSync(new URL(archivo, dir))) {
      escenas.push(ya)
      continue
    }
    const r = await elevenlabs.textToSpeech.convertWithTimestamps(VOZ.id, {
      text: texto,
      modelId: VOZ.modelo,
      languageCode: VOZ.idioma,
      voiceSettings: AJUSTES,
      previousText: guion.escenas[i - 1]?.texto,
      nextText: guion.escenas[i + 1]?.texto,
      outputFormat: 'mp3_44100_128',
    })
    writeFileSync(new URL(archivo, dir), Buffer.from(r.audioBase64, 'base64'))
    const ps = palabras(r.alignment)
    const duracion = Math.round((ps.at(-1).fin + 0.2) * 100) / 100
    escenas.push({ texto, archivo, huella: h, duracion, palabras: ps })
    gastados += texto.length
  }
  writeFileSync(fjson, JSON.stringify({ voz: VOZ, escenas }, null, 1))
  const total = escenas.reduce((s, e) => s + e.duracion, 0)
  console.log(`${guion.id}: ${escenas.length} escenas, ${total.toFixed(1)} s de voz, ${gastados} caracteres gastados`)
}

const args = process.argv.slice(2)
if (args.includes('--coste')) {
  let suma = 0
  for (const g of GUIONES) {
    const n = g.escenas.reduce((s, e) => s + e.texto.length, 0)
    suma += g.bloqueado ? 0 : n
    console.log(`${g.id.padEnd(16)} ${String(n).padStart(4)} caracteres${g.bloqueado ? ' (bloqueado, no se genera)' : ''}`)
  }
  const s = await elevenlabs.user.subscription.get()
  console.log(`Total ${suma} · saldo ${s.characterLimit - s.characterCount} de ${s.characterLimit} (plan ${s.tier})`)
} else {
  const lista = args.includes('todos') ? GUIONES.filter((g) => !g.bloqueado) : GUIONES.filter((g) => args.includes(g.id))
  if (!lista.length) {
    console.error('Indica ids de guiones.mjs, "todos" o --coste')
    process.exit(1)
  }
  for (const g of lista) await generar(g)
}
