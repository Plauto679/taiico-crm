# Inteligencia Artificial · Etapa 2

[Especificación](README.md) · [Plan de aceptación](plan.md) · [Piloto de Contacto](piloto.md)

## Uso en TAIICO

Abrir **Inteligencia Artificial** desde el menú. El piloto requiere administración central, operación de Accesos y de Contacto con Clientes, lectura de Clientes y alcance MetLife. La primera instalación está en pausa. La comparativa de modelos se puede consultar sin activar el procesamiento.

1. Revisar la comparativa y verificar que el costo y los tiempos sean aceptables.
2. En Configuración elegir funciones, modelo y límites. El valor inicial sugerido es USD 5 al mes para nuevos registros y cero para históricos. Es una configuración, no un cargo ni una autorización.
3. Solo después de aprobar proveedor y datos permitidos, elegir Observación, leer el aviso y autorizar texto. Guardar. Incluir registros anteriores requiere autorización independiente y presupuesto positivo para el histórico.
4. Registrar un contacto de prueba y pulsar Actualizar en Inteligencia Artificial. En Análisis revisar las evidencias numeradas y las sugerencias. Dejar la corrección vacía si el resultado fue correcto. Una corrección documenta el error y no entrena el modelo.
5. Pausar para detener nuevos envíos de texto. Una consulta en curso puede terminar. Al reanudar se consideran los registros pendientes desde la primera activación según la fecha original. Si se desactiva el histórico no se envían nuevos lotes de ese grupo. Los resultados guardados permanecen disponibles mientras siga autorizado el expediente.

La primera pantalla de Análisis muestra los 40 resultados más recientes con acceso vigente. Los campos de fecha son frases de la evidencia. En modo Observación no se asignan vencimientos, se cambian trámites ni se crean, cierran o envían tareas o mensajes. La propuesta de cierre se deja apagada inicialmente.

## Datos y ejecución

- El proveedor recibe el texto acotado con sentido, asunto, resultado, notas y siguiente paso, junto con el contexto del hilo si existe. Se omiten los archivos y los campos de identificación del expediente. Se filtran patrones frecuentes de nombres registrados, pólizas, correos, teléfonos, RFC y enlaces. Un texto libre puede conservar datos personales o clínicos. No se garantiza anonimización.
- Se utiliza la API Responses de OpenAI con store desactivado, sin herramientas, en una llamada estructurada por grupo y como máximo una segunda llamada autorizada para ambigüedad. La configuración de Plauto permanece independiente.
- El proceso del servidor ejecuta un consumidor en segundo plano. Los eventos de Contacto son la cola durable. ai_configs conserva las versiones de la política y ai_runs conserva huella, referencias de origen, resultado, consumo, reservas y revisión. El consumidor vuelve a revisar permisos, revisión de configuración y alcance antes de inferir. El diseño de piloto supone una sola instancia de backend.
- Para una fuente con identificador de hilo fiable se separan expediente, póliza, canal, cuenta e interlocutor. Se conservan los originales y se agrupa tras 2 segundos de silencio o un máximo de 10 segundos de forma predeterminada. Cada llamada y nota manual actual es independiente. Los mensajes de Gmail y WhatsApp con hilo se conectarán en las etapas 4 y 5.
- La entrada de texto tiene un límite aproximado de caracteres equivalente al presupuesto de contexto elegido. Si lo supera se señala para revisión sin enviar el lote. No se trunca silenciosamente una solicitud extensa. El resumen previo y las sugerencias del hilo ayudan a diferenciar una actualización de una nueva solicitud.
- El costo por lote es una estimación de tokens de entrada y salida. Se reserva margen para la llamada antes de comenzar. Los estados inciertos conservan la reserva por precaución y no se reenvían solos. Un presupuesto insuficiente mantiene los lotes en espera. El costo del piloto sintético no forma parte de los indicadores de contactos reales.
- La autorización de histórico cubre los eventos disponibles en Contacto anteriores a la primera activación, no importa buzones externos. Estos lotes se procesan después de los nuevos, sin efectos operativos.

## Evaluación

El programa backend/scripts/benchmark_contact_ai.py requiere la opción explícita --run-synthetic y la ruta --output de un archivo JSONL. Al ejecutarse consume API y reutiliza los casos ya guardados en ese archivo. No consulta el directorio ni la base de clientes. El resumen agregado mostrado en pantalla está en backend/services/ai_benchmark.json.

Se comparan las intenciones de creación de tareas contra etiquetas predeterminadas. Se ejecutan 20 situaciones con 10 variantes de saludo por modelo. Cada variante pesa igual. Las pruebas incluyen peticiones múltiples, negaciones, cambios de opinión, errores de dictado, mensajes sin tarea e instrucciones maliciosas. Precisión y cobertura se calculan sobre intenciones. Un acierto exacto exige coincidencia del conjunto completo de intenciones y salida válida. El tiempo se mide por llamada exitosa, sin la espera de agrupación, los reintentos ni la cola.

La comparativa no evalúa precisión de fechas, calidad de resumen ni cumplimiento de compromisos reales. Falta contrastarla con casos etiquetados por Operaciones antes de automatizar cambios en Pendientes. Conservar en observación cualquier categoría sin validación suficiente.

Tarifas de referencia en USD por millón de tokens de entrada y salida consultadas el 14 de diciembre de 2026. [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) usa 0.10 y 0.50. [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) usa 0.75 y 4.50. No se descuentan aciertos de caché.

## Operación

Migración Alembic 20261214_0030. Se ensayó actualización, reversión y nueva actualización en copia temporal. Respaldo previo en .runtime/contact-backups/before-0030.db. Para detener el procesamiento utilizar Pausar. No degradar la base si ya hay resultados que deban conservarse.


## Automatización continua del piloto

En **Inteligencia Artificial → Configuración** se puede pausar el proceso, ajustar el presupuesto y seleccionar qué tipos de pendientes se crean o actualizan. La activación de diciembre de 2026 usa GPT-5.4 mini con un límite estimado de 5 USD al mes y sin procesamiento histórico. Ninguna de estas opciones habilita envíos de WhatsApp.

- En Gmail se considera el correo entrante con póliza de la cuenta activa de quien autorizó el análisis y, al detectar cierres, las respuestas elegibles de esa cuenta. Quedan fuera los demás buzones y las importaciones manuales.
- En la línea de WhatsApp de prueba se pueden asignar al titular del piloto los textos nuevos con póliza identificada cuando coinciden el responsable de la línea y el administrador de IA. Sin asignación automática, el titular debe tomar el mensaje.
- Para carteras mixtas se comprueba el asunto del correo o el texto de WhatsApp. Debe indicar una póliza directa de al menos cinco dígitos mediante una referencia como «Póliza 123456» o «GMM 123456». Se descartan referencias contradictorias, varios números largos o mensajes sin identificación suficiente. No se infiere la cartera con IA.
- Los registros de CRM y Bitácora mantienen su alcance anterior. Solo las solicitudes entrantes nuevas y con responsable pueden generar pendientes. El histórico importado desde Excel no genera acciones.


## Cierre automático por evidencia

En Inteligencia Artificial → Configuración, activa **Identificar posibles cierres** y **Cerrar automáticamente solicitudes atendidas** en modo Acciones. Para detener solamente los cierres por IA, desmarca la segunda opción. Cada cierre deja una entrada en el historial y enlaces al contacto original y a la respuesta. En Pendientes → Atención a Clientes selecciona Resueltos y cancelados para revisar o reabrir un caso.

- Se comprueban la cartera, el cliente, la póliza, el responsable, los permisos, la fecha posterior a la última gestión y que exista un único pendiente abierto de ese tipo. Si el caso cambia durante el análisis, no se cierra.
- Una respuesta general requiere el mismo hilo de Gmail. Una entrega de póliza, factura o cotización requiere un correo enviado por el titular con un adjunto compatible y una respuesta que atienda la petición. Fuera del hilo, por ejemplo tras un WhatsApp, incluye el número de póliza en el asunto. Gmail debe identificar el mensaje como enviado. El sistema comprueba indicios locales de PDF con nombre descriptivo o XML de CFDI. No verifica el contenido completo ni la recepción por el destinatario. Los adjuntos no se envían a la IA.
- Una devolución de llamada requiere registrar una llamada saliente con notas y resultado Atendida, Contestada, Llamada atendida o Contacto efectivo.
- Los pendientes en espera del cliente, las cancelaciones, los importados sin evidencia, los pagos, los movimientos de póliza y los siniestros requieren intervención humana. La regla de renovaciones por SMTP permanece independiente. El cierre no envía comunicaciones ni modifica la póliza o la cotización.
