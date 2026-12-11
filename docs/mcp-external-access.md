# MCP externo de TAIICO: autorización, consultas y bitácora de cobranza

Implementación local, 6 de diciembre de 2026. Deshabilitada por defecto; no se han
creado credenciales reales, registrado aplicaciones reales ni desplegado el servidor.
La autenticación existente del CRM y su Excel permanecen sin cambios.

## Capacidades expuestas

Solo `get_my_access`, `list_policies`, `list_renewals`, `list_receivables` y
`list_pending_items`. Cada herramienta exige simultáneamente el permiso CRM actual
y el scope delegado. El usuario también conserva su alcance por registro, agente,
promotoría y aseguradora según el servicio de origen.

| Scope | Permiso CRM |
|---|---|
| `profile:read` | Perfil vigente |
| `policies:read` | Pólizas lectura |
| `renewals:read` | Renovaciones lectura |
| `receivables:read` | Cobranza lectura y consulta de bitácora |
| `receivables:write` | Cobranza lectura y operación; añadir seguimientos |
| `pending:read` | Pendientes lectura |

El catálogo del servidor es una lista explícita independiente del catálogo interno:
Solo se habilita la escritura explícita de seguimientos de cobranza con el nuevo scope.
Ni un token manipulado ni una llamada directa habilitan otros cambios, propuestas de
contactos, confirmaciones, búsqueda de clientes o documentos. Plauto mantiene sus capacidades
internas existentes. Los límites de fuentes de las consultas están descritos en
[Consultas compartidas](mcp-queries-v1.md), incluida cobranza canónica MetLife únicamente.

## Flujo para una persona sin sesión del CRM

1. Agrega la URL pública del MCP a una aplicación compatible y registrada.
2. El cliente descubre metadatos OAuth y abre la pantalla de TAIICO.
3. La persona introduce allí el usuario y contraseña del Excel y selecciona los
   permisos solicitados. La contraseña no llega a la aplicación de IA.
4. El servidor valida el Excel y los permisos, y devuelve un código de 120 segundos
   a la URL registrada, conservando el `state` del cliente.
5. El cliente intercambia el código con su verificador PKCE S256 por un token de
   acceso de hasta 10 minutos y uno de renovación. La autorización dura 30 días.
6. Cada renovación rota el refresh token; reutilizar un código o refresh consumido
   revoca la autorización completa después de verificar los datos del cliente/PKCE.
7. La persona puede revisar y revocar conexiones en `/api/external/connections`.
   Plauto muestra un enlace «Mis conexiones de IA» cuando MCP está habilitado.

Las pantallas de autorización y gestión usan formularios del servidor, cookies
HttpOnly/Secure/SameSite=Lax, comprobación de Origin, tokens antifalsificación,
protección contra iframes, no-store y no-referrer. Gestión requiere autenticarse de
nuevo contra Excel; su sesión dura 10 minutos. No se reutiliza una cookie del CRM
para autorizar llamadas MCP.

## Frescura, permisos y revocación

El lector externo del Excel es independiente del fallback offline del CRM. Mantiene
una caché de **30 segundos como máximo**. Al vencerla debe leer Drive: si no puede,
responde 503 y no prolonga el acceso con snapshots viejos. Los permisos se aplican en
cada llamada. Eliminar al usuario, retirar permisos o cambiar contraseña surte efecto
externo al renovar esa caché, como máximo 30 segundos después de una lectura válida.

Cada autorización guarda una huella HMAC de la credencial (no la contraseña). Un
cambio de contraseña o de `MCP_AUTH_SECRET` invalida autorizaciones anteriores.

Revocar desde la pantalla o `/revoke` persiste en SQLite y se verifica en cada
solicitud, sin caché de revocación. También se comprueba al terminar una consulta:
si la conexión fue revocada o sus scopes cambiaron, se descarta su resultado.
Una revocación no borra información que el cliente ya recibió. Desactivar
`MCP_ENABLED` bloquea temporalmente todo acceso; reactivarlo conserva las
conexiones no revocadas. Rotar el secreto obliga a autorizar de nuevo.

## Transporte y compatibilidad

Streamable HTTP, respuestas JSON, sin sesiones de transporte ni SSE persistente.
Negocia `2025-11-25` y `2025-06-18`. Implementa initialize, ping, tools/list,
tools/call y notificaciones initialized/cancelled (aceptadas sin ejecución adicional).
GET/DELETE del endpoint MCP autenticado devuelven 405. No hay recursos, prompts,
tareas asíncronas ni registro dinámico de clientes en este MVP.

Se validó transporte y flujo OAuth completo (discovery → PKCE → consentimiento →
token → llamada) con el SDK oficial Python MCP 1.30.0 y un transporte HTTP ASGI de
prueba. Esto no sustituye el piloto con la aplicación final y el proxy de producción.

Clientes OAuth públicos, **prerregistrados**, con token_endpoint_auth_method `none`.
Una aplicación que exija exclusivamente registro dinámico o un client secret requiere
un adaptador posterior; no debe prometerse compatibilidad universal. No se descarga
metadata de clientes ni se aceptan redirect URIs suministradas arbitrariamente.

Referencias del protocolo implementado:
[Autorización MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization),
[Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports),
[Herramientas MCP](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

## Configuración de despliegue

Variables en `backend/.env.example`. Establecer en el entorno privado del backend:

```dotenv
MCP_ENABLED=true
MCP_PUBLIC_BASE_URL=https://DOMINIO-DEL-CRM/api/external
MCP_AUTH_SECRET=SECRETO-ALEATORIO-PRIVADO-DE-AL-MENOS-32-BYTES
MCP_AUTH_STORE_PATH=/RUTA-PRIVADA-PERSISTENTE/mcp-access.sqlite3
MCP_CLIENTS_JSON={"CLIENT_ID":{"name":"Nombre de la aplicación","redirect_uris":["https://RETORNO-EXACTO-DEL-CLIENTE/callback"]}}
MCP_ALLOWED_ORIGINS=
MCP_ALLOW_LOCAL_HTTP=false
```

Los valores en mayúsculas son marcadores, no una configuración utilizable.
Generar un secreto exclusivo con `python -c "import secrets; print(secrets.token_urlsafe(48))"`
y guardarlo únicamente en el gestor de secretos/entorno privado. Nunca incluirlo en
commits, chats, documentos públicos ni la configuración del cliente MCP.

La URL pública incluye `/api/external` porque Next.js reenvía `/api/*` al backend.
También se agregó un rewrite de `/.well-known/*` al backend para discovery:

- MCP: `https://DOMINIO/api/external/mcp`
- Autorizar: `https://DOMINIO/api/external/authorize`
- Token: `https://DOMINIO/api/external/token`
- Revocar token: `https://DOMINIO/api/external/revoke`
- Gestión humana: `https://DOMINIO/api/external/connections`
- Metadata del recurso: `https://DOMINIO/.well-known/oauth-protected-resource/api/external/mcp`
- Metadata del emisor: `https://DOMINIO/.well-known/oauth-authorization-server/api/external`

Si se publica el backend directamente, usar `/external` en vez de `/api/external`.
No confiar en Host o X-Forwarded-Host para construir URLs OAuth: se usa exclusivamente
la URL configurada. El reverse proxy debe conservar Authorization, Origin, Accept,
Content-Type, MCP-Protocol-Version, WWW-Authenticate y Set-Cookie; no cachear estas rutas.
Mantener FastAPI en loopback detrás del proxy confiable. El limitador IP reutiliza
la política actual de confianza en cabeceras del proxy local.

Para clientes que se ejecutan en un navegador, registrar el Origin exacto en
`MCP_ALLOWED_ORIGINS` y `CORS_ALLOWED_ORIGINS`; el middleware permite el header MCP
y expone WWW-Authenticate. No usar `*`. Los formularios solo aceptan el Origin propio.
HTTP solo se admite para localhost/loopback, con opt-in y fuera de producción.

### Persistencia y operación

El almacén de autorizaciones es un SQLite separado del CRM, creado al habilitar y
usar MCP, con modo 0600. No requiere migración de las tablas del CRM ni escrituras al
Excel. Mantenerlo fuera del repositorio y de directorios públicos, con copias privadas.
Contiene usuarios, permisos, clientes, hashes de tokens y eventos de auditoría.
No contiene contraseñas, tokens de acceso/refresh en claro, resultados ni argumentos
de consultas. Los tokens CSRF de las sesiones de gestión son datos internos del almacén.

Varios workers **en un solo host** comparten el mismo archivo; las transacciones
BEGIN IMMEDIATE serializan consumo de códigos, rotación, cuotas y revocación.
No usar SQLite sobre una unidad de red ni desplegar múltiples hosts con archivos
independientes: para esa topología hace falta mover este almacén a una base compartida.
El secreto debe ser idéntico en todos los workers. Las claves de cursores MCP se
calculan a partir de ese secreto y sobreviven reinicios/cambios de worker; los cursores
internos de Plauto conservan su comportamiento anterior.

Cuotas persistentes: 120 solicitudes/minuto/IP; login 20 intentos/15 minutos/IP y
10/15 minutos/usuario (incluyen éxitos); MCP 60 solicitudes/minuto/conexión.
Máximo 4 consultas concurrentes por worker y cuerpos limitados a 32 KiB.
La fuente aún puede cargar datasets completos antes de paginarlos: medir tiempos
con las carteras reales antes de abrir el piloto. Estos límites no sustituyen
límites de conexión y tiempo del reverse proxy.

Los eventos `authorize`, `token_issue`, `token_replay`, `revoke`, `user_revoke` y
`tool:<nombre>` guardan actor, cliente, conexión, hora y resultado. La auditoría
general del CRM excluye `/external/*` para no capturar cuerpos OAuth. El almacén
limpia secretos vencidos hace más de 31 días y contadores vencidos; no elimina
automáticamente autorizaciones ni auditoría. Definir su retención operativa antes
de un uso extendido. No registrar cuerpos ni cabeceras Authorization en el proxy.

## Pruebas reproducibles

```sh
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_external_mcp.py backend/tests/test_crm_queries.py backend/tests/test_crm_capabilities.py backend/tests/test_plauto.py backend/tests/test_auth.py -q
```

`test_external_mcp_sdk.py` es opcional y se omite si no está instalado `mcp`.
Para repetir la prueba con el SDK sin cambiar dependencias del backend:

```sh
.venv/bin/python -m pip install --target /tmp/taiico-mcp-sdk-check 'mcp==1.30.0'
PYTHONPATH=/tmp/taiico-mcp-sdk-check:backend .venv/bin/python -m pytest backend/tests/test_external_mcp_sdk.py -q
```

Las pruebas usan un Excel sintético y almacenes temporales; no necesitan credenciales
reales ni conexiones a Drive. Cubren consumo concurrente de códigos, PKCE, audience,
redirects exactos, CSRF, scopes, caché caducada, contraseña cambiada, usuario eliminado,
rotación, revocación, límite de intentos, transporte y separación de solo lectura.

## Piloto ChatGPT: activación del 6 de diciembre de 2026

Servidor activo: `https://taiico-crm.com/api/external/mcp`.
Cliente OAuth público prerregistrado: `taiico-chatgpt-pilot`; sin client secret,
con Authorization Code + PKCE S256. Callback autorizado exacto:
`https://chatgpt.com/connector_platform_oauth_redirect`.
El servidor anuncia RFC 9207 y agrega `iss` a las respuestas de autorización.
Si ChatGPT muestra otro callback, registrar esa URI exacta antes de continuar;
no usar comodines ni desactivar la validación.

Configuración privada en `backend/.env`, respaldada en
`.runtime/mcp/activation-backup/backend.env`. La configuración del piloto está en
`.runtime/mcp/deployment.json` y el almacén persistente en
`.runtime/mcp/access.sqlite3`; estos archivos no deben compartirse ni versionarse.
Backend launchd: `com.taiico.crm.backend` en 7777. Frontend:
`com.taiico.crm.frontend` en 3000, usando `NEXT_DIST_DIR=.next-mcp-pilot-20261206`
en el plist instalado. Cloudflare publica el dominio. Para próximos despliegues,
construir la versión seleccionada antes de cambiar NEXT_DIST_DIR y reiniciar.
El plist anterior del frontend está en `.runtime/mcp/activation-backup/`.

Verificado públicamente: discovery OAuth 200, MCP sin token 401,
conexiones 200, login 200 y páginas privadas redirigidas a login.
Directorio canónico de usuarios Excel accesible. Build de Next exitoso;
27 pruebas de MCP y 2 pruebas con SDK oficial pasaron durante la activación.

### Conexión y prueba pendiente con la cuenta del usuario

1. En ChatGPT web, Plugins → + → Add custom MCP server (o Apps → Create
   en la interfaz anterior), según los permisos de la cuenta.
2. Nombre: TAIICO CRM. Endpoint: el servidor indicado arriba. OAuth con cliente
   existente `taiico-chatgpt-pilot`, sin secreto. Confirmar el callback mostrado.
3. Autenticarse exclusivamente en la página de TAIICO con el usuario y contraseña
   del Excel. Autorizar primero solo `profile:read`.
4. Pedir que ejecute `get_my_access` y muestre los permisos disponibles.
5. En `https://taiico-crm.com/api/external/connections`, iniciar sesión y revocar
   ChatGPT · TAIICO piloto. Solicitar una nueva ejecución de `get_my_access`:
   debe rechazar el acceso o pedir reconexión, sin devolver una consulta nueva.
   Una respuesta anterior conservada en el chat no constituye otra consulta.
6. Verificar el registro de revocación y después habilitar los scopes de lectura
   que requiera el piloto mediante una nueva autorización explícita.

La conexión de ChatGPT y la revocación con credenciales reales están pendientes;
las pruebas automatizadas no sustituyen esa validación final.

Guía oficial: https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt

## Corrección del formulario del 9 de diciembre de 2026

Los formularios HTML usan Referrer-Policy: same-origin para que un POST nativo
conserve Origin. Con no-referrer, Chrome enviaba Origin: null y el guard rechazaba
el login antes de comprobar credenciales. Las redirecciones y respuestas JSON
conservan no-referrer. No se aceptan orígenes nulos o ajenos.

Se añadieron logo y estilos responsive; prueba visual a 390 px sin desbordamiento.
El flujo de ChatGPT móvil en un teléfono real aún debe validarse. Preparación del
directorio y estado detallado: [preparacion.md](openai-plugin/preparacion.md).

## Formularios simultáneos

Cada formulario nuevo utiliza una cookie propia derivada del identificador de transacción. Abrir otra autorización o Mis conexiones ya no invalida el primer formulario. Se mantiene un límite de diez minutos, consumo único y vínculo al navegador. Se verificó públicamente el flujo de cancelación de dos autorizaciones abiertas antes de una tercera pantalla de gestión: ambas respondieron 303 access_denied. No se usaron credenciales reales ni se concedió acceso durante esta comprobación.


## Seguimiento de cobranza por MCP (9 de diciembre de 2026)

El servidor 0.2.0 incorpora dos herramientas que utilizan la misma bitácora que la
pantalla de Cobranza. No representan envíos de correo/WhatsApp ni cambios de pago.

- `get_receivable_follow_ups`: insurer, branch, policy_number. Scope
  `receivables:read`; consulta el historial, fechas y responsables.
- `add_receivable_follow_up`: los mismos campos más request_id (UUID), channel,
  outcome y comment. Scope `receivables:write` y permiso CRM de operación en
  cobranza. Añade una nota, conserva todo el historial y devuelve `saved`, `entry`,
  `request_id` y `notice`. El usuario y la fecha provienen del servidor.

`insurer`: METLIFE, SURA o AARCO_AXA. METLIFE requiere VIDA o GMM; las otras
aseguradoras requieren GENERAL. Se preservan ceros iniciales de policy_number.
`channel`: Correo electrónico, WhatsApp, Llamada u Otro. `outcome`: Contacto
realizado, Sin respuesta, Aviso de cancelación, Promesa de pago o Nota interna.
`comment` admite de 1 a 5000 caracteres, después de quitar espacios exteriores.

Ejemplo de llamada solicitada por una persona:

```json
{
  "name": "add_receivable_follow_up",
  "arguments": {
    "insurer": "METLIFE",
    "branch": "VIDA",
    "policy_number": "000123",
    "request_id": "1e6c83fc-86af-4bce-961e-881b62f65c04",
    "channel": "WhatsApp",
    "outcome": "Sin respuesta",
    "comment": "Se contactó al cliente por WhatsApp; pendiente de respuesta."
  }
}
```

El modelo solo debe ejecutar esta herramienta cuando la persona solicite registrar
el seguimiento y haya identificado la póliza y aseguradora/ramo. Si existe
ambigüedad, resolverla antes de escribir. No inventar un contacto o pago ni afirmar
que la herramienta envió un mensaje. Los UUID del ejemplo no son reutilizables
para nuevas gestiones: generar uno nuevo por intención y conservarlo para reintentos.

Los reintentos idénticos devuelven el mismo registro sin duplicarlo. El mismo UUID
con contenido distinto produce conflicto. Se vuelve a comprobar el alcance de la
póliza incluso al recuperar un resultado anterior. Auditoría conserva procedencia
`mcp`, UUID, autor y fecha. La cuenta aislada de demostración continúa sin escritura.

Las conexiones anteriores no ganan permisos: hay que volver a autorizar la conexión
solicitando `receivables:write`. Renovar un token no puede ampliar sus scopes. Si el
cliente mantiene el catálogo en caché, actualizar o reconectar la integración. La
anotación `readOnlyHint` de la herramienta de escritura es false, `destructiveHint`
es false y `idempotentHint` es true por el UUID obligatorio.

La preparación pública de plugin de `integrations/openai-plugin/build_draft.py`
corresponde a la versión anterior de solo lectura. Antes de publicar otra versión,
actualizar su descripción, casos y evaluación; este cambio de servidor no publica
ni reconfigura automáticamente el paquete instalado en ChatGPT.
