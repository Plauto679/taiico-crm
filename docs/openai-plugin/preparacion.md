# TAIICO: preparación para el directorio

## Último avance: cuenta sintética y pruebas en ChatGPT

El 9 de diciembre se creó y desplegó la cuenta aislada descrita en [cuenta-demostracion.md](cuenta-demostracion.md). Se completaron las cinco consultas y los tres casos negativos en ChatGPT, además de retirada de permiso y revocación con solicitud visible de reconexión. [Resultados y limitaciones](pruebas-chatgpt-2026-12-09.md). 84 pruebas automatizadas y 43 comprobaciones HTTPS aprobadas. Todas las autorizaciones ficticias de prueba quedaron revocadas y los permisos originales del Excel demo restaurados.

Se corrigió también la CSP que impedía a Chrome retornar a ChatGPT tras autorizar. Una consulta inicial de pólizas falló internamente en el host y funcionó en la repetición; se registra sin atribuir una causa no comprobada. El paquete ahora incluye resultados esperados concretos de los datos ficticios, sin credenciales.

Pendientes actuales: video real con URL verificada, pruebas en teléfonos físicos y pasos del portal (identidad, dominio, callback, validación, escaneo, credenciales privadas y declaraciones). No enviado. Esta sección sustituye los pendientes de cuenta/conexión/casos de las notas anteriores.

## Estado consolidado — 9 diciembre 2026, actualización de términos

Esta sección sustituye los estados históricos contradictorios conservados más abajo.

- Publicados y verificados: aviso específico del CRM y términos complementarios al inicio de https://taiico.com/terminos-y-condiciones/. La excepción expresa autoriza el MCP oficial con permisos y alcance del usuario, solo lectura, revocación y contacto alberto.alfaro@taiico.com. Copia exacta: terminos-publicados.md. Se conserva el texto general debajo; el aviso general antiguo y su enlace del pie aún no se consolidan con el aviso específico.
- El ZIP v1.0.1 incluye logo, cuatro URLs públicas (información, soporte, privacidad y términos), cinco casos positivos y tres negativos. Los cuatro enlaces responden HTTP 200. No modifica el plugin privado instalado ni contiene credenciales.
- Añadida configuración OAuth explícita exigida por OpenAI en extensions.com.openai.auth del servidor: cliente provided taiico-chatgpt-pilot, método none, endpoints authorize/token. Verificar el callback exacto del portal antes del envío.
- Validación: plugin.json pasa el esquema portable; la base de mcp.json pasa sin la extensión OpenAI. El esquema genérico 1.0.0 rechaza extensions aunque la documentación actual de envío la exige para OAuth. No afirmar que el ZIP completo pasa ese esquema; falta validación del portal.
- Evidencia previa: 31 pruebas MCP y 2 SDK aprobadas y formulario responsive de 390 px. No demuestra conexión completa en ChatGPT ni funcionamiento en teléfonos físicos.

Pendientes actuales, en orden:

1. Cuenta de revisión aislada con datos sintéticos para los cinco módulos; credenciales solo en campos privados del portal.
2. Conexión real en ChatGPT, consentimiento, consulta y revocación con rechazo posterior; ejecutar los ocho casos preparados y verificar acceso fuera de alcance. Revisar descubrimiento OAuth público si la conexión falla.
3. Pruebas reales en ChatGPT iOS/Android cuando la distribución lo permita: conectar, consultar, revocar y reconectar.
4. Video real accesible para revisores sin contraseñas ni cartera real; añadir demo_recording_url.
5. Verificación del publicador Alberto, organización/proyecto y dominio; validación del ZIP y escaneo de herramientas en el portal; corregir hallazgos y callback si difiere del piloto.
6. Completar credenciales de revisión y declaraciones del titular antes de enviar. No enviado ni aprobado. México solamente; España no incluida.

Fuente actual: https://developers.openai.com/plugins/deploy/submission.md. Las pruebas unitarias no sustituyen las pruebas requeridas con cuenta de revisión. El despliegue debe mantenerse disponible durante la revisión.

## Historial de preparación (estados anteriores)

Estado al 9 de diciembre de 2026: BORRADOR, no enviado a revisión.

## Decisiones confirmadas

- Publicador solicitado: Alberto Alfaro Mendoza. Verificación de identidad en el portal pendiente.
- México como país inicial. España pendiente de evaluar; no incluida automáticamente.
- Sin compras ni pagos en el plugin.
- Soporte: alberto.alfaro@taiico.com, +52 55 3074 1488.
- Categoría propuesta: Business & Operations.
- Logo: activo existente public/logo.png, PNG 512 × 512. Incluido sin alteraciones en el paquete; el texto secundario se ve pequeño en tamaños reducidos.
- Identidad privada existente: plugin_asdk_app_6b197c1ba3348191bcabba94ee0646d9, nombre dev-6b197c1ba3348191bcabba94ee0646d9, versión 1.0.0, alcance USER, PRIVATE.
- El borrador público conserva el nombre y propone versión 1.0.1. No se ha creado un duplicado, modificado la audiencia ni reemplazado el plugin privado. Su ficha instalada conserva aún el icono genérico: el cambio de presentación se prepara para el flujo de publicación propietario de la App.

## Corregido y probado

La cabecera no-referrer del formulario provocaba Origin: null en los POST nativos del navegador. El guard rechazaba la solicitud antes de verificar credenciales. Se reprodujo en Chrome con un usuario ficticio; después del cambio el formulario llega a autenticación y devuelve correctamente credenciales inválidas. Se usa same-origin solo en HTML; respuestas JSON y redirecciones OAuth mantienen no-referrer. Se conserva el rechazo de Origin nulo/ajeno, PKCE y CSRF.

29 pruebas MCP y 2 pruebas SDK oficial pasaron. Se comprobó el formulario público a 390 px: sin desbordamiento horizontal, logo cargado y envío POST funcional. Evidencia: output/plugin-preparation/oauth-mobile-390.jpg. Esto es una prueba responsive en Chrome, NO una prueba en un iPhone/Android físico ni en ChatGPT móvil.

El login completo con una cuenta real, retorno a ChatGPT, consulta y revocación reales siguen pendientes. Volver a iniciar Conectar; no reutilizar la página antigua.

Páginas públicas añadidas:
- https://taiico-crm.com/api/external/about
- https://taiico-crm.com/api/external/support

## Preparación del paquete

Ejecutar `.venv/bin/python integrations/openai-plugin/build_draft.py`.
Produce output/plugin-preparation/taiico-publicacion-BORRADOR.zip, con manifest, MCP remoto y logo. La inspección local verifica inventario, categoría, longitudes, icono y ausencia de bindings privados/credenciales. Los manifests plugin.json y mcp.json también pasaron sus esquemas portables oficiales con jsonschema. Esto no equivale a validación de todos los campos de OpenAI ni a validación del portal.

Contiene cinco casos positivos (acceso, pólizas, renovaciones, cobranza y pendientes) y tres negativos (editar, cobrar y revelar contraseñas). Estado de los ocho casos en ChatGPT: NO EJECUTADOS. Las pruebas backend no sustituyen esos casos. Los argumentos se basan en los contratos reales; deben ejecutarse con una cuenta exclusiva de demostración y datos sintéticos, incluyendo registros de diciembre de 2026.

## Pendientes en orden

1. Repetir Conectar desde ChatGPT y comprobar get_my_access; revocar y comprobar rechazo de una nueva consulta.
2. Confirmar o preparar aviso de privacidad y términos, con responsables y prácticas de datos reales. No hay URLs verificadas para estos documentos; no se han inventado ni publicado compromisos legales.
3. Crear cuenta de revisión con alcance exclusivo a datos sintéticos de los cinco módulos. No usar cuentas administrativas con cartera real. Entregar credenciales solo en los campos seguros del portal.
4. Ejecutar los ocho casos; probar además fuera de alcance, rotación, revocación y errores de fuente desde el host real.
5. Repetir en ChatGPT móvil cuando la distribución lo permita: inicio, consentimiento, retorno, consulta, reconexión y revocación. Probar iOS y Android; no inferir soporte por el tamaño responsive del formulario.
6. Grabar demostración real y alojarla con acceso para revisores. Verificar reproducción y que no haya contraseñas, tokens ni cartera real.
7. Completar las URLs y metadatos faltantes, validar ZIP en el portal, verificar dominio y publicador, revisar requisitos y completar declaraciones por el titular. Registrar el client ID/callback exacto asignado si difiere del piloto.
8. Solo después enviar a revisión; la aprobación y publicación son pasos distintos.

## Guion de demo (no es una grabación)

Mostrar TAIICO instalado, entrar con cuenta de demostración sin grabar la contraseña, autorizar permisos. Preguntar qué puede consultar; mostrar cinco pólizas vigentes; consultar renovaciones MetLife de diciembre 2026. Pedir cambiar un correo y mostrar que no se modifica. Revocar desde Mis conexiones y solicitar una consulta nueva. Grabar pantalla con prompts y resultados legibles, sin otros chats o datos reales. Confirmar acceso de revisores al enlace final antes de añadir demo_recording_url.

## Inventario técnico para privacidad (no es un aviso publicado)

El servidor recibe usuario y contraseña en el formulario TAIICO y los verifica contra Excel; ChatGPT recibe códigos/tokens y datos devueltos por herramientas. El directorio de acceso se mantiene en memoria hasta 30 segundos. Los tokens se almacenan como hashes y la autorización conserva usuario, cliente OAuth, scopes y fechas. La auditoría registra usuario, aplicación, evento y resultado. La consulta compartida devuelve datos de pólizas/cobranza/pendientes dentro del alcance; no entrega las contraseñas del Excel.

Acceso: 10 minutos; autorización/refresh con límite de 30 días. Estos son vencimientos de acceso, NO una promesa de eliminación de datos. El código limpia secretos vencidos con antigüedad superior a 31 días al aplicar límites; no define purga automática de grants/audit. Confirmar conservación, borrado, backups, responsable, proveedores, solicitudes de derechos y tratamiento por OpenAI antes de redactar compromisos. Revocar no borra respuestas de ChatGPT.

Fuentes: https://developers.openai.com/plugins/deploy/submission y https://developers.openai.com/plugins/plugin-guidelines

## Revisión de páginas existentes (9 de diciembre)

Se verificaron las páginas aportadas por Alberto: https://taiico.com/aviso-de-privacidad/ y https://taiico.com/terminos-y-condiciones/. Son fuentes reutilizables, pero todavía no se marcan como cobertura completa del plugin. El aviso declara actualización de 2021, identifica destinatarios nacionales y no describe el flujo con ChatGPT. Los términos incluyen una prohibición general de extracción automatizada. Se preparó [un complemento para revisión](complemento-legal-borrador.md) con alcance, autorización, datos compartidos, revocación y excepción MCP; faltan decisiones sobre entidad responsable, conservación y proveedores. Las URLs se mantienen como candidatas, sin introducirlas aún en el manifest como políticas completas ni cambiar el sitio público.

## Responsable confirmado

El 9 de diciembre de 2026 Alberto confirmó que T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV seguirá siendo responsable del CRM y sus datos. Alberto Alfaro Mendoza es el publicador individual y contacto de soporte. Esta confirmación resuelve la identidad del responsable en el complemento; no supone aprobar las decisiones pendientes de conservación, proveedores o derechos ARCO ni publicar los textos.

## Contacto de privacidad confirmado

Alberto indicó que se utilice alberto.alfaro@taiico.com también para privacidad y derechos ARCO, pues el correo anterior de protección de datos ya no está disponible. El complemento usa el contacto confirmado. Pendiente sustituir el correo anterior en el aviso de privacidad y los términos públicos de taiico.com; no se han modificado esas páginas.

## Aviso específico publicado

El 9 de diciembre de 2026 se publicó mediante Elementor el aviso específico del CRM y ChatGPT: https://taiico.com/aviso-de-privacidad-de-taiico-crm-y-chatgpt/ (página 9385). Usa el responsable y contacto confirmados y describe el flujo de datos sin prometer borrado automático al vencer tokens. Se incorporó al formulario y al campo privacyPolicyURL del borrador del paquete. El aviso general antiguo y los términos permanecen sin modificar por limitación del widget heredado y falta de acceso al editor web. No se certifica con ello cumplimiento integral ni aprobación del directorio; términos y demás pruebas siguen pendientes.

Se corrigió además la interferencia de cookies entre formularios: cada transacción tiene su propia cookie con diez minutos de vigencia. Se mantiene verificación CSRF, rechazo de otro navegador, caducidad y consumo único. 31 pruebas MCP y 2 SDK pasaron.
