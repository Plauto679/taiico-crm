import type { HelpGuide } from './help-catalog';
import type { MODULE_CATALOG } from './module-catalog';

type ModuleId = (typeof MODULE_CATALOG)[number][0] | 'mesa-control';

// One visual scene per guide step. Labels describe the control/action being demonstrated.
const actions: Record<ModuleId, string[]> = {
  inicio: ['Elegir módulo', '¿Cómo usar este módulo?', 'Buscar en Ayuda'],
  cobranza: ['Aseguradora y fechas', 'Filtrar pólizas', 'Revisar pago'],
  renovaciones: ['Filtrar vencimientos', 'Abrir póliza', 'Revisar documentos'],
  cumpleanos: ['Filtrar clientes', 'Abrir registro', 'Revisar contacto'],
  cumpleanos_agentes: ['Filtrar cumpleaños', 'Buscar agente', 'Revisar contacto'],
  agentes: ['Buscar agente', 'Abrir ficha', 'Editar y guardar'],
  pendientes: ['Elegir sección', 'Abrir detalle', 'Integración del expediente', 'Continuar seguimiento'],
  cartera: ['Aseguradora y ramo', 'Buscar póliza', 'Asignar prospectador'],
  prospectadores: ['Buscar prospectador', 'Registrar prospectador', 'Revisar y guardar'],
  cobranza_prospectadores: ['Elegir periodo', 'Vista previa', 'Aplicar carga', 'Revisar excepciones'],
  estados_agentes: ['Generar estados', 'Ver / editar', 'Guardar estado', 'Registrar pago'],
  polizas: ['Buscar póliza', 'Registrar póliza', 'Revisar carga'],
  clientes: ['Buscar cliente...', 'Abrir cliente', 'Guardar cambios'],
  recluta: ['Filtrar prospectos', 'Agregar recluta', 'Documentos'],
  dashboards: ['Personalizar', 'Actualizar', 'Ver detalle'],
  configuracion_mail: ['Cuenta remitente', 'Guardar configuración', 'Probar conexión'],
  mails_automaticos: ['Revisar automatización', 'Editar', 'Guardar programación'],
  carga_bases: ['Seleccionar fuente', 'Cargar reporte', 'Revisar conciliación', 'Aplicar carga'],
  time_machine: ['Seleccionar base', 'Elegir respaldo', 'Confirmar restauración'],
  accesos: ['Buscar usuario', 'Editar alcance', 'Guardar permisos', 'Comprobar acceso'],
  cotizaciones: ['Nueva cotización', 'Guardar registro', 'Iniciar cotización', 'Enviar cotización'],
  gestion_comercial: ['Crear oportunidad', 'Completar datos', 'Actualizar etapa', 'Revisar seguimiento'],
  logs: ['Filtrar historial', 'Localizar acción', 'Ver detalle'],
  rrhh: ['Colaboradores / Vacaciones', 'Abrir colaborador', 'Registrar cambios'],
  redes_sociales: ['Seleccionar publicación', 'Guardar cambios', 'Registrar resultados'],
  campanas: ['Crear campaña', 'Prueba interna', 'Revisar envío', 'Consultar resultados'],
  finanzas: ['Empresa y periodo', 'Vista previa', 'Revisar conciliación', 'Presupuestos y proyecciones'],
  'mesa-control': ['Nueva solicitud', 'Datos y documentos', 'Leer documento o escaneo', 'Enviar a revisión', 'Validar y registrar en Pendientes', 'Abrir en Pendientes'],
};

export function journeyForGuide(guide: HelpGuide) {
  return guide.steps.map((description, index) => ({
    action: actions[guide.id as ModuleId]?.[index] ?? `Paso ${index + 1}`,
    description,
  }));
}
