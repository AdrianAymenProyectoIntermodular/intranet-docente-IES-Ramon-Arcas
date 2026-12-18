// Muestras cortas en castellano con las voces masculinas candidatas (plan gratuito: voces prediseñadas).
import { createWriteStream } from 'node:fs'
import { Readable } from 'node:stream'
import { finished } from 'node:stream/promises'
import { elevenlabs } from './elevenlabs.mjs'

const TEXTO = 'Registrar un retraso te lleva diez segundos: eliges al alumno, confirmas la hora y listo.'
const VOCES = { daniel: 'onwK4e9ZLuTAKqWW03F9', george: 'JBFqnCBsd6RMkjVDRZzb', brian: 'nPczCjzI2devNBz1zQrb', liam: 'TX3LPaxmHKxFdv7VOQHJ' }

for (const [nombre, id] of Object.entries(VOCES)) {
  const audio = await elevenlabs.textToSpeech.convert(id, { text: TEXTO, modelId: 'eleven_v4', languageCode: 'es' })
  await finished(Readable.fromWeb(audio).pipe(createWriteStream(`muestras/${nombre}.mp3`)))
  console.log(`muestras/${nombre}.mp3`)
}
const s = await elevenlabs.user.subscription.get()
console.log(`Gastados ${s.characterCount}/${s.characterLimit}`)
