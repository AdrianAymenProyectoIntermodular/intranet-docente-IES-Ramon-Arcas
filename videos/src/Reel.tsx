import type { CSSProperties } from 'react'
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  interpolate,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion'

export const FPS = 30
export const INTRO = 75 // 2,5 s
export const OUTRO = 90 // 3 s

const SOL = '#f7a903'
const SOL_WASH = '#fff6e0'
const TINTA = '#16223a'
const TINTA_2 = '#4f5a6b'
const DISPLAY = "'Roboto Slab Variable', Georgia, serif"
const TEXTO = "'Figtree Variable', 'Segoe UI', sans-serif"

// Pantalla: la grabación (1920×1080) reducida para dejar sitio a los subtítulos debajo.
const W = 1920
const H = 1080
const K = 0.84
const PANT = { x: (W - W * K) / 2, y: 30, w: W * K, h: H * K }

type Caja = { x: number; y: number; w: number; h: number }
type Evento =
  | { tipo: 'foco'; t: number; caja: Caja; zoom: number; ms?: number }
  | { tipo: 'soltar'; t: number }
  | { tipo: 'clic'; t: number; x: number; y: number }
  | { tipo: 'mover'; t: number; fin: number; desde: { x: number; y: number }; hasta: { x: number; y: number } }
type Palabra = { w: string; ini: number; fin: number }

export type DatosReel = {
  titulo: string
  grabacion: {
    duracion: number
    escenas: { inicio: number; fin: number }[]
    eventos: Evento[]
    fotogramas: { t: number; f: string }[]
  }
  voz: { escenas: { archivo: string; duracion: number; palabras: Palabra[] }[] }
}
export type PropsReel = { id: string; datos?: DatosReel }

const suave = Easing.bezier(0.45, 0, 0.2, 1)

/** Objetivo de cámara en el instante t (ms): centro y zoom, sin suavizar. */
function objetivo(datos: DatosReel, t: number) {
  const { eventos, escenas } = datos.grabacion
  let activo: Extract<Evento, { tipo: 'foco' }> | null = null
  for (const e of eventos) {
    if (e.t > t) break
    if (e.tipo === 'foco') activo = e
    if (e.tipo === 'soltar') activo = null
  }
  if (activo) {
    const caduca = activo.ms ? activo.t + activo.ms : Infinity
    const escena = escenas.find((s) => activo!.t >= s.inicio && activo!.t < s.fin)
    // Un foco sin duración se mantiene hasta el final de su escena.
    const fin = Math.min(caduca, escena ? escena.fin : Infinity)
    if (t < fin) {
      const z = activo.zoom
      const cx = activo.caja.x + activo.caja.w / 2
      const cy = activo.caja.y + activo.caja.h / 2
      return {
        cx: Math.min(Math.max(cx, W / 2 / z), W - W / 2 / z),
        cy: Math.min(Math.max(cy, H / 2 / z), H - H / 2 / z),
        z,
      }
    }
  }
  return { cx: W / 2, cy: H / 2, z: 1 }
}

/** Cámara suavizada: media ponderada del objetivo en los últimos 800 ms (transiciones sin saltos). */
function camara(datos: DatosReel, t: number) {
  const N = 16
  let cx = 0
  let cy = 0
  let z = 0
  let peso = 0
  for (let i = 0; i <= N; i++) {
    const k = i / N
    const p = Math.sin(Math.PI * (k * 0.5 + 0.5)) + 0.05 // más peso al presente
    const o = objetivo(datos, t - k * 800)
    cx += o.cx * p
    cy += o.cy * p
    z += o.z * p
    peso += p
  }
  return { cx: cx / peso, cy: cy / peso, z: z / peso }
}

function raton(datos: DatosReel, t: number) {
  const movs = datos.grabacion.eventos.filter((e): e is Extract<Evento, { tipo: 'mover' }> => e.tipo === 'mover')
  if (!movs.length || t < movs[0].t) return null
  let pos = movs[0].desde
  for (const m of movs) {
    if (t < m.t) break
    if (t >= m.fin) {
      pos = m.hasta
      continue
    }
    const k = suave((t - m.t) / Math.max(1, m.fin - m.t))
    return { x: m.desde.x + (m.hasta.x - m.desde.x) * k, y: m.desde.y + (m.hasta.y - m.desde.y) * k }
  }
  return pos
}

function fotograma(datos: DatosReel, t: number) {
  const fs = datos.grabacion.fotogramas
  let lo = 0
  let hi = fs.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (fs[mid].t <= t) lo = mid
    else hi = mid - 1
  }
  return fs[lo].f
}

function Cursor({ x, y, pulsando }: { x: number; y: number; pulsando: number }) {
  const s = 1.15 - pulsando * 0.15
  return (
    <svg
      width={44}
      height={44}
      viewBox="0 0 24 24"
      style={{ position: 'absolute', left: x - 6, top: y - 4, transform: `scale(${s})`, transformOrigin: '6px 4px', filter: 'drop-shadow(0 3px 6px rgba(0,0,0,.35))' }}
    >
      <path d="M5 3l14 8-6.5 1.6L9.5 19z" fill={TINTA} stroke="#fff" strokeWidth={1.6} strokeLinejoin="round" />
    </svg>
  )
}

function Pantalla({ id, datos }: { id: string; datos: DatosReel }) {
  const frame = useCurrentFrame()
  const t = (frame / FPS) * 1000
  const cam = camara(datos, t)
  const tx = W / 2 - cam.cx * cam.z
  const ty = H / 2 - cam.cy * cam.z
  const pos = raton(datos, t)
  const clics = datos.grabacion.eventos.filter((e): e is Extract<Evento, { tipo: 'clic' }> => e.tipo === 'clic')
  const recientes = clics.filter((c) => t >= c.t && t < c.t + 600)
  const pulsando = recientes.length ? Math.max(0, 1 - (t - recientes.at(-1)!.t) / 250) : 0

  return (
    <div style={{ position: 'absolute', inset: 0, transform: `translate(${tx}px, ${ty}px) scale(${cam.z})`, transformOrigin: '0 0' }}>
      <Img src={staticFile(`grabaciones/${id}/${fotograma(datos, t)}`)} style={{ width: W, height: H, display: 'block' }} />
      {recientes.map((c) => {
        const k = (t - c.t) / 600
        return (
          <div
            key={c.t}
            style={{
              position: 'absolute',
              left: c.x - 40,
              top: c.y - 40,
              width: 80,
              height: 80,
              borderRadius: '50%',
              border: `5px solid ${SOL}`,
              transform: `scale(${0.3 + k * 1.1})`,
              opacity: 1 - k,
            }}
          />
        )
      })}
      {pos && <Cursor x={pos.x} y={pos.y} pulsando={pulsando} />}
    </div>
  )
}

/** Subtítulos tipo reel: frases cortas y la palabra que suena resaltada. */
function Subtitulos({ datos }: { datos: DatosReel }) {
  const frame = useCurrentFrame()
  const t = (frame / FPS) * 1000
  const { escenas } = datos.grabacion
  const i = escenas.findIndex((s, k) => t >= s.inicio && (k === escenas.length - 1 || t < escenas[k + 1].inicio))
  if (i < 0) return null
  const escena = datos.voz.escenas[i]
  const local = (t - escenas[i].inicio) / 1000
  if (!escena || local > escena.duracion + 0.3) return null
  // Trozos de hasta 7 palabras, cortando antes en pausas (coma, punto, dos puntos).
  const trozos: Palabra[][] = [[]]
  for (const p of escena.palabras) {
    const actual = trozos.at(-1)!
    actual.push(p)
    if (actual.length >= 7 || (/[,.:;?!]$/.test(p.w) && actual.length >= 3)) trozos.push([])
  }
  const visibles = trozos.filter((tr) => tr.length)
  const trozo = visibles.find((tr) => local < tr.at(-1)!.fin + 0.05) ?? visibles.at(-1)!
  const entrada = spring({ frame: Math.round((local - trozo[0].ini) * FPS), fps: FPS, config: { damping: 18, stiffness: 220 } })
  return (
    <div
      style={{
        position: 'absolute',
        left: 0,
        right: 0,
        top: PANT.y + PANT.h + 14,
        bottom: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        transform: `translateY(${(1 - entrada) * 14}px)`,
        opacity: entrada,
      }}
    >
      <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 50, color: TINTA, letterSpacing: -0.5, display: 'flex', flexWrap: 'wrap', justifyContent: 'center', maxWidth: 1700, gap: 2 }}>
        {trozo.map((p) => {
          const dicha = local >= p.ini
          const sonando = local >= p.ini && local < p.fin + 0.08
          return (
            <span
              key={p.ini}
              style={{
                padding: '2px 12px',
                borderRadius: 14,
                background: sonando ? SOL : 'transparent',
                color: dicha ? TINTA : 'rgba(22,34,58,.38)',
              }}
            >
              {p.w}
            </span>
          )
        })}
      </div>
    </div>
  )
}

function Fondo() {
  const frame = useCurrentFrame()
  const giro = frame * 0.08
  return (
    <AbsoluteFill style={{ background: `linear-gradient(160deg, ${SOL_WASH} 0%, #f6f5f1 55%, #efeee9 100%)` }}>
      <div
        style={{
          position: 'absolute',
          width: 1100,
          height: 1100,
          right: -380,
          top: -520,
          borderRadius: '50%',
          background: `radial-gradient(circle, rgba(247,169,3,.30) 0%, rgba(247,169,3,0) 65%)`,
          transform: `rotate(${giro}deg)`,
        }}
      />
    </AbsoluteFill>
  )
}

function Intro({ titulo }: { titulo: string }) {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  const logo = spring({ frame, fps, config: { damping: 12 } })
  const texto = spring({ frame: frame - 8, fps, config: { damping: 16 } })
  const salida = interpolate(frame, [INTRO - 14, INTRO], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  return (
    <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', opacity: salida }}>
      <Img src={staticFile('marca/sol.png')} style={{ width: 170, transform: `scale(${logo}) rotate(${(1 - logo) * -90}deg)` }} />
      <div style={{ marginTop: 36, textAlign: 'center', opacity: texto, transform: `translateY(${(1 - texto) * 30}px)` }}>
        <div style={{ fontFamily: TEXTO, fontWeight: 700, fontSize: 34, letterSpacing: 6, color: '#8a5c00', textTransform: 'uppercase' }}>
          Primeros pasos
        </div>
        <div style={{ fontFamily: DISPLAY, fontWeight: 700, fontSize: 104, color: TINTA, marginTop: 8 }}>{titulo}</div>
      </div>
    </AbsoluteFill>
  )
}

function Outro() {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  const e = spring({ frame, fps, config: { damping: 16 } })
  return (
    <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', opacity: e }}>
      <Img src={staticFile('marca/sol.png')} style={{ width: 120, transform: `scale(${e})` }} />
      <div style={{ fontFamily: DISPLAY, fontWeight: 700, fontSize: 72, color: TINTA, marginTop: 28 }}>Intranet docente</div>
      <div style={{ fontFamily: TEXTO, fontSize: 36, color: TINTA_2, marginTop: 6 }}>IES Ramón Arcas Meca · Lorca</div>
      <div style={{ position: 'absolute', bottom: 40, fontFamily: TEXTO, fontSize: 22, color: TINTA_2 }}>
        Datos de demostración ficticios · Voz generada con ElevenLabs
      </div>
    </AbsoluteFill>
  )
}

export function Reel({ id, datos }: PropsReel) {
  const frame = useCurrentFrame()
  const { fps, durationInFrames } = useVideoConfig()
  if (!datos) return null
  const cuerpo = durationInFrames - INTRO - OUTRO
  const entrada = spring({ frame: frame - INTRO + 12, fps, config: { damping: 18, stiffness: 120 } })
  const salida = interpolate(frame, [INTRO + cuerpo - 10, INTRO + cuerpo + 8], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  const marco: CSSProperties = {
    position: 'absolute',
    left: PANT.x,
    top: PANT.y,
    width: PANT.w,
    height: PANT.h,
    borderRadius: 22,
    overflow: 'hidden',
    boxShadow: '0 30px 80px rgba(22,34,58,.28), 0 0 0 1px rgba(22,34,58,.08)',
    transform: `translateY(${(1 - entrada) * 60}px) scale(${0.94 + entrada * 0.06 - (1 - salida) * 0.04})`,
    opacity: Math.min(entrada, salida),
    background: '#fff',
  }
  return (
    <AbsoluteFill>
      <Fondo />
      <Sequence durationInFrames={INTRO}>
        <Intro titulo={datos.titulo} />
      </Sequence>
      <Sequence from={INTRO} durationInFrames={cuerpo}>
        <div style={marco}>
          <div style={{ width: W, height: H, transform: `scale(${K})`, transformOrigin: '0 0', position: 'relative', overflow: 'hidden' }}>
            <Pantalla id={id} datos={datos} />
          </div>
        </div>
        <Subtitulos datos={datos} />
        {datos.voz.escenas.map((e, i) => (
          <Sequence key={e.archivo} from={Math.round((datos.grabacion.escenas[i].inicio / 1000) * FPS)}>
            <Audio src={staticFile(`voz/${id}/${e.archivo}`)} />
          </Sequence>
        ))}
      </Sequence>
      <Sequence from={INTRO + cuerpo}>
        <Outro />
      </Sequence>
    </AbsoluteFill>
  )
}
