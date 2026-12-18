import { Bus, ChevronLeft, ClipboardList, Search, Stethoscope } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { useUser } from '../../auth/auth-context'
import { Button } from '../../components/ui/Button'
import { Notice } from '../../components/ui/Feedback'
import { Checkbox, Field, Input, Select, Textarea } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import { useApi } from '../../hooks/useApi'
import { erroresFechas, esGestor, fechasPayload, TIPO_AUSENCIA, type ValorFechas } from '../../lib/expedientes'
import { isoLocal } from '../../lib/format'
import { errorMessage } from '../../services/api'
import { createAusencia, listFranjas } from '../../services/modulos'
import type { Ausencia, AusenciaCreatePayload, AusenciaTipo } from '../../services/types'
import { listDirectorio } from '../../services/usuarios'
import { CamposFechas } from './CamposFechas'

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
  const [fechas, setFechas] = useState<ValorFechas>({ desde: isoLocal(), hasta: isoLocal(), porHoras: false, franjas: [] })
  const [motivo, setMotivo] = useState('')
  const [actividad, setActividad] = useState('')
  const [participantes, setParticipantes] = useState<string[]>([])
  const [buscar, setBuscar] = useState('')
  const [errores, setErrores] = useState<Errores>({})
  const [errorApi, setErrorApi] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)

  const companeros = useMemo(() => {
    const q = buscar.trim().toLowerCase()
    return (directorio.data ?? []).filter(
      (p) => p.id !== para && (!q || `${p.name} ${p.departamento}`.toLowerCase().includes(q)),
    )
  }, [directorio.data, para, buscar])

  const alternar = (lista: string[], id: string) => (lista.includes(id) ? lista.filter((x) => x !== id) : [...lista, id])

  const validar = (): Errores => {
    const e: Errores = { ...erroresFechas(fechas) }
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
      ...fechasPayload(fechas),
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

          <CamposFechas
            valor={fechas}
            onChange={setFechas}
            franjas={franjas.data}
            cargando={franjas.loading}
            errores={errores}
          />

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
