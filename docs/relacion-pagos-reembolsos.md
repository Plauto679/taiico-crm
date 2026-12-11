# Relación de pagos de reembolsos

Disponible únicamente en Pendientes > Siniestros > Reembolso. Seleccionar solicitud del asegurado y finiquito (PDF/JPG/PNG) del expediente vinculado. Se incluyen subcarpetas. Los archivos se cargan desde Integración del expediente con el historial y los permisos existentes.

El botón Analizar y comparar lee ambos documentos: OCR local (Apple Vision) y reglas deterministas por etiquetas y coordenadas. No llama a OpenAI ni a otras APIs de IA, y no existe fallback remoto. Solo descarga de Drive los documentos seleccionados, como el resto del expediente. Los formatos que no pueden reconocerse quedan para revisión, sin inventar cifras. Máximo 25 MB y 20 páginas por archivo. Guarda resultado con huellas, versiones, usuario, fecha y evidencia por página en `.runtime/pending-payments`, con permisos de archivo 0600. No modifica documentos, estatus ni pagos. No envía correos.

Los resultados son borradores para revisión. Una cifra ausente nunca equivale a cero. Las coincidencias automáticas exigen factura única o concepto literal único sin factura; las ambiguas permanecen separadas. Las deducciones globales no se distribuyen entre conceptos. Se conservan explícitamente Reclamado, No cubierto y Pagado del Desglose de Gastos. Si el desglose supera el neto total, se conservan sus columnas y no se presentan como neto por concepto. Discrepancias de identidad o moneda impiden calcular diferencias. Cada selección se valida contra la carpeta autorizada antes y después de procesar; una modificación de archivos invalida la vigencia del resultado.

Para ver un ejemplo real, localizar el folio Titán 1761628, registro 2026-09-07 12:39. La solicitud y finiquito contienen diferencias de identificadores: deben mostrarse para revisión y no corregirse por suposición.

La versión inicial usó OpenAI para el ejemplo real. A partir de esta revisión, los resultados llevan engine=local-ocr-v1; los anteriores se identifican en pantalla y se marcan para regeneración local. No se borran registros previos por este cambio.
