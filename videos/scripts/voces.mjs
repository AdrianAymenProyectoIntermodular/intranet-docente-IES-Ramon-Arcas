// Lista las voces prediseñadas masculinas (las únicas que el plan gratuito puede usar por API) y el saldo de caracteres.
import { elevenlabs } from './elevenlabs.mjs'
const { voices } = await elevenlabs.voices.getAll()
for (const v of voices.filter((v) => v.category === 'premade' && v.labels?.gender === 'male'))
  console.log(v.voiceId, v.name, JSON.stringify(v.labels))
const s = await elevenlabs.user.subscription.get()
console.log(`Plan ${s.tier}: ${s.characterCount}/${s.characterLimit} caracteres usados`)
