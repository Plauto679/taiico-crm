# Finanzas en MCP y Plauto

2026-12-13. Nuevo consentimiento `finance:read`, con permiso vigente de lectura
(o de operación) en el módulo `finanzas`. Reutiliza los servicios que usa la UI;
el módulo actual autoriza Finanzas a nivel de módulo, sin una ACL por empresa.
TLA/TS/CONSOLIDADO son filtros de consulta, no límites de autorización adicionales.
No modifica el perfil de Pamela ni las autorizaciones ya emitidas.

Herramientas de solo lectura:
- `get_finance_overview`: ingresos, egresos, flujo neto, saldos registrados,
  serie mensual y estado de fuentes. Fechas obligatorias inclusivas.
- `list_finance_movements`: movimientos reales con empresa, banco, fechas,
  búsqueda, categoría y páginas de hasta 100 registros.
- `get_finance_cash_flow`: proyecciones activas por empresa, escenario y horizonte
  de 7 a 730 días, con paginación. No equivale a pagos realizados.

No se exponen cuentas/CLABE, rutas de archivos ni errores internos de las fuentes.
La información procede del registro del CRM; no consulta saldos bancarios en vivo.
No convierte divisas. La serie mensual tiene un máximo de 12 meses.
No se habilitan operaciones de escritura, facturas, clasificación ni presupuestos.
El usuario de demostración permanece excluido de Finanzas reales.

Pamela debe iniciar una nueva autorización y comprobar que aparezca
“Consultar Finanzas: ingresos, egresos y flujo proyectado”. Si ChatGPT conserva
los scopes anteriores, agregar `finance:read` a los ámbitos predeterminados en
los ajustes OAuth de su aplicación y volver a conectar. No ampliar grants viejos.

Ejemplos: “Consulta ingresos, egresos y flujo neto de TLA del 1 al 13 de diciembre
 de 2026”; “Lista los egresos registrados de BBVA en ese periodo”; “Consulta las
proyecciones de TLA para los próximos 90 días, escenario base”.

Las pruebas usan SQLite aislada y datos ficticios: totales, filtros por empresa,
paginación, validación de entradas, consentimiento, permisos vigentes y revocación.
Pendiente la prueba final desde la cuenta de ChatGPT de Pamela.
