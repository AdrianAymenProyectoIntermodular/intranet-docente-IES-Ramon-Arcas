// Guiones de los vídeos de primeros pasos (spec docs/specs/M-16-videos-onboarding.md).
// Cada escena es una frase de locución y la acción que se graba mientras suena.
// `id` coincide con el id del módulo en frontend/src/lib/navigation.ts y en VIDEOS_MODULO.
// Presupuesto: plan gratuito de ElevenLabs (10.000 caracteres/mes); ver `npm run voz -- --coste`.

const main = (h) => h.page.locator('main')

/** Etiqueta de la franja lectiva en curso (hora de Madrid) en el selector de franjas de convivencia. */
async function franjaActual(h) {
  const opciones = await h.page.getByLabel('Franja').locator('option').allTextContents()
  const ahora = new Intl.DateTimeFormat('es-ES', { timeZone: 'Europe/Madrid', hour: '2-digit', minute: '2-digit' }).format(new Date())
  const actual = opciones.find((o) => {
    const m = o.match(/(\d\d:\d\d)–(\d\d:\d\d)/)
    return m && m[1] <= ahora && ahora < m[2]
  })
  if (!actual) throw new Error(`Graba convivencia en horario lectivo: a las ${ahora} no hay franja en curso`)
  return actual
}

export const GUIONES = [
  {
    id: 'anuncios',
    titulo: 'Tablón de anuncios',
    ruta: '/anuncios',
    escenas: [
      {
        texto: 'Todo lo que el centro tiene que contarte está en el tablón de anuncios.',
        accion: async (h) => {
          await h.pausa(600)
          await h.foco(main(h).getByRole('heading', { name: 'Tablón de anuncios' }), { zoom: 1.5, ms: 2600 })
        },
      },
      {
        texto:
          'Los destacados se quedan arriba, y con estas pestañas separas los avisos generales de los de tu departamento.',
        accion: async (h) => {
          await h.foco(main(h).locator('article, li').filter({ hasText: 'Destacado' }).first(), { zoom: 1.3, ms: 2600 })
          await h.pausa(2800)
          await h.clic(main(h).getByText('Departamento', { exact: true }).first(), { zoom: 1.5 })
          await h.pausa(1600)
          await h.clic(main(h).getByText('Todos', { exact: true }).first())
        },
      },
      {
        texto: '¿Buscas algo concreto? Filtra por curso o escribe una palabra, por ejemplo, claustro.',
        accion: async (h) => {
          await h.apuntar(main(h).getByRole('combobox').first())
          await h.pausa(900)
          await h.escribir(main(h).getByPlaceholder('Buscar en el tablón'), 'claustro', { zoom: 1.5 })
          await h.pausa(900)
          await h.soltar()
        },
      },
      {
        texto:
          'Si eres del equipo directivo, pulsa Publicar anuncio: título, texto, a quién va dirigido y, si quieres, hasta qué día se verá.',
        accion: async (h) => {
          await h.page.getByPlaceholder('Buscar en el tablón').fill('')
          await h.clic(h.page.getByRole('button', { name: 'Publicar anuncio' }), { zoom: 1.4 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.25 })
          await h.escribir(d.getByLabel('Título'), 'Excursión a Cartagena con 4º ESO')
          await h.escribir(d.getByLabel('Contenido'), 'Salida el martes a las 8:30.')
          await h.elegir(d.getByLabel('Ámbito'), { label: 'Geografía e Historia' })
          await h.elegir(d.getByLabel('Curso'), { label: '4º ESO' })
          await h.fecha(d.getByLabel('Caduca el'), '2026-12-22')
        },
      },
      {
        texto: 'Al caducar, el anuncio desaparece solo. Así el tablón nunca se llena de avisos viejos.',
        accion: async (h) => {
          await h.clic(h.page.getByRole('dialog').getByRole('button', { name: 'Publicar', exact: true }))
          await h.soltar()
        },
      },
    ],
  },
  {
    id: 'rrss',
    titulo: 'Publicaciones en redes',
    ruta: '/solicitudes?tipo=rrss',
    escenas: [
      {
        texto: '¿Habéis hecho una actividad que merece salir en las redes del centro? Pídelo desde Publicaciones.',
        accion: async (h) => {
          await h.pausa(500)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 3000 })
        },
      },
      {
        texto:
          'Pulsa Nueva publicación y cuenta qué se hizo, con quién y cuándo. Elige tu departamento y adjunta las fotos.',
        accion: async (h) => {
          await h.clic(h.page.getByRole('button', { name: 'Nueva publicación' }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.2 })
          await h.escribir(d.getByLabel('Título de la actividad'), 'Visita al Museo Arqueológico de Lorca')
          await h.escribir(d.getByLabel('Descripción breve'), 'El jueves, 1º de Bachillerato recorrió la sala romana con su guía.')
          await h.elegir(d.getByLabel('Departamento responsable'), { label: 'Geografía e Historia' })
          await h.apuntar(d.getByRole('button', { name: 'Imágenes de la actividad' }))
        },
      },
      {
        texto:
          'Debajo ves cómo le llegará al equipo de redes. Con tu texto se genera un borrador que ellos revisan antes de publicar: nada sale de forma automática.',
        accion: async (h) => {
          const d = h.page.getByRole('dialog')
          await h.foco(d.getByText('Así llegará al responsable'), { zoom: 1.5 })
          await h.pausa(4500)
          await h.clic(d.getByRole('button', { name: 'Enviar solicitud' }), { zoom: 1.4 })
        },
      },
      {
        texto: 'Después, sigue el estado de tu petición en la lista: pendiente, en curso o finalizada.',
        accion: async (h) => {
          await h.pausa(600)
          await h.foco(main(h).getByRole('table'), { zoom: 1.3 })
        },
      },
    ],
  },
  {
    id: 'retrasos',
    titulo: 'Retrasos',
    ruta: '/retrasos',
    escenas: [
      {
        texto: 'Registrar un retraso te lleva diez segundos.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { name: 'Registrar retraso' }), { zoom: 1.5, ms: 2400 })
        },
      },
      {
        texto: 'Busca al alumno por su nombre, o filtra por grupo, y selecciónalo.',
        accion: async (h) => {
          await h.escribir(main(h).getByRole('searchbox', { name: 'Buscar alumno por nombre' }), 'Noa', { zoom: 1.4 })
          await h.pausa(500)
          await h.clic(main(h).getByRole('button', { name: /Noa Hidalgo Llamas/ }))
        },
      },
      {
        texto: 'La fecha y la hora ya vienen puestas. Solo falta el módulo, y tu horario te sugiere los tuyos.',
        accion: async (h) => {
          await h.foco(main(h).getByLabel('Hora de llegada'), { zoom: 1.5, ms: 2600 })
          await h.pausa(2600)
          await h.escribir(main(h).getByLabel('Módulo o asignatura'), 'DWEC', { zoom: 1.5 })
        },
      },
      {
        texto: 'Pulsa Registrar retraso y listo, queda guardado.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Registrar retraso' }), { zoom: 1.5 })
        },
      },
      {
        texto:
          'Al lado tienes el histórico del alumno en este curso, para ver de un vistazo si llega tarde a menudo.',
        accion: async (h) => {
          await h.foco(main(h).getByRole('heading', { name: 'Histórico del alumno' }).locator('..'), { zoom: 1.3 })
        },
      },
    ],
  },
  {
    id: 'emplazamiento',
    titulo: 'Emplazamiento en el aula',
    ruta: '/emplazamiento',
    escenas: [
      {
        texto: '¿Cómo se sienta tu alumnado? Diséñalo en Emplazamiento en el aula.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 3000 })
        },
      },
      {
        texto: 'Elige el grupo y el módulo. Si das clase a ese grupo, tu horario te lo sugiere.',
        accion: async (h) => {
          await h.elegir(main(h).getByLabel('Grupo'), '2DAW', { zoom: 1.5 })
          await h.escribir(main(h).getByLabel('Módulo o asignatura'), 'DWEC')
        },
      },
      {
        texto: 'Crea un diseño nuevo y escoge la forma del aula: filas, parejas, grupos de trabajo o en U.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Nuevo', exact: true }), { zoom: 1.5 })
          await h.soltar()
          const nombre = main(h).getByLabel('Nombre del diseño')
          await nombre.fill('')
          await h.escribir(nombre, 'Examen trimestral', { zoom: 1.4 })
          await h.elegir(main(h).getByLabel('Distribución'), { index: 0 })
          await h.pausa(700)
          await h.elegir(main(h).getByLabel('Distribución'), { index: 1 })
        },
      },
      {
        texto: 'Después pulsa un pupitre para sentar a un alumno, o repártelos al azar, y guarda el diseño.',
        accion: async (h) => {
          await h.soltar()
          await h.clic(main(h).getByRole('button', { name: 'Repartir al azar' }), { zoom: 1.3 })
          await h.pausa(1200)
          await h.soltar()
          await h.clic(main(h).getByRole('button', { name: 'Guardar diseño' }), { zoom: 1.4 })
        },
      },
      {
        texto:
          'Puedes guardar varias distribuciones de la misma clase, por ejemplo, una para exámenes y otra para trabajar en grupo.',
        accion: async (h) => {
          await h.pausa(500)
          await h.foco(main(h).getByRole('heading', { name: 'Diseños' }).locator('..'), { zoom: 1.5 })
        },
      },
    ],
  },
  {
    id: 'convivencia',
    titulo: 'Aula de convivencia',
    ruta: '/convivencia',
    escenas: [
      {
        texto: 'El aula de convivencia se organiza entera desde aquí.',
        accion: async (h) => {
          await h.pausa(500)
          await h.foco(main(h).getByRole('tablist').first(), { zoom: 1.6 })
        },
      },
      {
        texto:
          'Jefatura deriva a un alumno con Nueva derivación: elige al alumno, los días y las franjas, el motivo y el trabajo que tiene que hacer.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Nueva derivación' }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.2 })
          await h.escribir(d.getByRole('textbox', { name: /Nombre del alumno/ }), 'Noa Hid')
          await h.clic(d.getByRole('button', { name: /Noa Hidalgo Llamas/ }))
          await h.apuntar(d.getByText('Día completo', { exact: true }).last())
          await h.escribir(d.getByLabel('Motivo'), 'Interrumpe la clase de forma reiterada.')
          await h.escribir(d.getByLabel('Trabajo a realizar'), 'Ejercicios 3 a 6 del tema 4.')
        },
      },
      {
        texto: 'El motivo solo lo ve jefatura. El profesor del aula ve únicamente el nombre, el grupo y la tarea.',
        accion: async (h) => {
          await h.clic(h.page.getByRole('dialog').getByRole('button', { name: 'Derivar alumno' }))
          await h.pausa(700)
          await h.foco(main(h).getByRole('listitem').filter({ hasText: 'Noa Hidalgo Llamas' }), { zoom: 1.7 })
        },
      },
      {
        texto:
          'En Hoy en el aula tienes el cuadrante del día: quién está de guardia en cada franja y qué alumnos van.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('tab', { name: 'Hoy en el aula' }), { zoom: 1.5 })
          await h.pausa(600)
          await h.soltar()
          await h.pausa(1500)
          await h.desplazar(500)
        },
      },
      {
        texto: 'Y si falta el profesor de guardia, en Sustituciones nombras a otro para esa franja.',
        accion: async (h) => {
          await h.desplazar(-800)
          await h.clic(main(h).getByRole('tab', { name: 'Sustituciones' }), { zoom: 1.4 })
          const franja = await franjaActual(h)
          await h.elegir(main(h).getByLabel('Franja'), { label: franja })
          await h.elegir(main(h).getByLabel('Docente'), { label: 'Laura Martínez Gómez' })
          await h.clic(main(h).getByRole('button', { name: 'Nombrar sustituto' }))
        },
      },
      {
        texto: 'Durante su hora, el responsable abre la pestaña Aula y pasa lista.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('tab', { name: 'Aula', exact: true }), { zoom: 1.4 })
          await h.pausa(700)
          await h.clic(main(h).getByRole('button', { name: /Asistió/ }).first(), { zoom: 1.6 })
        },
      },
    ],
  },
  {
    id: 'horario',
    titulo: 'Mi horario',
    ruta: '/horario',
    escenas: [
      {
        texto: 'Tu semana, de un vistazo: esto es Mi horario.',
        accion: async (h) => {
          await h.pausa(2500)
        },
      },
      {
        texto: 'Cada bloque es una hora: tus clases con el grupo y el aula, las guardias y las horas de reducción.',
        accion: async (h) => {
          await h.foco(main(h).getByText('DWEC', { exact: true }).first(), { zoom: 1.8, ms: 2200 })
          await h.pausa(2400)
          await h.foco(main(h).getByText('Guardia', { exact: true }).first(), { zoom: 1.8, ms: 2000 })
          await h.pausa(2200)
          await h.foco(main(h).getByText(/^Reducción/).first(), { zoom: 1.8, ms: 2000 })
        },
      },
      {
        texto: 'Arriba tienes el resumen: cuántas clases, guardias y reducciones haces a la semana.',
        accion: async (h) => {
          await h.foco(main(h).getByText(/clases, \d+ guardias/), { zoom: 1.8 })
        },
      },
      {
        texto: 'Y el día de hoy aparece marcado. En Inicio verás siempre lo que te toca hoy, sin buscarlo.',
        accion: async (h) => {
          await h.foco(main(h).getByText('Hoy', { exact: true }).first(), { zoom: 1.6, ms: 2500 })
          await h.pausa(2700)
          await h.clic(h.page.getByRole('link', { name: 'Inicio' }).first(), { zoom: 1.4 })
          await h.soltar()
        },
      },
    ],
  },
  {
    id: 'guardias',
    titulo: 'Guardias',
    ruta: '/guardias',
    // Ausencias ficticias de hoy (el módulo de ausencias es de Aymen) y dos docentes más de guardia en la franja 4.
    preparar: () => {
      const hoy = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Madrid' }).format(new Date())
      const dia = ['domingo', 'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado'][new Date(hoy).getDay()]
      return `["lucia.navarro@demo.intranet","irene.ferrer@demo.intranet"].forEach(e=>{const u=db.usuarios.findOne({email:e}); db.ausencias.insertOne({docente_id:u._id.toString(),fecha_inicio:"${hoy}",fecha_fin:"${hoy}",franjas:[],estado:"aprobada"})});
        ["elena.robles@demo.intranet","javier.soler@demo.intranet"].forEach(e=>{const u=db.usuarios.findOne({email:e}); const d=(u.horario["${dia}"]||[]).filter(b=>b.franja!=="4"); d.push({inicio:"11:25",fin:"12:20",franja:"4",tipo:"guardia",destino:"ordinaria"}); db.usuarios.updateOne({_id:u._id},{$set:{["horario.${dia}"]:d}})})`
    },
    escenas: [
      {
        texto: 'Cuando falta un compañero, sus clases se convierten en guardias. Las ves todas en Guardias.',
        accion: async (h) => {
          await h.pausa(500)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 3200 })
        },
      },
      {
        texto:
          'Jefatura pulsa Asignar guardias del día. La intranet elige, entre quien está de guardia en esa hora, a quien menos guardias ha hecho en ese hueco. Si hay empate, lo sortea.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Asignar guardias del día' }), { zoom: 1.5 })
          await h.pausa(900)
          await h.soltar()
          await h.pausa(1500)
          await h.foco(main(h).getByRole('listitem').filter({ hasText: 'Le corresponde' }).first(), { zoom: 1.6 })
        },
      },
      {
        texto: 'Si el asignado no puede, jefatura cambia quién la cubre.',
        accion: async (h) => {
          const g = main(h).getByRole('listitem').filter({ hasText: 'Le corresponde' }).filter({ hasText: '11:25' }).first()
          const guardia = (await g.count()) ? g : main(h).getByRole('listitem').filter({ hasText: 'Le corresponde' }).first()
          await h.clic(guardia.getByRole('button', { name: 'Cambiar quién la cubre' }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.4 })
          // La primera opción es quien la cubre ahora; se elige a otro docente disponible del hueco.
          await h.clic(d.getByRole('radio', { name: /^(?!.*la cubre ahora)/ }).first())
          await h.clic(d.getByRole('button', { name: 'Asignar a este docente' }))
          await h.soltar()
        },
      },
      {
        texto: 'Y al terminar, se marca como cubierta y se suma al contador del profesor.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Marcar como cubierta' }).first(), { zoom: 1.6 })
          await h.clic(h.page.getByRole('dialog').getByRole('button', { name: 'Marcar como cubierta' }))
        },
      },
      {
        texto: 'Con los botones de arriba cambias de día para ver el cuadrante de cualquier fecha.',
        accion: async (h) => {
          await h.soltar()
          await h.desplazar(-2000)
          await h.clic(main(h).getByRole('button', { name: 'Día siguiente' }), { zoom: 1.5 })
          await h.pausa(900)
          await h.clic(main(h).getByRole('button', { name: 'Hoy', exact: true }))
        },
      },
    ],
  },
  {
    id: 'solicitudes',
    titulo: 'Solicitudes',
    ruta: '/solicitudes',
    escenas: [
      {
        texto:
          'Una avería en el aula, material para tu departamento o cualquier otra petición: todo va por Solicitudes.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }).locator('..'), { zoom: 1.5, ms: 3500 })
        },
      },
      {
        texto:
          'Pulsa Nueva solicitud y elige el tipo. Por ejemplo, una incidencia: indica el aula, el equipo y qué le pasa. Puedes adjuntar una foto.',
        accion: async (h) => {
          await h.clic(h.page.getByRole('button', { name: 'Nueva solicitud' }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.2 })
          await h.clic(d.getByRole('button', { name: /Incidencia RMI/ }))
          await h.escribir(d.getByLabel('Título'), 'El proyector del aula A2 parpadea')
          await h.escribir(d.getByLabel('Aula o espacio'), 'A2')
          await h.escribir(d.getByLabel('Dispositivos afectados'), 'Proyector')
          await h.escribir(d.getByLabel('Qué ocurre'), 'Se apaga cada pocos minutos.')
          await h.apuntar(d.getByRole('button', { name: /Fotos de la avería/ }))
        },
      },
      {
        texto:
          'La solicitud llega a su responsable, y tú sigues su estado: pendiente, en curso, resuelta y finalizada.',
        accion: async (h) => {
          await h.clic(h.page.getByRole('dialog').getByRole('button', { name: 'Enviar solicitud' }))
          await h.soltar()
          await h.pausa(800)
          // Al enviarla se abre su ficha: progreso, responsable y estado.
          await h.foco(h.page.getByRole('dialog').getByRole('list', { name: 'Progreso de la solicitud' }), { zoom: 1.5 })
        },
      },
      {
        texto: 'Abre cualquiera para ver su historial y escribir comentarios.',
        accion: async (h) => {
          await h.page.keyboard.press('Escape')
          await h.soltar()
          await h.pausa(400)
          await h.clic(main(h).getByText('Pizarra digital descalibrada'), { zoom: 1.3 })
          await h.pausa(500)
          await h.foco(h.page.getByRole('region', { name: 'Actividad y comentarios' }), { zoom: 1.4 })
        },
      },
      {
        texto: 'Usa los filtros para ver solo un tipo, un estado o solo las tuyas.',
        accion: async (h) => {
          await h.page.keyboard.press('Escape')
          await h.soltar()
          await h.pausa(400)
          await h.clic(main(h).getByRole('tab', { name: /RMI/ }).first(), { zoom: 1.4 })
          await h.pausa(700)
          await h.clic(main(h).getByRole('tab', { name: /Todas/ }).first())
        },
      },
    ],
  },
  {
    id: 'fem',
    titulo: 'Formación en Empresas',
    ruta: '/fem',
    escenas: [
      {
        texto: 'En Formación en Empresas sigues a tu alumnado en prácticas.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 2800 })
        },
      },
      {
        texto: 'Arriba tienes el resumen: cuántos están en prácticas, cuántas empresas colaboran y el avance medio.',
        accion: async (h) => {
          await h.foco(main(h).getByText('En prácticas ahora').locator('../..'), { zoom: 1.5 })
        },
      },
      {
        texto:
          'Cada alumno muestra sus horas sobre las quinientas previstas. Para actualizarlas, pulsa Horas, escribe el total y guarda.',
        accion: async (h) => {
          await h.soltar()
          const fila = main(h).getByRole('row').filter({ hasText: 'En prácticas' }).first()
          await h.foco(fila, { zoom: 1.4, ms: 2500 })
          await h.pausa(2600)
          await h.clic(fila.getByRole('button', { name: /Actualizar horas/ }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          const horas = d.getByLabel('Horas cursadas')
          await horas.fill('')
          await h.escribir(horas, '410', { zoom: 1.5 })
          await h.clic(d.getByRole('button', { name: 'Guardar horas' }))
          await h.soltar()
        },
      },
      {
        texto: 'Filtra por estado o busca por alumno o empresa.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('tab', { name: /^Finalizadas/ }), { zoom: 1.4 })
          await h.pausa(900)
          await h.clic(main(h).getByRole('tab', { name: /^Todos/ }))
          await h.escribir(main(h).getByRole('searchbox', { name: 'Buscar alumno o empresa' }), 'Nexo')
        },
      },
      {
        texto: 'Y en la pestaña Mapa localizas todas las empresas colaboradoras.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('tab', { name: 'Mapa' }), { zoom: 1.5 })
          await h.soltar()
          await h.pausa(1500)
        },
      },
    ],
  },
  {
    id: 'direccion',
    titulo: 'Indicadores del centro',
    ruta: '/direccion',
    escenas: [
      {
        texto: 'Indicadores del centro reúne los datos clave para el equipo directivo.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 3000 })
        },
      },
      {
        texto: 'Solicitudes abiertas, docentes activos y alumnado en prácticas, siempre con datos reales.',
        accion: async (h) => {
          await h.foco(main(h).getByText('Solicitudes abiertas').first().locator('../..'), { zoom: 1.4 })
        },
      },
      {
        texto:
          'Debajo ves cómo van las solicitudes por tipo, las publicaciones en redes y las horas de Formación en Empresas.',
        accion: async (h) => {
          await h.soltar()
          await h.desplazar(420)
          await h.pausa(2500)
          await h.desplazar(380)
        },
      },
      {
        texto:
          'En retrasos tienes los datos por grupo y por módulo, y el alumnado que supera el umbral. Ese umbral lo ajustas tú: cambia el número y guarda.',
        accion: async (h) => {
          const titulo = main(h).getByRole('heading', { name: 'Retrasos por grupo' })
          await titulo.scrollIntoViewIfNeeded()
          await h.desplazar(150)
          await h.pausa(3500)
          const umbral = main(h).getByRole('spinbutton').first()
          await umbral.fill('')
          await h.escribir(umbral, '4', { zoom: 1.6 })
          await h.clic(main(h).getByRole('button', { name: 'Guardar umbral' }))
        },
      },
      {
        texto: 'También verás cómo se está usando el aula de convivencia.',
        accion: async (h) => {
          await h.soltar()
          await main(h).getByRole('heading', { name: /Uso del aula de convivencia/ }).scrollIntoViewIfNeeded()
          await h.desplazar(200)
        },
      },
    ],
  },
  {
    id: 'auditoria',
    titulo: 'Auditoría',
    ruta: '/auditoria',
    // Tras reiniciar la BD el registro está vacío: unas acciones ficticias de la última hora para enseñarlo.
    preparar: `const u=(e)=>db.usuarios.findOne({email:e}); const ahora=Date.now(); let n=0;
      const r=(e,accion,tipo,detalle)=>{const x=u(e); db.auditoria.insertOne({usuario_id:x._id.toString(),usuario_nombre:x.name,accion,recurso_tipo:tipo,recurso_id:null,detalle,fecha:new Date(ahora-(++n)*7*60000)})};
      r("laura.martinez@demo.intranet","usuarios.put_roles","usuario",{usuario:"Andrés Peñalver Gil",antes:["docente"],despues:["docente","responsable_ticket"]});
      r("marta.canovas@demo.intranet","retrasos.create","retraso",{alumno:"Noa Hidalgo Llamas",grupo:"2DAW",hora:"08:24",modulo:"DWES"});
      r("elena.robles@demo.intranet","anuncios.create","anuncio",{titulo:"Claustro ordinario del primer trimestre",ambito:"general"});
      r("javier.soler@demo.intranet","retrasos.create","retraso",{alumno:"Gala Quiles Jover",grupo:"2ESO-B",hora:"08:31",modulo:"Inglés"});
      r("laura.martinez@demo.intranet","usuarios.put_roles","usuario",{usuario:"Sergio Alcaraz Vidal",antes:["docente"],despues:["docente","responsable_ticket"]});`,
    escenas: [
      {
        texto: 'Auditoría registra las acciones importantes: quién hizo qué y cuándo.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }).locator('..'), { zoom: 1.6, ms: 3500 })
        },
      },
      {
        texto: 'Filtra por tipo de acción, por recurso o por fechas para encontrar lo que buscas.',
        accion: async (h) => {
          await h.elegir(main(h).getByLabel('Acción'), { label: 'Cambio de roles' }, { zoom: 1.5 })
          await h.pausa(1200)
          await h.elegir(main(h).getByLabel('Acción'), { index: 0 })
          await h.soltar()
        },
      },
      {
        texto: 'Cada fila muestra la fecha, el usuario y la acción. Pulsa Ver para el detalle del cambio.',
        accion: async (h) => {
          const fila = main(h).getByRole('row').filter({ has: h.page.getByRole('button', { name: 'Ver' }) }).first()
          await h.foco(fila, { zoom: 1.4, ms: 2500 })
          await h.pausa(2700)
          await h.clic(fila.getByRole('button', { name: 'Ver' }), { zoom: 1.5 })
          await h.soltar()
        },
      },
      {
        texto: 'Es solo de lectura: nadie puede modificar ni borrar el registro.',
        accion: async (h) => {
          await h.foco(h.page.getByRole('dialog'), { zoom: 1.4 })
        },
      },
    ],
  },
  {
    id: 'usuarios',
    titulo: 'Usuarios y roles',
    ruta: '/admin/usuarios',
    escenas: [
      {
        texto: 'Desde Usuarios y roles gestionas quién entra en la intranet.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 3000 })
        },
      },
      {
        texto: 'Cuando un profesor accede por primera vez, su cuenta queda pendiente. Revísala y pulsa Aprobar.',
        accion: async (h) => {
          await h.clic(main(h).getByText('Pendientes', { exact: true }).first(), { zoom: 1.5 })
          await h.pausa(700)
          const fila = main(h).getByRole('row').filter({ hasText: 'Hugo Carrasco' })
          await h.foco(fila, { zoom: 1.4 })
          await h.pausa(1200)
          await h.clic(fila.getByRole('button', { name: 'Aprobar' }))
          const d = h.page.getByRole('dialog')
          if (await d.count()) await h.clic(d.getByRole('button', { name: /Aprobar|Confirmar|Activar/ }).last())
        },
      },
      {
        texto:
          'Con Editar le asignas departamento, roles y competencias, como responsable de incidencias o de compras.',
        accion: async (h) => {
          await h.clic(main(h).getByText('Todas', { exact: true }).first())
          await h.soltar()
          const fila = main(h).getByRole('row').filter({ hasText: 'Andrés Peñalver' })
          await h.clic(fila.getByRole('button', { name: 'Editar' }), { zoom: 1.4 })
          const d = h.page.getByRole('dialog')
          await h.foco(d.getByRole('group', { name: 'Roles' }), { zoom: 1.3 })
          await h.clic(d.getByRole('checkbox', { name: /Tutoría FEM/ }))
          await h.foco(d.getByRole('group', { name: 'Solicitudes que gestiona' }), { zoom: 1.3 })
          await h.clic(d.getByRole('checkbox', { name: /Gestión de compras/ }))
          await h.clic(d.getByRole('button', { name: 'Guardar cambios' }))
          await h.soltar()
        },
      },
      {
        texto: 'Si alguien aún no ha entrado, dalo de alta con su correo del centro.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Dar de alta' }).first(), { zoom: 1.5 })
          await h.soltar()
          await h.pausa(2200)
          await h.page.keyboard.press('Escape')
        },
      },
      {
        texto: 'Y con los filtros localizas a cualquiera por estado, rol o departamento.',
        accion: async (h) => {
          await h.elegir(main(h).getByRole('combobox').first(), { label: 'Jefatura de estudios' }, { zoom: 1.5 })
          await h.pausa(1200)
          await h.soltar()
        },
      },
    ],
  },
  {
    id: 'horarios-admin',
    titulo: 'Horarios del profesorado',
    ruta: '/admin/horarios',
    escenas: [
      {
        texto: 'La administración crea el horario de cada docente desde Horarios.',
        accion: async (h) => {
          await h.pausa(400)
          await h.foco(main(h).getByRole('heading', { level: 1 }).locator('..'), { zoom: 1.5, ms: 3400 })
        },
      },
      {
        texto:
          'Elige un docente y verás su semana. Pulsa una hora para poner una clase, una guardia o una reducción, con su grupo y su aula.',
        accion: async (h) => {
          await h.elegir(main(h).getByLabel('Docente', { exact: true }), { label: 'Elena Robles Marín · Matemáticas' }, { zoom: 1.5 })
          await h.soltar()
          await h.pausa(1200)
          await h.clic(main(h).getByRole('button', { name: 'Martes, franja 1, 08:15 a 09:10' }), { zoom: 1.5 })
          const d = h.page.getByRole('dialog')
          await h.foco(d, { zoom: 1.4 })
          await h.elegir(d.getByLabel('Tipo'), { index: 0 })
          await h.escribir(d.getByLabel('Asignatura'), 'Matemáticas')
          await h.escribir(d.getByLabel('Grupo'), '2ESO-B')
          await h.escribir(d.getByLabel('Aula'), 'B2')
          await h.clic(d.getByRole('button', { name: 'Aplicar' }))
          await h.soltar()
        },
      },
      {
        texto: 'Los cambios no se aplican hasta que pulsas Guardar.',
        accion: async (h) => {
          await h.clic(main(h).getByRole('button', { name: 'Guardar', exact: true }), { zoom: 1.6 })
        },
      },
      {
        texto: 'En Franjas del centro defines las horas de clase y los recreos, comunes para todo el claustro.',
        accion: async (h) => {
          await h.soltar()
          await h.clic(main(h).getByRole('tab', { name: 'Franjas del centro' }), { zoom: 1.4 })
          await h.soltar()
          await h.pausa(600)
          await h.foco(main(h).getByRole('table'), { zoom: 1.2 })
        },
      },
    ],
  },
  {
    id: 'privacidad',
    titulo: 'Privacidad y datos',
    ruta: '/perfil',
    // DNI ficticio (formato válido) para que el formulario no salga vacío.
    preparar: `db.usuarios.updateOne({email:"laura.martinez@demo.intranet"},{$set:{dni:"12345678Z",telefono:"600 123 456"}})`,
    escenas: [
      {
        texto: 'Tus datos personales están en Mi perfil.',
        accion: async (h) => {
          await h.pausa(300)
          await h.foco(main(h).getByRole('heading', { level: 1 }), { zoom: 1.6, ms: 2500 })
        },
      },
      {
        texto:
          'Revisa tu nombre, tu DNI y tu teléfono: se usan para rellenar los documentos que generes. Si algo no está bien, corrígelo y guarda.',
        accion: async (h) => {
          const tel = main(h).getByLabel('Teléfono')
          await h.foco(main(h).getByRole('heading', { name: 'Datos personales' }).locator('..'), { zoom: 1.4, ms: 4000 })
          await h.pausa(4200)
          await tel.fill('')
          await h.escribir(tel, '968 000 000', { zoom: 1.6 })
          await h.clic(main(h).getByRole('button', { name: 'Guardar cambios' }))
        },
      },
      {
        texto: 'En Privacidad y datos puedes descargar una copia de toda tu información en cualquier momento.',
        accion: async (h) => {
          await h.soltar()
          await main(h).getByRole('heading', { name: 'Privacidad y datos' }).scrollIntoViewIfNeeded()
          await h.desplazar(200)
          await h.foco(main(h).getByRole('heading', { name: 'Privacidad y datos' }).locator('..'), { zoom: 1.4 })
          await h.apuntar(main(h).getByRole('button', { name: 'Descargar mis datos' }))
        },
      },
    ],
  },
  {
    id: 'notificaciones',
    titulo: 'Notificaciones',
    ruta: '/notificaciones',
    // BLOQUEADO: la bandeja necesita el backend de notificaciones (I4-01, Aymen). No se genera voz ni vídeo.
    bloqueado: true,
    escenas: [
      {
        texto:
          'En Notificaciones tienes los avisos que te afectan: anuncios destacados, guardias, cambios de horario y solicitudes.',
      },
      { texto: 'Las no leídas aparecen primero, y el contador del menú te dice cuántas te quedan.' },
      { texto: 'Activa los avisos en este dispositivo desde Mi perfil y te llegarán aunque tengas la intranet cerrada.' },
    ],
  },
]
