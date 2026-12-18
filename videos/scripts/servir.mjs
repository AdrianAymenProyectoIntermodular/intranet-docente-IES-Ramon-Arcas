// Frontend de la intranet para grabar los vídeos: puerto 5174 contra el backend aislado de vídeos (8001).
import { spawn } from 'node:child_process'
const frontend = new URL('../../frontend/', import.meta.url)
spawn('npm', ['run', 'dev', '--', '--port', '5174', '--strictPort'], {
  cwd: frontend,
  stdio: 'inherit',
  shell: true,
  env: { ...process.env, VITE_API_BASE_URL: 'http://localhost:8001' },
})
