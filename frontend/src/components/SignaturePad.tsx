import { Eraser, PenLine } from 'lucide-react'
import { useCallback, useEffect, useId, useRef, useState, type PointerEvent } from 'react'
import { Button } from './ui/Button'

type Punto = { x: number; y: number }

type Props = {
  /** Recibe la firma como data-URL PNG (`data:image/png;base64,…`). */
  onFirmar: (dataUrl: string) => void | Promise<void>
  /** Texto del botón de confirmar. */
  confirmLabel?: string
  busy?: boolean
  disabled?: boolean
}

const ALTO_CSS = 180
const GROSOR_CSS = 3
const COLOR = '#16223a'
// Límites que valida el backend (firma_service): la exportación se ajusta para no salirse.
const EXPORT_MAX = { w: 2000, h: 1000 }
const EXPORT_MIN = { w: 100, h: 40 }
const MARGEN_CSS = 12

function trazar(ctx: CanvasRenderingContext2D, trazos: Punto[][], escala: number, origen: Punto = { x: 0, y: 0 }) {
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  ctx.strokeStyle = COLOR
  ctx.fillStyle = COLOR
  ctx.lineWidth = GROSOR_CSS * escala
  for (const trazo of trazos) {
    const p = trazo.map((q) => ({ x: (q.x - origen.x) * escala, y: (q.y - origen.y) * escala }))
    if (p.length === 1) {
      // Un toque sin arrastrar: un punto.
      ctx.beginPath()
      ctx.arc(p[0].x, p[0].y, ctx.lineWidth / 2, 0, Math.PI * 2)
      ctx.fill()
      continue
    }
    ctx.beginPath()
    ctx.moveTo(p[0].x, p[0].y)
    for (let i = 1; i < p.length; i++) ctx.lineTo(p[i].x, p[i].y)
    ctx.stroke()
  }
}

/**
 * Exporta solo la zona firmada (con margen) a PNG transparente, entre 100×40 y 2000×1000 px, a 2×
 * si cabe: la firma ocupa el recuadro del PDF y pasa con holgura el mínimo de trazo del backend.
 */
function exportar(trazos: Punto[][]): string {
  const puntos = trazos.flat()
  const minX = Math.min(...puntos.map((p) => p.x)) - MARGEN_CSS
  const minY = Math.min(...puntos.map((p) => p.y)) - MARGEN_CSS
  const ancho = Math.max(...puntos.map((p) => p.x)) + MARGEN_CSS - minX
  const alto = Math.max(...puntos.map((p) => p.y)) + MARGEN_CSS - minY
  const escala = Math.min(2, EXPORT_MAX.w / ancho, EXPORT_MAX.h / alto)
  const lienzo = document.createElement('canvas')
  lienzo.width = Math.max(EXPORT_MIN.w, Math.round(ancho * escala))
  lienzo.height = Math.max(EXPORT_MIN.h, Math.round(alto * escala))
  const ctx = lienzo.getContext('2d')
  if (!ctx) throw new Error('El navegador no permite dibujar la firma')
  // Si la zona es más pequeña que el mínimo, la firma queda centrada.
  const dx = (lienzo.width - ancho * escala) / 2 / escala
  const dy = (lienzo.height - alto * escala) / 2 / escala
  trazar(ctx, trazos, escala, { x: minX - dx, y: minY - dy })
  return lienzo.toDataURL('image/png')
}

/**
 * Firma manuscrita en pantalla (F3-05 RF-15): dedo, lápiz o ratón con Pointer Events.
 * `touch-action: none` evita que la página se desplace mientras se firma. Se adapta al ancho del
 * contenedor y a `devicePixelRatio`; los trazos se guardan en coordenadas CSS y se redibujan al
 * cambiar el tamaño, así que no se pierden al girar el móvil.
 */
export function SignaturePad({ onFirmar, confirmLabel = 'Firmar', busy = false, disabled = false }: Props) {
  const contenedor = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const trazos = useRef<Punto[][]>([])
  const activo = useRef<number | null>(null)
  const [vacia, setVacia] = useState(true)
  const ayudaId = useId()

  const redibujar = useCallback(() => {
    const c = canvas.current
    const caja = contenedor.current
    if (!c || !caja) return
    const dpr = window.devicePixelRatio || 1
    const ancho = caja.clientWidth
    c.width = Math.round(ancho * dpr)
    c.height = Math.round(ALTO_CSS * dpr)
    c.style.width = `${ancho}px`
    c.style.height = `${ALTO_CSS}px`
    const ctx = c.getContext('2d')
    if (!ctx) return
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.clearRect(0, 0, c.width, c.height)
    trazar(ctx, trazos.current, dpr)
  }, [])

  useEffect(() => {
    redibujar()
    const caja = contenedor.current
    if (!caja) return
    const observador = new ResizeObserver(() => redibujar())
    observador.observe(caja)
    return () => observador.disconnect()
  }, [redibujar])

  const punto = (e: PointerEvent<HTMLCanvasElement>): Punto => {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  const empezar = (e: PointerEvent<HTMLCanvasElement>) => {
    if (disabled || busy || activo.current !== null) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    activo.current = e.pointerId
    trazos.current.push([punto(e)])
    redibujar()
    setVacia(false)
  }

  const mover = (e: PointerEvent<HTMLCanvasElement>) => {
    if (activo.current !== e.pointerId) return
    e.preventDefault()
    // Los eventos agrupados dan trazos suaves con lápices y pantallas de alta frecuencia.
    const eventos = e.nativeEvent.getCoalescedEvents?.() ?? [e.nativeEvent]
    const r = e.currentTarget.getBoundingClientRect()
    const trazo = trazos.current[trazos.current.length - 1]
    for (const ev of eventos) trazo.push({ x: ev.clientX - r.left, y: ev.clientY - r.top })
    redibujar()
  }

  const terminar = (e: PointerEvent<HTMLCanvasElement>) => {
    if (activo.current !== e.pointerId) return
    activo.current = null
  }

  const borrar = () => {
    trazos.current = []
    setVacia(true)
    redibujar()
  }

  const firmar = () => {
    if (vacia) return
    void onFirmar(exportar(trazos.current))
  }

  return (
    <div className="signature-pad">
      <div ref={contenedor} className={['signature-pad-area', vacia && 'is-empty'].filter(Boolean).join(' ')}>
        <canvas
          ref={canvas}
          className="signature-pad-canvas"
          role="img"
          aria-label={vacia ? 'Recuadro de firma, vacío' : 'Recuadro de firma con tu firma trazada'}
          aria-describedby={ayudaId}
          onPointerDown={empezar}
          onPointerMove={mover}
          onPointerUp={terminar}
          onPointerCancel={terminar}
        />
        {vacia && (
          <span className="signature-pad-placeholder" aria-hidden>
            <PenLine size={18} /> Firma aquí
          </span>
        )}
        <span className="signature-pad-line" aria-hidden />
      </div>
      <p id={ayudaId} className="field-hint">
        Firma con el dedo, un lápiz o el ratón. La firma manuscrita necesita un puntero: no se puede trazar con
        el teclado.
      </p>
      <p className="sr-only" aria-live="polite">
        {vacia ? 'La firma está vacía' : 'Firma trazada'}
      </p>
      <div className="signature-pad-actions">
        <Button variant="ghost" icon={Eraser} onClick={borrar} disabled={vacia || busy || disabled}>
          Borrar
        </Button>
        <Button variant="primary" icon={PenLine} onClick={firmar} disabled={vacia || disabled} loading={busy}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  )
}
