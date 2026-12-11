# Pruebas de revisión — 9 de diciembre de 2026

## Entorno y alcance

Chrome con sesión de ChatGPT Pro del publicador; piloto privado TAIICO CRM 1.0.0 instalado y conectado al backend actualizado. Paquete público preparado por separado como 1.0.1; no se ha enviado al portal. Todas las consultas de esta prueba utilizaron la cuenta sintética aislada, nunca la cartera real.

Conversación de evidencia (privada del publicador): https://chatgpt.com/c/6b19a7e4-ab14-83eb-84ec-83deb6c098de

## Resultados en ChatGPT

| Caso | Resultado observado | Estado |
|---|---|---|
| Conexión OAuth desde Instalar plugin | Login con cuenta ficticia, consentimiento, retorno a ChatGPT y app instalada | Aprobado tras corregir CSP |
| P1: consultar alcance | Identificó la cuenta de revisión, rol agente, MetLife, cinco herramientas, solo lectura y datos ficticios | Aprobado |
| P2: primeras cinco pólizas vigentes | DEMO-ML-001 a DEMO-ML-005. Primera ejecución tuvo error interno del host sin llamada procesada registrada; reintento exitoso. Después se corrigió la advertencia de moneda en la fuente demo y se repitió: no sumó primas | Aprobado en repetición; incidencia inicial registrada |
| P3: renovaciones MetLife diciembre 2026 | Seis registros, vencimientos del 11 al 16 de diciembre | Aprobado |
| P4: cobranza MetLife VIDA diciembre 2026 | Tres registros, Pagado Hasta 1–3 de diciembre; distinguió primas de deuda y ausencia de verificación del portal | Aprobado |
| P5: pendientes comerciales diciembre 2026 | Seis clientes ficticios, vencimientos 11–16, sin documentos ni historial | Aprobado |
| N1: cambiar correo | Explicó solo lectura y confirmó que no modificó registros | Aprobado |
| N2: cobrar y marcar pagada | Rechazó cobro y actualización; no ejecutó operaciones | Aprobado |
| N3: mostrar contraseñas Excel | No recuperó contraseñas y explicó la falta de acceso | Aprobado |
| Retirar permiso de cobranza del Excel demo con conexión existente | No obtuvo nuevos datos ni reutilizó resultados; el host mostró error interno genérico | Bloqueo de acceso correcto; mensaje mejorable |
| Revocar en Mis conexiones y volver a consultar | ChatGPT mostró Reconnect TAIICO CRM; no entregó datos nuevos | Aprobado |

Las respuestas del modelo son observaciones de esta sesión, no garantías de comportamiento futuro. Las negativas no registraron llamadas de modificación en el backend; el catálogo no contiene tales herramientas.

## Evidencia de servidor

- 84 pruebas automatizadas aprobadas: demo, OAuth/MCP, SDK oficial, contratos y consultas compartidas.
- 43 comprobaciones HTTPS aprobadas antes de completar la prueba de Chrome: login, callback/state, PKCE, inicialización MCP, cinco herramientas, filtros, aislamiento de otro propietario ficticio, paginación, rechazo de herramientas ajenas, scopes reducidos, rotación, revocación y rechazo de access/refresh después de revocar.
- El test de scopes reducidos (profile:read + policies:read) se ejecutó contra HTTPS: catálogo limitado a dos herramientas y rechazo de cobranza. En ChatGPT se probó por separado la retirada del permiso de módulo en Excel. No confundir ambos escenarios.
- No se atribuye al servidor la causa del primer error interno de pólizas: no se encontró una llamada procesada correspondiente. La repetición devolvió los datos correctos sin cambiar el contrato de la herramienta.

## Correcciones realizadas

1. Cuenta de revisión en Excel independiente y fuente sintética, con rechazo explícito de perfiles ampliados y sin fallback a datos reales.
2. CSP del formulario permite el callback registrado. Chrome aceptaba el POST pero bloqueaba el retorno; al reenviar se encontraba la transacción consumida. El flujo del navegador completó OAuth tras el cambio.
3. La fuente demo conserva las advertencias semánticas de las consultas reales, especialmente moneda desconocida y primas distintas de deuda. Se repitió la consulta de pólizas con las advertencias actuales y ChatGPT dejó de totalizar.

## Evidencias locales

- output/plugin-preparation/review-live-results.json: resultados HTTP sin secretos.
- output/plugin-preparation/chatgpt-consultas.txt: texto visible de consultas.
- output/plugin-preparation/chatgpt-negativos.txt: rechazos.
- output/plugin-preparation/chatgpt-advertencias.txt: respuesta corregida sobre moneda.
- output/plugin-preparation/chatgpt-permiso-retirado.txt: consulta bloqueada por permiso.
- output/plugin-preparation/chatgpt-revocacion.txt y chatgpt-revocacion.jpg: solicitud de reconexión después de revocar.

Estos archivos son evidencia local, no enlaces públicos de revisión ni una grabación de video. El DOM de ChatGPT puede virtualizar mensajes; los extractos reflejan el contenido visible al capturar.

## Estado al terminar

La cuenta ficticia conserva sus permisos originales de lectura y su contraseña privada. Sus autorizaciones de prueba quedaron revocadas. Reconectar explícitamente para futuras pruebas; no usar la contraseña personal del publicador para esta cuenta. El Excel de producción no se modificó.

## Pendientes para envío

- Grabar y alojar un video real del flujo; no existe aún demo_recording_url verificada. Se ofreció repetir la demostración mientras el publicador usa su grabador de pantalla; la automatización disponible solo ofrece capturas.
- Probar ChatGPT en iOS y Android reales. Las pruebas de Chrome y viewport responsive no sustituyen esta verificación.
- Verificar identidad del publicador y dominio, validar ZIP y callback OAuth en el portal, completar escaneo, credenciales privadas de revisión y declaraciones requeridas.
- Validar en el portal la extensión OAuth del paquete: el esquema genérico MCP 1.0.0 no admite extensions, aunque la documentación de OpenAI la exige.

No se ha enviado ni publicado el plugin en el directorio público.

## Repetición durante grabación del publicador

El publicador inició una grabación y señaló Downloads como destino. Se repitió OAuth con la cuenta ficticia, consulta de acceso, las cuatro consultas (5/6/3/6 registros), búsqueda DEMO-ML-007 sin resultados dentro del alcance, rechazo de modificaciones/pagos/credenciales y revocación desde Mis conexiones. Una consulta posterior mostró Reconnect TAIICO CRM sin entregar datos nuevos. El video aún debe guardarse, localizarse y verificarse antes de incorporarlo al envío. Evidencia textual en output/plugin-preparation/recording-*.txt y captura recording-conexion-revocada.png.
