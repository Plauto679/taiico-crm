# Cruce EMI ACUM con documentos de renovación SURA

Ejecución explícita: `.venv/bin/python backend/jobs/reconcile_sura_pdf_expedientes.py .runtime/sura-renewals/review/2026-11-26 --apply`.
Sin `--apply` produce solo el diagnóstico. No envía correos ni altera las fechas o números del registro histórico.

El número puede cambiar: el cruce requiere fecha fin EMI ACUM = inicio del documento, mismo ramo y nombre completo normalizado del contratante. Debe ser único en ambos sentidos. No se vincula solo por fecha o nombre. El RFC se extrae de la sección del contratante de una carátula que también confirme oficina, ramo, nuevo número y ambas fechas. Se excluyen RFC genéricos y el de SURA. Los RFC en conflicto o existentes en otro cliente requieren homologación.

Utiliza los clientes de SuraPolicyClient de la carga acumulada, no los registros históricos de Policy utilizados por el reporte de revisión original. Crea o reutiliza la carpeta única por RFC y una subcarpeta de renovación con el número nuevo; sube el PDF completo, incluidos sus anexos. La subida compara hashes para evitar duplicados y no sobrescribe contenido diferente.

La relación anterior/nueva, fuente EMI ACUM, vigencias, hash y liga se guarda en Client.metadata_json.sura_pdf_renewals. La carpeta única queda en los campos normales del cliente. El resultado detallado queda en expedientes-reconciliation.json junto a los PDF. Los errores se pueden reintentar: se reutilizan las carpetas y los archivos idénticos.

Validado con seis pruebas de cambio de número, identidad, fechas, ramo, RFC genérico y carátula incorrecta. Antes de la aplicación del 26 de noviembre se conservó respaldo SQLite en .runtime/backups/before-sura-pdf-expedientes-20261126.sqlite.

## Registro independiente del antecedente EMI ACUM

Por instrucción del usuario, `backend/jobs/register_sura_documents.py CARPETA --apply` identifica clientes por RFC y nombre corroborados en la carátula, sin exigir póliza anterior. Antes de crear un cliente busca RFC existente y nombre exacto normalizado. Duplicados de nombre/RFC, registros archivados o RFC discordantes quedan pendientes de homologación.

La tabla sura_document_records conserva la clasificación y evidencia del PDF, separada del Excel. El módulo de SURA combina ambas fuentes y enlaza el expediente y la documentación. Las cancelaciones se verifican por clave completa, vigencia y texto explícito “SE CANCELA LA PÓLIZA”; se aplican solo a ese número, sin cancelar otras pólizas del mismo cliente. Los endosos quedan diferenciados. Una carta de solicitud de documentos permite confirmar identidad, pero queda como Documentación pendiente y se archiva separada de las renovaciones.

Cada documento conserva nombre, hash y procedencia. Un archivo distinto para la misma póliza requiere revisión; no se reemplaza silenciosamente. No hay envíos de correo. El registro se ejecutó de manera explícita; el job diario de revisión no aplica cambios de identidad automáticamente.

## Envío autorizado el 27 de noviembre de 2026

`backend/jobs/send_sura_registered_renewals.py --send` entrega únicamente registros con estatus Documentación de renovación recibida, identidad actual confirmada, expediente y PDF íntegro; revalida la carátula antes del envío. Endosos, documentos pendientes, cancelaciones y vigencias vencidas quedan excluidos. Se conserva la regla de destinatarios internos/externos acordada, con copias habituales y Gilberto. Una asignación externa a otra póliza que contradice o no tiene confirmación en el cliente bloquea el envío.

El diario compartido .runtime/sura-renewals/deliveries.json se reclama antes de SMTP. Envíos confirmados, en proceso o de entrega incierta nunca se reenvían automáticamente. Se registra Enviado al cliente o Enviado al prospectador en la fuente visible en Renovaciones. Las excepciones permanecen en registered-delivery-result.json. El LaunchAgent com.taiico.crm.renewal-sura-delivery revisa una vez al día a las 15:00 hora local de la Mac (actualmente Europe/Madrid), sin ejecución al iniciar sesión; no convierte documentos sin revisión en elegibles. La revisión diaria del portal continúa separada.
