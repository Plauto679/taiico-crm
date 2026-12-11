# Consulta de contactos por MCP — 10 de diciembre de 2026

Se habilita `search_clients` en el catálogo externo existente. Busca por nombre, RFC o número de póliza y devuelve identidad básica, teléfono y correo del registro Clientes. Reutiliza la operación compartida con Plauto y `scope_client_query`; no realiza búsquedas en correo ni deduce teléfonos.

Requisitos simultáneos: permiso CRM de lectura de Clientes y autorización delegada OAuth `clients:read`. Una autorización anterior no adquiere ese scope automáticamente. Reconectar solicitando `clients:read` y aceptar “Consultar clientes y sus datos de contacto”. Si el host conserva el catálogo o scopes antiguos, actualizar la configuración/descubrimiento de la app antes de reconectar; comprobar que el formulario muestra el permiso y que `get_my_access` devuelve `search_clients`.

Se devuelven hasta 12 coincidencias. `partial=true` requiere precisar la búsqueda. Los homónimos requieren confirmar identidad. Un teléfono vacío significa ausencia de dato registrado, no autorización para sustituirlo por un teléfono corporativo. Los contactos no se presentan como verificados o vigentes.

La extensión no habilita expedientes, edición de contactos ni `get_client_overview` en el catálogo MCP. La cuenta sintética de revisión mantiene su aislamiento y no tiene acceso a esta consulta real.

Validación: 84 pruebas de clientes MCP, capacidades compartidas, OAuth/MCP, demo y Plauto aprobadas. Nuevas pruebas cubren teléfono autorizado, cliente de otra promotoría excluido, eliminación del permiso CRM, conexión sin scope y teléfono ausente. Pendiente prueba de usuario en ChatGPT después de renovar consentimiento; no se han extraído contactos reales en esta validación.

Antes del envío público, actualizar cobertura de demo, ficha y casos de revisión para el alcance final: el borrador anterior y su grabación corresponden al piloto previo, no prueban esta herramienta nueva ni los seguimientos de cobranza agregados posteriormente.

## Consentimiento y permisos vigentes (2026-12-10)

El usuario puede consentir todos los scopes solicitados aunque su perfil todavía
no tenga esos módulos. Autorizar y renovar tokens conserva ese consentimiento;
no concede permisos del CRM. Cada listado de herramientas y ejecución valida el
perfil vigente y el alcance de cartera mediante la capa compartida. El directorio
Excel tiene una caché máxima de 30 segundos. Habilitar o retirar permisos modifica
el acceso efectivo dentro de los scopes consentidos; los scopes no consentidos
requieren una nueva autorización. La revocación sigue invalidando la conexión.

Validación: 77 pruebas aprobadas, incluida conexión con todos los scopes, bloqueo
de llamadas sin permiso, habilitación posterior, retiro y renovación, y revocación.
Una prueba preexistente de paginación espera dos pólizas y obtiene tres; reproduce
el mismo fallo restaurando las validaciones OAuth anteriores en memoria.
Pendiente: repetir la conexión real de Katia en ChatGPT; su cuenta no fue modificada.
