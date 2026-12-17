import { Eraser } from 'lucide-react'
import { useState } from 'react'
import { Button } from '../../components/ui/Button'
import { Field, Input, Select } from '../../components/ui/Field'
import { Modal } from '../../components/ui/Modal'
import type { BloqueEdit } from '../../lib/horarioEditor'
import type { BloqueTipo, DestinoGuardia } from '../../services/types'

const VACIO: BloqueEdit = { tipo: 'clase', asignatura: '', grupo: '', aula: '', destino: 'ordinaria' }

const TIPO_LABEL: Record<BloqueTipo, string> = {
  clase: 'Clase',
  guardia: 'Guardia',
  reduccion: 'Reducción horaria',
}

type Props = {
  titulo: string
  descripcion: string
  /** Contenido actual de la celda (null = vacía). */
  valor: BloqueEdit | null
  recreo: boolean
  onAplicar: (valor: BloqueEdit) => void
  onVaciar: () => void
  onClose: () => void
}

/** Formulario de una celda (día × franja). Solo desactiva lo que no aplica; valida el servidor. */
export function BloqueModal({ titulo, descripcion, valor, recreo, onAplicar, onVaciar, onClose }: Props) {
  const [form, setForm] = useState<BloqueEdit>(valor ?? { ...VACIO, tipo: recreo ? 'guardia' : 'clase' })
  const set = <K extends keyof BloqueEdit>(k: K, v: BloqueEdit[K]) => setForm((f) => ({ ...f, [k]: v }))

  const esGuardia = form.tipo === 'guardia'
  const tipos: BloqueTipo[] = recreo ? ['guardia'] : ['clase', 'guardia', 'reduccion']
  const permiteDestino = esGuardia && !recreo

  const aplicar = () => {
    onAplicar({
      tipo: form.tipo,
      asignatura: esGuardia ? '' : form.asignatura.trim(),
      grupo: form.tipo === 'clase' ? form.grupo.trim() : '',
      aula: form.aula.trim(),
      destino: permiteDestino ? form.destino : 'ordinaria',
    })
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={titulo}
      description={descripcion}
      size="sm"
      footer={
        <>
          {valor && (
            <Button variant="ghost" icon={Eraser} onClick={onVaciar}>
              Vaciar
            </Button>
          )}
          <span className="grow" />
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button variant="primary" onClick={aplicar}>
            Aplicar
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault()
          aplicar()
        }}
      >
        <Field label="Tipo" hint={recreo ? 'En un recreo solo se admite guardia.' : undefined}>
          <Select value={form.tipo} onChange={(e) => set('tipo', e.target.value as BloqueTipo)}>
            {tipos.map((t) => (
              <option key={t} value={t}>
                {TIPO_LABEL[t]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={form.tipo === 'reduccion' ? 'Motivo de la reducción' : 'Asignatura'}>
          <Input
            value={form.asignatura}
            maxLength={60}
            disabled={esGuardia}
            onChange={(e) => set('asignatura', e.target.value)}
          />
        </Field>
        <Field label="Grupo">
          <Input
            value={form.grupo}
            maxLength={60}
            disabled={form.tipo !== 'clase'}
            onChange={(e) => set('grupo', e.target.value)}
          />
        </Field>
        <Field label={recreo ? 'Zona' : 'Aula'} hint={recreo ? 'Por ejemplo, «Planta baja».' : undefined}>
          <Input value={form.aula} maxLength={60} onChange={(e) => set('aula', e.target.value)} />
        </Field>
        <Field
          label="Destino de la guardia"
          hint={!permiteDestino ? 'Solo las guardias de franjas lectivas pueden ser de convivencia.' : undefined}
        >
          <Select
            value={permiteDestino ? form.destino : 'ordinaria'}
            disabled={!permiteDestino}
            onChange={(e) => set('destino', e.target.value as DestinoGuardia)}
          >
            <option value="ordinaria">Guardia ordinaria</option>
            <option value="convivencia">Aula de convivencia</option>
          </Select>
        </Field>
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
