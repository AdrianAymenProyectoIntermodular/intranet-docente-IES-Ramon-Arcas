// Cliente de ElevenLabs para la locución de los vídeos.
// La key (ELEVENLABS_API_KEY) vive en el .env de la raíz del repo, que está en .gitignore;
// se carga aquí antes de crear el cliente. Nunca se escribe en el código.
import { ElevenLabsClient } from '@elevenlabs/elevenlabs-js'

process.loadEnvFile(new URL('../../.env', import.meta.url))

export const elevenlabs = new ElevenLabsClient()
