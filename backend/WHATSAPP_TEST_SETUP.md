# WhatsApp renewal test setup

This integration is test-only. It refuses to send unless `WHATSAPP_TEST_MODE=true`
and the configured recipient is present in `WHATSAPP_TEST_ALLOWLIST`.

## Meta template

Create and approve a Utility template in WhatsApp Manager:

- Name: `renewal_ready_test`
- Language: Spanish (Mexico), `es_MX`
- Body:

```text
Hola, {{1}}. Ya está disponible la renovación de tu póliza MetLife GMM {{2}} para el periodo {{3}}–{{4}}. Tu agente {{5}} dará seguimiento contigo. Por seguridad, no compartimos documentos sensibles directamente sin validación.
```

Parameter order:

1. Client name
2. Policy number
3. Period start year
4. Period end year
5. Responsible agent name

## Local configuration

Copy the WhatsApp values shown by Meta into `backend/.env`. Never commit tokens.

```dotenv
WHATSAPP_TEST_MODE=true
WHATSAPP_TEST_RECIPIENTS=<comma-separated E.164 test numbers, digits only>
WHATSAPP_TEST_ALLOWLIST=<the same comma-separated test numbers>
WHATSAPP_ACCESS_TOKEN=<temporary or system-user token>
WHATSAPP_PHONE_NUMBER_ID=<Meta phone-number ID>
WHATSAPP_BUSINESS_ACCOUNT_ID=<Meta WABA ID>
WHATSAPP_API_VERSION=<version from Meta's generated API example>
WHATSAPP_RENEWAL_TEMPLATE_NAME=renewal_ready_test
```

Use `POST /whatsapp/renewal/preview` before every test send. The real send endpoint
is `POST /whatsapp/renewal/send-test`. Both accept:

```json
{
  "client_name": "Cliente Prueba",
  "policy_number": "1330274",
  "period_start": 2026,
  "period_end": 2027,
  "agent_name": "Agente Taiico"
}
```

Every send attempt is recorded in `agent_actions`. The access token and full Meta
response are never stored there.

When using Meta's test phone number, every recipient must also be added and verified
in Meta's test-recipient list. A production WhatsApp Business phone number does not
use that test-recipient list, but customer opt-in and approved templates are still
required.

## Canal compartido de Taiico y cobranza (2026-12-09)

La integración de renovaciones descrita arriba sigue siendo solo de pruebas.
El nuevo canal compartido está en `services/whatsapp_channel.py` y su primer
adaptador está en `services/collection_whatsapp.py`. No necesita otro número por
módulo. Cada futuro adaptador debe validar sus propios permisos y registros antes
de preparar o enviar un borrador; el canal guarda el usuario, módulo y contexto.

Estado actual: número de Taiico pendiente de adquirir/vincular. El canal está
apagado por defecto y no se han enviado mensajes reales para validar esta función.
La bitácora permite preparar una vista previa aun sin configuración, pero bloquea
el envío tanto en la interfaz como en el servidor.

### Activación cuando exista el nuevo número

1. Activar la línea y confirmar que se conserva su titularidad y el acceso a SMS
   o llamadas. Revisar con el operador las condiciones de permanencia, pagos y
   recuperación del número; un plan barato no implica permanencia incondicional.
2. Revisar el portafolio empresarial de Taiico en Meta y sus administradores.
   Registrar/vincular el número a WhatsApp Business Platform (Cloud API). Antes
   de registrarlo también en la app móvil, revisar el flujo vigente de coexistencia
   o migración para esa cuenta.
3. Completar la verificación del número y los requisitos que Meta muestre para
   esa cuenta. Configurar la facturación de la plataforma cuando corresponda.
   El costo del plan del operador es independiente de los cargos de la API.
4. Configurar en el servidor el token de acceso con los permisos adecuados,
   `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, la versión vigente
   `WHATSAPP_API_VERSION` y `WHATSAPP_SENDER_NUMBER` en formato internacional con +.
   No guardar tokens en el repositorio ni enviarlos por chat.
5. Crear la plantilla `taiico_aviso_cancelacion`, idioma `es_MX`, y solicitar su
   revisión por Meta. El contenido y orden de variables deben coincidir exactamente
   con el bloque de abajo. Confirmar su aprobación antes de establecer
   `WHATSAPP_CANCELLATION_TEMPLATE_APPROVED=true`.
6. Activar primero `WHATSAPP_SEND_ENABLED=true`, `WHATSAPP_TEST_MODE=true` y una
   lista de números internos en `WHATSAPP_TEST_ALLOWLIST`. Probar con autorización
   explícita: una preparación no envía, y un envío aceptado debe crear una sola
   entrada en la bitácora con usuario, fecha UTC, destinatario e ID de Meta.
7. Antes de ampliar a producción, definir y conectar la recepción de respuestas
   y webhooks firmados de estados (enviado/entregado/leído/fallido), probarlos y
   establecer la atención de respuestas y bajas. Esto aún NO está implementado en
   este cambio. Hoy se guarda únicamente `accepted`, nunca entrega o lectura.
8. Comprobar el consentimiento de destinatarios y el flujo de bajas; después
   desactivar el modo de pruebas deliberadamente. Incorporar cada módulo con su
   propia plantilla y autorización, sin duplicar credenciales o el número.

### Plantilla de cobranza

```text
Hola, {{1}}. Tu póliza {{2}} de {{3}} está en riesgo de cancelación por falta de pago. Por favor regulariza tu pago o comparte tu comprobante si ya pagaste. Responde a este mensaje si necesitas apoyo. Taiico Life Advisors.
```

Variables: 1 nombre del cliente, 2 número de póliza, 3 aseguradora. No se agrega
una fecha de cancelación ni un importe que no estén confirmados. La vista previa
es fija para que coincida con la plantilla que se configure en Meta.

### API y persistencia

- `GET /cobranza/whatsapp/status`: estado de configuración sin secretos.
- `POST /cobranza/cancellation-whatsapp`: contexto aseguradora/ramo/póliza;
  devuelve borrador y estado. Requiere permiso de operación y acceso a la póliza.
- `POST /cobranza/cancellation-whatsapp/{id}/send`: `to` internacional con + y
  `consent: true`; no acepta un autor proporcionado por el navegador.
- `.runtime/whatsapp-outbox`: borradores y comprobantes persistentes con permisos
  restringidos. Conservarlos junto con los respaldos de la base de datos para no
  perder la protección contra duplicados.
- El identificador de mensaje de Meta debe existir antes de registrar aceptación.
  Un rechazo conocido permite corregir/reintentar; una respuesta ambigua bloquea
  otro intento con el mismo borrador. No crear un nuevo borrador para saltar este
  bloqueo sin revisar primero el resultado del proveedor.
- Si Meta aceptó y falla el guardado en la base, reintentar el mismo borrador
  recupera el registro del comprobante sin enviar otra vez.
- No hay cola de envíos automáticos ni reintentos automáticos. Los avisos requieren
  una acción explícita desde la bitácora; la casilla de consentimiento deja
  constancia de la confirmación del administrativo para ese envío, no constituye
  un registro centralizado de consentimientos ni de bajas.

Referencias oficiales revisadas el 2026-12-09:
- [Plantillas y respuesta de mensajes, colección oficial de Meta](https://www.postman.com/meta/whatsapp-business-platform/request/q2k7j58/send-sample-text-message)
- [Precios de WhatsApp Business Platform](https://business.whatsapp.com/products/platform-pricing)
