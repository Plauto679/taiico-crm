# Etapa 5 · Línea general de WhatsApp

El piloto utiliza [WhatsApp Cloud API de Meta](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api). Las conversaciones de WhatsApp personal, las líneas de cada área, Muse y los mensajes anteriores a la conexión quedan fuera del receptor. La integración captura respuestas enviadas desde Contacto y actualizaciones de los avisos de Cobranza que tengan comprobante de Meta.

## Activación en pruebas

1. En el entorno privado del backend, configurar WHATSAPP_ACCESS_TOKEN vigente, WHATSAPP_API_VERSION, WHATSAPP_BUSINESS_ACCOUNT_ID, WHATSAPP_PHONE_NUMBER_ID y WHATSAPP_SENDER_NUMBER en formato internacional con el signo +. Confirmar que todos corresponden a la misma línea de pruebas. No guardar secretos en el repositorio.
2. Definir WHATSAPP_APP_SECRET y un WHATSAPP_VERIFY_TOKEN aleatorio independiente. Usar WHATSAPP_SCOPE_USER para indicar el usuario de cartera autorizado. Los mensajes entrantes se registran sin responsable salvo que se active la asignación automática de textos al titular del piloto en Inteligencia Artificial.
3. Mantener WHATSAPP_TEST_MODE=true y limitar WHATSAPP_TEST_ALLOWLIST al número controlado para la prueba. Iniciar con WHATSAPP_SEND_ENABLED=false y WHATSAPP_CONTACT_ENABLED=false. Reiniciar el servicio para aplicar cambios.
4. Verificar en Meta la URL https://taiico-crm.com/api/external/whatsapp con el token de verificación. Suscribir la aplicación a la cuenta y al campo messages. Habilitar WHATSAPP_CONTACT_ENABLED tras comprobar el alcance. Las notificaciones requieren firma SHA-256 y coincidencia de cuenta y línea.
5. Probar con una línea autorizada de un cliente de prueba identificado en Clientes. Confirmar que un texto repetido con el mismo identificador genera un solo registro, que otra línea no se importa y que los adjuntos se recuperan desde el expediente. Se excluyen los números compartidos y prospectos. En cartera mixta se exige una referencia explícita y única a una póliza directa. En cartera exclusivamente directa, los mensajes sin referencia pueden guardarse como contacto general.
6. Para probar la salida con autorización, revisar primero el interruptor compartido WHATSAPP_SEND_ENABLED que también afecta a Cobranza. Tomar el mensaje en Contacto, confirmar consentimiento y responder desde el mensaje recibido en las últimas 24 horas. Validar aceptación, entrega y lectura. Ante una respuesta incierta del proveedor, revisar el comprobante antes de preparar otro envío. Las conversaciones proactivas requieren una plantilla aprobada y no se habilitan desde este formulario.
7. Para detener el piloto, desactivar la suscripción y WHATSAPP_CONTACT_ENABLED. Conservar los originales cifrados en .runtime/contact-whatsapp con sus respaldos y la clave de Mail bajo resguardo separado.

## Audio y límites

La descarga se limita a 25 MB por adjunto. El responsable puede transcribir un audio manualmente. Para transcripción automática local se requiere instalar faster-whisper y definir WHATSAPP_LOCAL_WHISPER_DIR con pesos locales compatibles. No se descarga un modelo en ejecución. La transcripción se procesa en segundo plano y respeta una transcripción manual existente. La prueba automatizada de audio usa contenido simulado. Queda por verificar la transcripción con una nota real.

La entrega actual utiliza un proceso de backend y bloqueo local. Antes de ampliar a varios procesos, migrar la coordinación a un mecanismo compartido. El historial de entrega muestra el estado más avanzado confirmado. La verificación con Meta sigue pendiente hasta contar con credenciales vigentes.

## Alta de una línea dedicada

Cuando WHATSAPP_CONTACT_PHONE_ID está configurado, Contacto usa exclusivamente WHATSAPP_CONTACT_WABA_ID y WHATSAPP_CONTACT_ACCESS_TOKEN para esta línea. Los identificadores y el token de pruebas anteriores permanecen separados. WHATSAPP_CONTACT_APP_ID identifica la aplicación autorizada. El número de cliente se compara con las variantes mexicanas +52 y +521, preservando el identificador que envía Meta al responder.

La validación de la URL y la selección de messages en Meta Developers son independientes de la [suscripción de la aplicación a la cuenta de WhatsApp](https://www.postman.com/meta/whatsapp-business-platform/request/c1ai24q/subscribe-to-your-waba). Para la conexión real hay que confirmar ambas y el estado de publicación de la aplicación.

Para completar el alta con acceso de usuario del sistema limitado a la cuenta, ejecutar en la raíz del servidor `.venv/bin/python backend/jobs/connect_contact_whatsapp.py`. El asistente local solicita credenciales ocultas, valida la cuenta y la línea, y requiere confirmación antes de completar el registro y la suscripción. No pasar credenciales en argumentos ni en el chat. Conservar el PIN de dos pasos en el gestor de contraseñas corporativo. El asistente no guarda el PIN ni activa envíos o recepción. Si una operación termina sin confirmar, revisar en Meta antes de reintentar. Usar primero con el canal detenido. La validación local se ha realizado con respuestas simuladas.

## Autoservicio de copia de póliza

En **Pendientes → Atención a Clientes**, abrir una solicitud automática de copia recibida en la línea de WhatsApp y pulsar **Comprobar requisitos sin enviar**. Esta consulta no envía mensajes. El acceso requiere al responsable de la línea, administración central y permisos de operación en Contacto, Pendientes, Renovaciones y Accesos. El piloto solo cubre pólizas MetLife directas.

Se exige una solicitud individual y explícita como «Solicito copia de mi póliza 123456 por WhatsApp», número principal único y una sola póliza identificada. El CRM compara nombre y RFC del contratante, ramo y vigencia con la base de la aseguradora. Los estados numéricos sin equivalencia validada, fechas vencidas, ambigüedades y documentos faltantes requieren revisión manual. No se elige otra vigencia ni se infiere otra póliza.

El expediente de Drive debe contener un solo PDF de póliza o carátula identificable. Se excluyen documentos del agente. La primera página debe contener el número de póliza y el contratante. La coincidencia automática no sustituye la revisión del archivo. El responsable debe comprobar el PDF y verificar identidad y consentimiento mediante un canal independiente antes de autorizar la primera entrega. La autorización dura 24 horas y solo sirve para ese contratante, línea, teléfono, vigencia y PDF exactos. Puede revocarse desde el pendiente de origen. Una nueva solicitud compatible durante ese plazo puede atenderse automáticamente tras una entrega confirmada.

La salida está deshabilitada por defecto. Se requieren los dos interruptores WHATSAPP_SEND_ENABLED y WHATSAPP_POLICY_SELF_SERVICE. El primero también afecta a otros módulos. No activarlos para consultar requisitos. Se respeta la lista de prueba. El envío utiliza el archivo en memoria mediante el [identificador de documento de Meta](https://www.postman.com/meta/whatsapp-business-platform/request/zjtbdpz/send-document-message-by-id). No se comparte el enlace de Drive ni se envía el PDF al modelo.

El historial registra la reserva, la aceptación de Meta y la entrega. Solo un aviso firmado de entrega o lectura de la misma línea, mensaje y destinatario cierra el pendiente sin cambios posteriores. Si falla la entrega o no hay confirmación, comprobar el historial y Meta antes de intervenir. No hay reintento automático.
