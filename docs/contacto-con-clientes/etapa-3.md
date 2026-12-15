# Etapa 3 · Seguimiento operativo de Contacto con Clientes

Piloto del 14 de diciembre de 2026. La captura manual funciona sin activar Inteligencia Artificial. El acceso requiere ser administrativo con autorización sobre Clientes, Contacto, Pendientes, cartera y área de destino. Se mantienen las reglas de cartera directa del [piloto](piloto.md).

## Probar el flujo

1. En Contacto con Clientes, abrir un expediente y pulsar **Registrar contacto**. Seleccionar póliza y capturar la interacción. En Seguimiento elegir una acción y, si procede, una fecha. El campo Próximo paso aporta el detalle del pendiente. Sin acción seleccionada queda como nota.
2. Para partir de una interacción existente, desplegar su tarjeta y usar **Crear pendiente**. Una sugerencia de IA disponible puede precargar la acción. Verificar la información antes de guardar. Para solicitudes distintas de la misma clase, usar referencias distintas, por ejemplo el recibo o cobertura solicitada.
3. En **Pendientes → Atención a Clientes** abrir el seguimiento. Consultar sus evidencias, responsables y cambios. Elegir Dar seguimiento, actualizar fecha, estado o responsable autorizado y escribir el motivo. Los casos resueltos o cancelados se consultan desde el filtro de cerrados y se pueden reabrir si no hay otro asunto activo con la misma clave.
4. Los enlaces Contacto 1, Contacto 2 y siguientes llevan al registro exacto. Ver historial completo devuelve al expediente.

Las pruebas que se realicen en la instancia publicada guardan datos reales. No usar expedientes reales para cotizaciones ficticias. Las verificaciones del desarrollo se hicieron con una base aislada, agentes de ejemplo y un libro de Excel en memoria.

## Destinos

| Módulo | Comportamiento |
|---|---|
| Pendientes | Atención a Clientes reúne las mismas tareas visibles en cada área. Para movimientos y siniestros permite consultar trámites existentes por póliza y RFC con los permisos de la fuente. El alta o cambio de un trámite formal se realiza en su formulario habitual. |
| Cobranza | Seguimientos de contacto muestra verificaciones de pago, referencia capturada, últimos recibos disponibles y enlace a la Bitácora de la póliza. Un seguimiento resuelto no marca el recibo pagado. |
| Renovaciones | La identidad incluye el vencimiento de la póliza. El enlace abre el ramo y periodo con búsqueda por póliza. Cerrar la entrega no significa renovar la póliza. |
| Cotizaciones | Solicitudes de clientes permite completar una solicitud preliminar. Solo al confirmar ramo, producto y agente autorizado se escribe Cotizaciones.xlsx y se vincula la oportunidad. La selección del agente comercial es independiente del responsable del seguimiento. |
| Gestión Comercial | El mismo seguimiento de cotización muestra el avance de la oportunidad vinculada. El enlace lleva a su tarjeta activa. Las tareas propias de las etapas comerciales conservan su ciclo habitual. |

## Automatización y límites

En Inteligencia Artificial hay tres modos. Pausa detiene nuevas inferencias. Observación conserva las sugerencias sin aplicar cambios. Acciones por categoría exige consentimiento y selección explícita. No se habilitaron automatizaciones durante la publicación.

- En modo de acciones se pueden crear o actualizar seguimientos de entradas nuevas verificadas. Se conserva la persona de la conversación cuando tiene acceso. Si falta un responsable elegible, la gestión manual se asigna a quien la registra. La importación nunca acredita la autoría de la interacción.
- Los históricos, las importaciones, las salidas y las sugerencias ambiguas quedan fuera de las altas automáticas. Las fechas relativas admitidas son hoy, mañana y pasado mañana, interpretadas en Ciudad de México. Las fechas ISO son válidas. Otras expresiones pasan a revisión.
- El cierre automático disponible es el de envío de renovación desde el compositor del CRM, con SMTP aceptado, adjuntos, destinatario registrado y vigencia coincidente. Es opcional y no cierra tareas en espera del cliente. Para los demás casos el cierre es manual hasta validar evidencia suficiente.
- Las solicitudes comerciales necesitan un expediente elegible. La incorporación de prospectos sin póliza de cartera directa queda pendiente de definir su identidad y alcance. Los conectores de Gmail y WhatsApp siguen en etapas posteriores.

## Controles técnicos

La migración 20261214_0033 incorpora contact_cases y reutiliza Task. La clave activa distingue expediente, póliza, intención y referencia. El historial conserva los identificadores de evidencia. La revisión evita sobrescribir cambios concurrentes. La conversión genera un identificador de cotización estable por solicitud. Tras una interrupción se consulta el libro antes de escribir y se valida la coincidencia de cliente, ramo, producto y agente. Cualquier conflicto requiere conciliación.

Se comprobó subida, reversión y nueva subida en copia temporal. Respaldo local anterior a la migración en .runtime/contact-backups/before-0033.db. Para suspender el piloto detener las acciones y retirar permisos, conservando tareas, evidencias y auditoría.
