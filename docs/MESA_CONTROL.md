# Mesa de control con Plauto

Actualización del 14 de diciembre de 2026 · [Mesa de Control](https://taiico-crm.com/mesa-control)

## Revisión compartida

La **revisión** abarca el expediente completo. El **cotejo** es la constancia que deja el agente en el documento al compararlo con el original. Confirmar un dato en el visor no sustituye esa constancia.

Los administrativos con acceso a Pendientes consultan las revisiones de sus promotorías. Con permiso de operación pueden confirmar y editar datos extraídos durante la revisión. El historial conserva el autor y la lectura original. La persona que inició la revisión conserva la validación final, la confirmación general del expediente y la devolución. Los permisos del lector y el alta del piloto siguen separados.

Los comprobantes vencidos generan un aviso editable. Guardar las notas no envía correo. Consulta la [guía de Emisión GMM](GUIA_EMISION_GMM_PF.md) para la preparación manual del mensaje.

## Expedientes y carpetas existentes

Cada movimiento tiene un UUID persistente en SQL. Los documentos se guardan en:

`Raíz actual de clientes / RFC - Nombre / Emisión GMM - Mesa - UUID`

Se reutiliza `_client_folder_for_row` de Pendientes y su bloqueo de creación por RFC. No se configura una raíz independiente de Mesa ni se comparten carpetas nuevas. El RFC debe ser propio del contratante; no se aceptan RFC genéricos para crear la carpeta. Tras crear la subcarpeta, no se puede cambiar el RFC del movimiento. Se verifica su pertenencia al padre esperado al reutilizarla y se recupera mediante una propiedad de Drive si hubo una interrupción antes de guardar en SQL.

Los permisos heredados de Drive siguen siendo los del proceso existente. El acceso exclusivo de esta entrega corresponde a la aplicación Mesa; no se modificaron permisos de carpetas históricas. Descargas por backend autenticado, sin exponer identificadores de Drive ni conceder permisos públicos. Las operaciones no leen indiscriminadamente las carpetas de clientes.

## Flujo y revisión humana

- Emisión GMM de persona física: captura, documentos por movimiento y requisitos condicionales de reconocimiento de antigüedad.
- Estados: `draft → submitted → reviewing → validated/correction`. La devolución exige motivo, campo/documento y explicación. Solo el administrativo que tomó la revisión puede resolverla.
- Toda modificación de datos, nuevo archivo o borrador generado devuelve el expediente a preparación. Las escrituras llevan control de versión y las revisiones registran la versión y documentos revisados.
- Plauto orienta y propone datos desde mensajes. La propuesta completa se confirma antes de guardarla. No separa automáticamente nombres y apellidos ni acepta declaraciones médicas por inferencia.
- Crear el mismo UUID con la misma cuenta es idempotente. Un agente, cuando se habilite, seguirá restringido por RFC, promotoría y permisos.

Los borradores no se insertan en Pendientes. La validación administrativa crea o recupera su registro en el Excel canónico, según la entrega de conexión descrita abajo. No se ingresan a MetLife. Las renovaciones y demás módulos conservan su funcionamiento. Jev no es dependencia ni recibe datos.

## Extracción con evidencia

La lectura de documentos del movimiento admite PDF con texto, PDF escaneado, JPG y PNG, hasta 4 MB y 30 páginas. Usa OCR local de Apple Vision para imágenes y páginas rasterizadas; muestra el texto por página y marca la procedencia OCR. Reconoce posibles RFC, CURP, correos y teléfonos, además de nombres/apellidos que estén explícitamente etiquetados. No divide un nombre completo sin etiquetas ni atribuye automáticamente una coincidencia al contratante: puede ser un dato de otra persona del documento.

Al confirmar, el backend vuelve a comprobar el valor y su página contra el contenido original, verifica la huella del archivo y registra evidencia, documento, actor y versión. No guarda valores que no coincidan con la evidencia. No se corrigen por suposición letras confundidas con números. El OCR puede equivocarse o no leer una imagen; se conserva la alternativa de captura manual y la confirmación humana sigue siendo obligatoria.

## Borrador de solicitud oficial

Se admite exclusivamente **MédicaLife Familiar**, persona física. El archivo oficial consultado conserva `ver25` en la URL, pero el contenido muestra `IG-1-002 VER. 27`. Se fija al SHA-256 `efc99565e1b842a1c7d77890e30c9a0d590b53107d476a087920d03d239e4eab`.

Fuente: https://www.metlife.com.mx/content/dam/metlifecom/mx/pdfs/recas/Seguros-Individuales/Seguros-de-Gastos-Medicos-y-Accidentes-MedicaLife-Familiar/ig-1-002-ver25-validacion.pdf

El borrador conserva las 15 páginas del archivo y añade campos editables para nombres, apellidos, RFC, CURP, correo y teléfono confirmados. Mantiene declaraciones, autorizaciones, datos médicos y firmas sin completar. Cada página indica **BORRADOR PARCIAL**. No cuenta automáticamente como solicitud completa/firmada y no satisface ese requisito del checklist.

Se verifica la huella de la plantilla antes del llenado y se reabre el resultado para validar los valores canónicos de los campos. Se rechazan textos que no caben, caracteres no compatibles y productos distintos. El PDF generado queda en la carpeta del movimiento con fuente, versión de plantilla y versión de datos en su procedencia. El original se conserva en `backend/assets/metlife_forms/`.

## Actualización diaria de formato

El LaunchAgent `com.taiico.crm.mesa-forms` ejecuta `backend/jobs/check_mesa_forms.py` a las 10:15, hora del Mac servidor, y al cargarse. Consulta el catálogo oficial y el PDF sin credenciales de clientes. Solo permite la fuente HTTPS de MetLife, limita descargas y no sigue redirecciones.

Si cambia el enlace del catálogo o el contenido del PDF, bloquea la generación hasta revisar y versionar el mapeo. No activa automáticamente una plantilla desconocida. Un fallo de consulta también bloquea la generación; la comprobación caduca tras siete días. El estado se muestra en la página y queda en `.runtime/mesa-form-status.json`; los logs del job no incluyen datos de clientes. Primera ejecución verificada con salida 0.

## Despliegue y validación

- Respaldo consistente SQLite y copia restringida de configuración en `.runtime/deploy-backups/mesa-20261109-004828/`.
- Migración aplicada desde `20261029_0023` a `20261109_0024`.
- Frontend inicial en `.runtime/releases/mesa-control-20261109`, sustituido por `.next-mesa-ocr-20261109-final` a través de `.next`; destino previo conservado en el manifiesto de respaldo.
- Backend y frontend reiniciados mediante sus LaunchAgents existentes. No se reiniciaron los jobs de renovaciones ni se enviaron mensajes.
- Suite completa: 488 pruebas y 117 subtests; compilación de producción y TypeScript correctos. Se añadieron comprobaciones posteriores focalizadas de confirmación de extracción.
- Pruebas de API aisladas cubren acceso exclusivo, permisos, carpeta por RFC, rechazo de cambio de identidad, flujo de revisión, conflictos de versión, procedencia de extracción y propuestas sin escritura automática.
- PDF con datos ficticios: campos canónicos y apariencias verificados, 15 páginas renderizadas e inspeccionadas, conservación del original y bloqueos por cambio de plantilla/producto/desbordamiento.
- Interfaz real de producción comprobada en escritorio/móvil sin errores JS. Se abrió el formulario sin crear expedientes de prueba. Se verificó lectura de la raíz existente de Drive y capacidad de crear subcarpetas; no se subieron documentos reales durante estas comprobaciones.

Pendiente para ampliar: más campos y productos e ingreso a aseguradora. No habilitar usuarios adicionales sin instrucción del titular del piloto.


## OCR y guía de campos: actualización del 9 de noviembre

- `backend/ocr/recognize.swift` usa Vision/PDFKit localmente; `backend/ocr/build.sh` genera `.runtime/mesa-ocr/recognize` en el Mac servidor. No se distribuye un binario compilado en Git. Para otro servidor se debe instalar un lector compatible explícitamente; si falta el ejecutable, se devuelve un error claro, sin enviar imágenes a otro proveedor.
- Worker con dos lecturas simultáneas, timeout de 90 segundos, límite de 4 MB/30 páginas y 100.000 caracteres. Usa un directorio temporal privado que se elimina al terminar, incluso ante error o timeout. No ejecuta comandos provenientes del documento ni registra texto en logs.
- Los PDFs mixtos conservan texto nativo y lectura OCR de las páginas con imágenes. Se muestran hasta 40 coincidencias y hasta 6.000 caracteres por página en la vista; los recortes se indican. El número de página se mantiene en la evidencia confirmada.
- «Usar esta lectura con Plauto» permite orientar con el documento seleccionado del mismo movimiento. El OCR es local; únicamente al solicitar esta orientación se envía el texto seleccionado al proveedor de Plauto ya configurado, con `store=false`. No se envían las imágenes. El usuario puede elegir cualquier página inicial; el contexto contiene hasta cinco páginas por consulta, con indicación de lectura parcial. No se consultan otros expedientes ni carpetas completas.
- Plauto recibe los campos faltantes y formula una pregunta a la vez. Los valores propuestos desde la lectura deben aparecer en las páginas seleccionadas o en el mensaje del usuario, y requieren confirmación antes de guardarse.
- El panel muestra cuántos campos del **llenado parcial** están resueltos y las secciones que todavía deben completarse en el formato: domicilio/identificación, información laboral, producto/coberturas, pago/familia, salud, privacidad/firmas y beneficiarios. Un indicador completo de campos mapeados nunca declara completa la solicitud.
- «No tiene apellido materno» requiere confirmación explícita. Se almacena separado del texto y no puede coexistir con un apellido capturado.
- `backend/assets/metlife_forms/catalog.json` separa producto, versión, huella, campos mapeados, preguntas y guía por sección. Actualmente solo está habilitado el formato ya verificado. Los demás formatos se incorporarán posteriormente con su propia fuente oficial, comprobación de actualidad, mapeo, prueba de llenado y revisión; no se reutilizará un PDF de otro producto.

Despliegue sin migración adicional ni cambio de propietario. Respaldo previo y manifiesto: `.runtime/deploy-backups/mesa-ocr-20261109-011834/`. El control diario volvió a verificar la fuente oficial. Se comprobaron por HTTPS acceso del propietario, OCR disponible, bloqueo de otra cuenta administrativa y de solicitudes anónimas.

Validación: suite completa con 504 pruebas y 117 subtests; pruebas focalizadas adicionales para selección de páginas posteriores. OCR real probado con imagen y PDF escaneado ficticios, confirmación con evidencia, límites, limpieza de temporales, PDF mixto, nombres sin inferencia, guía progresiva y acceso exclusivo. Interfaz de escritorio/móvil probada con fixtures para lectura, confirmación, orientación desde documento y continuación al siguiente campo. Compilación, TypeScript y lint correctos. No se crearon expedientes ni subieron documentos reales de prueba a producción.


## Reembolso inicial y complemento: entrega del 9 de noviembre

El selector de nueva solicitud admite emisión y reembolso GMM. El tipo de movimiento queda fijo después de crear el expediente. Los expedientes anteriores conservan emisión por defecto; los nuevos campos viven en el JSON existente, sin migración SQL. En reembolso, `client_name`/`rfc` y los datos de identidad sin prefijo corresponden al **asegurado titular**; `contractor_name` identifica a quien contrató la póliza y `patient_*` al paciente. Nunca se copian datos de una persona a otra por suposición. La confirmación de extracción permite elegir titular o paciente para nombres/CURP y registra esa atribución.

Se conserva el mismo acceso exclusivo, alcance, historial, reserva de revisión y resolución de carpetas por RFC. La carpeta del movimiento se llama `Reembolso GMM - Mesa - UUID` dentro de la carpeta actual del RFC del titular. No se crean permisos públicos, se habilitan otros usuarios ni se envían solicitudes a MetLife.

### Reglas y documentos

`mesa_claims.py` distingue inicial/complemento, paciente menor de edad/CURP, cambio de cuenta bancaria, medicamentos, estudios, histopatología, desglose de facturas, firma digital y respuesta a requerimiento. Las condiciones empiezan en `null`: no responder no equivale a «No». Complemento requiere número de siniestro; respuesta a requerimiento requiere DCN. Se solicitan documentos según las respuestas y se comprueban fechas confirmadas contra límites de calendario; mesa debe contrastarlas con los originales.

Fuente contrastada: [reembolso MetLife](https://www.metlife.com.mx/tramites-y-servicios/tramites-de-seguros-de-gastos-medicos/reembolso/). Se detectó una discrepancia real: el portal señala estado de cuenta de hasta seis meses; el checklist del PDF vigente, página 5, señala tres meses. **El piloto aplica tres meses, lo informa en la interfaz y exige revisión administrativa del criterio**. No se presenta como un requisito unificado de ambas fuentes. Domicilio: tres meses; informe médico de complemento: seis meses. Los casos especiales no resueltos por estas reglas requieren revisión de mesa y condiciones de póliza.

Se admiten facturas XML CFDI 3/4 de hasta 1 MB únicamente en su categoría: sin DTD, entidades, NUL ni recursos externos. Se conservan como originales privados; no se mandan al OCR. Las facturas PDF se aportan en categoría separada. La presencia de un PDF y un XML **no comprueba** que coincidan todas las facturas: el administrativo debe revisar cada pareja, RFC, conceptos, importes y total. La validación exige cinco comprobaciones explícitas (identidad, informes médicos, facturas, condiciones/vigencias y solicitud firmada) y comentario, registrados en el historial. Editar datos/documentos invalida esa revisión.

### Formatos oficiales y generación

- Solicitud de reclamación GMM **VG-2-068 VER. 12**, seis páginas. Fuente enlazada desde el portal: `https://www.metlife.com.mx/content/dam/metlifecom/mx/pdfs/common-files/reclamacion-gmm/solicitud-de-reclamacion-gastos-medicos-mayores-vg-2-068-ver-12-pdf-editable.pdf`. SHA-256 `f7d41d38c376b80376c872f74c024f83221c68d1e85511b75659572fb15056b2`.
- Informe médico **CC-1-020 VER. 7**, cuatro páginas. Fuente: `https://www.metlife.com.mx/content/dam/metlifecom/mx/pdfs/internas/Soy-Cliente/Tramites-y-Servicios/Programar-Cirugia/Informe-medico.pdf`. SHA-256 `7f5efd22a6b8c6fc5b2779e885caa49622f9469fe3fce72f211d135022d7b792`. Se ofrece el formato oficial y lectura de documentos recibidos. Lo llena y firma cada médico; no se generan diagnósticos ni firmas.

El job diario existente comprueba además la presencia de ambos enlaces en el portal y sus hashes. Guarda estado independiente en `.runtime/mesa-form-status-claims.json`. Cambios, errores o comprobación vencida bloquean la generación. No activa nuevas plantillas automáticamente. Esta comprobación no sustituye una revisión de cambios en requisitos redactados en las páginas web.

La solicitud se conserva editable, con sus seis páginas y aviso de borrador parcial. Se llenan datos confirmados de titular/paciente, contratante, póliza, contacto, tipo de reembolso y siniestro/DCN cuando aplican. No se llenan importes, CLABE, información clínica, declaraciones, consentimientos ni firmas. Se borran valores precargados del original, incluida una fecha de ejemplo; se normalizan rectángulos invertidos y propiedades heredadas de celdas, manteniendo el árbol canónico y las apariencias coincidentes. El borrador nunca satisface el requisito de solicitud firmada.

Plauto recibe datos y condiciones del reembolso y, solo al elegir un documento, sus páginas seleccionadas. Propone cambios para confirmación, orienta a un faltante a la vez y distingue titular/paciente. El informe médico continúa siendo documentación externa: la lectura orienta sobre omisiones, sin certificación clínica.

### Validación de esta entrega

Suite completa: 514 pruebas y 117 subtests; comprobación posterior focalizada de propuestas Plauto con condiciones nulas y conservación del tipo de movimiento. Compilación de producción, TypeScript y lint correctos. PDF ficticio renderizado en sus seis páginas y validación de valores canónicos/widgets/apariencias, sin fecha precargada ni consentimientos marcados. Prueba de navegador con datos ficticios: creación, inicial/complemento, cuenta bancaria condicional, XML, propuesta Plauto, borrador que no satisface firma y revisión administrativa obligatoria; escritorio y móvil sin desbordamiento horizontal ni errores JS. No se crean expedientes reales de prueba en producción.

Frontend de esta entrega: `.next-mesa-claims-20261109-final`. Pago directo y cirugía programada continúan pendientes; comparten documentos, pero requieren sus propias reglas antes de habilitarse.

Activación verificada en localhost y `https://taiico-crm.com`: propietario permitido, otra cuenta administrativa bloqueada en API/generación/página, anónimo bloqueado; emisión y reembolso con fuentes verificadas y OCR disponible. Respaldo SQLite consistente y manifiesto en `.runtime/deploy-backups/mesa-claims-20261109-015940/`. Se reiniciaron solo backend y frontend; no hubo migración ni cambio del propietario. Comprobación focalizada final: 23 pruebas, incluido el esquema de propuestas de Plauto.


## Ampliación autorizada del piloto: Pamela (2026-11-09)

Por instrucción explícita del propietario se habilitó `pamela.alfaro@taiico.com`, única cuenta de Pamela localizada en el directorio del CRM. Se conserva `MESA_OWNER_USERNAME` y se agrega `MESA_OPERATOR_USERNAMES` como lista de usuarios exactos separados por coma. Una invitación solo funciona con permiso de operación existente en Pendientes y rol admitido; sin propietario configurado todo el piloto permanece cerrado. No se concede acceso al resto de administradores ni se amplían roles, promotorías o permisos de Pamela.

Pamela ya tenía rol administrativo y permiso de operación en Pendientes, por lo que puede preparar expedientes, tomar revisión, solicitar correcciones y validar dentro de su alcance actual. Se mantiene la reserva de revisión por administrativo y el historial. Esta autorización reemplaza la limitación previa de propietario único; el resto del flujo permanece igual.

Se respaldó la configuración en `.runtime/deploy-backups/mesa-pamela-20261109-091444/` y se reinició solo el backend. Sin migración ni nuevo build frontend. Verificación pública HTTPS: propietario y Pamela con operación/revisión; otra cuenta administrativa bloqueada; anónimo bloqueado. Dieciocho pruebas focalizadas aprobadas, incluyendo invitación explícita, permiso de operación obligatorio y cierre sin propietario. No se crearon expedientes para probar producción.

Se envió desde el correo de Alberto la explicación del alcance actual, flujo, límites, etapas futuras y solicitud de recomendaciones y visto bueno de Pamela. El envío fue autorizado por el propietario y confirmado como enviado.


## Conexión operativa con Pendientes (2026-11-09)

«Validar y registrar en Pendientes» conserva primero la revisión humana y después registra emisión GMM en Emisión y Servicios, o reembolso inicial/complemento en Siniestros. Los expedientes ya validados ofrecen «Registrar en Pendientes». Se conserva el piloto de Alberto y Pamela, los permisos actuales de Pendientes y el alcance por promotoría/agente. El responsable inicial es quien validó, incluso si otra persona reintenta el registro.

El enlace conserva la carpeta del movimiento dentro del RFC actual; se comprueban padre, identificador y propiedad privada de Drive. No se crea otra carpeta. Pendientes reconoce los requisitos publicados y tipos documentales de Mesa; las descargas de esos documentos pasan por el CRM con comprobación de permiso, alcance y pertenencia a la carpeta. No se comparten archivos públicamente.

El UUID del expediente se guarda en tres columnas internas del XLSX: ID Mesa, Carpeta Mesa y Revisión Mesa. Se ocultan del resumen y se bloquean en la edición normal. El enlace `/pendientes?source=...&mesa=UUID` resuelve el registro actual por UUID aunque cambie de fila. Si el UUID está duplicado, desapareció después de confirmarse o no coincide su identidad/carpeta, se exige conciliación en vez de recrearlo.

La revisión SQL y la escritura en Drive no son una transacción única. Una falla mantiene la validación y muestra el reintento; una escritura aceptada cuya respuesta se perdió se recupera por UUID. Se utiliza el bloqueo común de escrituras del CRM y se vuelve a leer el XLSX antes de subirlo para detectar cambios externos. Esto no elimina la pequeña ventana de carrera con una edición externa posterior a esa segunda lectura. Antes de cada escritura se guarda un respaldo privado en `.runtime/mesa-pending-backups/` (configurable con `MESA_PENDING_BACKUP_DIR`). El escritor modifica el paquete XML sin regenerar el libro con pandas/openpyxl.

El vínculo es de creación y recuperación: no sobrescribe responsable, estatus ni seguimiento ya modificados en Pendientes. Si después se cambia el expediente, se vuelve a exigir revisión y se informa que los cambios operativos deben revisarse en Pendientes. No hay sincronización bidireccional, envío a MetLife, correos automáticos ni migración masiva de expedientes anteriores.

Pruebas: suite completa de 527 pruebas y 117 subtests, seguida de 29 pruebas focalizadas con tres casos adicionales para responsable original, descargas privadas y requisitos publicados. TypeScript, lint y build de producción aprobados. Navegador con fixtures: revisión obligatoria, fallo y reintento, enlace confirmado, selección por UUID en fila desplazada, documentos por categoría, escritorio y móvil. No se insertaron registros ficticios en producción.

Activación: frontend `.next-mesa-pending-20261109`, sin migración SQL ni cambio de permisos. Respaldo consistente previo y manifiesto en `.runtime/deploy-backups/mesa-pending-20261109-212646/`. Comprobación final focalizada: 79 pruebas aprobadas.

Verificación posterior por localhost y HTTPS público: Alberto y Pamela con operación/revisión, otro administrador bloqueado y anónimo rechazado; ambas fuentes canónicas de Pendientes disponibles. No se modificaron sus filas para verificar el despliegue.

## Ampliación autorizada del piloto: Flor (2026-11-10)

Por instrucción del propietario se agregó `florgabriela.flores@taiico.com` a `MESA_OPERATOR_USERNAMES`, conservando a Pamela y al propietario. Es la única cuenta de Flor localizada en el directorio y ya tenía rol administrativo y operación en Pendientes. No se modificaron sus promotorías, roles ni permisos de otros módulos.

Respaldo privado previo y manifiesto: `.runtime/deploy-backups/mesa-flor-20261110-104435/`. Solo se reinició backend; sin cambios de código, migración ni build frontend. Se verificó por HTTPS operación/revisión de Alberto, Pamela y Flor, sesión y página de Flor, bloqueo de otro administrador y rechazo anónimo.

Se envió a Flor desde `alberto.alfaro@taiico.com` la explicación original de Pamela, adaptada con el registro operativo en Pendientes, recuperación sin duplicados, misma carpeta y responsable inicial; distingue seguimiento operativo de sincronización bidireccional y envío a MetLife. Incluye solicitud de recomendaciones y conserva el papel de Pamela en el visto bueno final. Gmail confirmó SENT, mensaje `1a1c4d8e431dfee3`.

## Cirugía programada y pago directo (2026-11-15)

Se incorporan `cirugia_programada_gmm` y `pago_directo_gmm`, conservando emisión y reembolso. Cada movimiento mantiene su tipo después de crearse. El acceso sigue limitado al propietario y operadores invitados (Pamela y Flor); no se amplían permisos ni se crean registros de prueba en producción.

Fuentes oficiales revisadas el 15 de noviembre de 2026:
- Cirugía: https://www.metlife.com.mx/tramites-y-servicios/tramites-de-seguros-de-gastos-medicos/cirugia-programada/
- Pago directo: https://www.metlife.com.mx/tramites-y-servicios/tramites-de-seguros-de-gastos-medicos/ingreso-hospitalitario/

### Preparación y revisión

La cirugía captura hospital y fecha prevista; avisa cuando la anticipación es menor a los diez días indicados por el portal, sin inventar un plazo de autorización. Una fecha ya pasada debe revisarse antes de remitir a mesa. El piloto conserva identificación en complementos porque el checklist del PDF la pide aunque el portal la limita a iniciales; esta diferencia se muestra y requiere contraste administrativo.

Pago directo distingue ingreso, estancia y egreso. Incluye credencial, expediente clínico, reporte del hospital, actas del Ministerio Público cuando corresponden y, para egreso, nota de alta y cuenta hospitalaria. El consentimiento se exige salvo carta pase de cirugía confirmada y aportada. La pantalla aclara que Mesa no reporta el ingreso y que no se debe esperar a completar el expediente para buscar atención de emergencia.

Ambos flujos separan titular y paciente, conservan las condiciones sin responder como desconocidas y contemplan menores sin CURP, estudios, histopatología, firma digital, requerimientos previos y presupuesto/aceptación de honorarios de médicos fuera de convenio. No heredan la exigencia de facturas y cuenta bancaria del titular propia de reembolso. Son reglas de preparación documental, no un dictamen de cobertura.

La revisión exige comprobaciones distintas de reembolso: identidad/producto, informes, condiciones de cobertura, honorarios y firma/consentimiento, además de anticipación o proceso hospitalario. Una respuesta negativa sobre red/pago/estancia no se interpreta automáticamente como rechazo o aceptación; el administrativo debe resolver/documentar la situación según la póliza. El portal de ingreso menciona MédicaLife Primordial y matiza la estancia superior a 24 horas según condiciones: se informa para no generalizar una regla a todos los productos. El informe médico se revisa con antigüedad máxima de seis meses y debe actualizarse también cuando cambie el médico, tratamiento o padecimiento, según el propio formato.

### Formatos y registro operativo

Se reutiliza la solicitud VG-2-068 VER. 12 verificada, marcando únicamente `PROGRAMACION` o `INGRRESO` según el movimiento; se conservan páginas, campos editables y apariencias. No se completan diagnósticos, importes, consentimiento ni firmas. Consentimiento informado VG-2-142 Ver.1, dos páginas: `https://www.metlife.com.mx/content/dam/metlifecom/mx/pdfs/cirugia-programada/consentimiento-informado-vg-2-142-ver-1.pdf`; SHA-256 `2acb9b1f9ceae9cc3822f2bad19d2fa2956d497614f76ad0616e51e273f89042`. Se enlaza para completar y firmar externamente; no se autocompleta.

El informe médico de pago directo se enlaza desde el portal con nombre `CC-1-020-VER5.pdf`, pero el contenido verificado es CC-1-020 VER.7 y coincide con el hash ya registrado del informe utilizado en cirugía. Se conserva la URL específica del trámite y se comprueba su contenido. El job diario verifica solicitud, informe y consentimiento por cada portal, con estados independientes; un error en un trámite no habilita su generación usando la verificación de otro.

Al validar se registra en Siniestros como «Cirugía Programada» o «Pago Directo», con la misma carpeta por RFC, responsable inicial y recuperación por UUID. La variante histórica «Cirugía Progamada» se sigue aceptando para compatibilidad; los nuevos movimientos de Mesa usan la escritura correcta. El registro no fija fecha de ingreso a aseguradora ni envía trámites. La ayuda del CRM y el contexto de Plauto incluyen ambos recorridos.

Validación de esta entrega: 558 pruebas y 121 subtests en la suite completa; 41 pruebas focalizadas posteriores al ajuste final de revisión y fecha del registro. TypeScript, lint y build aprobados. PDFs ficticios comprobados en valores canónicos y widgets, y renderizados (seis páginas, modalidad correcta, sin precargar consentimientos). Navegador: ambos recorridos, documentos condicionales, borrador que no satisface firma, propuesta Plauto, revisión obligatoria, vínculo a Siniestros y móvil sin desbordamiento.

Activado en `.next-mesa-hospital-20261115-final`, sin migración ni ampliación de acceso. Respaldo consistente SQLite y manifiesto en `.runtime/deploy-backups/mesa-hospital-20261115-081059/`. Reinicio solo backend/frontend. Comprobación diaria ejecutada satisfactoriamente para emisión, reembolso, cirugía y pago directo. Verificación pública: las tres cuentas del piloto, bloqueo de otro administrador y anónimo, opciones de nuevo trámite y ayuda actualizada. No se crearon expedientes, documentos ni filas operativas de prueba en producción.

### Piloto de extracción y evidencia — 24 noviembre 2026

Implementación local, sin activar aceptación automática ni notificaciones:

- PDF de hasta 25 MB y 120 páginas. Los documentos que exceden los límites del
  trabajador OCR se dividen en bloques internos de cinco páginas, reducidos por
  tamaño cuando corresponde. La evidencia mantiene el número de página original.
  Una página que por sí sola exceda 4 MB puede requerir revisión manual; JPG/PNG
  siguen sujetos al límite de 4 MB del trabajador. Los fallos de bloques son
  explícitos y no equivalen a documentos faltantes.
- RFC de personas físicas y morales; propuestas adicionales de nombres, domicilio,
  identificación y nacimiento desde etiquetas SUD. No se garantiza cobertura de
  todos los campos ni exactitud OCR. El texto visible tiene un máximo de 6.000
  caracteres por página; su truncamiento queda marcado como lectura parcial.
- Los contactos de emisores conocidos (CFE, SAT, MetLife) se etiquetan como emisor
  y no se pueden aplicar mediante el endpoint anterior de confirmación. Los demás
  datos permanecen sin rol hasta revisión. El RFC moral se conserva como evidencia,
  sin sobrescribir el modelo anterior de persona física.
- Operación puede confirmar, corregir o descartar un candidato indicando persona
  y rol. Correcciones y descartes requieren motivo. Se conserva snapshot de la
  extracción en `MesaCase.documents`, decisiones acumuladas y evento de auditoría
  con documento, SHA256, página, valor original, actor, fecha y revisión.
- `POST /mesa-control/cases/{case_id}/documents/{document_id}/review-extraction`
  exige permiso de operación, perfil administrador, alcance del expediente,
  hash de documento coincidente, candidato verificable y revisión no obsoleta.
  No cambia datos de Pendientes; reabre la preparación para invalidar validaciones
  previas. No genera aceptación ni comunicaciones. El JSON se conserva en la BD
  del expediente; esta entrega no exporta automáticamente un archivo a Drive.
- La interfaz permite abrir la página original, registrar una decisión y consultar
  las revisiones previas. No certifica firma, cotejo físico ni suscripción médica.

Se repitió la lectura offline con los mismos 15 archivos (hash idéntico) de dos
expedientes existentes de emisión: GMM y Vida persona moral. Las evidencias con
información personal se guardan únicamente en directorios locales ignorados por
Git, nunca como fixtures. Los tests del repositorio usan documentos sintéticos.

Desplegado el 24/11/2026 en `.next-mesa-evidence-20261124T141505Z`.
Respaldo consistente SQLite, configuración y reversión frontend en
`.runtime/deploy-backups/mesa-evidence-20261124T141505Z/`.
62 pruebas de Mesa y build de producción aprobados. Reinicio únicamente de
backend/frontend. Verificación pública HTTPS: Pamela, Alberto y Flor con
operación/revisión y OCR; anónimo y otro administrador bloqueados. Se comprobó
el nuevo endpoint sin escribir registros y la entrega del nuevo componente JS
bajo la sesión de Pamela. Sin migración, ampliación de acceso, aceptación
automática, cambios de expedientes reales ni envío de notificaciones.

### Revisión asistida de Siniestros — 24 noviembre 2026

`mesa_claim_review.py` separa la revisión documental de reembolso, cirugía y pago
 directo con condiciones de tres estados: aplica, no aplica y por confirmar.
Los nombres de archivos no acreditan su tipo ni la integridad del documento.
Cada regla incluye fuente oficial, fecha y hash de consulta; inventario de fuentes
en `backend/assets/metlife_claim_review/sources.json`. No sustituye condiciones
particulares de póliza ni selección médica. La consulta es versionada, no un
monitor automático de cambios de las páginas.

La interfaz coloca esta revisión antes de los documentos y retira del recorrido
visible de Siniestros el generador y chat de llenado de solicitudes. La captura
operativa existente sigue disponible para el personal; esta entrega no añade un
portal externo ni deduce todas las condiciones automáticamente.

Operación registra resultado, motivo y evidencia con página. Las decisiones se
invalidan si cambian datos, documentos, clasificación, revisiones de extracción
o versión de fuentes. Los conflictos comparan exclusivamente datos que operación
asignó a la misma persona y rol. Se preserva el histórico. No hay migración SQL.

Case Management es un aviso separado, no requisito ni inscripción. Registrar una
posible oportunidad exige confirmar diagnóstico documentado del paciente y aportar
evidencia. No se infieren diagnósticos de palabras sueltas, antecedentes o notas.
No se mandan mensajes ni se realizan cambios de cobertura/aceptación automáticos.

Prueba de lectura: dos expedientes reales de reembolso y uno de programación de
medicamentos; este último se mantuvo fuera de las tres modalidades, sin reclasificar.
Se localizaron 15 expedientes no vacíos vinculados a Siniestros, sin muestra real
identificada de cirugía/pago directo; esas ramas se probaron con casos sintéticos.
Se conservaron los XML sin afirmar conciliación fiscal automática. Los resultados
con datos personales quedan únicamente en `tmp/` y `output/`, ignorados por Git.

La extracción conserva ahora todo el texto dentro del límite total de 400.000
caracteres; solo el contexto enviado al chat conserva el recorte explícito de
6.000 caracteres por página. Esto evita perder evidencia en documentos extensos.

Publicado en el piloto el 24/11/2026: `.next-mesa-claims-review-20261124T143457Z`.
Respaldo SQLite y rollback en `.runtime/deploy-backups/mesa-claims-review-20261124T143457Z/`.
69 pruebas focalizadas, TypeScript, lint y build aprobados. Verificación HTTPS de
las tres cuentas, endpoint nuevo y componente entregado a Pamela; anónimo y otro
administrador bloqueados. La lista actual de Mesa no contenía casos de Siniestros:
la prueba de documentos se hizo offline con las carpetas existentes de Pendientes,
sin importarlas, duplicarlas ni crear casos ficticios en producción. La revisión
nueva aparece al seleccionar un expediente de Siniestros en Mesa. No hubo envíos,
aceptación automática, migraciones ni ampliación de accesos.

### Revisión visual para operación — 25 noviembre 2026

`DocumentEvidenceWorkspace` muestra imagen y candidatos de la página seleccionada
lado a lado, con zoom, navegación, vista ampliada y corrección/confirmación/descarte
con el historial anterior. Se conservan texto completo y avisos de páginas sin
campos. No hay recuadros de coordenadas inventadas ni certificación de firmas.

El endpoint autenticado `GET /mesa-control/cases/{case_id}/documents/{document_id}/pages/{page}/image`
requiere administración con operación, alcance del caso y hash de extracción que
coincida con el archivo de Drive. Devuelve PNG privado sin caché. El renderizado
PDFium está serializado por mutex y limitado a 2400 píxeles de lado mayor; imágenes
originales también admitidas. Dependencias declaradas: pypdfium2 y Pillow.

Publicado en `.next-mesa-visual-20261125T144609Z` con respaldo SQLite y rollback en
`.runtime/deploy-backups/mesa-visual-20261125T144609Z/`. 47 pruebas focalizadas,
TypeScript, lint y build aprobados. Navegador con fixtures: imagen, campos por
página, corrección sin escrituras reales, navegación, zoom, Escape y móvil sin
desbordamiento. Pamela/Flor y endpoint verificados por HTTPS; anónimo bloqueado.

La vista expone los candidatos disponibles; no integra todavía al CRM el prototipo
local de JSON fiscal ni la reconstrucción de entregas históricas de Pendientes.

### Revisión administrativa de Emisión GMM · 14 de diciembre de 2026

En el piloto, quien prepara el trámite guarda la solicitud, carga cada soporte en su categoría y pulsa **Enviar a revisión**. El administrativo usa **Actualizar bandeja**, selecciona el expediente por nombre y código y pulsa **Abrir revisión**. La lectura se solicita al abrir cada archivo. Se puede cambiar de documento, página o zoom y consultar las decisiones anteriores. Los XML quedan fuera del visor.

Cada decisión requiere persona y rol. Corregir o descartar requiere motivo. La decisión anota la evidencia, conserva la captura y mantiene la revisión activa para quien la tomó. Editar datos o agregar documentos vuelve a abrir la preparación. Tras la primera decisión se reutiliza la lectura completa de servidor únicamente si coinciden la versión del extractor y el SHA-256 verificado contra Drive. Cerrar el visor no guarda decisiones sin confirmar.

Para la prueba, salir con **Volver al expediente** y usar **Solicitar corrección** con motivo, campo y explicación. **Validar y registrar en Pendientes** es una operación real. Los expedientes creados y documentos adjuntos en el piloto se conservan aunque no se valide.

Despliegue en .next-mesa-cotejo-20261214, sin migraciones ni cambio de accesos. Pruebas de Mesa (75), compilación, lint de los dos componentes, navegación con documentos sintéticos y verificación HTTPS. Respaldo del frontend anterior y comprobaciones en .runtime/mesa-cotejo-dec.

### Ingreso documental · 14 de diciembre de 2026

Las nuevas solicitudes se abren con la primera carga. Elegir trámite, agente si hay varias opciones, y la variante que determina los requisitos. En Emisión GMM persona física se solicitan cinco categorías y dos adicionales si hay reconocimiento de antigüedad. Se permiten varias identificaciones. Reembolso y cirugía distinguen inicial o complemento. Pago directo agrega la etapa hospitalaria. Administración completa las condiciones y puede devolver el expediente para solicitar soportes que resulten necesarios. La captura anterior se mantiene en los expedientes existentes.

El agente puede entregar el conjunto de documentos sin nombre, RFC o producto. La bandeja identifica el caso por código. Al tomar la revisión de Emisión, Mesa lee la última SUD y la última cotización, propone datos con página de origen y abre la revisión. El nombre se propone desde etiquetas del bloque inicial del contratante y el RFC desde las primeras dos páginas cuando es único. Los productos reconocidos dependen de las etiquetas o menciones disponibles. Si las dos fuentes sugieren productos diferentes, se deja la resolución al revisor. Al salir del visor, comparar y pulsar **Confirmar datos del expediente**. Las decisiones individuales del visor registran evidencia y las correcciones de la ficha se hacen al confirmar los datos. En Siniestros, la ficha administrativa sigue requiriendo captura y revisión manual.

Los originales sin vincular se guardan en el servidor, en MESA_INTAKE_DIR (por defecto .runtime/mesa-intake, privado, fuera de Git). Conservar este directorio junto con la base de datos al respaldar y restaurar. No hay caducidad automática de pruebas ni de expedientes devueltos. La validación requiere confirmación del administrativo asignado y requisitos completos. Solo entonces se transfieren los archivos a Drive por RFC, con verificación de contenido y recuperación por identificador en reintentos. Las copias locales se eliminan tras guardar la referencia de Drive en SQL. Si falla el registro, atender el aviso de reintento sin crear un expediente nuevo.

Versión .next-mesa-ingreso-20261214. Verificados los cuatro listados por HTTPS, 80 pruebas de Mesa y carga de seis PDF del caso 85 en entorno local aislado con revisión y confirmación. No se generaron registros de producción en la prueba.

### Identificaciones, carta y cotización · 14 de diciembre de 2026

En la carga documental de Emisión GMM se cuenta cada identificación. Adjuntar un archivo por persona con ambas caras. Usar **Agregar otra identificación** para incorporar las demás antes de entregar o al corregir. Las observaciones para TAIICO se guardan al enviar y se muestran a la revisora. Si el trámite ya está en revisión, solicitar corrección y volver a enviar el mismo expediente.

La revisión requiere identificar a la persona y verificar visualmente la leyenda de cotejo del agente, ambas caras, legibilidad y bordes. Los indicios OCR de leyenda, anverso, reverso y texto junto al borde son alertas. El domicilio completo debe coincidir con la solicitud para poder prescindir del comprobante. En otro caso, la revisora vincula un comprobante verificado por identificación. La validación queda bloqueada con revisiones faltantes o negativas. Si se corrige una copia dañada, marcarla como sustituida únicamente por la nueva identificación de la misma persona.

La categoría **Carta Firma SUD** también reconoce cargas anteriores de Sign Now. La lectura de la carta física identifica campos por etiquetas y posición de las columnas, distingue el folio y la fecha de la entrevista y mantiene las firmas para inspección humana. La cotización reconoce el formato de venta nueva y desglosa solicitantes. No se garantiza la lectura de variantes, manuscritos ni documentos ilegibles. Las nuevas lecturas se obtienen al abrir cada archivo, sin sustituir decisiones anteriores.

Versión .next-mesa-lectura-20261214. Pruebas aisladas con dos identificaciones, carta física y cotización, 82 pruebas de Mesa y verificación de lectura sin modificar el expediente del piloto.

### Lector y reglas de Mesa de Control · 14 de diciembre de 2026

El [manual de configuración](LECTOR_REGLAS_MESA.md) describe las variantes por ramo y documento, las muestras, el editor de campos y la publicación. El titular administra por separado el acceso de operadores administrativos del piloto. El servidor exige autorización en cada lectura, prueba, cambio e historial. No se otorgó acceso a terceros.

La ruta /mesa-control/lector es independiente del alta de expedientes. No utiliza automáticamente expedientes de clientes como muestras. El catálogo de ejemplo no se activa por abrir el módulo. Tras publicar, cada nueva toma de revisión de Emisión GMM guarda una copia de la configuración de ese momento y la fecha del envío en horario de Ciudad de México. Los errores bloquean la validación y las ambigüedades requieren revisión administrativa. Las decisiones sobre los valores configurados se verifican contra la versión del documento y pueden cambiar la evaluación sin alterar el original. Los expedientes que se encontraban en revisión antes de la publicación quedan sin cambios.
