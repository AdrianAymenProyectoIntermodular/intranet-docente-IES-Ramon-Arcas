// Abre una sesión local de la usuaria ficticia de demostración sin pasar por Google:
// crea un refresh opaco en Redis (como hace auth_service.store_refresh) y lo pone como cookie.
// Solo para el entorno local de grabación: backend aislado (puerto 8001, BD intranet_videos) con seed_demo.
import { execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'

export const EMAIL_DEMO = 'laura.martinez@demo.intranet'
const RAIZ = new URL('../../', import.meta.url)

function mongo(js) {
  return execFileSync('docker', ['compose', 'exec', '-T', 'mongo', 'mongosh', 'intranet_videos', '--quiet', '--eval', js], {
    cwd: RAIZ,
    encoding: 'utf8',
  }).trim()
}

/** Ejecuta JS en la BD de vídeos (nunca en la de desarrollo). */
export function mongoVideos(js) {
  return mongo(js)
}

export function abrirSesion() {
  mongo(`db.usuarios.updateOne({email:"${EMAIL_DEMO}"},{$set:{name:"Laura Martínez Gómez",roles:["admin","directiva","jefatura","docente","tutor","responsable_ticket"],competencias:["rmi","compras","rrss"]}})`)
  const id = mongo(`print(db.usuarios.findOne({email:"${EMAIL_DEMO}"})._id.toString())`)
  const token = randomUUID()
  execFileSync('docker', ['compose', 'exec', '-T', 'redis', 'redis-cli', 'SET', `refresh:${token}`, id, 'EX', '86400'], { cwd: RAIZ })
  return { name: 'refresh_token', value: token, domain: 'localhost', path: '/api/v1/auth', httpOnly: true, sameSite: 'Lax' }
}
