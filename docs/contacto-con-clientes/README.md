# Contacto con Clientes e Inteligencia Artificial

**TAIICO CRM · Especificación funcional v1.0 · 14 de diciembre de 2026**

Documento de diseño para Producto, Operaciones, Desarrollo y QA. Los requisitos acordados se distinguen de los valores propuestos para el piloto y de las capacidades externas por verificar. No describe una versión desplegada.

[Diseño técnico y contratos](tecnica.md) · [Plan por etapas y pruebas de aceptación](plan.md)

## 1. Resultado esperado

Al abrir el expediente de un cliente de cartera directa, cualquier administrativo autorizado podrá reconstruir qué pidió, qué contestó TAIICO, qué documentos intercambiaron y quién debe hacer qué. Desde un pendiente se podrá abrir el mensaje que lo originó y, desde el mensaje, consultar el avance del trámite.

El equipo seguirá usando sus canales habituales. El CRM permitirá iniciar envíos y registrar llamadas. La primera versión no sustituye Gmail o WhatsApp con una bandeja de respuesta en tiempo real. Tampoco habilita el módulo para agentes ni prospectadores.

## 2. Quién entra en el historial

| Situación | Comportamiento |
|---|---|
| Cliente de cartera directa, teléfono o correo registrado y coincidencia única | Vincular con su identificador en Clientes. Comprobar también la cartera del asunto. |
| Teléfono o correo familiar o empresarial compartido | Resolver con póliza, trámite o hilo ya verificado. Si persiste la duda, no guardar contenido ni asignar por nombre. Permitir volver a procesar desde el origen tras corregir Clientes. |
| Cliente con pólizas directas y de agentes | Incorporar solo asuntos verificables de cartera directa. Ante duda, excluir del procesamiento automático. |
| Remitente desconocido o cartera externa | Excluir antes de almacenar contenido, descargar adjuntos o llamar a la IA. Contabilizar únicamente el motivo agregado. |
| Prospecto que pide cotización | Excepción limitada a Cotizaciones. Requiere prospecto identificado, contacto registrado y solicitud vinculada a TAIICO. No habilita importar su buzón ni otras conversaciones. |
| Llamada manual | Seleccionar un expediente autorizado. Si se indica número, debe estar registrado. Una nota interna nunca se presenta como cita del cliente. |

**Decisión propuesta para prospectos.** Si escribe un desconocido, el administrativo registra primero al prospecto y su medio de contacto desde el flujo comercial. Después puede vincular expresamente la solicitud desde la fuente. No se analizarán todos los mensajes desconocidos buscando posibles ventas. Si se convierte en cliente, enlazar ambos expedientes conservando la procedencia, sin duplicar mensajes. Esta excepción se habilita únicamente cuando exista una identificación fiable del prospecto.

**Permisos.** Dirección y administrativos ven todas las áreas del historial de cada cliente autorizado, incluidas comunicaciones de Siniestros. Consultar no concede permisos para modificar trámites, enviar, exportar o configurar conectores. El mismo filtro rige búsquedas, conteos, archivos, IA, Plauto y MCP. Los permisos del módulo de origen siguen vigentes al abrir un trámite. Un cambio de área o responsable no reescribe la autoría pasada.

## 3. Experiencia de uso

| Ubicación | Acciones y contenido |
|---|---|
| Contacto con Clientes → Actividad | Cronología por fecha original. Buscar texto, cliente y póliza. Filtrar por periodo, canal, sentido, área, responsable, motivo y estado. Ver origen y salud de sincronización. |
| Conversaciones | Agrupar por hilo y mostrar mensajes en orden, transcripciones, adjuntos, resumen, compromisos y vínculos. Distinguir original, nota manual, transcripción y reporte de IA. |
| Clientes → Contacto con Clientes | Mismo historial limitado al expediente. Registrar contacto, iniciar correo o WhatsApp y abrir seguimiento. |
| Cobranza, Renovaciones, Pólizas, Siniestros y Cotizaciones | Vista filtrada del mismo registro. Mostrar último contacto relevante antes de enviar para evitar gestiones repetidas. |
| Pendientes → Atención a Clientes | Tareas sin otro destino natural, con responsable, vencimiento, estado, evidencia y reasignación. Desde Contacto se abre esta vista filtrada. Vista consolidada con trámites y tareas comerciales sin contar dos veces una acción. |
| Estadísticas | Sin respuesta, tiempos de primera respuesta, compromisos vencidos, carga por responsable, contactos repetidos y cobertura por canal. Separar eventos históricos y canales incompletos. |
| Configuración → Canales | Cuenta, área, usuario asociado, estado de conexión, última sincronización, errores, alcance y progreso del histórico. |
| Configuración → Inteligencia Artificial | Administración central descrita en la sección 6. |

La ficha de cada interacción muestra participante, cuenta, administrativo identificado, área al momento del contacto, sentido, fecha original, origen, texto completo disponible, adjuntos, estado del envío, clasificación múltiple y referencias. Si solo existe un resumen se indica expresamente. Los cambios manuales conservan la versión anterior.

### Canales

- **Correo corporativo.** Vincular cada buzón con su usuario verificado. Mantener el envío SMTP autorizado. Sincronizar recibidos y enviados con acceso independiente. No importar un hilo entero por una sola coincidencia. Un correo enviado desde el CRM y encontrado después en Gmail se muestra una vez.
- **WhatsApp general.** Una línea empresarial inicial, preparada para varias. Registrar al usuario que envía desde el CRM, mensajes entrantes y eventos de entrega disponibles. No atribuir un mensaje de cuenta compartida a un empleado sin evidencia. Las líneas normales de cada área quedan fuera de esta cobertura automática.
- **Muse vía MCP.** Probar por separado registro de originales y detección de pendientes. Un informe puede aportar una solicitud verificable aunque falte el original. Sin identidad comprobable no se incorpora. No se presupone acceso a chats, audios, historial ni ejecución periódica.
- **Llamadas y otros contactos.** Botón «Registrar contacto» con cliente, sentido, fecha y hora, canal, motivo, resultado, notas, referencias y siguiente acción opcional. Precargar usuario y hora, permitir corrección auditada. Si el usuario ya creó la tarea, la IA la reutiliza.
- **Audios.** Conservar transcripción, idioma, fuente y referencia del mensaje. Preferir la transcripción disponible. Si solo llega el archivo, transcribir cuando esté autorizado y eliminar la copia temporal al terminar. Guardar el original es opcional y queda desactivado por defecto. Señalar transcripción ausente o dudosa.

## 4. De la conversación a la acción

La clasificación admite varios motivos por mensaje. La IA identifica solicitudes, compromisos, quién debe actuar, fechas explícitas y evidencia. El CRM aplica las reglas de operación. Una conversación puede generar varias tareas distintas y muchos mensajes pueden corresponder a una sola tarea.

| Evidencia | Destino y efecto esperado |
|---|---|
| «Mañana les mando el comprobante» | Cobranza. Esperando al cliente, con seguimiento para verificar recepción. |
| Comprobante recibido | Registrar recepción y vincular documento. Cerrar la solicitud de comprobante si corresponde. Solo Cobranza valida el pago. |
| «¿Me reenvías mi renovación?» | Renovaciones. Crear o actualizar la acción de envío, vinculada al periodo correcto. |
| Alta de dependiente, cambio de beneficiario | Emisión y Servicios. Reutilizar trámite existente o pedir los datos faltantes. |
| Consulta sobre reembolso | Siniestros. Vincular expediente si es inequívoco. Responder la consulta no liquida el siniestro. |
| Factura, aclaración, devolución de llamada o queja | Atención a Clientes si no existe un trámite más específico. |
| Solicitud de precio o nueva cobertura | Cotizaciones y, cuando proceda, Gestión Comercial. |
| Saludo, agradecimiento o aviso sin acción | Conservar en el historial sin crear tarea. |

**Responsable.** Primero la persona que lleva la conversación. Si no se conoce, usar responsable del trámite, titular operativo de la cuenta, responsable del área o cola sin asignar, en ese orden propuesto. Solo asignar a personal autorizado. Aceptar una conversación compartida permite asumirla. Una respuesta ocasional de otro usuario no transfiere la tarea. Una reasignación manual prevalece y queda auditada. El agente de la cotización y el administrativo responsable son campos distintos.

**Ciclo.** Abierto → en curso → en espera del cliente o de TAIICO → resuelto. Permitir reapertura y cancelación justificada. El vencimiento se deriva de fecha verificable o regla operativa configurada. Conservar la frase original y resolver «mañana» desde la fecha local del mensaje. Si falta precisión, dejar sin fecha y señalarlo.

**Cierre automático.** Exigir evidencia posterior vinculada a la misma solicitud. «Te la mando en un momento» mantiene abierta la tarea. Para «enviar póliza» verificar salida exitosa con documento correcto. Para «confirmar recepción» exigir acuse. Un rebote posterior reabre el envío. Una respuesta automática o un «gracias» aislado no cierran obligaciones. Permitir siempre corregir, deshacer y ver el motivo. La IA no envía mensajes autónomamente ni declara pagos, emisiones o siniestros resueltos.

## 5. Cotizaciones y Gestión Comercial

Incorporar una solicitud preliminar aunque falte producto. Registrar solicitante, responsable, mensaje, ramo si se conoce, necesidad, datos faltantes y próxima acción. Si ya existe una solicitud coincidente, añadir seguimiento. Una segunda cobertura independiente puede originar otra solicitud.

**Flujo propuesto** · Recibida → esperando información → lista para cotizar → en elaboración → enviada → seguimiento comercial → aceptada, rechazada o desistida.

Mantener los estados técnicos actuales de la cotización. Promover la solicitud una vez que cumpla las validaciones de ramo, producto y agente. Reutilizar la liga de datos y la oportunidad comercial. Enviar una propuesta cumple el pendiente de envío y deja abierto el seguimiento comercial. La aceptación permite iniciar Emisión mediante el proceso autorizado. No añadir ramos sin soporte por inferencia de IA.

## 6. Módulo de Inteligencia Artificial

Servicio común para Contacto, Pendientes, Cotizaciones, Plauto y demás módulos. Funciona en segundo plano aunque nadie tenga abierto el chat. Configuración restringida a administradores designados.

- Seleccionar por función proveedor autorizado, modelo, versión de instrucciones, presupuesto, límite de contexto, reglas de escalamiento y modo apagado, observación o automático.
- Separar clasificación, resumen, extracción de tareas, cierres y transcripción. Pausar cada función sin detener la captura de mensajes.
- Mostrar uso diario y mensual por módulo, costo estimado, latencias, errores, cola, escalamiento, duplicados evitados, correcciones, cierres revertidos y versión que tomó cada decisión.
- Revisar evidencia y corregir decisiones dentro del alcance autorizado. Configurar modelos no da acceso automático al contenido de los expedientes.

## 7. Histórico

Importar los 12 meses anteriores al inicio de sincronización de cada cuenta, según disponibilidad. Conservar después todo el historial incorporado, sin vencimiento anual. Mantener los registros internos previos de Cobranza aunque sean más antiguos. No generar tareas, recordatorios ni envíos masivos al reconstruir el pasado. Presentar posibles asuntos todavía abiertos para revisión al cierre de la importación. Informar fechas cubiertas y huecos por canal.
