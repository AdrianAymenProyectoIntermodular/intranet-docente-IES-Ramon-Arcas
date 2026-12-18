// Genera las capturas de docs/capturas con un Chromium/Edge headless vía
// Chrome DevTools Protocol (Node >= 22: WebSocket nativo, sin dependencias).
// Mismo enfoque que docs/capturas/capturar.mjs de la Web pública.
//
// Requisitos: stack levantado (docker compose up -d), seed cargado con la cuenta de demostración
//   docker compose exec backend python -m scripts.seed_demo --admin-email demo.admin@iesramonarcas.example
// y la PWA servida (cd frontend && npm run dev).
// Uso: node docs/capturas/capturar.mjs [--base http://localhost:5173] [--api http://localhost:8000]
//                                      [--email demo.admin@iesramonarcas.example] [--browser "ruta\msedge.exe"]
//
// El login real es OAuth con Google y no se puede automatizar: el script pide al backend una sesión
// local de refresco (scripts/sesion_capturas.py, solo desarrollo), la pone como cookie y la PWA
// arranca sola con POST /auth/refresh. Al terminar se cierran todas las sesiones de esa cuenta ficticia.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 ? process.argv[i + 1] : fallback;
};
const BASE = arg('base', 'http://localhost:5173');
const API = arg('api', 'http://localhost:8000');
const EMAIL = arg('email', 'demo.admin@iesramonarcas.example');
const BROWSER =
  arg('browser') ??
  [
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    '/usr/bin/chromium',
    '/usr/bin/google-chrome',
  ].find((p) => existsSync(p));
if (!BROWSER) throw new Error('No se encontró Edge/Chrome; usa --browser');

const DESKTOP = { width: 1280, height: 800, mobile: false };
const MOBILE = { width: 390, height: 844, mobile: true };

/** Pulsa la pestaña con ese texto (role="tab"). */
const pestana = (texto) =>
  `[...document.querySelectorAll('[role="tab"]')].find((t) => t.textContent.trim().startsWith(${JSON.stringify(texto)}))?.click()`;

/**
 * [fichero, ruta, viewport, espera extra en ms (mapas, gráficos), JS a ejecutar antes de capturar]
 * Solo pantallas que el seed llena de datos: guardias y convivencia se añadirán cuando el seed tenga
 * ausencias (Fase 3) y derivaciones. Auditoría no se captura: guarda los inicios de sesión reales de
 * quien haya usado la intranet en local, que no deben acabar en el repositorio.
 */
const SHOTS = [
  ['inicio.png', '/', DESKTOP],
  ['anuncios.png', '/anuncios', DESKTOP],
  ['solicitudes.png', '/solicitudes', DESKTOP],
  ['horario.png', '/horario', DESKTOP],
  ['retrasos.png', '/retrasos', DESKTOP],
  ['fem-mapa.png', '/fem', DESKTOP, 3000, pestana('Mapa')],
  ['direccion.png', '/direccion', DESKTOP, 1000],
  ['usuarios.png', '/admin/usuarios', DESKTOP],
  ['franjas.png', '/admin/horarios', DESKTOP, 0, pestana('Franjas')],
  ['perfil.png', '/perfil', DESKTOP],
  ['inicio-movil.png', '/', MOBILE],
  ['solicitudes-movil.png', '/solicitudes', MOBILE],
  ['horario-movil.png', '/horario', MOBILE],
];

/** Ejecuta el script de sesión dentro del contenedor del backend. */
function sesion(...args) {
  const r = spawnSync('docker', ['compose', 'exec', '-T', 'backend', 'python', '-m', 'scripts.sesion_capturas', ...args], {
    cwd: root,
    encoding: 'utf8',
  });
  if (r.status !== 0) throw new Error(`scripts.sesion_capturas ${args[0]} falló: ${(r.stderr || r.stdout || r.error || '').toString().trim()}`);
  return r.stdout.trim();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const profile = mkdtempSync(join(tmpdir(), 'intranet-capturas-'));
const port = 9300 + Math.floor(Math.random() * 500);
const browser = spawn(BROWSER, [
  '--headless=new',
  `--remote-debugging-port=${port}`,
  `--user-data-dir=${profile}`,
  '--no-first-run',
  '--hide-scrollbars',
  '--force-prefers-reduced-motion',
  '--lang=es-ES',
  'about:blank',
]);

async function cdpTarget() {
  for (let i = 0; i < 50; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((t) => t.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch {
      /* el navegador aún arranca */
    }
    await sleep(200);
  }
  throw new Error('El navegador no expuso DevTools');
}

const ws = new WebSocket(await cdpTarget());
await new Promise((r) => ws.addEventListener('open', r, { once: true }));
let seq = 0;
const pending = new Map();
ws.addEventListener('message', (e) => {
  const msg = JSON.parse(e.data);
  if (msg.id && pending.has(msg.id)) {
    pending.get(msg.id)(msg);
    pending.delete(msg.id);
  }
});
const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, (msg) => (msg.error ? reject(new Error(`${method}: ${msg.error.message}`)) : resolve(msg.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });
const evaluate = async (expression) =>
  (await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result.value;

async function goto(path, viewport, extra = 0) {
  await send('Emulation.setDeviceMetricsOverride', {
    width: viewport.width,
    height: viewport.height,
    deviceScaleFactor: 1,
    mobile: viewport.mobile,
  });
  await send('Page.navigate', { url: BASE + path });
  // SPA: esperar a la cabecera de la página y a que no quede ningún indicador de carga
  let estado = 'cargando';
  for (let i = 0; i < 80; i++) {
    await sleep(250);
    estado = await evaluate(`(() => {
      if (document.readyState !== 'complete') return 'cargando';
      if (document.querySelector('.access-title')) return 'sin-sesion';
      const listo = document.querySelector('.page-header h1, main h1')
        && !document.querySelector('.loading-block, .spinner, [aria-busy="true"]');
      return listo ? 'listo' : 'cargando';
    })()`).catch(() => 'cargando');
    if (estado !== 'cargando') break;
  }
  if (estado === 'sin-sesion') throw new Error(`${path}: la PWA muestra la pantalla de acceso (¿sesión no válida?)`);
  if (estado !== 'listo') throw new Error(`${path}: la página no terminó de cargar`);
  await sleep(700 + extra); // animaciones de entrada, fuentes y teselas del mapa
}

const token = sesion('crear', '--email', EMAIL);
try {
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Network.enable');
  // Fechas y campos <input type="date"> en castellano, como los ve el profesorado.
  await send('Emulation.setLocaleOverride', { locale: 'es-ES' });
  await send('Emulation.setTimezoneOverride', { timezoneId: 'Europe/Madrid' });
  await send('Network.setCookie', {
    name: 'refresh_token',
    value: token,
    url: `${API}/api/v1/auth`,
    path: '/api/v1/auth',
    httpOnly: true,
    sameSite: 'Lax',
  });
  for (const [file, path, viewport, extra, accion] of SHOTS) {
    await goto(path, viewport, accion ? 0 : extra);
    if (accion) {
      await evaluate(accion);
      await sleep(700 + (extra ?? 0));
    }
    const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    writeFileSync(join(here, file), Buffer.from(data, 'base64'));
    console.log(`✓ ${file}  (${path}, ${viewport.width}×${viewport.height})`);
  }
} finally {
  // Primero se cierra el navegador (ya no puede rotar más tokens) y después se revocan las sesiones.
  ws.close();
  browser.kill();
  await sleep(500);
  rmSync(profile, { recursive: true, force: true });
  try {
    console.log(sesion('revocar', '--email', EMAIL));
  } catch (err) {
    console.error(String(err));
  }
}
