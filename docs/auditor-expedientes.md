# Auditor de expedientes en Pendientes

En Emisión y Servicios, filtra la columna Expediente o abre **Auditor de expedientes**. El reporte incluye emisiones históricas y concluidas, con la clasificación de persona física o moral de Pendientes. Un guion indica que la fila está fuera del alcance del auditor o que aún no cargó el reporte.

- Verde indica que se detectó la documentación básica y no hay discrepancias bloqueantes.
- Amarillo pide revisar faltantes, coincidencias de titular, excepciones, lectura o captura de póliza. Una póliza presente que falta capturar en el CRM también queda en amarillo.
- Rojo requiere haber listado la carpeta y sus subcarpetas sin encontrar archivos.
- Gris significa que no se pudo verificar la integración. Puede faltar RFC o carpeta, existir un error de lectura o haber cambios posteriores al corte.

Abre la fila y elige **Integración del expediente** para revisar los hallazgos. La lista de carga conserva sus coincidencias por nombre. El auditor usa texto de primera página, reconocimiento de imágenes local de Apple Vision y reglas de clasificación. Busca también pólizas y carátulas en ZIP. No se envía contenido a modelos externos. Hay límites de 8 MiB por archivo y de 20 carpetas y 150 archivos por trámite. El resultado no certifica firmas, vigencia, cobertura ni la pertenencia de todos los adjuntos. Revisa los originales antes de pedir documentos.

Para persona física revisa solicitud, carta de firma, identificación, domicilio y cotización. Para persona moral agrega cédula fiscal y artículo 492. La lista publicada de Mesa puede omitir domicilio o pedir antigüedad y continuidad. Para trámites concluidos o con póliza se espera también la carátula. Las coincidencias de número se comprueban sobre los dígitos. No se cambian datos del CRM ni Drive.

## Operación

La instancia local usa el agente de macOS `com.taiico.crm.expediente-audit`. El primer recorrido exitoso de cada semana desde el lunes a las 08:00 de Ciudad de México guarda el corte. El proceso revisa cada cinco minutos si hace falta recuperar una ejecución, atender una carga de archivos o procesar **Revisar ahora** de administración central. Esa acción actualiza la vista actual sin sobrescribir el corte semanal. Un cambio directo en Drive se verá en la siguiente revisión. El Mac necesita la sesión operativa y credenciales de lectura de Drive. En otra instalación adapta las rutas de `ops/launchd/com.taiico.crm.expediente-audit.plist` y compila el OCR de Mesa con `backend/ocr/build.sh`.

El reporte semanal omite los verdes y permite filtrar por responsable y descargar Excel desde el CRM. Se conservan 12 cortes privados bajo `.runtime/expediente-audit/weekly`. Administración central ve el histórico completo. Los demás administrativos ven solo registros coincidentes dentro de su alcance vigente. Los agentes ven el semáforo de los trámites a los que tienen acceso. Las observaciones se reutilizan por versión del archivo y se depuran a los 90 días. No se conserva texto OCR ni copias de los adjuntos en este almacenamiento.

## Correos de auditoría

El agente de producción lleva la opción `--mail-from-date 2026-12-21`. En Mails automáticos se configura cada envío por separado con frecuencia diaria, semanal (uno o varios días) o mensual y hora de Ciudad de México. El agente comprueba la programación cada cinco minutos y espera una auditoría iniciada a partir de la hora configurada. El corte semanal se conserva de manera independiente.

Los mensajes individuales se envían sin copias ni adjuntos solo a quienes tengan pendientes. Alberto recibe el consolidado por responsable incluso si no hay pendientes. Cada semáforo agrupa los cuatro estados por responsable y tipo de expediente. Cada enlace abre Pendientes con esos filtros, incluso después de iniciar sesión. La lista refleja el estado vigente al abrirla. Solo se detallan los casos en revisión, vacíos y sin verificar.

Antes de distribuir se vuelve a consultar Pendientes y el directorio de accesos. Para enviar un caso se exige una asignación sin cambios, permisos vigentes de administración y lectura de Pendientes y alcance sobre la fila. Se reconocen las etiquetas históricas Dayana y JP. Si falta un destinatario autorizado, el caso queda solo en el consolidado. No se contacta a los clientes.

Los reanálisis y las ejecuciones sin la opción de correo no vuelven a distribuir el reporte. En caso de indisponibilidad se recupera durante el mismo día. Las entregas se registran por fecha local y destinatario en `.runtime/expediente-audit/mail`. El estado `accepted` indica aceptación por SMTP. Un rechazo confirmado admite hasta tres intentos en total. Si la aceptación es incierta o el proceso se interrumpe durante el envío, se conserva `uncertain` y no se repite automáticamente. Comprueba la bandeja de enviados antes de cualquier reenvío manual.

## Siniestros

Abre **Pendientes → Siniestros → Auditor de expedientes**. El semáforo y el Excel pertenecen a la pestaña activa. Se incluyen los registros pagados, rechazados, suspendidos y en proceso. La fila y el folio ayudan a separar varios trámites de una misma póliza. La revisión manual vuelve a recorrer ambas pestañas.

Cuando existe un expediente publicado por Mesa, prevalece su lista de documentos por trámite. En registros anteriores se usa la lista de Siniestros de Pendientes. Se revisan solicitud del asegurado, identificación, domicilio, informe médico y facturas. Se busca el finiquito al figurar como pagado. En programaciones todavía sin pago no se exige factura. La programación de medicamentos se revisa también por receta y la de cirugía por consentimiento. Estas son señales administrativas para revisión humana, no una decisión de procedencia.

La lectura local revisa primera página, imágenes, PDF (hasta 20 MiB si Drive los identifica como PDF), CFDI XML y archivos compatibles dentro de ZIP de tamaño limitado. Los folios fiscales se comparan mediante huellas cuando existen tanto PDF como XML. No se valida el timbrado ante el SAT ni se interpretan diagnósticos. Un archivo sin lectura puede requerir revisión aun cuando se hayan identificado todas las categorías.

Los siniestros se incluyen en el mismo mensaje que las emisiones. Cada responsable ve sus filas autorizadas y Alberto recibe el consolidado, incluidos los casos sin asignar. Para siniestros se indica fila y póliza en el correo y se omiten nombres de pacientes y archivos clínicos. El detalle y la exportación se consultan en el CRM con sesión y permisos.
