# Etapa 5 · Línea general de WhatsApp

El piloto utiliza [WhatsApp Cloud API de Meta](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api). Las conversaciones de WhatsApp personal, las líneas de cada área, Muse y los mensajes anteriores a la conexión quedan fuera del receptor. La integración captura respuestas enviadas desde Contacto y actualizaciones de los avisos de Cobranza que tengan comprobante de Meta.

## Activación en pruebas

1. En el entorno privado del backend, configurar WHATSAPP_ACCESS_TOKEN vigente, WHATSAPP_API_VERSION, WHATSAPP_BUSINESS_ACCOUNT_ID, WHATSAPP_PHONE_NUMBER_ID y WHATSAPP_SENDER_NUMBER en formato internacional con el signo +. Confirmar que todos corresponden a la misma línea de pruebas. No guardar secretos en el repositorio.
2. Definir WHATSAPP_APP_SECRET y un WHATSAPP_VERIFY_TOKEN aleatorio independiente. Usar WHATSAPP_SCOPE_USER para indicar el usuario de cartera autorizado. Solo controla el alcance de importación. Los mensajes entrantes se registran sin responsable.
3. Mantener WHATSAPP_TEST_MODE=true y limitar WHATSAPP_TEST_ALLOWLIST al número controlado para la prueba. Iniciar con WHATSAPP_SEND_ENABLED=false y WHATSAPP_CONTACT_ENABLED=false. Reiniciar el servicio para aplicar cambios.
4. Verificar en Meta la URL https://taiico-crm.com/api/external/whatsapp con el token de verificación. Suscribir la aplicación a la cuenta y al campo messages. Habilitar WHATSAPP_CONTACT_ENABLED tras comprobar el alcance. Las notificaciones requieren firma SHA-256 y coincidencia de cuenta y línea.
5. Probar con una línea autorizada de un cliente de prueba identificado en Clientes. Confirmar que un texto repetido con el mismo identificador genera un solo registro, que otra línea no se importa y que los adjuntos se recuperan desde el expediente. Los números compartidos, prospectos y carteras mixtas se excluyen. Si hay varias pólizas directas, el registro se vincula al cliente sin elegir una arbitrariamente.
6. Para probar la salida con autorización, revisar primero el interruptor compartido WHATSAPP_SEND_ENABLED que también afecta a Cobranza. Tomar el mensaje en Contacto, confirmar consentimiento y responder desde el mensaje recibido en las últimas 24 horas. Validar aceptación, entrega y lectura. Ante una respuesta incierta del proveedor, revisar el comprobante antes de preparar otro envío. Las conversaciones proactivas requieren una plantilla aprobada y no se habilitan desde este formulario.
7. Para detener el piloto, desactivar la suscripción y WHATSAPP_CONTACT_ENABLED. Conservar los originales cifrados en .runtime/contact-whatsapp con sus respaldos y la clave de Mail bajo resguardo separado.

## Audio y límites

La descarga se limita a 25 MB por adjunto. El responsable puede transcribir un audio manualmente. Para transcripción automática local se requiere instalar faster-whisper y definir WHATSAPP_LOCAL_WHISPER_DIR con pesos locales compatibles. No se descarga un modelo en ejecución. La transcripción se procesa en segundo plano y respeta una transcripción manual existente. La prueba automatizada de audio usa contenido simulado. Queda por verificar la transcripción con una nota real.

La entrega actual utiliza un proceso de backend y bloqueo local. Antes de ampliar a varios procesos, migrar la coordinación a un mecanismo compartido. El historial de entrega muestra el estado más avanzado confirmado. La verificación con Meta sigue pendiente hasta contar con credenciales vigentes.

## Alta de una línea dedicada

Cuando WHATSAPP_CONTACT_PHONE_ID está configurado, Contacto usa exclusivamente WHATSAPP_CONTACT_WABA_ID y WHATSAPP_CONTACT_ACCESS_TOKEN para esta línea. Los identificadores y el token de pruebas anteriores permanecen separados. WHATSAPP_CONTACT_APP_ID identifica la aplicación autorizada. El número de cliente se compara con las variantes mexicanas +52 y +521, preservando el identificador que envía Meta al responder.

La validación de la URL y la selección de messages en Meta Developers son independientes de la [suscripción de la aplicación a la cuenta de WhatsApp](https://www.postman.com/meta/whatsapp-business-platform/request/c1ai24q/subscribe-to-your-waba). Para la conexión real hay que confirmar ambas y el estado de publicación de la aplicación.

Para completar el alta con acceso de usuario del sistema limitado a la cuenta, ejecutar en la raíz del servidor `.venv/bin/python backend/jobs/connect_contact_whatsapp.py`. El asistente local solicita credenciales ocultas, valida la cuenta y la línea, y requiere confirmación antes de completar el registro y la suscripción. No pasar credenciales en argumentos ni en el chat. Conservar el PIN de dos pasos en el gestor de contraseñas corporativo. El asistente no guarda el PIN ni activa envíos o recepción. Si una operación termina sin confirmar, revisar en Meta antes de reintentar. Usar primero con el canal detenido. La validación local se ha realizado con respuestas simuladas.
