import { Bus, ChevronLeft, ClipboardList, Search, Stethoscope } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { useUser } from '../../auth/auth-context'
import { Button } from '../../components/ui/Button'
import { Notice } from '../../components/ui/Feedback'
import { Checkbox, Field, Input, Select, Textarea } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import { useApi } from '../../hooks/useApi'
import { esGestor, TIPO_AUSENCIA } from '../../lib/expedientes'
import { isoLocal } from '../../lib/format'
import { errorMessage } from '../../services/api'
import { createAusencia, listFranjas } from '../../services/modulos'
import type { Ausencia, AusenciaCreatePayload, AusenciaTipo } from '../../services/types'
import { listDirectorio } from '../../services/usuarios'

const ICONOS: Record<AusenciaTipo, LucideIcon> = {
  generica: Stethoscope,
  administrativa: ClipboardList,
  extraescolar: Bus,
}
const MAX_PARTICIPANTES = 40

type Errores = Partial<Record<'fechas' | 'franjas' | 'actividad' | 'motivo', string>>

/**
 * Comunicar una ausencia (F3-05 RF-1…RF-3): primero el tipo y después el formulario. Jefatura y
 * administración pueden registrarla para otro docente; en una extraescolar se eligen los participantes
 * del directorio del personal (RF-3b).
 */
export function NuevaAusenciaModal({ onClose, onCreated }: { onClose: () => void; onCreated: (a: Ausencia) => void }) {
  const user = useUser()
  const gestor = esGestor(user.roles)
  const franjas = useApi(listFranjas)
  const directorio = useApi(listDirectorio)

  const [tipo, setTipo] = useState<AusenciaTipo | null>(null)
  const [para, setPara] = useState(user.id)
  const [desde, setDesde] = useState(isoLocal())
  const [hasta, setHasta] = useState(isoLocal())
  const [porHoras, setPorHoras] = useState(false)
  const [elegidas, setElegidas] = useState<string[]>([])
  const [motivo, setMotivo] = useState('')
  const [actividad, setActividad] = useState('')
  const [participantes, setParticipantes] = useState<string[]>([])
  const [buscar, setBuscar] = useState('')
  const [errores, setErrores] = useState<Errores>({})
  const [errorApi, setErrorApi] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)

  const lectivas = useMemo(() => (franjas.data ?? []).filter((f) => f.tipo !== 'recreo'), [franjas.data])
  const companeros = useMemo(() => {
    const q = buscar.trim().toLowerCase()
    return (directorio.data ?? []).filter(
      (p) => p.id !== para && (!q || `${p.name} ${p.departamento}`.toLowerCase().includes(q)),
    )
  }, [directorio.data, para, buscar])

  const alternar = (lista: string[], id: string) => (lista.includes(id) ? lista.filter((x) => x !== id) : [...lista, id])

  const validar = (): Errores => {
    const e: Errores = {}
    if (!desde || (!porHoras && !hasta)) e.fechas = 'Indica las fechas.'
    else if (!porHoras && hasta < desde) e.fechas = 'La fecha de fin no puede ser anterior a la de inicio.'
    if (porHoras && elegidas.length === 0) e.franjas = 'Marca al menos una franja.'
    if (tipo === 'extraescolar' && !actividad.trim()) e.actividad = 'Indica la actividad.'
    if (motivo.length > 500) e.motivo = 'Máximo 500 caracteres.'
    return e
  }

  const submit = async (ev: FormEvent) => {
    ev.preventDefault()
    if (!tipo) return
    const errs = validar()
    setErrores(errs)
    if (Object.keys(errs).length) return
    const payload: AusenciaCreatePayload = {
      tipo,
      fecha_inicio: desde,
      fecha_fin: porHoras ? desde : hasta,
      franjas: porHoras ? elegidas : [],
      ...(motivo.trim() ? { motivo: motivo.trim() } : {}),
      ...(para !== user.id ? { docente_id: para } : {}),
      ...(tipo === 'extraescolar' ? { actividad: actividad.trim(), participantes } : {}),
    }
    setEnviando(true)
    setErrorApi(null)
    try {
      onCreated(await createAusencia(payload))
    } catch (err) {
      // Los `detail` del backend ya vienen en castellano (solapes, fechas, participantes…).
      setErrorApi(errorMessage(err))
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={tipo ? `Ausencia ${TIPO_AUSENCIA[tipo].label.toLowerCase()}` : 'Comunicar una ausencia'}
      description={tipo ? TIPO_AUSENCIA[tipo].ayuda : '¿Qué tipo de ausencia es?'}
      footer={
        tipo && (
          <>
            <Button variant="ghost" icon={ChevronLeft} onClick={() => setTipo(null)} className="mr-auto">
              Cambiar tipo
            </Button>
            <Button variant="ghost" onClick={onClose}>
              Cancelar
            </Button>
            <Button variant="primary" type="submit" form="form-ausencia" loading={enviando}>
              Registrar ausencia
            </Button>
          </>
        )
      }
    >
      {!tipo ? (
        <ul className="tipo-picker">
          {(Object.keys(TIPO_AUSENCIA) as AusenciaTipo[]).map((t) => {
            const Icon = ICONOS[t]
            return (
              <li key={t}>
                <button type="button" className="tipo-option" onClick={() => setTipo(t)}>
                  <span className="tipo-option-icon">
                    <Icon size={22} aria-hidden />
                  </span>
                  <span>
                    <span className="tipo-option-title">{TIPO_AUSENCIA[t].label}</span>
                    <span className="subtle">{TIPO_AUSENCIA[t].ayuda}</span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      ) : (
        <form id="form-ausencia" className="form" onSubmit={(e) => void submit(e)} noValidate>
          {errorApi && <Notice tone="aviso">{errorApi}</Notice>}

          {gestor && (
            <Field label="Docente" hint="Jefatura y administración pueden registrarla en nombre de otro docente.">
              <Select value={para} onChange={(e) => setPara(e.target.value)}>
                <option value={user.id}>Yo ({user.name})</option>
                {(directorio.data ?? [])
                  .filter((p) => p.id !== user.id)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.departamento || 'Sin departamento'}
                    </option>
                  ))}
              </Select>
            </Field>
          )}

          <fieldset className="field">
            <legend className="field-label">Duración</legend>
            <div className="segmented" role="radiogroup" aria-label="Duración">
              <label className="segmented-option">
                <input type="radio" name="duracion" checked={!porHoras} onChange={() => setPorHoras(false)} />
                <span>Uno o varios días completos</span>
              </label>
              <label className="segmented-option">
                <input type="radio" name="duracion" checked={porHoras} onChange={() => setPorHoras(true)} />
                <span>Unas horas de un día</span>
              </label>
            </div>
          </fieldset>

          <div className="form-row">
            <Field label={porHoras ? 'Día' : 'Desde'} required error={errores.fechas}>
              <Input type="date" value={desde} onChange={(e) => setDesde(e.target.value)} />
            </Field>
            {!porHoras && (
              <Field label="Hasta" required hint="Como máximo 31 días.">
                <Input type="date" value={hasta} min={desde} onChange={(e) => setHasta(e.target.value)} />
              </Field>
            )}
          </div>

          {porHoras && (
            <fieldset className="field">
              <legend className="field-label">
                Franjas<span className="field-required" aria-hidden> *</span>
              </legend>
              {franjas.loading ? (
                <p className="subtle">Cargando franjas…</p>
              ) : lectivas.length === 0 ? (
                <Notice tone="aviso">El centro aún no tiene franjas configuradas: registra el día completo.</Notice>
              ) : (
                <div className="franjas-check">
                  {lectivas.map((f) => (
                    <Checkbox
                      key={f.id}
                      label={`${f.inicio}–${f.fin}`}
                      checked={elegidas.includes(f.id)}
                      onChange={() => setElegidas((l) => alternar(l, f.id))}
                    />
                  ))}
                </div>
              )}
              {errores.franjas && (
                <p className="field-error" role="alert">
                  {errores.franjas}
                </p>
              )}
            </fieldset>
          )}

          {tipo === 'extraescolar' && (
            <>
              <Field label="Actividad" required error={errores.actividad}>
                <Input
                  value={actividad}
                  maxLength={120}
                  onChange={(e) => setActividad(e.target.value)}
                  placeholder="Visita al Museo Arqueológico de Lorca"
                />
              </Field>
              <fieldset className="field">
                <legend className="field-label">Otros docentes que participan</legend>
                <p className="field-hint">
                  Se registra una ausencia para cada uno y cada cual firma la suya. {participantes.length} de{' '}
                  {MAX_PARTICIPANTES} como máximo.
                </p>
                <div className="picker">
                  <label className="search">
                    <Search size={16} aria-hidden />
                    <span className="sr-only">Buscar docentes</span>
                    <input type="search" placeholder="Nombre o departamento" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
                  </label>
                  <div className="picker-results">
                    {directorio.loading ? (
                      <p className="picker-loading">Cargando el profesorado…</p>
                    ) : directorio.error ? (
                      <p className="picker-empty">{directorio.error}</p>
                    ) : companeros.length === 0 ? (
                      <p className="picker-empty">Nadie coincide con la búsqueda.</p>
                    ) : (
                      <ul className="picker-list">
                        {companeros.map((p) => (
                          <li key={p.id}>
                            <Checkbox
                              label={p.name}
                              description={p.departamento || undefined}
                              checked={participantes.includes(p.id)}
                              disabled={!participantes.includes(p.id) && participantes.length >= MAX_PARTICIPANTES}
                              onChange={() => setParticipantes((l) => alternar(l, p.id))}
                            />
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </fieldset>
            </>
          )}

          <Field
            label="Motivo"
            error={errores.motivo}
            hint={
              tipo === 'generica'
                ? 'Opcional ahora; si no lo indicas, te lo pediremos al subir el justificante.'
                : 'Opcional. Aparecerá en el PDF.'
            }
          >
            <Textarea value={motivo} maxLength={500} rows={3} onChange={(e) => setMotivo(e.target.value)} />
          </Field>
        </form>
      )}
    </Modal>
  )
}
