# Reporte de emisión SURA

La unidad del CRM es **una póliza**, no una línea por riesgo ni una vigencia.
Carga de bases → SURA analiza el Excel y presenta cuántas filas de origen se
consolidan en registros únicos antes de aplicar la actualización.

## Consolidación

- La llave completa de Gil es **oficina + ramo + número de póliza**. No depende
  de la columna H ni de una concatenación sin separadores.
- Un mismo número en oficinas o ramos distintos identifica pólizas diferentes;
  no se fusionan por coincidir únicamente el número.
- Cada llave produce un único registro normalizado. Riesgos y vigencias no
  forman parte de la llave y no crean registros adicionales.
- Los tipos de riesgo se guardan como un conjunto de atributos sin repeticiones.
  Una póliza con Home y Casualty aparece una sola vez al filtrar cualquiera de
  esos riesgos. Home se muestra como **Home · Casa**.
- Los campos iguales se guardan una vez. Los valores distintos se guardan como
  atributos únicos, también asociados a su riesgo, sin elegir la primera fila.
- No se suman automáticamente primas repetidas, cancelaciones ni suplementos.
  Los importes distintos quedan disponibles para revisión por riesgo.
- Las vigencias reportadas son atributos de la póliza. Se muestra la vigencia
  válida con **fin más reciente** (y luego inicio más reciente en caso de empate).
  El filtro de vencimientos se aplica después de consolidar: una vigencia vieja
  no vuelve a introducir la póliza en un rango histórico.
- Las fechas invertidas se señalan. Si hay otra vigencia válida, se utiliza esa;
  si no existe ninguna válida, la póliza queda fuera de Vencimientos.
- Los duplicados exactos no generan filas ni repiten valores normalizados.
  Encabezados repetidos, como Sucursal, se distinguen por ocurrencia.

El lector v2 guarda registros de póliza consolidados, no las líneas del Excel
como registros del CRM. El archivo original se conserva como respaldo, junto
con referencias de hoja y fila. Los archivos v1 históricos se adaptan a la misma
consolidación al consultarlos, sin modificar el respaldo anterior.

## Actualización

La vista previa no altera Cartera ni Renovaciones y vence a las 24 horas. Aplicar
requiere un reporte acumulado con la información completa de las pólizas
incluidas, no un extracto por riesgo. Se reemplaza el registro consolidado de
cada póliza incluida y se conservan las demás. Las cargas anteriores quedan
como historial de fuente, sin aumentar el número de pólizas activas en la vista.

Si otra carga cambia la base después de la vista previa, se exige volver a
analizar. Reaplicar el token o el mismo archivo no duplica registros. Las
aplicaciones se serializan entre procesos del servidor local; un despliegue
con varios hosts requeriría un bloqueo compartido.

## Pantallas y permisos

Cartera → SURA → Reporte de emisión y Renovaciones → SURA / Promotoría SURA →
Vencimientos del reporte comparten los mismos registros consolidados. La tabla,
los contadores, el detalle y las exportaciones mantienen granularidad de póliza.
Las asignaciones de prospectadores y la gestión de renovaciones previa conservan
sus pestañas. Este lector no crea automáticamente expedientes ni envía correos.

Se exige permiso del módulo y de SURA. Los agentes solo ven pólizas cuyas claves
de agente les pertenecen; claves vacías o mixtas fallan cerrado. Aplicar requiere
operación en Carga de bases y ser el usuario que creó la vista previa.

## Despliegue y validación

La migración sigue siendo `20261125_0025`: el cambio de consolidación modifica el
contenido JSON, no el esquema. Aplicar mediante el procedimiento habitual de
Alembic y desplegar backend y frontend. La integración con la descarga del portal
SURA queda fuera de esta primera fase de carga manual.

Pruebas: `PYTHONPATH=backend pytest backend/tests/test_sura_emision.py` en una base
aislada. Cubren riesgos múltiples, vigencias múltiples, repeticiones exactas,
actualización de la misma póliza, filtros posteriores a la consolidación,
compatibilidad v1, permisos y preservación del original.

## Clientes y expediente único

Al aplicar un reporte se registra una vinculación persistente por llave completa de póliza con Clientes. Las recargas conservan el cliente vinculado. Un RFC individual válido permite reutilizar el cliente existente; sin RFC se crea un prospecto por póliza, sin fusionar homónimos automáticamente. Los cambios de contratante o los RFC contradictorios quedan pendientes de revisión. Homologar clientes permite resolver identidades comunes y conserva las vinculaciones SURA.

En Clientes → Editar, completar el RFC habilita «Generar o vincular expediente al guardar». Se busca primero una carpeta por RFC en la raíz configurada; si existe se reutiliza, si no se crea. Las coincidencias múltiples requieren revisión. La liga se guarda en el cliente y se refleja en Cartera y Renovaciones SURA. El cambio de RFC desvincula el expediente de la identidad anterior. La carga masiva no crea carpetas en Drive sin esta selección.
