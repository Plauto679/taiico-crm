# Renovador SURA

Implementación: `backend/jobs/run_sura_renewal_agent.py`. Hora diaria: 07:00 Ciudad de México. El LaunchAgent consulta cada cinco minutos y reclama una sola corrida por fecha. Una corrida interrumpida requiere conciliación: no se repite automáticamente el mismo día.

## Estado de puesta en marcha

Activo en **modo review**, todos los días a las 07:00 de Ciudad de México. Solo descarga, compara y envía avisos/informe internos. Los envíos a clientes, prospectadores y agentes siguen desactivados. Gilberto (`gilberto.gonzalez@taiico.com`), confirmado por el usuario, recibe copia de la revisión y de las futuras renovaciones SURA. Credenciales verificadas con acceso real a T&M2. Calendario por flechas/días y consulta del 26/05/2026 al 26/05/2027 verificados: 71 emisiones. Descarga de un PDF probada y validados oficina, ramo, número, RFC y vigencia. La extracción de texto de SURA requiere reconocer también el encabezado tabular en modo layout. La prueba integral en modo consulta recorrió 71 emisiones sin errores fatales y sin cambios en CRM/Drive ni correos. El cierre del visor está identificado por aria-label Cerrar; queda pendiente probar una descarga completa asociada a una renovación coincidente del CRM.

Bloqueo de datos: 0 coincidencias exactas con número y fin de vigencia del CRM; 36 emisiones comparten número corto pero no fecha. Las demás no tienen candidato por número. No corregir fechas ni crear vínculos automáticamente a partir del número corto. Se necesita conciliar la cartera antes de habilitar envíos.

```bash
.venv/bin/python scripts/update-portal-credentials.py sura
.venv/bin/python scripts/update-portal-credentials.py metlife-new
.venv/bin/python backend/jobs/run_sura_renewal_agent.py --dry-run
```

Las contraseñas se solicitan ocultas, se guardan atómicamente en `backend/.env` (permisos 0600) y no modifican las demás variables. No se cambia la contraseña en el sitio de MetLife: se actualiza la que utiliza el CRM para acceder al portal nuevo.

El mapa versionado `backend/adapters/sura_selectors.json` se obtuvo del portal autenticado. `SURA_PORTAL_SELECTORS_FILE` permite sobrescribirlo para recalibración. Claves obligatorias en `adapters/sura_portal.py:REQUIRED_SELECTORS`. Los controles de meses deben incluir un solo mes con título/año y días; `calendar_day` excluye días de otros meses/deshabilitados. Los selectores de fila son relativos a `rows`; `next_page` identifica únicamente la flecha siguiente y debe exponer su estado deshabilitado. No configurar selectores por coordenadas de las capturas.

Después de calibrar, ejecutar `--portal-dry-run`: descarga y valida documentos localmente, sin correos ni cambios en CRM/Drive. Revisar el resultado, la identidad del PDF y todas las páginas, incluidos estados vacíos y última página. Configuración vigente: `SURA_RENEWAL_ENABLED=true` y `SURA_RENEWAL_MODE=review`. Cambiar a `delivery` requiere una instrucción explícita posterior del usuario; no hacerlo como consecuencia de una coincidencia o de una revisión terminada. `--review-now` ejecuta ahora la revisión interna, una vez por fecha.

## Flujo y reglas

- Emisiones → Ver detalle → Periodo → seis meses naturales atrás y seis adelante desde hoy. Selección por flechas y días, Aplicar y comprobación del rango mostrado. Se recorre toda la paginación; no es necesario filtrar por nombre.
- Primero se inventaría la consulta completa para detectar números cortos repetidos entre oficinas/ramos. Después se vuelve a recorrer para descargar.
- Solo agente SURA `007531` (T&M2, según las capturas). Otras claves se omiten; no hay envío a agentes externos.
- La cartera actual usa números cortos. Se exige coincidencia única de número y fecha final de la póliza anterior con el inicio de la renovación, además de oficina/ramo/número, RFC y ambas fechas en el PDF descargado. No se vincula por nombre solamente. Una clave completa previamente verificada impide cambiar de oficina/ramo.
- Cliente sin prospectador: envío al cliente. Pamela Asmara Alfaro Mendoza, Verónica Yunuen Alfaro Mendoza y Alberto Alfaro Mendoza: al cliente con las copias internas habituales (confirmado por el usuario).
- Un prospectador externo: envío a su correo. Asignación mixta, varios externos, correo ausente o prospectador solo en texto histórico: revisión. No se adivina un destinatario.
- Expediente único verificado por RFC; crear/reutilizar subcarpeta con la convención vigente de renovación. Subir el PDF antes de enviar y guardar la liga en la póliza. Contenido diferente con el mismo nombre no se sobrescribe.
- Avisos de inicio y cierre a los destinatarios configurados para MetLife. Semáforo al cierre a los destinatarios del informe de cartera: rojo vencidas/0–10 días, amarillo 11–30, verde 31–45. Ventana histórica de tres meses. Casos aún sin confirmar como cartera propia se cuentan explícitamente fuera del semáforo, y las incidencias figuran en el cierre.

## Recuperación

`.runtime/sura-renewals/deliveries.json` registra clave completa + inicio de vigencia y destinatarios. `sending`, `delivery_uncertain` y `sent` bloquean reenvíos. Ante fallo SMTP o interrupción, conciliar con el buzón antes de cambiar ese registro. `runs.json` registra la corrida; resultados por fecha incluyen errores y casos pendientes. No borrar estados para forzar reenvíos.

La ventana ±6 meses corresponde a consulta de emisiones; no se considera renovada una póliza por haber descargado el PDF. El estado final es enviada al cliente/prospectador.

## Revisión de correspondencia

`jobs/run_sura_review.py` no llama a la función de entrega ni actualiza CRM/Drive. Descarga en `.runtime/sura-renewals/review/FECHA/`, compara clave/RFC/nombre/vigencia y genera `comparison.json` y `correspondencia-sura.csv`. Envía inicio y resultado solo a los destinatarios internos configurados para MetLife, con copia a Gilberto. El estado de revisión es independiente de `deliveries.json`; no marca pólizas enviadas. Un fallo de SMTP queda incierto y no se reenvía automáticamente.
