# Expedientes de renovación

En Renovaciones → Actualizar Póliza, «Crear expediente de renovación / agregar archivos» abre el modal de Drive. Requiere permiso de operación sobre Renovaciones y acceso a la póliza. La identidad se resuelve por aseguradora, número, ramo y fin de vigencia; no acepta una carpeta destino arbitraria.

El expediente único debe estar vinculado en Clientes y corresponder al RFC. Si falta, se muestra la indicación y el enlace a Clientes. La creación de la renovación no crea el expediente único.

Se conserva la convención existente: `AAAA-MM-DD HH-MM Renovacion póliza NÚMERO AÑO - AÑO+1`, con fecha/hora de México y año del vencimiento. Se busca por descriptor dentro del expediente único para reutilizar una carpeta aunque su fecha de creación sea anterior. Coincidencias múltiples requieren revisión.

La selección y el arrastre de archivos son opcionales: máximo 20 archivos y 25 MB por carga. Se guarda inmediatamente `Policy.document_link` y se actualiza la vista. Cada archivo informa su resultado; los que fallan permanecen seleccionados para reintentar. Nombre y MD5 idénticos se reconocen como ya subidos. Un mismo nombre con contenido distinto no se sobrescribe y solicita renombrar el archivo. No se envían correos al crear o subir documentos.

Validación: pruebas de resolución y permisos de póliza, nomenclatura, carpeta padre, RFC, duplicados, límites, cargas parciales, reintentos y contrato HTTP sin adjuntos. Las pruebas utilizan Drive simulado y no crean carpetas de clientes reales.
