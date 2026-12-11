# Complemento para TAIICO CRM en ChatGPT

BORRADOR PARA REVISIÓN. No publicado ni incorporado como política vigente del plugin.
Revisión: 9 de diciembre de 2026. Es una propuesta de cobertura, no una certificación de cumplimiento legal.

## Fuentes existentes verificadas

- https://taiico.com/aviso-de-privacidad/ : accesible sin login; fecha declarada 21/07/2021.
- https://taiico.com/terminos-y-condiciones/ : accesible sin login.

El aviso proporciona domicilio, categorías de datos, finalidades, derechos ARCO y el contacto protecciondedatos@taiico.com, a cargo de Alberto Alfaro Mendoza. Los términos identifican a T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV. El aviso utiliza la denominación Grupo Taiico. Alberto confirmó el 9 de diciembre de 2026 que T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV seguirá siendo responsable del CRM y sus datos, aunque él publique el plugin como desarrollador.

## Cambios propuestos para revisión

### Responsable y publicador

T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV es responsable de TAIICO CRM y del tratamiento de sus datos personales. Alberto Alfaro Mendoza publica la integración como desarrollador y actúa como contacto de soporte técnico. La publicación a su nombre no sustituye a la sociedad como responsable.

### Alcance y operación

Esta sección se aplica a la integración TAIICO CRM con ChatGPT mediante MCP y al dominio taiico-crm.com. Permite a usuarios existentes consultar su acceso, pólizas, renovaciones, cobranza MetLife y pendientes dentro del alcance de su cuenta. La integración es de solo lectura y no permite modificar registros ni efectuar compras, cobros o pagos.

### Conexión y autorización

El usuario inicia sesión en la página de TAIICO con sus credenciales del CRM y selecciona los permisos que desea delegar. ChatGPT recibe una autorización técnica para consultar los datos correspondientes; el formulario de TAIICO no entrega la contraseña a ChatGPT. Los permisos delegados no amplían el acceso que el usuario tiene en el CRM.

### Información que circula

Al conectar la aplicación, TAIICO verifica las credenciales y mantiene registros de la autorización. Cuando ChatGPT ejecuta una consulta autorizada, recibe los campos que devuelve la herramienta correspondiente. Estos pueden incluir datos personales y de seguros de terceros dentro del alcance del usuario. La autorización del usuario del CRM no debe presentarse como sustituto automático de las obligaciones frente a esos titulares.

Antes de publicar, detallar las categorías exactas devueltas por cada herramienta, finalidad de la comunicación a OpenAI, proveedores que intervienen y condiciones aplicables. Clasificar jurídicamente los roles y posibles comunicaciones internacionales con base en los contratos y configuración reales, sin presuponer que toda comunicación es una transferencia o que todos los datos permanecen en México.

### Revocación y conservación

El usuario puede retirar el acceso desde Mis conexiones de IA en TAIICO. La revocación impide nuevas consultas con esa autorización, pero no elimina mensajes ni respuestas ya almacenados en ChatGPT. El ejercicio de derechos sobre datos personales y la revocación técnica de acceso son procedimientos distintos.

La implementación actual almacena hashes de tokens, metadatos de autorizaciones y eventos de auditoría. El vencimiento de tokens o autorizaciones no equivale a eliminación de los registros. Antes de publicar, definir plazos de conservación, tratamiento de respaldos, procedimiento de eliminación y responsabilidades de cada proveedor; no prometer eliminación automática a los 30 días.

### Excepción propuesta a los términos sobre automatización

El acceso automatizado mediante la integración MCP oficialmente habilitada por TAIICO se permite exclusivamente dentro de los permisos, finalidad y límites autorizados. Esta autorización no permite extraer información fuera del alcance de la cuenta, eludir controles, obtener contraseñas ni utilizar mecanismos de extracción no autorizados.

Este texto debe aprobarse e incorporarse expresamente a los términos aplicables para resolver la prohibición general de herramientas automatizadas de la sección 2. No basta con enlazar ambos textos sin establecer su relación.

### Uso de las respuestas

Las respuestas generadas por ChatGPT deben contrastarse con la información del CRM cuando sea necesario. Una consulta o respuesta no emite, renueva ni cancela una póliza y no acredita por sí misma que se haya realizado un pago. Una fuente no disponible no significa ausencia de registros.

### Contactos

Soporte técnico confirmado: Alberto Alfaro Mendoza, alberto.alfaro@taiico.com, +52 55 3074 1488.
Contacto confirmado para privacidad, derechos ARCO y solicitudes de revocación del consentimiento: alberto.alfaro@taiico.com, a cargo de Alberto Alfaro Mendoza. El usuario indicó que el correo anterior de protección de datos ya no está disponible. Antes de publicar el complemento, sustituir las referencias al correo anterior en el aviso de privacidad y en los términos públicos; esas páginas aún no se han modificado.

## Decisiones pendientes del responsable

1. RESUELTO: T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV es responsable del CRM y sus datos; Alberto Alfaro Mendoza es el publicador individual.
2. CONTACTO RESUELTO: alberto.alfaro@taiico.com atenderá privacidad y derechos ARCO. Pendiente actualizar las páginas públicas y revisar el alcance del aviso para datos de clientes consultados por agentes.
3. Definir conservación, eliminación y respaldos de autorizaciones/auditoría.
4. Revisar proveedores, contratos y posibles tratamientos internacionales, incluida la configuración de OpenAI utilizada.
5. Aprobar la excepción de automatización y el alcance del complemento. Revisar las cláusulas sobre comercio y atribución de comunicaciones para no trasladarlas indiscriminadamente a conversaciones de IA.
6. Publicar las versiones aprobadas y verificar sus URLs antes de completar privacyPolicyURL y termsOfServiceURL en el paquete.

México es el país inicial del borrador. España permanece fuera hasta revisar los requisitos aplicables; no se presume que la cobertura del aviso mexicano sea suficiente.
