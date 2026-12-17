import { Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button'
import { Checkbox, Field, Input, Textarea } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import { isoLocal } from '../../lib/format'
import { errorMessage } from '../../services/api'
import { anularDerivacion, createDerivacion, patchDerivacion } from '../../services/convivencia'
import { listAlumnos } from '../../services/modulos'
import type { Alumno, Derivacion, DerivacionPatchPayload, Franja } from '../../services/types'
import { etiquetaFranja } from './utils'

const MOTIVO_MAX = 500
const TRABAJO_MAX = 2000
const ANULACION_MAX = 300

function mismasFranjas(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && [...a].sort().join('|') === [...b].sort().join('|')
}

/** Buscador de alumnado (GET /alumnos, máx. 50): se consulta con una pausa al teclear. */
function BuscadorAlumno({ valor, onElegir }: { valor: Alumno | null; onElegir: (a: Alumno | null) => void }) {
  const [q, setQ] = useState('')
  const [resultados, setResultados] = useState<Alumno[]>([])
  const [buscando, setBuscando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const temporizador = useRef<number | undefined>(undefined)
  const peticion = useRef(0)

  useEffect(() => () => window.clearTimeout(temporizador.current), [])

  const escribir = (texto: string) => {
    setQ(texto)
    window.clearTimeout(temporizador.current)
    const id = ++peticion.current
    if (texto.trim().length < 2) {
      setResultados([])
      setBuscando(false)
      setError(null)
      return
    }
    setBuscando(true)
    temporizador.current = window.setTimeout(() => {
      listAlumnos({ q: texto.trim() })
        .then((r) => {
          if (id !== peticion.current) return
          setResultados(r)
          setError(null)
        })
        .catch((err) => {
          if (id === peticion.current) setError(errorMessage(err))
        })
        .finally(() => {
          if (id === peticion.current) setBuscando(false)
        })
    }, 300)
  }

  if (valor) {
    return (
      <div className="row-between conv-alumno-elegido">
        <span>
          <strong>{valor.nombre}</strong> <span className="subtle">{valor.grupo}</span>
        </span>
        <Button size="sm" variant="ghost" onClick={() => onElegir(null)}>
          Cambiar
        </Button>
      </div>
    )
  }
  return (
    <div className="stack-sm">
      <div className="row">
        <Search size={16} aria-hidden />
        <Input
          className="grow"
          value={q}
          placeholder="Nombre del alumno (mínimo 2 letras)"
          onChange={(e) => escribir(e.target.value)}
        />
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {buscando ? (
        <p className="subtle" role="status">
          Buscando…
        </p>
      ) : q.trim().length >= 2 && !error && resultados.length === 0 ? (
        <p className="subtle">No se han encontrado alumnos</p>
      ) : (
        resultados.length > 0 && (
          <ul className="conv-resultados">
            {resultados.map((a) => (
              <li key={a.id}>
                <button type="button" className="conv-resultado" onClick={() => onElegir(a)}>
                  <strong>{a.nombre}</strong> <span className="subtle">{a.grupo}</span>
                </button>
              </li>
            ))}
          </ul>
        )
      )}
    </div>
  )
}

type Props = {
  /** null = alta; con derivación = edición. */
  derivacion: Derivacion | null
  franjas: Franja[]
  onClose: () => void
  onGuardada: (d: Derivacion) => void
}

/** Alta y edición de una derivación. El servidor valida (solapes, fechas, franjas) y su `detail` se muestra tal cual. */
export function DerivacionModal({ derivacion, franjas, onClose, onGuardada }: Props) {
  const edita = derivacion !== null
  const hoy = isoLocal()
  const [alumno, setAlumno] = useState<Alumno | null>(null)
  const [fechaInicio, setFechaInicio] = useState(derivacion?.fecha_inicio ?? hoy)
  const [fechaFin, setFechaFin] = useState(derivacion?.fecha_fin ?? hoy)
  const [diaCompleto, setDiaCompleto] = useState(derivacion ? derivacion.franjas.length === 0 : true)
  const [elegidas, setElegidas] = useState<string[]>(derivacion?.franjas ?? [])
  const [motivo, setMotivo] = useState(derivacion?.motivo ?? '')
  const [trabajo, setTrabajo] = useState(derivacion?.trabajo ?? '')
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const franjasFinales = diaCompleto ? [] : elegidas
  const completo =
    (edita || alumno !== null) &&
    fechaInicio &&
    fechaFin &&
    motivo.trim() &&
    trabajo.trim() &&
    (diaCompleto || elegidas.length > 0)

  const alternar = (id: string) =>
    setElegidas((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))

  const guardar = async (e?: FormEvent) => {
    e?.preventDefault()
    if (!completo || guardando) return
    setError(null)
    setGuardando(true)
    try {
      if (derivacion) {
        const cambios: DerivacionPatchPayload = {}
        if (fechaInicio !== derivacion.fecha_inicio) cambios.fecha_inicio = fechaInicio
        if (fechaFin !== derivacion.fecha_fin) cambios.fecha_fin = fechaFin
        if (!mismasFranjas(franjasFinales, derivacion.franjas)) cambios.franjas = franjasFinales
        if (motivo.trim() !== derivacion.motivo) cambios.motivo = motivo.trim()
        if (trabajo.trim() !== derivacion.trabajo) cambios.trabajo = trabajo.trim()
        if (Object.keys(cambios).length === 0) {
          onClose()
          return
        }
        onGuardada(await patchDerivacion(derivacion.id, cambios))
      } else if (alumno) {
        onGuardada(
          await createDerivacion({
            alumno_id: alumno.id,
            fecha_inicio: fechaInicio,
            fecha_fin: fechaFin,
            franjas: franjasFinales,
            motivo: motivo.trim(),
            trabajo: trabajo.trim(),
          }),
        )
      }
    } catch (err) {
      // 409 (solape, versión) y 422 se muestran tal cual; el formulario conserva lo escrito.
      setError(errorMessage(err))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={edita ? 'Editar derivación' : 'Nueva derivación'}
      description={edita ? `${derivacion.alumno_nombre} · ${derivacion.grupo}` : undefined}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={guardando}>
            Cancelar
          </Button>
          <Button variant="primary" onClick={() => void guardar()} loading={guardando} disabled={!completo}>
            {edita ? 'Guardar cambios' : 'Derivar alumno'}
          </Button>
        </>
      }
    >
      <form className="stack" onSubmit={(e) => void guardar(e)}>
        {!edita && (
          <Field label="Alumno" required>
            <BuscadorAlumno valor={alumno} onElegir={setAlumno} />
          </Field>
        )}
        <div className="conv-form-grid">
          <Field label="Desde" required>
            <Input
              type="date"
              value={fechaInicio}
              min={edita ? undefined : hoy}
              onChange={(e) => setFechaInicio(e.target.value)}
            />
          </Field>
          <Field label="Hasta" required>
            <Input type="date" value={fechaFin} min={fechaInicio || undefined} onChange={(e) => setFechaFin(e.target.value)} />
          </Field>
        </div>
        <fieldset className="conv-franjas">
          <legend className="field-label">Franjas</legend>
          <Checkbox
            label="Día completo"
            checked={diaCompleto}
            onChange={(e) => setDiaCompleto(e.target.checked)}
          />
          {!diaCompleto &&
            franjas.map((f) => (
              <Checkbox
                key={f.id}
                label={etiquetaFranja(f)}
                checked={elegidas.includes(f.id)}
                onChange={() => alternar(f.id)}
              />
            ))}
          {!diaCompleto && franjas.length === 0 && <p className="subtle">No hay franjas lectivas configuradas</p>}
        </fieldset>
        <Field label="Motivo" required hint="Solo lo ve jefatura.">
          <Textarea rows={3} maxLength={MOTIVO_MAX} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Field>
        <Field label="Trabajo a realizar" required hint="Lo verá el docente del aula.">
          <Textarea rows={4} maxLength={TRABAJO_MAX} value={trabajo} onChange={(e) => setTrabajo(e.target.value)} />
        </Field>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}

/** Anulación: exige `motivo_anulacion`; nunca se borra la derivación. */
export function AnularDerivacionModal({
  derivacion,
  onClose,
  onAnulada,
}: {
  derivacion: Derivacion
  onClose: () => void
  onAnulada: (d: Derivacion) => void
}) {
  const [motivo, setMotivo] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const anular = async (e?: FormEvent) => {
    e?.preventDefault()
    if (!motivo.trim() || guardando) return
    setError(null)
    setGuardando(true)
    try {
      onAnulada(await anularDerivacion(derivacion.id, motivo.trim()))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Anular derivación"
      description={`${derivacion.alumno_nombre} · ${derivacion.grupo}. La derivación no se borra: queda anulada en el histórico.`}
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={guardando}>
            Cancelar
          </Button>
          <Button variant="danger" onClick={() => void anular()} loading={guardando} disabled={!motivo.trim()}>
            Anular derivación
          </Button>
        </>
      }
    >
      <form className="stack" onSubmit={(e) => void anular(e)}>
        <Field label="Motivo de la anulación" required>
          <Textarea rows={3} maxLength={ANULACION_MAX} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Field>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
