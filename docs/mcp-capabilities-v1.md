# Capacidades compartidas de TAIICO — contrato v1.0

Nota de actualización (9 de diciembre de 2026): la ampliación MCP con consulta y escritura
de bitácora de cobranza está documentada en [Acceso externo MCP](mcp-external-access.md).
El texto siguiente describe la primera entrega.

Estado: primera entrega, 6 de diciembre de 2026. Plauto consume la capa compartida;
no se publica todavía un servidor MCP, OAuth, tokens ni conexiones externas.
La autenticación existente contra el Excel y la cookie del CRM se conservan.

La implementación posterior de autorización y servidor de solo lectura está
documentada en [Acceso externo MCP](mcp-external-access.md); continúa deshabilitada
hasta configurar el despliegue.

## Arquitectura y frontera de confianza

`Plauto → crm_capabilities.execute → operaciones/servicios → datos autorizados`.
El futuro adaptador MCP llamará al mismo dispatcher, después de verificar el token,
resolver el perfil vigente desde el directorio actual y construir `CapabilityContext`
con `channel='mcp'` y los scopes efectivamente delegados. Ese objeto es interno:
no autentica, no verifica tokens y nunca se construye con argumentos del modelo.
La ausencia de scopes en un contexto MCP deniega el acceso.

El perfil procede de `current_access_profile` en las rutas actuales. Ninguna herramienta
acepta usuario, contraseña, rol, promotorías o scopes como argumentos de autorización.
No existe herramienta de login. La futura pantalla de autorización validará las
credenciales del Excel en el backend, sin entregarlas al modelo.

Los permisos efectivos son la intersección de permisos CRM, scopes delegados,
restricciones del canal y alcance del registro. Descubrir una herramienta no sustituye
su autorización: el dispatcher verifica todo de nuevo al ejecutarla. Los permisos de
operación conservan las reglas de `AccessProfile.can_operate`, incluso para agentes.

## Contratos ejecutables de esta entrega

Entradas Pydantic estrictas, sin propiedades adicionales, en
`backend/services/crm_capabilities/contracts.py`. Catálogo y políticas en `__init__.py`.
Los argumentos son objetos JSON. Todos los campos indicados son obligatorios.

| Nombre canónico | Entrada | Permiso CRM | Scope MCP | Salida |
|---|---|---|---|---|
| `get_my_access` | `{}` | Perfil autenticado | `profile:read` | versión, usuario, rol, promotorías, aseguradoras, permisos CRM y herramientas efectivas |
| `search_clients` | `query: string` | Clientes lectura | `clients:read` | `clients[]`, `partial`; o aviso de consulta demasiado corta |
| `get_client_overview` | `client_id: string` | Clientes lectura | `clients:read` | `client`, `policies[]`, `renewals[]`, `section_access`, aviso de fuente |
| `propose_contact_update` | `client_id: string`, `correo: string/null`, `telefono: string/null` | Clientes lectura y operación | `clients:propose` | `proposal` pendiente o `notice` si no hay cambios |
| `search_documents` | `client_id`, `query` | Clientes lectura, no agente | No disponible externamente | Resultado del servicio documental actual |
| `read_document` | `client_id`, `file_id` | Clientes lectura, no agente | No disponible externamente | Resultado del servicio documental actual |
| `search_legacy_folders` | `query` | Clientes lectura, administración central | No disponible externamente | Resultado del archivo antiguo actual |
| `legacy_documents` | `folder_id` | Clientes lectura, administración central | No disponible externamente | Resultado del archivo antiguo actual |
| `read_legacy_document` | `folder_id`, `file_id` | Clientes lectura, administración central | No disponible externamente | Resultado del archivo antiguo actual |

Las herramientas documentales se mantienen para Plauto; ningún scope puede habilitarlas
en el canal externo en esta versión. El servicio de Drive conserva las verificaciones
de pertenencia del archivo al inventario/carpeta autorizados.

Identificadores: 1–256 caracteres. Búsquedas: hasta 4000 caracteres de entrada para
compatibilidad con Plauto; se usan los primeros 180 para buscar. Clientes exige al
menos dos caracteres tras quitar espacios; devuelve como máximo 12 coincidencias y
marca `partial` cuando hay más. Los comodines se interpretan literalmente.

`client` y cada elemento de `clients` conservan `{id, nombre, rfc, correo, telefono,
url}`. No se cambia la respuesta existente de la interfaz en esta extracción.
`policies[]` conserva `{numero, aseguradora, estado, vigencia_fin}`;
`renewals[]` conserva `{poliza, vencimiento, estado}`. Ambas listas conservan el
límite heredado de 30: no deben usarse para calcular totales de cartera.

Secciones del resumen:

- `policies`: requiere **Cartera lectura** y, para MCP, `policies:read`.
- `renewals`: requiere **Renovaciones lectura** y, para MCP, `renewals:read`.
- `section_access` indica `allowed` o `forbidden` en cada sección. Una lista vacía
  con `forbidden` no constituye evidencia de ausencia de datos.

El resumen conserva la política de Plauto existente: cliente visible por
`scope_client_query`, exclusión de clientes inactivos y filtro de pólizas asignadas
para agentes. Esta extracción no certifica todos los filtros de aseguradora de los
servicios del CRM. Su auditoría es requisito previo a habilitar un adaptador externo.

Compatibilidad: `client_overview` y `propose_contact` son alias de los nombres canónicos.
Plauto sigue anunciando esos alias para conservar su integración. No hay alias que
eluda permisos o validación. Las rutas `/plauto/status`, `/plauto/chat`,
`/plauto/clients/{client_id}/documents` y `/plauto/actions/{action_id}` se conservan.
El flag `PLAUTO_ENABLED`, la concurrencia, cuotas y proveedor de IA pertenecen al
adaptador Plauto, no a las operaciones compartidas.

## Propuestas y confirmación

`correo` admite hasta 254 caracteres y `telefono` hasta 40. `null` conserva el valor;
`""` lo borra. Se conserva la validación de formato de correo del servicio existente.
La propuesta devuelve `{id, title, before, after, expires_at, status: "pending"}`.
Caduca a los 15 minutos y pertenece al usuario que la creó.

La confirmación NO es una herramienta del catálogo. Solo la ruta autenticada actual
la invoca. La operación compartida comprueba permisos, propietario, alcance, caducidad
y valores anteriores antes de actualizar. Conserva la transacción, protección contra
repeticiones/conflictos y auditoría. La ruta programa la sincronización con el espejo
solo si efectivamente ejecutó un cambio; un reintento no la programa de nuevo.
La auditoría mantiene los nombres históricos de Plauto por compatibilidad. Antes de
publicar propuestas externas se añadirá la procedencia/aplicación al registro y un
mecanismo de entrega de la propuesta a la pantalla de aprobación.

## Errores

- 400: herramienta desconocida.
- 403: módulo, scope o canal no autorizado.
- 404: cliente fuera de alcance/inexistente, propuesta ajena o Plauto deshabilitado.
- 409: propuesta caducada, ya reclamada concurrentemente o datos modificados.
- 422: entrada inválida; el mensaje no reproduce argumentos potencialmente sensibles.

Los errores de autenticación siguen perteneciendo al adaptador (401). Los errores
HTTP actuales se mantienen para reutilizar los manejadores de Plauto; un futuro
adaptador MCP deberá traducirlos a errores de herramienta/protocolo apropiados.

## Plan original de consultas (implementación actual en documento separado)

Las cuatro consultas de listas ya están implementadas y conectadas a Plauto.
Ver [Consultas compartidas](mcp-queries-v1.md) para sus contratos vigentes, fuentes,
permisos y límites. La tabla siguiente conserva el plan inicial, no el contrato
ejecutable actual. `get_portfolio_metrics` continúa reservado.

Las diferencias respecto del plan inicial están documentadas en el contrato de consultas.

| Herramienta | Entrada propuesta | Permiso CRM y scope | Resultado |
|---|---|---|---|
| `list_policies` | `client_id?`, `insurer?`, `status?`, `limit`, `cursor?` | **Pólizas** lectura + `policies:read` | Página de pólizas autorizadas |
| `list_renewals` | `client_id?`, `date_from`, `date_to`, `status?`, `limit`, `cursor?` | Renovaciones lectura + `renewals:read` | Página de renovaciones |
| `list_receivables` | `date_from`, `date_to`, `status?`, `limit`, `cursor?` | Cobranza lectura + `receivables:read` | Página de registros de cobranza |
| `list_pending_items` | `client_id?`, `status?`, `date_from?`, `date_to?`, `limit`, `cursor?` | Pendientes lectura + `pending:read` | Página de pendientes |
| `get_portfolio_metrics` | `metric`, `date_from`, `date_to`, `group_by?` | Permisos CRM y scopes de todos los módulos requeridos | Métrica calculada en backend |

`list_policies` corresponde al registro `/polizas`, que exige `polizas`, y no al
resumen heredado de Plauto que exige `cartera`. No son permisos intercambiables.
Las nuevas consultas reutilizarán las reglas del servicio dueño de sus datos;
no consultarán tablas sin pasar por su alcance autorizado.

Contrato de página previsto: `{data, meta: {contract_version, source,
source_updated_at, filters, partial, next_cursor, warnings}}`. Fechas ISO 8601,
`source_updated_at: null` si se desconoce (no sustituirla por la hora de consulta),
límite predeterminado 25 y máximo 100. Cursores opacos vinculados a filtros y alcance.
Periodos inclusivos según fecha de negocio en America/Mexico_City; validación de
inicio <= fin. Estados y agrupaciones serán enumeraciones del módulo, sin SQL libre.
Importes decimales como cadenas, acompañados de moneda.

Métricas iniciales reservadas: `renewals_due`, `receivables_by_status`,
`pending_by_status`, `policies_by_insurer_status`. Antes de implementarlas se fijarán
las fuentes, definición de estado, fechas, moneda y deduplicación contra el módulo.
No se calcularán métricas sobre páginas recortadas.

## Secuencia y condiciones de salida

1. Esta entrega: contratos, políticas, extracción y regresión de Plauto/Excel.
2. Nuevas consultas y métricas compartidas, con pruebas de aislamiento por registro,
   agente, promotoría y aseguradora y conciliación con las pantallas del CRM.
3. Autorización externa con login sobre Excel, scopes, tokens revocables, vigencia de
   perfiles/caché, auditoría por llamada y cuotas compartidas entre procesos.
4. Adaptador MCP de lectura y piloto con un cliente compatible.
5. Propuestas externas con procedencia auditable y aprobación humana en el CRM.

No quedan implementados por anticipado OAuth, revocación, paginación del MCP,
auditoría de lecturas compartidas, políticas de exportación ni cuotas distribuidas.
No se modifica el Excel, el esquema de base de datos ni la infraestructura.

## Verificación local

```sh
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_crm_capabilities.py backend/tests/test_plauto.py backend/tests/test_auth.py -q
```

Las pruebas usan SQLite en memoria, directorios de usuarios de prueba y mocks de
Drive/modelo. Cubren permisos delegados, argumentos no confiables, equivalencia de
canales, restricciones documentales, propuestas y regresión de autenticación Excel.
