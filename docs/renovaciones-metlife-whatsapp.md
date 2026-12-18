# Avisos de renovación MetLife GMM

El agente diario avisa por WhatsApp después de que SMTP acepta el correo. No adjunta documentos. Usa la plantilla de utilidad en español de México `taiico_renovacion_metlife_gmm`, con los cuatro últimos dígitos de la póliza. Antes de enviar verifica el idioma, el contenido, la categoría y la aprobación en Meta.

La salida de este agente utiliza únicamente la línea general de Contacto. Requiere `WHATSAPP_CONTACT_ENABLED=true` y `WHATSAPP_RENEWALS_ENABLED=true`. Para parar solo los avisos de renovación cambia este último a `false`. Los interruptores de pruebas y envíos compartidos de otros módulos no controlan este flujo. No se usa el número de prueba.

- Cliente directo. En Clientes, al editar la ficha, marca la autorización solo si el cliente ya aceptó estos avisos. Al retirar la marca o cambiar el teléfono se pierde la autorización para ese número. Deben coincidir póliza, cliente activo y correo. No se aceptan números compartidos entre clientes.
- Agente externo. Se comprueban la clave, el correo, el número único y el permiso de WhatsApp de la encuesta del directorio. No se envía un segundo aviso al cliente.
- Los mensajes internos y las copias no generan avisos. Una respuesta BAJA, STOP, BAJA RENOVACIONES o CANCELAR RENOVACIONES en la línea general bloquea avisos de renovación a ese número.
- Una solicitud a Meta reserva la póliza y el vencimiento. Si la aceptación es incierta, verificar en Meta antes de considerar otro envío. Los comprobantes posteriores se registran en `renewal_whatsapp_receipt`. La aceptación no confirma la entrega.
- El agente consulta Cobranza antes de buscar documentos. Una fecha Pagado hasta anterior al vencimiento indica que conviene verificar los recibos si faltan documentos. Es insuficiente para confirmar un adeudo. Si supera al vencimiento se revisa la vigencia y se omite el envío.
