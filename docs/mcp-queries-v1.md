# Consultas compartidas de Plauto

Implementadas el 6 de diciembre de 2026. Estas consultas se ejecutan mediante
`crm_capabilities.execute`, y ya están disponibles en Plauto según los permisos
actuales del usuario. Continúa la autenticación existente contra el Excel.
No se publica aún un servidor MCP ni se crean tokens de conexión externa.

## Herramientas y permisos

| Herramienta | Permiso CRM | Scope externo futuro | Fuente y alcance |
|---|---|---|---|
| `list_policies` | Pólizas lectura | `policies:read` | Registro de Pólizas, usando `polizas.scoped`: aseguradoras, pólizas asignadas para agentes, promotorías para administrativos y excepción compartida AARCO/AXA del módulo |
| `list_renewals` | Renovaciones lectura | `renewals:read` | Mismo servicio de `/renovaciones/upcoming` y `scope_renewal_rows`; MetLife, SURA y AARCO/AXA según autorización |
| `list_receivables` | Cobranza lectura | `receivables:read` | Base canónica MetLife VIDA/GMM; misma `collection_base` utilizada por Cobranza, con filtro de aseguradora, promotoría o clave de agente |
| `list_pending_items` | Pendientes lectura | `pending:read` | Emisión/Servicios y Siniestros con `scope_pending_rows`; Comerciales con `list_commercial_pending`, incluido acceso por asignación de tarea |

Los scopes se intersectan con los permisos CRM; nunca los sustituyen. Ninguna
herramienta nueva exige permiso de Clientes. Plauto está disponible cuando se tiene
lectura de al menos uno de los cinco módulos: Clientes, Pólizas, Renovaciones,
Cobranza, Pendientes. Sus herramientas y sugerencias se adaptan al perfil.
Buscar clientes y consultar expedientes sigue exigiendo Clientes.

## Contratos de entrada

Todos los modelos son estrictos y rechazan propiedades adicionales. Identidad y
permisos nunca vienen del modelo. Los esquemas de función de Plauto requieren todas
las propiedades; los filtros opcionales se envían como `null`. La capa Python también
aplica los siguientes valores predeterminados cuando se omiten campos opcionales.

Comunes: `limit` entero 1–100 (predeterminado 25), `cursor` string/null (hasta 2048
caracteres), `status` string/null y `policy_number` string/null. La póliza se compara
exactamente, conservando ceros iniciales. El estado se compara sin distinguir
mayúsculas; no se infieren estados ni equivalencias semánticas.

- **Pólizas:** `client_id` y `insurer` opcionales. `insurer` es el ID del registro,
  por ejemplo `metlife`, `sura`, `aarco` o `axa`. Estado: `in_force`, `lapsed`,
  `cancelled`, `renewed` o null.
- **Renovaciones:** `date_from` y `date_to` obligatorios YYYY-MM-DD; `insurer`
  obligatorio (`METLIFE`, `SURA`, `AARCO_AXA`); `branch` ALL por defecto, VIDA o GMM
  solo para MetLife. Se filtra por **vencimiento de renovación**.
- **Cobranza:** periodo obligatorio; `insurer` solo `METLIFE`; `branch` obligatorio
  VIDA o GMM. Se filtra por **Pagado Hasta de la base**, no por fecha de pago,
  vencimiento de recibos ni resultado de la consulta al portal. `status` corresponde
  a Estado de póliza de la base. Las primas no constituyen deuda confirmada.
- **Pendientes:** periodo obligatorio; `source` obligatorio: `emision-servicios`,
  `siniestros` o `commercial`. Fecha: Fecha Inicio, fecha de registro de siniestro
  o vencimiento de tarea, respectivamente. Se excluyen filas sin fecha interpretable
  y se avisa. Comerciales no admite `policy_number`: no hay vínculo verificable.

Periodos inclusivos; fechas inexistentes o inicio posterior al fin generan 422 antes
de leer las fuentes. Plauto recibe la fecha actual de America/Mexico_City para
resolver peticiones relativas. Los filtros operan sobre fechas de negocio de cada
fuente; no se reinterpretan como una fecha universal de actualización.

Ejemplos de argumentos mínimos para el dispatcher (el esquema de Plauto incluye
además los filtros opcionales):

```json
{"insurer":"METLIFE","branch":"VIDA","date_from":"2026-12-01","date_to":"2026-12-31"}
```

El ejemplo sirve para `list_renewals` y `list_receivables`, pero sus fechas tienen
significados distintos. Para pendientes se sustituye insurer/branch por source.

## Respuesta paginada

`{data: [...], meta: {...}}`, versión de página `1.1`:

- `source`, `url`: fuente canónica y enlace al módulo.
- `source_updated_at`: null mientras la fuente no proporcione una fecha verificable.
- `filters`, `date_field`, `timezone`: contexto exacto del filtro.
- `scope`: rol, promotorías, aseguradoras y verificación del alcance por registro.
- `total_matching`: cantidad de filas autorizadas que coinciden, antes de paginar.
  No significa pólizas únicas ni un total monetario.
- `partial`, `next_cursor`: si quedan filas y cómo continuar con los mismos filtros.
- `warnings`: límites de cobertura, interpretación y datos faltantes.

Proyecciones permitidas:

| Consulta | Campos devueltos |
|---|---|
| Pólizas | ID, cliente ID, número, aseguradora, estado, inicio/fin, prima decimal como string, moneda null, frecuencia |
| Renovaciones | Número, contratante, aseguradora, vencimiento, estado, agente y promotoría |
| Cobranza | Número, contratante, aseguradora/ramo, estado, pagado hasta, fin de vigencia, primas decimal string, moneda de fuente, agente/promotoría, consulta al portal si existe |
| Pendientes | ID, número de póliza si existe, cliente, estado, fecha y promotoría; prioridad para comerciales |

No se devuelven correos, RFC, adjuntos, enlaces de expediente, diagnósticos,
historiales ni descripciones libres de tareas en estas cuatro consultas.
La moneda del registro de Pólizas es desconocida: se devuelve null y se advierte
que no se sumen importes entre pólizas. Se conservan las cifras de los servicios
canónicos; la conversión a string no recupera precisión perdida en fuentes float.

## Paginación y límites

Los cursores HMAC caducan a los 15 minutos. Están vinculados a herramienta, filtros
(incluido límite), usuario, rol, permisos, promotorías, aseguradoras, RFC, canal,
scopes y una huella del conjunto de resultados autorizado. Cambiar cualquiera de
ellos, modificar los datos o manipular el cursor produce 409 y exige reiniciar.
Las filas tienen orden determinista antes de paginar. Los datos se autorizan de
nuevo en cada página, incluso si el cursor estaba firmado correctamente.

Para Plauto la clave se genera en memoria por proceso. Reiniciar o cambiar de
worker invalida sus cursores. El adaptador externo ahora inyecta una clave estable
derivada de MCP_AUTH_SECRET, compartida entre workers; véase
[Acceso externo MCP](mcp-external-access.md). Para múltiples hosts, además de esa clave, el almacén de autorizaciones debe ser compartido. Actualmente las fuentes
se cargan antes de recortar la página; el límite controla salida al modelo, no el
coste de leer fuentes completas. Medir volumen y tiempos antes de un piloto externo.

## Cobertura y límites explícitos

- Cobranza usa únicamente la base canónica MetLife. Evidencia de pagos SURA/AARCO
  y recibos confirmados no se mezclan con primas. Otros insurer se rechazan.
- Renovaciones reutiliza el índice `upcoming`, no todos los nuevos flujos de
  revisión/entrega SURA. Su resultado no garantiza que todos los expedientes estén
  sincronizados. Los permisos de cada fuente se conservan.
- Pendientes conserva exactamente las reglas de su módulo, incluida la visibilidad
  de comerciales por asignación de tarea y los filtros de promotoría para admins.
- No se añaden métricas ni operaciones de escritura. La confirmación de contactos
  sigue siendo humana dentro del CRM.

## Cambios de arquitectura

`load_upcoming_renewals` es ahora un servicio síncrono reutilizable. El endpoint
asíncrono usa `run_in_threadpool` para todo el trabajo; Plauto, que corre en una ruta
síncrona, lo llama directamente. Se conservan los cálculos y filtros existentes.
`scope_pending_rows` extrae el filtro puro que ya utilizaba Pendientes; la interfaz
sigue añadiendo sus opciones administrativas fuera del filtro compartido.

## Verificación

Pruebas con SQLite en memoria y fuentes simuladas: permisos por módulo y scope,
usuario sin Clientes, promotoría, aseguradora, agente, fechas inclusivas, entradas
malformadas, proyecciones sin datos documentales, cursores alterados/expirados o con
cambio de datos, y llamadas del modelo a las herramientas nuevas.
Regresión de Plauto, Pólizas, Pendientes, Renovaciones, Cobranza y autenticación.
No se requieren credenciales ni consultas a producción para estas pruebas.

Plauto invoca Renovaciones en modo `strict`: un fallo de la fuente genera 502 con
mensaje genérico, nunca una lista vacía. La ruta HTTP conserva su comportamiento
previo mediante el valor predeterminado de ese parámetro interno.

### Cumpleaños de clientes

El MCP privado ofrece `list_client_birthdays` con el alcance `clients:read` y lectura de Clientes y Cumpleaños. Los resultados se limitan a la intersección de ambos módulos. Cada fila contiene el nombre y la fecha del cumpleaños en el periodo, sin RFC ni año de nacimiento.

| Solicitud | Argumentos |
| --- | --- |
| Cumpleaños de hoy | `{"period":"today"}` |
| Semana actual de lunes a domingo | `{"period":"week"}` |
| Mes calendario actual | `{"period":"month"}` |

Los periodos incluyen ambos extremos en horario de Ciudad de México. Se incluyen días transcurridos. En años no bisiestos el 29 de febrero se observa el 28. Consulta `meta.total_matching` para el total y usa `meta.next_cursor` como `cursor` hasta recibir null, conservando periodo y límite (de 1 a 100, por defecto 100). Si caduca el cursor o cambia el periodo, reinicia la consulta.
