import { useState, type FormEvent } from 'react'
import { useUser } from '../../auth/auth-context'
import { Button } from '../../components/ui/Button'
import { Notice } from '../../components/ui/Feedback'
import { Field, Input, Select, Textarea } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import { useApi } from '../../hooks/useApi'
import { erroresFechas, esGestor, fechasPayload, type ValorFechas } from '../../lib/expedientes'
import { isoLocal } from '../../lib/format'
import { errorMessage } from '../../services/api'
import { createComision, listFranjas } from '../../services/modulos'
import type { Comision, ComisionCreatePayload } from '../../services/types'
import { listDirectorio } from '../../services/usuarios'
import { CamposFechas } from '../ausencias/CamposFechas'

/** Organismo que propone la PWA (F3-05 RF-10); se puede cambiar. */
const ORGANISMO_POR_DEFECTO = 'Consejería de Educación y Formación Profesional'

type Errores = Partial<Record<'fechas' | 'franjas' | 'motivo' | 'organismo' | 'lugar', string>>

/** Solicitar una comisión de servicio (formación o reunión fuera del centro). Nace pendiente de firma. */
export function NuevaComisionModal({ onClose, onCreated }: { onClose: () => void; onCreated: (c: Comision) => void }) {
  const user = useUser()
  const gestor = esGestor(user.roles)
  const franjas = useApi(listFranjas)
  const directorio = useApi(() => (gestor ? listDirectorio() : Promise.resolve([])), [gestor])

  const [para, setPara] = useState(user.id)
  const [fechas, setFechas] = useState<ValorFechas>({ desde: isoLocal(), hasta: isoLocal(), porHoras: false, franjas: [] })
  const [motivo, setMotivo] = useState('')
  const [organismo, setOrganismo] = useState(ORGANISMO_POR_DEFECTO)
  const [lugar, setLugar] = useState('')
  const [observaciones, setObservaciones] = useState('')
  const [errores, setErrores] = useState<Errores>({})
  const [errorApi, setErrorApi] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)

  const submit = async (ev: FormEvent) => {
    ev.preventDefault()
    const e: Errores = { ...erroresFechas(fechas) }
    if (!motivo.trim()) e.motivo = 'Indica la formación o reunión.'
    if (!organismo.trim()) e.organismo = 'Indica el organismo convocante.'
    if (!lugar.trim()) e.lugar = 'Indica el lugar.'
    setErrores(e)
    if (Object.keys(e).length) return
    const payload: ComisionCreatePayload = {
      ...fechasPayload(fechas),
      motivo: motivo.trim(),
      organismo: organismo.trim(),
      lugar: lugar.trim(),
      ...(observaciones.trim() ? { observaciones: observaciones.trim() } : {}),
      ...(para !== user.id ? { docente_id: para } : {}),
    }
    setEnviando(true)
    setErrorApi(null)
    try {
      onCreated(await createComision(payload))
    } catch (err) {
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
      title="Solicitar comisión de servicio"
      description="Formación o reunión fuera del centro. Después se genera el documento y lo firmas en pantalla."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button variant="primary" type="submit" form="form-comision" loading={enviando}>
            Registrar comisión
          </Button>
        </>
      }
    >
      <form id="form-comision" className="form" onSubmit={(e) => void submit(e)} noValidate>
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
        <Field label="Motivo" required error={errores.motivo} hint="Formación o reunión a la que asistes.">
          <Textarea value={motivo} maxLength={500} rows={2} onChange={(e) => setMotivo(e.target.value)} />
        </Field>
        <div className="form-row">
          <Field label="Organismo convocante" required error={errores.organismo}>
            <Input value={organismo} maxLength={200} onChange={(e) => setOrganismo(e.target.value)} />
          </Field>
          <Field label="Lugar" required error={errores.lugar}>
            <Input value={lugar} maxLength={200} onChange={(e) => setLugar(e.target.value)} placeholder="CPR Región de Murcia, Murcia" />
          </Field>
        </div>
        <CamposFechas valor={fechas} onChange={setFechas} franjas={franjas.data} cargando={franjas.loading} errores={errores} />
        <Field label="Observaciones" hint="Opcional. Aparecerán en el PDF.">
          <Textarea value={observaciones} maxLength={500} rows={2} onChange={(e) => setObservaciones(e.target.value)} />
        </Field>
      </form>
    </Modal>
  )
}
