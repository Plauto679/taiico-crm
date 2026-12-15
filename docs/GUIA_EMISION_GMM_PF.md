# Emisión GMM · Persona física
Guía piloto para agentes y administración | 14 de diciembre de 2026 | Para revisar con Flor y Yola

## 1. Antes de registrar

Busca en [Pendientes](https://taiico-crm.com/pendientes) → Emisión y Servicios por RFC, contratante y folio. Comprueba el movimiento y la fecha. Si existe, abre esa fila. Si viene de Mesa de Control, comprueba primero el vínculo a Pendientes y usa el reintento si quedó pendiente de registro. Evita duplicar la operación.

Para una emisión nueva por captura directa, selecciona **Registrar Pendiente**. Busca al cliente en el registro maestro y confirma quién contrata y quién se asegura. Captura RFC del contratante, agente, clasificación GMM, tipo Emisión, solicitud EMISION PERSONA FISICA, producto, fecha de inicio, responsable y estatus. Usa los folios y la póliza cuando existan. Guarda con **Guardar pendiente**. La fecha de recepción y la de ingreso a la aseguradora son eventos distintos.

## 2. Qué entrega el agente y qué revisa administración

Abre la fila → **Integración del expediente**. Si falta RFC, completa **Detalle e historial** con el dato verificado. Si falta carpeta, usa **Crear carpeta**. Carga los archivos en su categoría y vuelve a abrirlos para comprobar legibilidad y pertenencia.

| Evidencia | Revisión propuesta |
|---|---|
| Solicitud Única Digital (SUD) | Folio, fecha, contratante, asegurados, producto y datos de agente. Identifica la versión y el canal. |
| Carta de firma SUD Sign Now | Mismo folio, participantes, fechas y posibilidad de verificar las firmas. Un trazo visible no acredita autenticidad. |
| Identificación oficial | Foto, nombre, nacimiento, vigencia y datos de identidad por persona. Contrasta cualquier diferencia con el original. |
| Comprobante de domicilio | Calle, números, colonia, CP y fecha de emisión. El manual consultado, pág. 10, contempla hasta tres meses y permite omitirlo si la identificación coincide con la solicitud. Mesa hoy exige el archivo. Si aplica la excepción, documenta la incidencia con Flor y evita subir un sustituto ficticio. |
| Cotización | Contrasta plan, asegurados, coberturas y condiciones económicas con lo solicitado. |
| Si se reconoce antigüedad | Mesa agrega dos categorías. La primera admite carta de reconocimiento o carátula anterior. La segunda pide carta de no periodo al descubierto. Revisa personas y continuidad de fechas. |
| Adicionales | Usa **Agregar documento adicional** para soportes del caso. Indica qué acreditan y de quién son. |

Estas son categorías del CRM. Para FRONT queda por acordar qué archivo sustituye a la SUD y qué evidencia acredita la firma. Antes de pedir una nueva firma o imprimir, revisa el soporte digital con Flor.

## 3. Revisión y seguimiento

- Compara cada valor con la página original y registra persona, documento, página, diferencia y acción. Separa contratante, titular, dependientes, agente y emisor del comprobante.
- Según la propuesta de Flor, revisa nombre y clave del agente, oficina CDMX, promotoría 119, participación inicialmente del 100 % editable y ambos correos con el del agente. Confirma cesiones y el catálogo de claves antes de corregir diferencias. Son criterios propuestos, pendientes de automatizar.
- Si falta algo, usa **Guardar seguimiento** para dejar fecha, faltante concreto, responsable y próximo paso. Ejemplo — “14 dic · Carta sin folio legible. Agente enviará copia completa. Revisar el 15 dic”. Actualiza el estatus y conserva la evidencia al resolverlo.
- Si el trámite se originó en Mesa, utiliza **Enviar a revisión** y **Abrir revisión**. Para devolver, indica motivo, campo o documento y acción requerida. Solo en un trámite real listo para registrar usa **Validar y registrar en Pendientes**. Verifica el vínculo, responsable y carpeta. El ingreso en SUD o FRONT se gestiona por separado.
- Al recibir respuesta, registra fecha, folio, resultado y siguiente acción. Al emitir, verifica la póliza, adjunta el soporte y actualiza el estatus. Un expediente con archivos todavía requiere revisión de contenido.

## Prueba con Flor

En el visor privado compara SUD p. 2, identificación B y comprobante. Después compara folio con carta y agente con directorio. Anota qué leyó mal el sistema, qué faltó y qué excepción corresponde. El visor es temporal. Registra las conclusiones sin copiar datos personales en notas compartidas.

Referencias internas — configuración de Mesa y Pendientes, Manual del Agente GMM Junio, pp. 10–11 (copia local consultada en noviembre de 2026) y comentarios de Flor. Validar las excepciones y el flujo FRONT antes de publicar como procedimiento definitivo.

## Prueba actualizada de Mesa de Control

1. En **Nueva solicitud**, elige Emisión GMM · Persona física. Selecciona el agente si hay varias opciones y marca antigüedad solo si se solicita. El primer archivo fija el trámite.
2. Usa **Subir archivo** en cada categoría. Selecciona ambas identificaciones juntas o usa **Agregar otro**. Para el expediente 85 usa los seis archivos de la carpeta 01. No captures nombre, RFC ni producto.
3. Si hay indicaciones para el equipo, escríbelas en **Observaciones para TAIICO**. Pulsa **Enviar a revisión** para guardar las notas, iniciar la lectura automática y solicitar el aviso por correo a Yola. En Siniestros el aviso va a Dayana. Los mensajes incluyen un enlace al expediente. Las observaciones y archivos se consultan dentro del CRM.
4. Abre el expediente desde el correo o desde la bandeja. El primer administrativo con permiso de operación que pulsa **Abrir revisión** queda a cargo. Los demás administrativos con permiso de operación en Pendientes para esa promotoría pueden confirmar y editar valores en **Abrir revisión**. La validación final y la devolución quedan a cargo de quien inició la revisión. Si dos personas cambian el mismo dato, vuelve a revisarlo antes de guardar. Revisa la SUD, la carta, las identificaciones, el comprobante y la cotización. Selecciona un valor para ubicarlo en el original. Si hay varias coincidencias, comprueba cuál corresponde. La palomita confirma la lectura original sin asignar una persona. El lápiz permite corregir el valor y registrar el motivo. También puedes asignar el rol de la persona o descartar un dato. El historial conserva la lectura y las decisiones anteriores.
5. Revisa primero la fecha de emisión del comprobante. Si supera tres meses a la recepción, se agrega un aviso a **Notas de la revisión para el agente** y puedes continuar. Verifica por separado las fechas futuras. Comprueba la fecha manualmente si el visor no logra identificarla. La fecha de impresión y la fecha de pago no sustituyen la de emisión.
6. Edita los hallazgos y pulsa **Guardar notas**. Son independientes de las observaciones de entrada del agente. **Preparar correo al agente** abre tu aplicación de correo. Verifica el destinatario y el texto antes de enviar. También puedes copiar las notas.
7. Cuando termines de revisar los datos de todos los archivos, revisa las comparaciones entre campos. Se usa la última decisión guardada. Las discrepancias marcadas como error requieren resolución antes de validar.
8. Al **Volver al expediente**, revisa el nombre, RFC y producto propuestos. Corrige o completa lo necesario y pulsa **Confirmar datos del expediente**. Para la prueba utiliza **Solicitar corrección**. Evita **Validar y registrar en Pendientes** porque crea un registro operativo real.
