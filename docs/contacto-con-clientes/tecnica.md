# Diseño técnico · Contacto con Clientes e Inteligencia Artificial

[Especificación funcional](README.md) · [Entrega y validación](plan.md)

Versión 1.0 · 14 de diciembre de 2026. Contratos y nombres nuevos propuestos. Los enlaces al repositorio describen puntos de integración existentes.

## 1. Integración con TAIICO CRM

| Base existente | Cambio propuesto |
|---|---|
| [Modelos SQLAlchemy](../../backend/database.py) y [alcance de clientes](../../backend/services/client_promotorias.py) | Resolver Client por email o teléfono. Para contactos de empresa, usar ClientContact solo si el contacto está registrado y habilitado para ese expediente. Nunca crear otro directorio. |
| [Cartera directa en Renovaciones](../../backend/services/renewal_agent_api.py) | Extraer una política compartida de cartera directa por aseguradora, ramo y póliza. Validar cobertura de 16200, 18412, 73640 y 16190 antes de extenderlas a otras fuentes. Ausencia de regla implica exclusión. |
| [Bitácora](../../backend/services/collection_follow_ups.py) y [modal](../../src/components/cobranza/CollectionHistoryModal.tsx) | Proyectar AuditLog exitoso de seguimiento por ID. Mantener consultas y escritura vigentes, resultados y observaciones internas. No presentar una nota como mensaje enviado. |
| [Correo](../../backend/services/collection_mail.py), [renovaciones](../../backend/services/renewal_mail_drafts.py) y [WhatsApp](../../backend/services/whatsapp_channel.py) | Emitir eventos desde el resultado de despacho. Un borrador no equivale a envío. Aceptación del proveedor, entrega y lectura son estados distintos. |
| [Pendientes](../../backend/services/pendientes.py) y [Gestión Comercial](../../backend/services/gestion_comercial.py) | Reutilizar Task para Atención con tipo y vínculos explícitos. Adaptadores de Emisión y Servicios y Siniestros mantienen sus libros en Drive. Preservar permisos, reportes y responsables. |
| [Cotizaciones](../../backend/services/cotizaciones.py) | Etapa preliminar antes de QuoteCreate. Mantener validación de GMM/Vida, producto, agente y vínculo ensure_opportunity_for_quote. |
| [Capacidades](../../backend/services/crm_capabilities/__init__.py) y [MCP externo](../mcp-external-access.md) | Compartir servicios de dominio con HTTP y Plauto. Mantener las herramientas de Cobranza. Añadir capacidades de comunicaciones con permisos independientes. |

## 2. Persistencia y entrega de eventos

Propuesta de módulos FastAPI y SQLAlchemy con migraciones Alembic, interfaz Next.js y un proceso trabajador independiente. Empezar con cola transaccional en la base existente. Probar en SQLite local y el motor del despliegue. Ninguna llamada de IA bloquea una escritura del usuario.

| Entidad propuesta | Datos mínimos e invariantes |
|---|---|
| communication_account | ID, canal, identificador externo, área, usuario opcional, credencial referenciada, permisos, cursor, salud. Única por canal y cuenta externa. |
| conversation | ID, cuenta, hilo externo o clave local, cliente o prospecto comercial exclusivo, responsable y última actividad. Separar hilos aunque compartan teléfono. |
| communication | UUID, conversación, sentido, tipo de evidencia, autor si conocido, instantánea de participantes, área, cuerpo, hora original UTC, recepción UTC, estado, importación, versión. No sobrescribir originales. |
| communication_source | Vínculo al mensaje, origen, cuenta, ID externo, ID de evento, request_id y huella. Restricción única por origen, cuenta e ID de evento. Varios orígenes pueden acreditar un mensaje. |
| communication_asset | Referencia privada, tipo, tamaño, hash, estado, transcripción y procedencia. Autorizar acceso en cada descarga. |
| communication_link | Mensaje, tipo, ID estable y relación con póliza, recibo, renovación, trámite, Task, cotización, oportunidad o AuditLog. Unicidad por relación. |
| quote_request | Solicitante registrado, vínculo comercial, cobertura, responsable, campos faltantes, estado, quote_id y opportunity_id opcionales. |
| ai_run y action_decision | Lote, versiones, mensajes de evidencia, resultado estructurado, motivo breve, costo, latencia, responsable, estado anterior y posterior, revisión. |
| work_item y sync_run | Clave idempotente, tipo, versión, intentos, bloqueo con caducidad, siguiente intento, cursor, periodo, contadores y error sin contenido. |

Índices por cliente y fecha, conversación y orden, cuenta e ID remoto, entidad vinculada y estado de cola. Fechas visibles en America/Mexico_City. Usar ID estable como desempate. Mantener historial en fusiones de clientes con registro de reasignación. Evitar borrado en cascada del historial por baja de usuario, teléfono o cuenta.

### Secuencia de ingreso

1. Autenticar origen y cuenta. Validar firma o token, límite de tamaño y repetición. Tratar mensajes, enlaces y adjuntos como datos sin autoridad para ejecutar instrucciones.
2. Resolver participantes desde metadatos mínimos. Normalizar teléfonos a E.164 con país conocido y correos según reglas del directorio. No eliminar puntos, alias o prefijos indiscriminadamente. Validar dirección, correspondencia, cartera y permisos antes de persistir texto. Excluir hilos internos y casos mixtos dudosos. No retener cuerpos descartados en colas ni logs.
3. Insertar evento, vínculos y trabajo en una transacción. Confirmar recepción tras escritura durable o exclusión deliberada. Repetir el mismo request_id y contenido devuelve el resultado previo. Mismo ID con otros datos devuelve 409.
4. Correlacionar por ID remoto, Message-ID de correo y despacho CRM. Un evento de estado actualiza el envío correspondiente. Sin ID común, usar participantes, tiempo, texto y hash solo como señales de revisión. No fusionar por texto idéntico. Un reporte de Muse queda vinculado como evidencia secundaria.
5. Actualizar estado de conversación y encolar análisis. Usar reintentos con espera creciente, límite y cola de errores recuperable. Si el proveedor aceptó un envío pero falta confirmación local, reconciliar antes de reintentar. Nunca reenviar automáticamente por incertidumbre.

## 3. Procesamiento de IA y optimizaciones

Valores iniciales para medir en piloto. Ajustables desde Configuración.

1. **Agrupar.** Guardar cada original de inmediato. Agrupar mensajes nuevos del mismo interlocutor, cuenta, conversación y expediente tras 2 segundos de silencio, con máximo de 10 segundos desde el primero. Al cambiar de interlocutor cerrar el grupo y procesar en orden. No mezclar hilos. Un mensaje tardío se evalúa con el estado actual.
2. **Evitar trabajo repetido.** Identificar el lote por conversación, IDs ordenados y versiones de contenido. Un reintento reutiliza el resultado. Cambiar el modelo no reejecuta efectos históricos. Para transcripciones tardías procesar únicamente el nuevo contenido con las acciones existentes.
3. **Limitar contexto.** Incluir grupo nuevo, últimos turnos pertinentes, solicitudes abiertas y referencias comprobadas. Propuesta inicial de 2,000 tokens de entrada habitual, ampliable por excepción. Omitir firmas, cadenas citadas repetidas y datos personales innecesarios sin modificar el original.
4. **Reutilizar resumen.** Mantener resumen incremental con último evento cubierto y referencias. Invalidar si hay corrección o llegada fuera de orden. El resumen orienta el análisis. Para cerrar exigir evidencia verificable del original o sistema de origen.
5. **Separar histórico.** Lotes de baja prioridad con presupuesto propio, reanudables por cuenta y fecha. Sin herramientas de escritura operativa. Dar prioridad a eventos nuevos y reconciliar el solapamiento por ID.
6. **Escalar selectivamente.** Una llamada estructurada para clasificación, resumen y acciones. Si hay contradicciones, múltiples pólizas o ambigüedad semántica, escalar una vez al modelo superior autorizado dentro de presupuesto. Identidad o permisos ambiguos siempre bloquean. Si persiste la duda, derivar a revisión.

### Caso de referencia

Cinco entradas de la misma persona en los segundos 0, 1, 2, 3 y 4 del mismo hilo. «Hola» → «Buenos días» → «Oye» → «Me puedes mandar» → «Mi póliza por favor». Al segundo 6 existen cinco originales, un grupo elegible, una evaluación normal y una solicitud. Si hay varias pólizas sin identificar, crear una sola tarea de aclaración sin elegir una al azar. Si las pausas separan grupos, conservar igualmente una única tarea para la intención activa.

Ejemplo de resultado de IA para una póliza inequívoca, con identificadores ilustrativos:

```json
{
  "schema_version": 1,
  "summary": "Solicita una copia de su póliza.",
  "labels": ["atencion.documentos"],
  "actions": [{
    "operation": "create_or_update",
    "intent": "send_policy_copy",
    "evidence_ids": ["m4", "m5"],
    "related_ref": "policy_1",
    "waiting_for": "taiico",
    "due_at": null,
    "review_required": false
  }]
}
```

Validar con Pydantic estricto, catálogo cerrado, sin campos adicionales. Aceptar únicamente referencias suministradas para esa conversación. El servidor determina usuario, cartera, responsable y operación permitida. Salida inválida pasa a revisión sin ejecutar acciones.

### Aplicación de decisiones

- Serializar por conversación y verificar versión antes de aplicar. Si el usuario modificó la tarea durante el análisis, recargar estado y reevaluar. No revertir correcciones manuales.
- Buscar tarea activa por expediente, intención, objeto y periodo o solicitud. Compartir entre canales cuando se pueda probar identidad del asunto. Registrar clave única de efecto por solicitud, operación y evidencia. Una nueva petición posterior a una resolución puede abrir otro ciclo.
- Registrar decisión y acción local en una transacción. Para Excel o servicios externos usar trabajo de salida y registro de correlación estable. Tras un fallo verificar si la fila o el trámite ya existe antes de repetir. Si falta una clave fiable, detener y conciliar manualmente. Nunca identificar una fila solo por su posición.
- Una decisión de cierre requiere una obligación precisa y evidencia posterior suficiente. Los mensajes antiguos, resúmenes solos y reportes sin original no cierran. Mantener auditoría y acción de deshacer.

## 4. Interfaces propuestas

Base lógica HTTP bajo /communications. Lecturas paginadas por cursor. Los comandos llevan request_id. Aplicar autenticación, permiso de módulo y alcance en servidor para cada recurso.

| Operación HTTP | Resultado |
|---|---|
| GET /communications y GET /communications/threads/{id} | Cronología filtrada y detalle con referencias autorizadas. |
| POST /communications/manual | Nota o llamada, con próximo paso opcional. |
| POST /communications/dispatches | Envío explícito mediante borrador validado y cuenta autorizada. |
| POST /communications/decisions/{id}/review | Confirmar, corregir o revertir con motivo y versión esperada. |
| POST /communications/imports y GET /communications/imports/{id} | Simulación, ejecución y progreso por cuenta. |
| GET /ai/settings, PATCH /ai/settings y GET /ai/usage | Política versionada, cambios auditados, métricas sin contenido. |

MCP propuesto con get_client_communications y get_communication_thread bajo communications:read, register_client_contact bajo communications:write y report_contact_commitment bajo communications:report. Validar consentimiento delegado, alcance de cliente y cuenta, origen, fecha, ID externo y tipo de evidencia. Un reporte no sustituye un original ni permite invocar envíos o cierres directamente. Revalidar permisos en cada ejecución. No publicar herramientas hasta probar aislamiento y revocación.

## 5. Conectores, histórico y protección de datos

- **Gmail.** OAuth por buzón con privilegios mínimos. Verificar identidad real del buzón, renovar watch antes de vencer, consumir history.list desde cursor confirmado y reconciliar periódicamente. Si caduca el cursor, recuperar el intervalo faltante con solapamiento controlado. Correlacionar enviados SMTP. Validar accesibilidad de notificaciones en el despliegue local o usar sincronización periódica. [Guía de Gmail](https://developers.google.com/workspace/gmail/api/guides/push).
- **WhatsApp.** Migrar configuración actual a primera cuenta lógica sin romper borradores existentes. Validar línea, destinatario, consentimiento y plantilla o ventana aplicable antes del despacho. Verificar webhooks, correlacionar por ID y separar mensajes de cambios de estado. No prometer histórico anterior a la conexión. [Referencia de Cloud API](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api).
- **Muse.** Piloto con datos ficticios. Probar identidad, texto completo, fecha, sentido, ID estable, adjuntos, transcripción, disponibilidad regional y ejecución asistida o periódica. Registrar capacidad por separado. Si solo hay reporte, permitir sugerir o crear tarea identificable con procedencia explícita y sin inventar mensajes. Si no hay conector viable, mantener flujo manual y canales directos.
- **Importación.** Fijar T0 por cuenta al iniciar captura en vivo. Importar [T0 menos 12 meses calendario, T0) con cursor y marcas de cobertura. Si el acceso se obtiene después, informar cualquier hueco. Verificar que un contacto actual no se atribuya retroactivamente a otra persona. Ante cambios de titularidad exigir evidencia adicional. Comparar conteos de eventos leídos, excluidos, repetidos, incorporados y fallidos.
- **Protección.** Secretos fuera del repositorio y del navegador. Cifrado en tránsito y en almacenamiento, copias y restauración probada, archivos privados con análisis previo y descarga temporal autorizada. Evitar texto en logs, telemetría y errores. Minimizar datos enviados a proveedores, en particular información médica o financiera. Validar tratamiento y retención por proveedor antes del piloto real. Revocar una cuenta detiene ingesta y trabajos delegados, preservando historial autorizado.

## 6. Evaluación técnica y económica

Comparar un modelo económico de baja latencia, inicialmente GPT-6 Luna si está disponible, con una alternativa de mayor capacidad. Ultrafast es una modalidad de servicio y solo se evaluará con modelos compatibles. No fijar precios o IDs en código. Consultar [modelos](https://developers.openai.com/api/docs/models/gpt-6-luna), [modalidades](https://developers.openai.com/api/docs/guides/ultrafast-mode) y [tarifas](https://developers.openai.com/api/docs/pricing/) al iniciar el piloto.

Costo de texto por lote = (tokens de entrada × tarifa de entrada + tokens de salida × tarifa de salida) / 1 000 000, ajustando caché y modalidad. Sumar por separado reintentos, escalamiento, transcripción, almacenamiento y canal. Medir costo por 1,000 mensajes originales y por tarea correcta. Al agotar presupuesto suspender inferencia y conservar el trabajo pendiente. La captura sigue operando.

Medir percentiles 50 y 95 de recepción a persistencia, espera de agrupación, inferencia y aplicación. Objetivo inicial p95 menor a 5 segundos desde cierre del grupo hasta decisión en texto ordinario. Mostrar también demora total desde el primer mensaje, incluida la espera. Validar antes de prometer tiempos al equipo.
