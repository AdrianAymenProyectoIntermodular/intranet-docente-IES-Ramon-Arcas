import { Ban, Clock, FileText, IdCard, Paperclip, Upload } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useUser } from '../../auth/auth-context'
import { SignaturePad } from '../../components/SignaturePad'
import { Button, ButtonLink } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { Notice } from '../../components/ui/Feedback'
import { Checkbox, Field, Input, Textarea } from '../../components/ui/Field'
import { useToast } from '../../components/ui/toast-context'
import { useNombre } from '../../hooks/useNombre'
import { tamanoLegible } from '../../lib/adjuntos'
import {
  abrirDescarga,
  esGestor,
  FORMATOS_JUSTIFICANTE,
  momentoTexto,
  puedeAnular,
  validarJustificante,
} from '../../lib/expedientes'
import { errorMessage } from '../../services/api'
import { anularAusencia, descargarJustificante, descargarPdfAusencia, firmarAusencia, subirJustificante } from '../../services/modulos'
import type { Ausencia, ExpedienteBase } from '../../services/types'

/** Operaciones de un expediente que cambian según sea ausencia o comisión. */
export type OperacionesExpediente<T extends ExpedienteBase> = {
  sujeto: string
  pdf: (id: string) => Promise<Blob>
  firmar: (id: string, firma: string) => Promise<T>
  anular: (id: string, motivo: string | undefined, actividad: boolean) => Promise<T>
}

/** Ver o descargar el PDF del expediente (el firmado, si ya lo está). */
export function BotonPdf<T extends ExpedienteBase>({ expediente: e, ops }: { expediente: T; ops: OperacionesExpediente<T> }) {
  const toast = useToast()
  const [abriendo, setAbriendo] = useState(false)
  if (e.estado === 'anulada') return null
  const abrir = async () => {
    setAbriendo(true)
    try {
      await abrirDescarga(() => ops.pdf(e.id), `${ops.sujeto}-${e.id}.pdf`)
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setAbriendo(false)
    }
  }
  return (
    <Button icon={FileText} onClick={() => void abrir()} loading={abriendo}>
      {e.estado === 'firmada' ? 'Ver PDF firmado' : 'Ver PDF'}
    </Button>
  )
}

/** Firma manuscrita del dueño (exige DNI en el perfil). El resto ve en qué punto está. */
export function FirmaExpediente<T extends ExpedienteBase>({
  expediente: e,
  ops,
  onUpdated,
}: {
  expediente: T
  ops: OperacionesExpediente<T>
  onUpdated: (e: T) => void
}) {
  const user = useUser()
  const toast = useToast()
  const nombre = useNombre()
  const [firmando, setFirmando] = useState(false)
  if (e.estado !== 'pendiente_firma') return null
  if (e.docente_id !== user.id) {
    return (
      <Notice tone="info" icon={Clock}>
        Pendiente de que {nombre(e.docente_id, e.docente_nombre)} la firme. Nadie puede firmar por otra persona.
      </Notice>
    )
  }
  if (!user.dni?.trim()) {
    return (
      <section className="expediente-accion" aria-label="Firma">
        <h3>Firma el documento</h3>
        <Notice tone="aviso" icon={IdCard}>
          Para firmar necesitamos tu DNI en el documento: complétalo en Mi perfil y vuelve aquí.
        </Notice>
        <div className="expediente-botones">
          <ButtonLink to="/perfil" variant="primary" icon={IdCard}>
            Ir a Mi perfil
          </ButtonLink>
        </div>
      </section>
    )
  }
  const firmar = async (dataUrl: string) => {
    setFirmando(true)
    try {
      onUpdated(await ops.firmar(e.id, dataUrl))
      toast.ok('Documento firmado')
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setFirmando(false)
    }
  }
  return (
    <section className="expediente-accion" aria-label="Firma">
      <h3>Firma el documento</h3>
      <p className="muted">
        Revisa el PDF y firma en el recuadro. Al firmar se genera el documento definitivo con tu firma y ya no
        se puede cambiar.
      </p>
      <SignaturePad onFirmar={firmar} busy={firmando} confirmLabel="Firmar documento" />
      <p className="subtle">La firma con AutoFirma todavía no está disponible: usa la firma manuscrita.</p>
    </section>
  )
}

/** Anular: el dueño antes del inicio, jefatura y administración mientras no sea final (RF-7). */
export function AnularExpediente<T extends ExpedienteBase>({
  expediente: e,
  ops,
  onUpdated,
  actividadId,
}: {
  expediente: T
  ops: OperacionesExpediente<T>
  onUpdated: (e: T) => void
  actividadId?: string | null
}) {
  const user = useUser()
  const toast = useToast()
  const [abierto, setAbierto] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [toda, setToda] = useState(false)
  if (!puedeAnular(e, user.id, user.roles)) return null
  const anular = async () => {
    try {
      onUpdated(await ops.anular(e.id, motivo.trim() || undefined, toda))
      toast.ok(toda ? 'Actividad anulada para todos los participantes' : 'Anulada')
    } catch (err) {
      toast.error(errorMessage(err))
      throw err
    }
  }
  return (
    <>
      <div className="expediente-botones">
        <Button variant="ghost" icon={Ban} onClick={() => setAbierto(true)}>
          Anular
        </Button>
      </div>
      <ConfirmDialog
        open={abierto}
        title={`¿Anular la ${ops.sujeto === 'ausencia' ? 'ausencia' : 'comisión'}?`}
        confirmLabel="Anular"
        tone="danger"
        onConfirm={anular}
        onClose={() => setAbierto(false)}
      >
        <div className="stack">
          <p>
            Se retirarán las guardias pendientes que generó. Si alguna guardia ya se ha hecho, no se podrá anular.
          </p>
          <Field label="Motivo (opcional)">
            <Textarea value={motivo} maxLength={300} rows={2} onChange={(ev) => setMotivo(ev.target.value)} />
          </Field>
          {actividadId && esGestor(user.roles) && (
            <Checkbox
              label="Anular la actividad para todos los participantes"
              checked={toda}
              onChange={(ev) => setToda(ev.target.checked)}
            />
          )}
        </div>
      </ConfirmDialog>
    </>
  )
}

/** Subida del justificante (solo genéricas, solo el dueño, una vez pasado el fin: RF-4). */
function JustificanteAusencia({ ausencia: a, onUpdated }: { ausencia: Ausencia; onUpdated: (a: Ausencia) => void }) {
  const user = useUser()
  const toast = useToast()
  const nombre = useNombre()
  const [archivo, setArchivo] = useState<File | null>(null)
  const [motivo, setMotivo] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [subiendo, setSubiendo] = useState(false)
  const [abriendo, setAbriendo] = useState(false)
  const dueno = a.docente_id === user.id
  if (a.tipo !== 'generica') return null

  const ver = async () => {
    setAbriendo(true)
    try {
      await abrirDescarga(() => descargarJustificante(a.id), a.justificante?.nombre ?? 'justificante')
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setAbriendo(false)
    }
  }

  if (a.justificante) {
    return (
      <section className="expediente-accion" aria-label="Justificante">
        <h3>Justificante</h3>
        <p className="muted">
          {a.justificante.nombre} · {tamanoLegible(a.justificante.tamano)} · subido el {momentoTexto(a.justificante.subido_en)}
        </p>
        <div className="expediente-botones">
          <Button icon={Paperclip} onClick={() => void ver()} loading={abriendo}>
            Ver justificante
          </Button>
        </div>
      </section>
    )
  }
  if (a.estado === 'registrada') {
    return (
      <Notice tone="info" icon={Clock}>
        {dueno ? 'Podrás' : `${nombre(a.docente_id, a.docente_nombre)} podrá`} subir el justificante a partir del{' '}
        {momentoTexto(a.fin_en)}.
      </Notice>
    )
  }
  if (a.estado !== 'pendiente_justificante') return null
  if (!dueno) {
    return (
      <Notice tone="aviso" icon={Clock}>
        Falta que {nombre(a.docente_id, a.docente_nombre)} suba el justificante.
      </Notice>
    )
  }

  const enviar = async (ev: FormEvent) => {
    ev.preventDefault()
    if (!archivo) {
      setError('Elige el archivo del justificante.')
      return
    }
    const fallo = validarJustificante(archivo)
    if (fallo) {
      setError(fallo)
      return
    }
    if (!a.motivo && !motivo.trim()) {
      setError('Indica el motivo de la ausencia.')
      return
    }
    setSubiendo(true)
    setError(null)
    try {
      onUpdated(await subirJustificante(a.id, archivo, motivo.trim() || undefined))
      toast.ok('Justificante subido: ya puedes firmar')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setSubiendo(false)
    }
  }

  return (
    <form className="expediente-accion" aria-label="Subir el justificante" onSubmit={(ev) => void enviar(ev)} noValidate>
      <h3>Sube el justificante</h3>
      <p className="muted">Un único archivo {FORMATOS_JUSTIFICANTE.texto} de hasta 5 MB. Después ya no se puede cambiar.</p>
      {error && <Notice tone="aviso">{error}</Notice>}
      <Field label="Archivo" required>
        <Input
          type="file"
          accept={FORMATOS_JUSTIFICANTE.accept}
          onChange={(ev) => {
            setArchivo(ev.target.files?.[0] ?? null)
            setError(null)
          }}
        />
      </Field>
      {!a.motivo && (
        <Field label="Motivo" required>
          <Textarea value={motivo} maxLength={500} rows={2} onChange={(ev) => setMotivo(ev.target.value)} />
        </Field>
      )}
      <div className="expediente-botones">
        <Button type="submit" variant="primary" icon={Upload} loading={subiendo}>
          Subir justificante
        </Button>
      </div>
    </form>
  )
}


const OPS_AUSENCIA: OperacionesExpediente<Ausencia> = {
  sujeto: 'ausencia',
  pdf: descargarPdfAusencia,
  firmar: (id, firma) => firmarAusencia(id, { proveedor: 'manuscrita', firma_base64: firma }),
  anular: anularAusencia,
}

/** Lo que se puede hacer con una ausencia según su estado y quién la mira (F3-05 RF-14). */
export function AccionesAusencia({ ausencia, onUpdated }: { ausencia: Ausencia; onUpdated: (a: Ausencia) => void }) {
  return (
    <>
      <JustificanteAusencia ausencia={ausencia} onUpdated={onUpdated} />
      <FirmaExpediente expediente={ausencia} ops={OPS_AUSENCIA} onUpdated={onUpdated} />
      <div className="expediente-botones">
        <BotonPdf expediente={ausencia} ops={OPS_AUSENCIA} />
        <AnularExpediente expediente={ausencia} ops={OPS_AUSENCIA} onUpdated={onUpdated} actividadId={ausencia.actividad_id} />
      </div>
    </>
  )
}
