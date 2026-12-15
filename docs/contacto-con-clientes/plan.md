# Plan de implementación y aceptación

[Especificación funcional](README.md) · [Diseño técnico](tecnica.md)

Versión 1.0 · 14 de diciembre de 2026. Secuencia por dependencias, sin fechas comprometidas. Cada etapa se libera mediante interruptores por función y cuenta. Operaciones valida los casos y Desarrollo conserva evidencia de pruebas sin contenido personal.

## Etapas

| Etapa | Trabajo y dependencias | Condición para avanzar |
|---|---|---|
| 0 · Preparación | Mapear cartera directa por aseguradora, usuarios, buzones, cuentas y responsables. Muestrear duplicados y contactos compartidos. Definir prospecto identificable. Preparar datos sintéticos y prueba de restauración. Iniciar en paralelo validación de Muse y alta de línea general. | Matriz de cartera y accesos verificada. Desconocidos y agentes excluidos. Los conectores pendientes no bloquean el núcleo. |
| 1 · Historial | Migraciones aditivas, política de acceso, referencias, cola, cronología, expediente, llamadas y búsquedas. Proyectar Bitácora sin modificar AuditLog. Instrumentar envíos internos de Cobranza y Renovaciones. | Un administrativo reconstruye la conversación desde Clientes y Cobranza. Conteos conciliados, sin duplicar envíos o perder notas. Primera versión utilizable sin IA. |
| 2 · Inteligencia Artificial | Configuración, presupuesto, métricas, clasificación, resumen, agrupación y evaluación de modelos. Primero en observación, con decisiones simuladas. Depende de 1 para eventos reales. | Comparativa de precisión, costo y tiempos. Aislamiento validado. Pruebas de agrupación, fallos y límites superadas. |
| 3 · Acciones operativas | Atención a Clientes en Pendientes, adaptadores de trámites, Cotizaciones preliminares, Gestión Comercial y vínculos. Activar primero creación, después actualización y finalmente cierre por tipo de acción. | Cada intención llega a un solo destino. Reintentos seguros. Operaciones puede revisar y revertir. Cierres habilitados únicamente para categorías validadas. |
| 4 · Gmail | Piloto de un buzón corporativo. Autorizar lectura, enlazar enviados y recibidos, comprobar SMTP, reconciliar cortes y ampliar por cuenta. Requiere 1. Puede probarse en paralelo con 2 y 3. | Envío desde CRM y copia en Gmail aparecen una vez. Recuperación tras interrupción sin pérdida ni correo ajeno. |
| 5 · WhatsApp general | Configurar línea y webhooks, receptor, estados, adjuntos y transcripción. Incorporar toma de responsabilidad compartida. Requiere 1 y línea habilitada. | Intercambio bidireccional verificado con cuenta de prueba. Se identifica al emisor del CRM sin atribuir autoría incierta. |
| 6 · MCP y Muse | Integrar capacidades con Plauto, probar permisos delegados y validar Muse por separado para originales y reportes. Requiere 1 y para acciones automáticas 3. | Publicar solo capacidades demostradas. Documentar cobertura y limitaciones por cuenta. Si Muse no permite acceso, cerrar el piloto con alcance reducido sin frenar Gmail o WhatsApp general. |
| 7 · Histórico y despliegue | Simular, importar y conciliar 12 meses por cuenta disponible. Habilitar métricas, revisar pendientes aún vigentes y ampliar al resto de administrativos. | Informe de cobertura y faltantes, conteos conciliados, sin tareas retroactivas automáticas ni mensajes enviados. Restauración verificada y guía operativa entregada. |

El histórico puede comenzar por canal en cuanto se estabilice la captura en vivo. No esperar a Muse para iniciar Gmail. La primera entrega no depende de acceso a servicios de IA.

## Pruebas de aceptación

| ID | Escenario reproducible | Resultado exigido |
|---|---|---|
| AT01 | Dos administrativos autorizados de áreas distintas y un agente consultan la misma ficha por UI, URL directa y MCP. | Ambos administrativos ven el mismo historial. El agente no recibe resultados, conteos, adjuntos ni contenido en resúmenes. |
| AT02 | Dirección desconocida, contacto familiar ambiguo, póliza externa y cliente con cartera mixta. | Cero contenido fuera de alcance en base, logs, archivos y solicitudes de IA. Solo se conserva el asunto directo verificable. |
| AT03 | Registrar llamada con tarea manual y reprocesar dos veces la misma entrada. | Una llamada y una tarea asignada al interlocutor administrativo. Un cambio de contenido con la misma clave produce conflicto. |
| AT04 | Proyectar dos veces la Bitácora previa y añadir seguimiento desde el MCP existente. | Mismos IDs de origen, fechas, resultados y autores. Visible en las dos vistas sin duplicación. Observaciones internas separadas. |
| AT05 | Enviar «Hola», «Buenos días», «Oye», «Me puedes mandar», «Mi póliza por favor» en cinco segundos. Repetir la entrega. | Cinco originales, un lote, una inferencia en el caso normal y un solo pendiente. Repetir con pausas mayores y comprobar que sigue habiendo una sola tarea. |
| AT06 | Alternar dos clientes, dos cuentas y respuestas del administrativo. Agregar un mensaje tardío. | Ningún cruce de contexto. Orden estable y estado vigente respetado. |
| AT07 | Cliente envía comprobante, pide factura y solicita alta de cónyuge. | Registrar recepción, abrir dos acciones distintas y vincularlas. No marcar pago aplicado. |
| AT08 | Promesa de envío, adjunto correcto, confirmación y posterior rebote simulado. | Una promesa no cierra. Cierre con evidencia adecuada según obligación. Reapertura del envío fallido y registro de cada decisión. |
| AT09 | Cliente pide cotización sin producto, completa datos y vuelve a preguntar por WhatsApp. | Una solicitud preliminar, una cotización válida al completar requisitos, una oportunidad vinculada y seguimiento sin duplicación. |
| AT10 | Desconocido solicita cotización. Se registra como prospecto y se vincula expresamente la solicitud. | Antes del registro no hay contenido almacenado. Después solo se admite la conversación comercial autorizada. |
| AT11 | Recibir en cuenta compartida, tomar conversación, reasignar y recibir otra respuesta. | Sin autor inventado. Se respeta la asignación explícita y se preserva el historial anterior. |
| AT12 | Repetir correo SMTP por Gmail, webhook de WhatsApp y reporte de Muse sobre la misma gestión. | No duplicar originales ni tareas. Resumen secundario identificable. Dos mensajes reales idénticos con ID distinto permanecen separados. |
| AT13 | Audio con transcripción, sin transcripción y con versión tardía. | No volver a transcribir lo ya disponible. Sin audio recuperable indicar limitación. Una sola acción por solicitud y sin copia temporal al finalizar. |
| AT14 | Interrumpir sincronización y reanudar durante importación de un año. Repetir importación. | Sin huecos no informados, duplicados, envíos ni tareas antiguas automáticas. Los registros previos a la ventana siguen accesibles. |
| AT15 | Desactivar IA, agotar presupuesto, simular salida inválida e insertar instrucciones maliciosas en el mensaje. | Captura disponible. Sin acciones no autorizadas. Reprocesamiento controlado de trabajos pendientes. |
| AT16 | Interrumpir después de escribir una fila externa y antes de confirmar localmente. | El reintento recupera el vínculo o pasa a conciliación sin insertar otra fila. |
| AT17 | Revocar cuenta y permisos mientras hay trabajos activos. | Se bloquean nuevas lecturas y operaciones delegadas. El historial permanece disponible solo para perfiles autorizados. |
| AT18 | Consultar 20 mensajes con resumen previo y simular un caso ambiguo. | Contexto acotado, un único escalamiento autorizado y costos contabilizados. Si continúa la duda queda en revisión. |

## Piloto de automatización

Propuesta inicial para acordar con Operaciones. Usar al menos 200 conversaciones sintéticas o desidentificadas con resultados etiquetados por el equipo, incluyendo errores de dictado, fechas relativas, varios asuntos, mensajes breves, hilos resueltos, correcciones y negativos. Reservar una parte para evaluación sin ajustar instrucciones con esos ejemplos.

- Medir precisión de creación (tareas correctas entre creadas) y cobertura (solicitudes detectadas entre esperadas). Objetivos iniciales de 95 % y 90 %, respectivamente.
- Para habilitar cierres de una categoría exigir evidencia suficiente en el piloto, al menos 50 decisiones evaluadas de esa categoría y cero cierres incorrectos observados. Mantener en observación las categorías sin muestra. Revisar semanalmente correcciones al arrancar.
- Cero exposición entre carteras, acciones duplicadas por reintentos o cambios operativos sin autorización. Cualquier incidente de esos tipos bloquea la función afectada.
- Comparar alternativas sobre los mismos casos, usando latencia p95, costo por tarea correcta y errores por categoría. Si la precisión es similar, elegir el menor costo que cumpla el objetivo de tiempo.

## Despliegue y reversión

1. Probar migración y restauración en una copia controlada. Registrar conteos de origen y establecer los interruptores apagados por defecto.
2. Activar lectura y captura para un grupo administrativo piloto. Comparar una muestra con cada fuente. Encender acciones por categoría tras validar sus pruebas.
3. Ante un error, desactivar el conector, la acción o el modelo afectado. Conservar originales y cursor válido. Volver a las pantallas existentes cuando proceda. No borrar el historial para revertir una versión.
4. Corregir efectos identificables con operaciones compensatorias auditadas. Conciliar sistemas externos antes de reanudar. Verificar recuperación y revisar costos antes de ampliar cobertura.

## Decisiones por confirmar antes de cada integración

- **Operaciones** valida claves por aseguradora, responsable de la línea general, tratamiento de contactos compartidos y excepción comercial para prospectos.
- **Administración de cuentas** confirma buzones, permisos, número general y capacidades observadas de Muse.
- **Tecnología y Dirección** aprueban proveedores, datos permitidos, presupuesto, objetivos de calidad y política de almacenamiento de adjuntos antes de usar contenido real.
