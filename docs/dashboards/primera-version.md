# Tablero personal de control

`/dashboards` reúne indicadores de módulos autorizados. Cada usuario puede seleccionar, ocultar y ordenar tarjetas, guardar su distribución y actualizar los datos bajo demanda. La preferencia se guarda como evento `dashboard_layout` por usuario en AgentAction; no modifica la configuración de Inicio ni los datos de negocio.

Fuentes:
- Renovaciones: MetLife GMM de atención directa al cliente, dentro del alcance de pólizas del usuario. Reutiliza los criterios del informe: pendientes de envío, hasta 45 días por vencer y vencidas de los últimos tres meses. Rojo ≤10 días incluyendo vencidas; amarillo 11–30; verde 31–45.
- Pendientes: fuentes canónicas filtradas por usuario y las mismas reglas de `build_pending_report`. Verde ≤5, amarillo 6–10 y rojo >10. Los casos sin una duración válida no se suman.
- Campañas: acumulado de envíos registrados, rebotes, errores, pendientes y respuestas reales. Excluye respuestas internas de prueba. No infiere lecturas, aperturas ni conversiones. El alcance coincide con el módulo Campañas.
- Agente renovador: última corrida MetLife GMM registrada y sus contadores. No prueba que el proceso esté vivo ni que el correo de cierre se haya enviado.
- Mails automáticos: programación habilitada/pausada y horarios con zona horaria. Es configuración, no confirmación de ejecución.
- Cargas: estados persistidos de hasta 20 cargas recientes y las últimas 5 ingestiones, sin ejecutar ni reparar procesos. Vista previa y aplicación se distinguen.

Los indicadores globales de agente, automatizaciones y cargas se limitan a administración central y al permiso del módulo; cargas requiere operación, igual que su módulo de origen. Cada endpoint valida acceso independientemente de la interfaz. Las tarjetas fallan de manera independiente y una fuente inaccesible nunca se presenta como cero.

La hora de consulta se muestra en la zona del navegador; el corte operativo del semáforo de renovaciones usa CDMX. Las fuentes pueden conservar sus propias cachés. No hay refresco periódico automático en esta versión; usar Actualizar.

El análisis previo de cobranza se conserva en `/dashboards/cobranza`, enlazado solo con permiso de Cobranza. Las consultas mantienen sus comprobaciones de acceso.

Validación: persistencia por usuario y orden, pérdida de permisos, bloqueo de métricas globales, aislamiento de errores, exclusión de encuestas de prueba y filtro de alcance en renovaciones. Compilación Next/TypeScript y comprobación de fuentes reales sin mutaciones de negocio.
