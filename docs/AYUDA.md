# Ayuda del CRM

Disponible en `/ayuda` y en el menú lateral. Incluye buscador por módulo o tarea y 28 guías: los 27 módulos de `MODULE_CATALOG` y Mesa de control. Cada guía explica propósito, recorrido, resultado y consideraciones del flujo actual.

En las rutas de esos módulos, el signo de interrogación flotante abre «¿Cómo usar este módulo?». No hay barra ni espacio reservado. La guía se abre en un diálogo sin desmontar el formulario de trabajo. El diálogo admite teclado, Escape, cierre explícito y retorno del foco al control que lo abrió.

«Cómo funciona» cierra la guía y arranca un recorrido sobre la pantalla real. Desde Ayuda navega primero a la ruta del módulo; el parámetro `journey` se consume después de validar el acceso. `HelpJourney` resalta el control real y posiciona la explicación a su lado, siguiéndolo al desplazar la pantalla, cambiar el tamaño o abrir una ficha. Los pasos de apertura avanzan con el clic del usuario; los campos y acciones de guardado se explican con avance manual. Finalizar la guía no confirma el éxito de una operación. No se ejecutan automáticamente cambios ni envíos y no se crean registros de ejemplo.

Si falta un control, está bloqueado por una ventana, está deshabilitado o no hay registros, se informa y se permite omitir el paso. No se resalta otro elemento como sustituto. Los archivos ocultos se señalan mediante su etiqueta real. Escape cierra únicamente el recorrido; cambiar de módulo o perder acceso también lo termina.

La biblioteca valida la sesión en servidor y filtra las guías según los permisos existentes. El acceso contextual verifica la sesión y se oculta si no puede validarla. Mesa exige `mesa_access`; no basta con tener Pendientes. Ayuda no concede permisos ni ejecuta operaciones sobre registros, envíos o bases. Los formularios públicos no muestran ayuda interna.

Contenido: `src/lib/help-catalog.ts`. Las claves del catálogo principal tienen instrucciones obligatorias comprobadas por TypeScript; al modificar un flujo, actualizar sus pasos, resultado y límites. Mesa se mantiene como guía adicional con su autorización particular. No hay generación de instrucciones con IA ni actualización automática del contenido. La ruta histórica `/estados-agentes` resuelve la guía de Estados de Prospectadores.

Componentes: `HelpCenter` (biblioteca), `ModuleHelp` (entrada contextual) y `HelpDialog` (lectura compartida). El contenido debe explicar controles existentes; no describir funcionalidades futuras como disponibles.

Validación: TypeScript, lint del código nuevo y build de producción; pruebas de navegador con cuenta administrativa y cuenta restringida, búsqueda con y sin resultados, modal contextual, cierre/retorno del foco, navegación, acceso anónimo y diseño de escritorio/móvil. No se requieren migraciones ni cambios de backend.

Entrega activada el 10 de noviembre de 2026: `.next-help-20261110-final`. Manifiesto de reversión: `.runtime/deploy-backups/help-20261110-160856/manifest.json`. Solo se reinició frontend. Verificación pública HTTPS de biblioteca y modal contextual, acceso de Pamela/Flor y redirección anónima al login; pruebas de navegador de las 26 guías, búsqueda, filtros de acceso, foco y móvil aprobadas.


## Recorridos sobre controles reales · diciembre de 2026

Las definiciones de `src/lib/help-journeys.ts` son obligatorias para cada módulo. Usan selectores específicos o nombres exactos de controles y anclas `data-journey` cuando hacen falta. Al cambiar una pantalla se deben revisar sus destinos; no se infieren botones a partir del texto de la guía. `help-journey-dom.ts` resuelve el control dentro de la ventana activa y calcula su área visible, incluyendo contenedores con desplazamiento.

Prueba reproducible con Chrome instalado, Playwright y esbuild aislados del proyecto (usa datos ficticios y bloquea APIs reales):

```sh
npm install --prefix /tmp/taiico-journey-tools --no-package-lock playwright esbuild
NODE_PATH=/tmp/taiico-journey-tools/node_modules NEXT_DIST_DIR=.next-help-real-20261209 node scripts/test-help-journeys.cjs
```

Usa `NEXT_DIST_DIR` del build que quieras comprobar; sus estilos deben existir. La prueba monta `ClientesView`, `HelpCenter`, `ModuleHelp` y sus modales reales: apertura desde ambas entradas, filtros, clic en fila, avance hasta guardar sin escrituras, teclado, Escape, ausencia de datos, retiro de permisos, selector de archivos oculto, diálogo nativo y geometría móvil. También comprueba que todas las guías tengan destinos válidos. Genera capturas de escritorio y móvil en una carpeta temporal `taiico-journey-test-*`. No comprueba las operaciones de negocio de todos los módulos.
