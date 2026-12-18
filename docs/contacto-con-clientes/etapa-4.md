# Etapa 4 · Piloto de Gmail

Desde Configuración de Mail → Gmail para Contacto con Clientes, los administrativos con acceso a Mail pueden consultar la guía. Cada administrativo habilitado puede activar y pausar su propia lectura. Para consultar originales también necesita permiso de operación de Contacto y acceso a la cartera. La disponibilidad se valida en el servidor. Guardar una cuenta SMTP no habilita la sincronización.

## Operación

El piloto usa la clave de aplicación ya configurada para esa cuenta de Google. El proceso abre IMAP en modo lectura y usa BODY.PEEK. La clave también sirve para enviar. Pausar el proceso conserva los registros y los permisos de envío. Revocar la clave en Google afecta a todos los procesos que la usan. OAuth individual con permisos limitados sigue previsto para la ampliación.

Se revisan los siete días anteriores al inicio y después los nuevos mensajes cada cinco minutos. Al reanudar se recuperan novedades desde el último lote completado. El histórico de un año queda separado. No hay borrado por antigüedad. La IA no procesa este origen durante la prueba.

## Alcance y comprobación

- La dirección principal registrada debe identificar a un solo cliente elegible. Se excluyen prospectos, terceros externos adicionales, listas y mensajes internos. Para cartera mixta se requiere una póliza directa inequívoca en el asunto.
- Primero se revisan encabezados. Solo se descarga un mensaje elegible de hasta 25 MB. El original cifrado incluye los adjuntos. Resguardar el directorio privado .runtime/contact-gmail junto con la base y mantener la clave de cifrado por separado.
- Gmail se deduplica por identificador y huella. La comparación con envíos previos del CRM usa remitente, destinatario, asunto, texto y una ventana de diez minutos. Podría confundir reenvíos idénticos o no reconocer cambios de formato.
- Antes de ampliar, comprobar con un intercambio legítimo de cartera directa la aparición de entrada y salida, la descarga y la ausencia de duplicados tras sincronizar de nuevo. Probar también una copia de envío SMTP. No usar un prospecto para validar la importación.

## Ampliación por cuenta y supervisión

La configuración de un solo buzón descrita arriba es el punto de partida. La ampliación conserva la activación del piloto y mantiene todas las cuentas adicionales deshabilitadas por defecto.

En Accesos, Dirección puede editar un administrativo de @taiico.com y elegir **Sincronización de correo con Contacto con Clientes → Permitir activación**. El permiso se registra por cuenta en el servidor del CRM con revisión, autor y fecha. Es independiente de la contraseña SMTP. Se requiere lectura de Configuración de Mail y Clientes y acceso a la cartera MetLife. El permiso de sincronización permite autorizar y pausar el buzón propio. Consultar los correos y descargar originales sigue requiriendo operación en Contacto. El titular debe confirmar la lectura en Configuración de Mail. Revocar el permiso pausa el buzón y volver a otorgarlo requiere una nueva activación. Se conserva el historial.

En Dashboards → Supervisión de Gmail se consultan el estado, la última sincronización correcta, el total de correos incorporados por cuenta y la incidencia actual. Una cuenta habilitada sin actualización durante más de 15 minutos se señala para revisión. El total es la suma por buzón. El panel consulta el CRM y no abre conexiones a Google. No incluye asuntos, contenidos, destinatarios ni credenciales. El acceso al panel se limita al titular del piloto con operación en Accesos y lectura en Dashboards.

La sincronización se ejecuta en un solo proceso del servidor. Cada cuenta tiene su propio cursor, directorio y prefijo de originales. Los correos de sincronización regular son privados del titular hasta que los incluya en una importación manual. Antes de escalar a varios procesos se requiere coordinación entre procesos.


## Importación manual de Gmail

En Configuración de Mail → Gmail para Contacto con Clientes, activa la lectura de tu buzón, elige de 1 a 12 meses y confirma el periodo antes de pulsar **Importar historial**. Se cuentan meses calendario hacia atrás desde el momento de la solicitud en Ciudad de México. Si el día no existe en el mes inicial, se toma el último día de ese mes. La fecha del historial corresponde al mensaje en Gmail.

La confirmación comparte el contenido de los mensajes elegibles del periodo, incluidos los ya registrados, con administrativos habilitados para Gmail y con operación en Contacto y acceso al expediente. La descarga del original sigue limitada al titular autorizado. Revocar el permiso de sincronización del titular oculta sus mensajes compartidos y conserva los registros.

El trabajo sigue al cerrar la página y conserva su propio avance por lotes. No modifica el cursor de sincronización regular. Pausar la lectura cancela la importación sin borrar los mensajes guardados. Tras reactivar la lectura, vuelve a elegir y confirmar el periodo para repetirla. El panel indica los correos revisados, nuevos, duplicados, excluidos y de más de 25 MB. El periodo elegido no fija una fecha de eliminación.
