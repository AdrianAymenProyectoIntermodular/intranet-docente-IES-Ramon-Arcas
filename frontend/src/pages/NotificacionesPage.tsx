import { Bell, BellOff, Check, ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { PageHeader } from '../components/layout/PageHeader'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { EmptyState, ErrorState, Skeleton } from '../components/ui/Feedback'
import { Tabs } from '../components/ui/Tabs'
import { useToast } from '../components/ui/toast-context'
import { useApi } from '../hooks/useApi'
import { EVENTO_NOTIFICACIONES } from '../hooks/useNoLeidas'
import { formatFechaHora, formatRelativa } from '../lib/format'
import { rutaDeNotificacion } from '../lib/notificaciones'
import { errorMessage } from '../services/api'
import { esServicioNoDisponible, fetchNotificaciones, patchNotificacion } from '../services/notificaciones'
import type { Notificacion, NotificacionPaginated } from '../services/types'

type Ver = 'no-leidas' | 'todas'
const LIMIT = 20

type Carga = { disponible: true; datos: NotificacionPaginated; page: number; ver: Ver } | { disponible: false }

export function NotificacionesPage() {
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const ver: Ver = params.get('ver') === 'todas' ? 'todas' : 'no-leidas'
  const page = Math.max(1, Number.parseInt(params.get('page') ?? '1', 10) || 1)

  const { data, error, loading, reload, setData } = useApi<Carga>(async () => {
    try {
      const datos = await fetchNotificaciones({ leida: ver === 'todas' ? undefined : false, page, limit: LIMIT })
      return { disponible: true, datos, page, ver }
    } catch (e) {
      if (esServicioNoDisponible(e)) return { disponible: false }
      throw e
    }
  }, [ver, page])

  const irA = (nuevaVer: Ver, nuevaPagina: number, replace = false) => {
    const next = new URLSearchParams()
    if (nuevaVer === 'todas') next.set('ver', 'todas')
    if (nuevaPagina > 1) next.set('page', String(nuevaPagina))
    setParams(next, { replace })
  }
  const enCurso = useRef(new Set<string>())

  /** Único punto de cambio de estado leída/no leída (el contador de la navegación se engancha aquí). */
  const marcar = useCallback(
    async (n: Notificacion, leida: boolean): Promise<boolean> => {
      if (enCurso.current.has(n.id)) return false
      enCurso.current.add(n.id)
      try {
        const actualizada = await patchNotificacion(n.id, leida)
        setData((prev) => {
          // Solo se llama con la bandeja ya cargada; si no, se deja el estado como está.
          if (prev?.disponible !== true) return prev as Carga
          const { datos } = prev
          const delta = n.leida === actualizada.leida ? 0 : actualizada.leida ? -1 : 1
          const quitar = ver === 'no-leidas' && actualizada.leida
          return {
            disponible: true,
            page: prev.page,
            ver: prev.ver,
            datos: {
              ...datos,
              items: quitar
                ? datos.items.filter((x) => x.id !== n.id)
                : datos.items.map((x) => (x.id === n.id ? actualizada : x)),
              no_leidas: Math.max(0, datos.no_leidas + delta),
              total: quitar ? Math.max(0, datos.total - 1) : datos.total,
            },
          }
        })
        window.dispatchEvent(new Event(EVENTO_NOTIFICACIONES))
        return true
      } catch (e) {
        toast.error(errorMessage(e))
        return false
      } finally {
        enCurso.current.delete(n.id)
      }
    },
    [setData, toast, ver],
  )

  const abrir = async (n: Notificacion) => {
    const ruta = rutaDeNotificacion(n)
    if (!ruta) return
    if (!n.leida) await marcar(n, true)
    navigate(ruta)
  }

  const disponible = data?.disponible !== false
  const datos = data?.disponible ? data.datos : null
  const totalPaginas = datos ? Math.max(1, Math.ceil(datos.total / LIMIT)) : 1
  // Página vacía pero no la primera (página borrada al marcar, ?page=99, recarga): vuelve a una válida.
  // Solo cuenta si los datos son de la página/pestaña actuales (useApi conserva los anteriores mientras carga).
  const paginaVacia =
    data?.disponible === true && data.page === page && data.ver === ver && data.datos.items.length === 0 && page > 1
  useEffect(() => {
    if (!paginaVacia) return
    const destino = page > totalPaginas ? totalPaginas : page - 1
    const next = new URLSearchParams()
    if (ver === 'todas') next.set('ver', 'todas')
    if (destino > 1) next.set('page', String(destino))
    setParams(next, { replace: true })
  }, [paginaVacia, page, totalPaginas, ver, setParams])

  return (
    <>
      <PageHeader title="Notificaciones" description="Avisos que te afectan: anuncios destacados, guardias, horario y solicitudes." />

      <div className="toolbar">
        <Tabs<Ver>
          label="Filtrar notificaciones"
          value={ver}
          onChange={(v) => irA(v, 1)}
          items={[
            { value: 'no-leidas', label: 'No leídas', count: datos && disponible ? datos.no_leidas : undefined },
            { value: 'todas', label: 'Todas' },
          ]}
        />
      </div>

      {loading || paginaVacia ? (
        <Skeleton lines={6} height={22} />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void reload()} />
      ) : !disponible ? (
        <EmptyState icon={BellOff} title="Bandeja no disponible todavía">
          La bandeja se activará cuando el servidor de notificaciones esté disponible.
        </EmptyState>
      ) : !datos || datos.items.length === 0 ? (
        <EmptyState icon={Bell} title={ver === 'no-leidas' ? 'No tienes notificaciones sin leer' : 'No tienes notificaciones'}>
          {ver === 'no-leidas' ? 'Cuando haya novedades que te afecten, aparecerán aquí.' : 'Todavía no has recibido ningún aviso.'}
        </EmptyState>
      ) : (
        <>
          <ul className="notif-lista" aria-label="Notificaciones">
            {datos.items.map((n) => {
              const ruta = rutaDeNotificacion(n)
              const contenido = (
                <>
                  <span className="notif-titulo">
                    {!n.leida && <Badge tone="info">Nueva</Badge>}
                    {n.titulo}
                  </span>
                  {n.mensaje && <span className="notif-mensaje">{n.mensaje}</span>}
                  <span className="notif-fecha subtle" title={formatFechaHora(n.creada_en)}>
                    {formatRelativa(n.creada_en)}
                  </span>
                </>
              )
              return (
                <li key={n.id} className={['notif', !n.leida && 'notif-nueva'].filter(Boolean).join(' ')}>
                  {ruta ? (
                    <button type="button" className="notif-cuerpo notif-abrir" onClick={() => void abrir(n)}>
                      {contenido}
                    </button>
                  ) : (
                    <div className="notif-cuerpo">{contenido}</div>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={n.leida ? RotateCcw : Check}
                    onClick={() => void marcar(n, !n.leida)}
                    aria-label={`${n.leida ? 'Marcar como no leída' : 'Marcar como leída'}: ${n.titulo}`}
                  >
                    {n.leida ? 'Marcar como no leída' : 'Marcar como leída'}
                  </Button>
                </li>
              )
            })}
          </ul>
          {totalPaginas > 1 && (
            <nav className="notif-paginas" aria-label="Paginación">
              <Button size="sm" icon={ChevronLeft} disabled={page <= 1} onClick={() => irA(ver, page - 1)}>
                Anterior
              </Button>
              <span className="subtle">
                Página {page} de {totalPaginas}
              </span>
              <Button size="sm" disabled={page >= totalPaginas} onClick={() => irA(ver, page + 1)}>
                Siguiente <ChevronRight size={16} aria-hidden />
              </Button>
            </nav>
          )}
        </>
      )}
    </>
  )
}
