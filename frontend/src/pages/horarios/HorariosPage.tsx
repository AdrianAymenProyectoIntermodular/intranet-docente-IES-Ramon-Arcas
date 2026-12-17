import { CalendarCog, CircleAlert, RefreshCw, Save, Undo2 } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useUser } from '../../auth/auth-context'
import { PageHeader } from '../../components/layout/PageHeader'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyState, ErrorState, Notice, Skeleton } from '../../components/ui/Feedback'
import { Field, Input, Select } from '../../components/ui/Field'
import { Tabs } from '../../components/ui/Tabs'
import { useToast } from '../../components/ui/toast-context'
import { useApi } from '../../hooks/useApi'
import { MQ, useMediaQuery } from '../../hooks/useMediaQuery'
import {
  aplicarCambio,
  aPayload,
  celdaEfectiva,
  claveCelda,
  diasConCambios,
  esRecreo,
  franjasOrdenadas,
  mapaBase,
  type BloqueEdit,
  type Cambios,
} from '../../lib/horarioEditor'
import { DIAS_SEMANA } from '../../lib/labels'
import { puede } from '../../lib/permissions'
import { ApiError, errorMessage } from '../../services/api'
import { listFranjas } from '../../services/modulos'
import { fetchHorarioUsuario, listUsuariosActivos, putHorarioUsuario } from '../../services/usuarios'
import type { Franja } from '../../services/types'
import { BloqueModal } from './BloqueModal'
import { FranjasPanel } from './FranjasPanel'
import { RejillaHorario } from './RejillaHorario'

type Vista = 'docentes' | 'franjas'

/** Administración → Horarios: edición del horario de cada docente y (solo admin) de las franjas. */
export function HorariosPage() {
  const user = useUser()
  const puedeFranjas = puede(user.roles, 'franjas.editar')
  const [vista, setVista] = useState<Vista>('docentes')
  const franjas = useApi(listFranjas)
  const [sucioHorario, setSucioHorario] = useState(false)
  const [sucioFranjas, setSucioFranjas] = useState(false)
  // Sube al docente-editor cuando las franjas cambian, para releer horarios con la cascada aplicada.
  const [versionFranjas, setVersionFranjas] = useState(0)

  // Aviso del navegador al cerrar o recargar con cambios sin guardar.
  // La navegación interna no se puede bloquear: la app usa <BrowserRouter> (no es un data router).
  const sucio = sucioHorario || sucioFranjas
  useEffect(() => {
    if (!sucio) return
    const aviso = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', aviso)
    return () => window.removeEventListener('beforeunload', aviso)
  }, [sucio])

  const ordenadas = useMemo(() => franjasOrdenadas(franjas.data ?? []), [franjas.data])

  return (
    <>
      <PageHeader
        title="Horarios"
        description="Crea y edita el horario semanal de cada docente. Los cambios no se aplican hasta que pulsas «Guardar»."
        breadcrumbs={[{ label: 'Administración' }, { label: 'Horarios' }]}
      />

      {puedeFranjas && (
        <Tabs<Vista>
          label="Secciones de horarios"
          value={vista}
          onChange={setVista}
          items={[
            { value: 'docentes', label: 'Horario por docente' },
            { value: 'franjas', label: 'Franjas del centro' },
          ]}
        />
      )}

      {franjas.loading && !franjas.data ? (
        <Skeleton lines={8} height={28} />
      ) : franjas.error && !franjas.data ? (
        <ErrorState message={franjas.error} onRetry={() => void franjas.reload()} />
      ) : (
        <>
          <div hidden={vista !== 'docentes'}>
            <HorarioDocente
              franjas={ordenadas}
              versionFranjas={versionFranjas}
              onDirty={setSucioHorario}
            />
          </div>
          {puedeFranjas && (
            <div hidden={vista !== 'franjas'}>
              <FranjasPanel
                franjas={franjas.data ?? []}
                onDirty={setSucioFranjas}
                onGuardadas={(f) => {
                  franjas.setData(f)
                  setVersionFranjas((v) => v + 1)
                }}
              />
            </div>
          )}
        </>
      )}
    </>
  )
}

type Aviso = { usuarioId: string; version: boolean; mensaje: string }
type CambiosDe = { horario: unknown; cambios: Cambios }

function HorarioDocente({
  franjas,
  versionFranjas,
  onDirty,
}: {
  franjas: Franja[]
  versionFranjas: number
  onDirty: (sucio: boolean) => void
}) {
  const toast = useToast()
  const movil = useMediaQuery(MQ.movil)
  const [params, setParams] = useSearchParams()
  const usuarioId = params.get('usuario') ?? ''
  const [filtro, setFiltro] = useState('')

  const usuarios = useApi(listUsuariosActivos)
  const horario = useApi(
    () => (usuarioId ? fetchHorarioUsuario(usuarioId) : Promise.resolve(null)),
    [usuarioId],
  )

  // Los cambios pertenecen a la versión cargada: al recargar o guardar se descartan solos.
  const data = horario.data && horario.data.usuario_id === usuarioId ? horario.data : null
  const [estado, setEstado] = useState<CambiosDe>({ horario: null, cambios: {} })
  const cambios: Cambios = data && estado.horario === data ? estado.cambios : {}
  const nCambios = Object.keys(cambios).length
  const sucio = nCambios > 0
  useEffect(() => {
    onDirty(sucio)
  }, [sucio, onDirty])
  useEffect(() => () => onDirty(false), [onDirty])

  const [editando, setEditando] = useState<{ dia: string; franja: Franja } | null>(null)
  const [guardando, setGuardando] = useState(false)
  const [aviso, setAviso] = useState<Aviso | null>(null)
  const [confirmar, setConfirmar] = useState<'recargar' | { usuario: string } | null>(null)

  const { celdas: base, sinFranja } = useMemo(
    () => (data ? mapaBase(data, franjas) : { celdas: new Map<string, BloqueEdit>(), sinFranja: [] }),
    [data, franjas],
  )

  // Tras guardar franjas, se relee el horario (la cascada pudo cambiar sus horas) salvo que haya
  // cambios locales sin guardar, que no se pierden.
  const recargaRef = useRef({ sucio, reload: horario.reload })
  useLayoutEffect(() => {
    recargaRef.current = { sucio, reload: horario.reload }
  })
  const primeraVez = useRef(true)
  useEffect(() => {
    if (primeraVez.current) {
      primeraVez.current = false
      return
    }
    if (!recargaRef.current.sucio) void recargaRef.current.reload()
  }, [versionFranjas])

  const elegido = (usuarios.data ?? []).find((u) => u.id === usuarioId)
  const q = filtro.trim().toLowerCase()
  const visibles = (usuarios.data ?? []).filter((u) => !q || u.name.toLowerCase().includes(q))
  const opciones = elegido && !visibles.includes(elegido) ? [elegido, ...visibles] : visibles

  const elegirUsuario = (id: string) => {
    setAviso(null)
    setParams(id ? { usuario: id } : {}, { replace: true })
  }
  const pedirUsuario = (id: string) => (sucio ? setConfirmar({ usuario: id }) : elegirUsuario(id))

  const registrar = (dia: string, franjaId: string, valor: BloqueEdit | null) => {
    if (!data) return
    setEstado({
      horario: data,
      cambios: aplicarCambio(base, cambios, claveCelda(dia, franjaId), valor),
    })
    setEditando(null)
  }

  const guardar = async () => {
    if (!data || guardando) return
    setGuardando(true)
    setAviso(null)
    try {
      const nuevo = await putHorarioUsuario(usuarioId, aPayload(data, franjas, cambios))
      horario.setData(nuevo)
      toast.ok('Horario guardado')
    } catch (err) {
      const mensaje = errorMessage(err)
      const version = err instanceof ApiError && err.status === 409 && /recarga/i.test(mensaje)
      // Se mantienen los cambios en pantalla para no perder lo editado.
      setAviso({ usuarioId, version, mensaje })
    } finally {
      setGuardando(false)
    }
  }

  const recargar = async () => {
    setAviso(null)
    await horario.reload()
  }

  const diasModificados = diasConCambios(cambios)
  const franjaEdit = editando?.franja
  const celdaEdit = editando && franjaEdit ? celdaEfectiva(base, cambios, claveCelda(editando.dia, franjaEdit.id)) : null
  const diaLabel = DIAS_SEMANA.find((d) => d.key === editando?.dia)?.label ?? ''

  return (
    <div className="stack">
      <div className="toolbar horarios-selector">
        <Field label="Buscar docente" className="horarios-filtro">
          <Input
            type="search"
            placeholder="Nombre"
            value={filtro}
            onChange={(e) => setFiltro(e.target.value)}
          />
        </Field>
        <Field label="Docente" className="horarios-docente">
          <Select
            value={usuarioId}
            disabled={usuarios.loading && !usuarios.data}
            onChange={(e) => pedirUsuario(e.target.value)}
          >
            <option value="">{usuarios.loading && !usuarios.data ? 'Cargando…' : 'Selecciona un docente'}</option>
            {opciones.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
                {u.departamento ? ` · ${u.departamento}` : ''}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {usuarios.error && <ErrorState message={usuarios.error} onRetry={() => void usuarios.reload()} />}

      {!usuarioId ? (
        <EmptyState icon={CalendarCog} title="Elige un docente">
          Selecciona a alguien de la lista para ver y editar su horario semanal.
        </EmptyState>
      ) : franjas.length === 0 ? (
        <EmptyState icon={CalendarCog} title="El centro aún no tiene franjas configuradas">
          Un administrador debe definir primero las franjas horarias.
        </EmptyState>
      ) : horario.error ? (
        <ErrorState message={horario.error} onRetry={() => void horario.reload()} />
      ) : !data ? (
        <Skeleton lines={8} height={28} />
      ) : (
        <>
          {sinFranja.length > 0 && (
            <Notice tone="aviso" icon={CircleAlert}>
              Este horario tiene {sinFranja.length} bloque(s) antiguo(s) que no coinciden con ninguna franja y no se
              pueden editar aquí: se perderán al guardar.
            </Notice>
          )}
          {aviso && aviso.usuarioId === usuarioId && (
            <Notice tone="aviso" icon={CircleAlert}>
              <div className="stack-sm">
                <span>{aviso.mensaje}</span>
                {aviso.version && (
                  <span>
                    Tus cambios siguen en pantalla. Si recargas, se descartan y verás el horario guardado.
                  </span>
                )}
                {aviso.version && (
                  <span>
                    <Button
                      size="sm"
                      icon={RefreshCw}
                      onClick={() => (sucio ? setConfirmar('recargar') : void recargar())}
                    >
                      Recargar
                    </Button>
                  </span>
                )}
              </div>
            </Notice>
          )}

          <div className="row horarios-barra">
            <p className="muted grow" aria-live="polite">
              {elegido ? `Horario de ${elegido.name}. ` : ''}
              {sucio
                ? `${nCambios} ${nCambios === 1 ? 'celda modificada' : 'celdas modificadas'} (${diasModificados
                    .map((d) => DIAS_SEMANA.find((x) => x.key === d)?.corto)
                    .join(', ')}), sin guardar.`
                : 'Pulsa una celda para editarla.'}
            </p>
            <Button
              variant="ghost"
              icon={Undo2}
              disabled={!sucio || guardando}
              onClick={() => setEstado({ horario: data, cambios: {} })}
            >
              Descartar
            </Button>
            <Button variant="primary" icon={Save} loading={guardando} disabled={!sucio} onClick={() => void guardar()}>
              Guardar
            </Button>
          </div>

          <RejillaHorario
            franjas={franjas}
            base={base}
            cambios={cambios}
            movil={movil}
            onEditar={(dia, franja) => setEditando({ dia, franja })}
          />
        </>
      )}

      {editando && franjaEdit && (
        <BloqueModal
          key={claveCelda(editando.dia, franjaEdit.id)}
          titulo={`${diaLabel}, ${franjaEdit.inicio}–${franjaEdit.fin}`}
          descripcion={esRecreo(franjaEdit) ? `Recreo ${franjaEdit.id}` : `Franja ${franjaEdit.id}`}
          valor={celdaEdit}
          recreo={esRecreo(franjaEdit)}
          onAplicar={(v) => registrar(editando.dia, franjaEdit.id, v)}
          onVaciar={() => registrar(editando.dia, franjaEdit.id, null)}
          onClose={() => setEditando(null)}
        />
      )}

      <ConfirmDialog
        open={confirmar !== null}
        title="¿Descartar los cambios sin guardar?"
        confirmLabel={confirmar === 'recargar' ? 'Recargar y descartar' : 'Descartar y cambiar'}
        tone="danger"
        onClose={() => setConfirmar(null)}
        onConfirm={async () => {
          const c = confirmar
          if (c === 'recargar') await recargar()
          else if (c) elegirUsuario(c.usuario)
        }}
      >
        Las celdas que has modificado en este horario se perderán.
      </ConfirmDialog>
    </div>
  )
}
