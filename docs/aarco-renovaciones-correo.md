# Recepción automática de renovaciones AARCO

El job `backend/jobs/run_aarco_renewal_inbox.py` consulta una vez al día, a las 15:00 hora local de la Mac (actualmente Europe/Madrid), el correo configurado de alberto.alfaro@taiico.com vía IMAP Gmail, usando la contraseña cifrada del CRM. Abre Todo el correo (incluidos archivados), o INBOX si Gmail no anuncia dicha carpeta. Lee con BODY.PEEK y modo readonly; no marca mensajes leídos ni envía correos.

Primera consulta: 90 días. Después: desde la última consulta correcta con dos días de solapamiento. UIDVALIDITY+UID evita releer; hash del mensaje identifica el paquete. Los fallos no avanzan el corte temporal. El proceso tiene bloqueo exclusivo.

Solo admite remitente exacto notificaciones@aarco3030.net, asunto RE - ENVDIGITAL y estado de renovación recibida en envío digital. Exige póliza anterior, RFC y vigencia; corrobora una carátula PDF con número nuevo, RFC y ambas fechas. Los formatos no reconocidos se conservan para revisión en lugar de asociarlos por nombre.

Busca en CRM la póliza anterior AARCO y su vencimiento igual al inicio nuevo. Comprueba nombre y RFC si está registrado. Cuando falta el RFC o el expediente único, vuelve a verificar los hashes y la carátula conservada. Con póliza anterior, vigencia, nombre y RFC confirmados, completa el RFC del cliente existente, lo marca identificado y crea o reutiliza su carpeta única. No crea un segundo cliente; detiene los casos con otro registro del mismo RFC o nombre, RFC genérico, identidad conflictiva o carpeta ambigua. Conserva evidencia del origen del RFC en la renovación y carga todos los PDF en su subcarpeta. Los registros anteriormente en espera se reprocesan en el siguiente ciclo. Usa el servicio existente que valida el RFC del nombre de carpeta y compara hashes para no duplicar ni sobrescribir archivos.

Al completar la carga establece **Documentación de renovación recibida**; no equivale a enviada, pagada ni renovada. Los estados previos de envío/cancelación se conservan y se pide revisión. Si la identidad o vigencia es ambigua, se mantiene el paquete pendiente en el reporte local.

Datos privados en `.runtime/aarco-renewals/messages/`: receipt.json, adjuntos numerados y state.json. Los nombres originales se conservan en el recibo y en Drive. `report.json` muestra resultados y excepciones; checkpoint.json guarda el progreso. Los archivos se escriben con permisos privados. No borrar la cola hasta confirmar su respaldo. No se incorpora documentación ni credenciales al repositorio.

LaunchAgent: com.taiico.crm.renewal-aarco-inbox, ejecución diaria a las 15:00 hora local, sin ejecución al iniciar sesión. Depende de que la Mac esté encendida, conectada a internet y la sesión del usuario iniciada. Logs en .runtime/logs/renewal-aarco-inbox*.log.

Validación: pruebas de clasificación, carátula y RFC, vigencia incorrecta, identidad conflictiva, creación de carpeta con RFC corroborado, bloqueo por duplicados o adjuntos alterados, conservación de estado enviado y reintento cuando existe expediente. Muestra real validada: póliza anterior 150249110402 → nueva 150249110403, cuatro PDF.

### Excepciones revisadas individualmente

`services/aarco_review_completion.py` permite completar expedientes con evidencia
revisada sin flexibilizar el lector automático. El plan fija cliente, RFC, hashes
de adjuntos, vínculo anterior y estatus esperado; rechaza cambios concurrentes.
Reutiliza documentos idénticos aunque tengan otro nombre. En expedientes manuales
conserva la carpeta y URL originales, y utiliza un acceso directo desde el
expediente único cuando corresponde. No modifica estatus de renovación ni envía
correos. Conserva los registros duplicados y vincula únicamente las pólizas y
renovaciones confirmadas al cliente con RFC acreditado.

La resolución queda en metadata del cliente y renovación, y en
`messages/<digest>/review-resolution.json`. El proceso diario omite exclusivamente
resoluciones con `documents_completed: true`; los conflictos sin resolver siguen
visibles. Las discrepancias de vigencia se documentan sin corregir automáticamente
las fechas del CRM ni inventar una póliza anterior.
