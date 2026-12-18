import type { HelpGuide } from './help-catalog';
import type { MODULE_CATALOG } from './module-catalog';

export type JourneyTarget = { selector: string; text?: string };
export type JourneyStep = {
  title: string;
  description: string;
  target: JourneyTarget;
  advance: 'manual' | 'click';
  missing: string;
};
type ModuleId = (typeof MODULE_CATALOG)[number][0] | 'mesa-control';
const css = (selector: string): JourneyTarget => ({ selector });
const control = (text: string): JourneyTarget => ({ selector: 'button, a, [role="tab"]', text });
const step = (title: string, description: string, target: JourneyTarget, advance: JourneyStep['advance'] = 'manual', missing = 'Este control requiere datos, permisos o una selección previa. Completa la indicación anterior o salta este paso.') : JourneyStep => ({ title, description, target, advance, missing });
const search = (selector = 'input[placeholder^="Buscar"]') => step('Busca el registro', 'Escribe en el campo resaltado para filtrar los registros. Cuando encuentres el que necesitas, pulsa Siguiente en esta guía.', css(selector));
const row = () => step('Abre un registro', 'Haz clic en la fila del registro que quieres consultar. Se abrirá su ficha y continuaremos allí.', css('tbody tr.cursor-pointer'), 'click', 'No hay filas disponibles para abrir. Ajusta los filtros o espera a que termine la carga. No es necesario crear datos para recorrer la guía.');
const save = (text = 'Guardar') => step('Revisa antes de guardar', 'Comprueba los datos del formulario. El botón resaltado guarda cambios reales: úsalo solo si quieres conservarlos. Puedes terminar la guía sin guardar.', control(text));
const table = () => step('Consulta los resultados', 'Revisa los registros visibles y sus columnas. Puedes usar los filtros de la tabla para afinar la consulta.', css('table'), 'manual', 'La tabla aparecerá cuando haya datos disponibles. Ajusta la selección o revisa el aviso del módulo.');

// Targets refer to rendered controls, never to a recreated screen or an arbitrary fallback.
// Read-only/review steps do not require performing a write to finish the guide.
export const HELP_JOURNEYS: Record<ModuleId, JourneyStep[]> = {
  mesa_lector: [
    step('Elige el formato', 'Selecciona el ramo y la categoría del documento.', control('Formatos')),
    step('Revisa las reglas', 'Compara los campos configurados para cada formato.', control('Reglas')),
    step('Prueba los cambios', 'Ejecuta una simulación antes de publicar.', control('Pruebas')),
  ],
  corporativo: [
    step('Elige el ejercicio', 'Usa las flechas para cambiar de año.', css('button[aria-label="Ejercicio siguiente"]')),
    step('Prepara la asamblea', 'Abre el formulario para revisar la agenda sugerida.', control('Registrar asamblea'), 'click'),
    step('Asigna un compromiso', 'Cada acuerdo lleva responsable y vencimiento.', control('Añadir acuerdo')),
    save('Guardar reunión'),
  ],
  activos: [
    search(),
    step('Consulta la disponibilidad', 'Filtra por estado para ver qué equipos están disponibles o en uso.', css('#asset-status')),
    step('Revisa los movimientos', 'Abre el historial de un activo para consultar sus responsables anteriores.', control('Historial')),
  ],
  portales: [
    search(),
    step('Revisa el acceso', 'Cada tarjeta muestra el usuario y los agentes habilitados. Abre la cuenta para consultar sus datos.', css('main article')),
  ],
  inteligencia: [
    step('Comprueba el alcance', 'Revisa si está pausado o en observación, y el consumo del mes.', css('#ai-status')),
    step('Compara los modelos', 'Los resultados sintéticos son independientes de los clientes.', control('Comparativa')),
    step('Define tus límites', 'Configura las funciones antes de autorizar el procesamiento.', control('Configuración')),
  ],
  contacto: [
    search(),
    step('Filtra la actividad', 'Despliega los filtros y aplica el periodo, canal o responsable que te interese.', css('form summary')),
    step('Registra una llamada', 'Elige al cliente y su póliza antes de guardar. El próximo paso queda como nota.', control('Registrar contacto'), 'manual', 'Para registrar contactos necesitas permiso de operación.'),
  ],
  inicio: [
    step('Elige tu área de trabajo', 'Estas tarjetas abren los módulos permitidos para tu cuenta. Al entrar a uno, usa su signo de interrogación para iniciar su recorrido.', css('a[href="/clientes"], a[href="/cobranza"], a[href="/pendientes"]')),
    step('Consulta Ayuda', 'Desde Ayuda puedes buscar una tarea e iniciar su recorrido directamente en el módulo correspondiente.', css('a[href="/ayuda"]')),
  ],
  clientes: [search('input[placeholder="Buscar cliente..."]'), row(),
    step('Comprueba la identidad', 'Esta es la ficha real del cliente que abriste. Verifica el nombre y el RFC antes de cambiar sus datos.', css('#edit-nombre')),
    step('Revisa el contacto', 'Comprueba el correo del cliente. Puedes corregirlo aquí si tienes autorización.', css('#edit-correo')),
    step('Consulta el expediente', 'Aquí aparece la liga de su expediente único. Debe corresponder al RFC del cliente.', css('#edit-expediente')),
    save(),
  ],
  cobranza: [
    step('Selecciona la aseguradora', 'Elige la aseguradora cuyo reporte necesitas consultar.', css('a[href*="?insurer="]')),
    step('Define el periodo', 'Ajusta las fechas y aplica el filtro del periodo que quieres consultar.', css('input[type="date"]')),
    step('Filtra la tabla', 'Usa este filtro para encontrar la póliza o el cliente dentro del reporte.', css('thead input, thead button')),
    table(),
  ],
  renovaciones: [
    step('Selecciona la aseguradora', 'Selecciona la aseguradora y revisa los filtros de vencimiento. En móvil, despliega primero los controles de filtros.', css('select[aria-label="Aseguradora"]')),
    search('#renewal-search'), row(),
    step('Revisa el seguimiento', 'Este formulario pertenece a la póliza que abriste. Comprueba el estado antes de modificarlo.', css('.fixed select')),
    step('Abre el expediente', 'Este control permite consultar o preparar la documentación de la renovación. Verifica la póliza y su vigencia.', control('Crear expediente de renovación / agregar archivos')),
  ],
  cumpleanos: [search(), step('Filtra el directorio', 'Puedes combinar los filtros por columna para ubicar los cumpleaños que necesitas.', css('input[aria-label^="Filtrar por"]')), table()],
  cumpleanos_agentes: [search(), step('Filtra por agente o promotoría', 'Usa los filtros del directorio y comprueba la información de contacto antes de preparar una felicitación.', css('input[aria-label^="Filtrar por"]')), table()],
  agentes: [search(), row(), step('Revisa los datos del agente', 'Comprueba la clave, promotoría y datos de contacto de la ficha abierta.', css('.fixed input')), save()],
  pendientes: [
    step('Selecciona el tipo de pendiente', 'Elige la sección que necesitas consultar. Luego abre uno de sus registros.', control('Emisión y Servicios')),
    row(),
    step('Consulta el expediente', 'La ficha muestra los documentos y requisitos del movimiento seleccionado.', control('Integración del expediente'), 'click'),
    step('Registra seguimiento', 'Vuelve a Seguimiento para revisar el historial y los cambios del caso.', control('Seguimiento'), 'click'),
    save('Guardar seguimiento'),
  ],
  cartera: [search('input[aria-label="Buscar en cualquier columna"]'), row(),
    step('Elige al prospectador', 'Selecciona al prospectador de la póliza abierta. Revisa su esquema y distribución antes de guardar.', css('select[name="prospector"]')), save()],
  prospectadores: [search(),
    step('Registra un prospectador', 'Si no existe en el directorio, abre el formulario de registro.', control('Registrar prospectador'), 'click'),
    step('Completa sus datos', 'Captura nombre, contacto y esquema de pago en el formulario real.', css('.fixed input')), save()],
  cobranza_prospectadores: [
    step('Elige el periodo', 'Haz clic en el periodo que deseas revisar antes de cargar estados de cuenta.', css('tbody tr.cursor-pointer'), 'click'),
    step('Selecciona el archivo', 'Carga el estado de cuenta correspondiente al periodo seleccionado.', css('input[type="file"]')),
    step('Revisa la vista previa', 'Al elegir el archivo se genera la vista previa. Revisa movimientos y excepciones antes de aplicarla.', css('.fixed table')),
    step('Revisa y aplica', 'Aplicar carga guarda los resultados reales. Confirma que el periodo, asignaciones e importes sean correctos; puedes finalizar la guía sin aplicarlos.', control('Aplicar carga')),
  ],
  estados_agentes: [
    step('Selecciona el periodo', 'Elige un periodo con estados generados. Generar / actualizar estados modifica los estados de ese periodo.', css('select')),
    step('Abre el estado', 'Haz clic en Ver / editar para consultar las comisiones y el destinatario del prospectador.', control('Ver / editar'), 'click'),
    save('Guardar cambios'),
    step('Revisa el envío', 'Enviar versión guardada utiliza datos reales. Revisa el destinatario y el estado antes de enviar; finalizar esta guía no envía correos.', control('Enviar versión guardada')),
  ],
  polizas: [search('input[aria-label="Buscar póliza, cliente o RFC"]'),
    step('Abre la ficha', 'Selecciona Ver ficha en la póliza que quieres revisar.', control('Ver ficha'), 'click'),
    step('Consulta o edita los datos', 'Abre los datos de la póliza para revisar su identidad y vínculo al expediente.', control('Editar datos / vincular expediente'), 'click'),
    save('Guardar póliza'),
  ],
  recluta: [search(),
    step('Agrega un recluta', 'Cuando el prospecto no exista, abre el formulario de registro.', control('Agregar Recluta'), 'click'),
    step('Captura sus datos', 'Completa la información disponible del prospecto. Los campos pertenecen al registro real.', css('.fixed input')),
    step('Revisa el registro', 'Confirma la información antes de registrar al prospecto. Puedes cerrar el formulario sin guardar al terminar la guía.', css('.fixed button[type="submit"]')),
  ],
  dashboards: [
    step('Personaliza tu tablero', 'Abre la selección de indicadores para configurar tu tablero.', control('Personalizar'), 'click'),
    step('Elige tus indicadores', 'Activa los indicadores y utiliza las flechas para ordenarlos.', css('[aria-label="Personalizar tablero"] input[type="checkbox"]')),
    save('Guardar mi tablero'),
    step('Actualiza las fuentes', 'Este botón vuelve a consultar las fuentes. Revisa el alcance y hora de consulta de cada tarjeta.', control('Actualizar')),
  ],
  configuracion_mail: [
    step('Configura el remitente', 'Captura la cuenta remitente que utilizarás para tus envíos.', css('input[type="email"]')),
    step('Contraseña de aplicación', 'Ingresa la contraseña de aplicación de Gmail, no la contraseña normal de Google.', css('input[type="password"]')),
    save(),
    step('Prueba la conexión', 'Después de guardar puedes probar la autenticación. Este control no envía un correo.', control('Probar conexión')),
  ],
  mails_automaticos: [
    step('Edita una automatización', 'Abre Editar en la automatización que quieres revisar.', control('Editar'), 'click'),
    step('Revisa la frecuencia', 'Selecciona la frecuencia y comprueba la hora y los destinatarios del envío.', css('select')),
    save(),
  ],
  carga_bases: [
    step('Selecciona la fuente', 'Elige la fuente del reporte que vas a actualizar.', css('[role="tablist"][aria-label="Fuente del reporte"] button')),
    step('Selecciona el reporte', 'Elige el archivo del reporte. Todavía no se aplica la actualización.', css('input[type="file"]')),
    step('Genera la vista previa', 'Haz clic para revisar conciliación, duplicados y cambios propuestos.', control('Generar vista previa'), 'click'),
    step('Confirma solo tras revisar', 'Este botón actualiza la base real y crea un respaldo. Revisa la vista previa antes de usarlo. Puedes terminar el recorrido sin aplicar.', control('Aplicar actualización y crear respaldo')),
  ],
  time_machine: [
    step('Selecciona una base', 'Elige la base cuyos respaldos quieres consultar.', css('[data-journey="backup-source"]'), 'click'),
    step('Revisa la versión', 'Comprueba fecha y versión. Restaurar abre la confirmación, todavía no reemplaza la base.', control('Restaurar'), 'click'),
    step('Comprueba la confirmación', 'Este es el diálogo real de restauración. Escribir RESTAURAR y confirmar reemplaza la base vigente. Para aprender no es necesario restaurar; termina la guía y cancela el diálogo.', css('.fixed input')),
  ],
  suplantacion: [search(), step('Consulta una cuenta', 'Ver como abre la confirmación. Escribe tu propia contraseña solo si quieres iniciar la consulta.', control('Ver como'))],
  accesos: [
    step('Busca al usuario', 'Revisa la lista para localizar la cuenta correcta antes de editar sus permisos.', css('table')),
    step('Abre sus permisos', 'Haz clic en Editar en la cuenta que necesitas revisar.', control('Editar'), 'click'),
    step('Configura el alcance', 'Revisa rol, aseguradoras, promotorías y los permisos de lectura u operación por módulo.', css('.fixed select')), save(),
  ],
  cotizaciones: [
    step('Crea una cotización', 'Abre Cotizar para identificar al cliente y el producto.', control('Cotizar'), 'click'),
    step('Completa la solicitud', 'Busca al cliente o captura un prospecto y revisa los datos requeridos.', css('.fixed input')),
    step('Registra la cotización', 'Registrar cotización crea un registro real. No significa que la aseguradora ya haya cotizado. Puedes finalizar sin registrarlo.', control('Registrar cotización')),
  ],
  gestion_comercial: [
    step('Abre una oportunidad', 'Haz clic para abrir el formulario de nueva oportunidad.', control('Nueva oportunidad'), 'click'),
    step('Selecciona al cliente', 'Busca un cliente o registra el prospecto y completa los datos comerciales.', css('.fixed input')),
    step('Revisa antes de crear', 'Crear oportunidad guarda un registro real en el tablero. Revisa sus datos antes de hacerlo.', control('Crear oportunidad')),
  ],
  logs: [search('input[placeholder="Usuario, acción, registro o ruta"]'),
    step('Filtra los eventos', 'Selecciona el módulo y resultado que necesitas investigar.', css('select')),
    step('Abre un evento', 'Selecciona una fila del historial para consultar los cambios registrados.', css('tbody tr.cursor-pointer'), 'click'),
    step('Revisa el detalle', 'Aquí puedes revisar los datos modificados. Consultar el evento no revierte los cambios.', css('.fixed dl')),
  ],
  rrhh: [
    step('Consulta colaboradores', 'Selecciona Colaboradores para revisar el directorio.', control('Colaboradores'), 'click'),
    table(),
    step('Consulta vacaciones', 'Abre Vacaciones para revisar las fechas y registros disponibles.', control('Vacaciones'), 'click'), table(),
  ],
  redes_sociales: [
    step('Elige la campaña', 'Selecciona la campaña cuyo contenido quieres consultar.', css('select[aria-label="Campaña"]')),
    step('Abre una publicación', 'Selecciona una pieza para ver su copy, arte y fecha propuesta.', css('[data-journey="social-post"]'), 'click'),
    step('Revisa el contenido', 'Edita el copy de la publicación si tienes operación. Las piezas publicadas permanecen bloqueadas.', css('textarea')),
    step('Consulta el historial', 'Abre el historial para revisar los cambios de esta publicación.', control('Historial de cambios')),
  ],
  campanas: [
    step('Crea una campaña', 'Abre el editor de una campaña nueva.', control('Nueva campaña'), 'click'),
    step('Prepara el mensaje', 'Completa la audiencia y el contenido. Revisa las variables antes de guardar.', css('textarea')),
    save('Guardar borrador'),
    step('Prueba interna', 'Este correo es el destinatario de la prueba. El envío de prueba es real; comprueba la dirección antes de pulsar Enviar correo de prueba.', css('#campaign-test-email')),
    step('Revisa la audiencia', 'Genera la vista previa para comprobar destinatarios y mensajes antes de aprobar cualquier envío.', control('Generar audiencia y vista previa')),
  ],
  finanzas: [
    step('Selecciona la empresa', 'Selecciona la empresa o consulta el consolidado antes de revisar sus movimientos.', control('CONSOLIDADO')),
    step('Carga un estado', 'Abre el formulario para elegir el estado bancario.', control('Cargar estados'), 'click'),
    step('Selecciona el archivo', 'Elige el archivo para generar una vista previa antes de publicar.', css('input[type="file"]')),
    step('Revisa la vista previa', 'Genera la vista previa y verifica la conciliación antes de publicar movimientos reales.', control('Previsualizar')),
  ],
  'mesa-control': [
    step('Abre una solicitud', 'Haz clic en Nueva solicitud para preparar el expediente.', control('Nueva solicitud'), 'click'),
    step('Selecciona el trámite', 'Elige emisión, reembolso, cirugía programada o pago directo según el caso.', css('select[aria-label="Trámite"]')),
    step('Identifica al titular', 'Completa los datos y verifica el RFC; el expediente se vincula a esa identidad.', css('input[placeholder="Puede completarse después"]')),
    step('Revisa antes de crear', 'Crear mi expediente guarda la solicitud real. Después podrás aportar documentos y enviarla a revisión. Puedes terminar la guía sin crearla.', control('Crear mi expediente')),
  ],
};

export function journeyForGuide(guide: HelpGuide): JourneyStep[] {
  return HELP_JOURNEYS[guide.id as ModuleId] ?? [];
}
