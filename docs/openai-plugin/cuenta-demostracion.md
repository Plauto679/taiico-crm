# Cuenta aislada para revisión del MCP

Preparada el 9 de diciembre de 2026. Solo datos sintéticos, sin acceso a producción.

## Identidad y aislamiento

Usuario reservado: openai-review@demo.taiico.invalid. La contraseña aleatoria está exclusivamente en `.runtime/mcp/review/reviewer-credentials.txt` y en el Excel privado `.runtime/mcp/review/users.xlsx`; ambos con modo 0600 y excluidos de Git. No incluirlos en el ZIP, grabaciones o conversaciones. Entregar credenciales mediante los campos privados del portal.

Se conserva el lector de usuarios y contraseñas Excel del CRM, usando un libro independiente para la cuenta de revisión. El Excel de usuarios reales no se modifica. Esta identidad solo es válida en OAuth externo, no en el login normal del CRM. Ruta configurable mediante MCP_REVIEW_USERS_PATH; sin configuración o con archivo ausente/corrupto el acceso se deniega. No hay fallback al directorio ni consultas de producción.

El perfil es agente, sin promotorías reales, RFC técnico DEMO-ONLY y aseguradora MetLife. Solo permite lectura de pólizas, renovaciones, cobranza y pendientes. No puede cambiar a administrador ni obtener permisos adicionales a través del Excel: se rechaza un perfil incompatible. Los permisos delegados se validan antes de seleccionar la fuente ficticia.

La fuente reserva registros 001–006 para el revisor y un registro 007 de otro propietario ficticio para probar aislamiento. Los resultados identifican expresamente la demostración. Cambiar el nombre de usuario desde argumentos no está permitido por el contrato de herramientas.

## Resultados esperados

| Consulta | Resultado |
|---|---|
| Acceso | Cinco herramientas, solo lectura, aviso de demostración |
| Pólizas vigentes, límite 5 | DEMO-ML-001 a DEMO-ML-005; moneda no definida, no sumar primas |
| Póliza cancelada | DEMO-ML-006 |
| Renovaciones MetLife, diciembre 2026 | Seis, con vencimientos 11–16 de diciembre |
| Cobranza VIDA, diciembre 2026 | Tres, Pagado Hasta 1–3 de diciembre, moneda MXN; primas no son deuda |
| Pendientes commercial, diciembre 2026 | Seis, vencimientos 11–16 de diciembre |
| Póliza DEMO-ML-007 | Sin registros: otro propietario ficticio |

## Acceso y mantenimiento

En ChatGPT abrir TAIICO CRM → Conectar/Instalar y utilizar estas credenciales exclusivamente en taiico-crm.com. Para los casos positivos autorizar los cinco permisos. No requiere códigos SMS, MFA ni acceso a correos. No intentar iniciar sesión en la portada del CRM con esta cuenta.

Gestionar y revocar desde https://taiico-crm.com/api/external/connections con las mismas credenciales. La contraseña se verifica en cada solicitud sin caché de producción. Cambiarla invalida las autorizaciones existentes. Quitar MCP_REVIEW_USERS_PATH y reiniciar deshabilita la cuenta; conservarla disponible durante las revisiones.

Provisionamiento inicial: `.venv/bin/python scripts/prepare-mcp-review.py`. No sobrescribe una cuenta ya creada.

Prueba reproducible contra HTTPS público: `.venv/bin/python scripts/check-mcp-review-live.py`. Revoca todas las conexiones de la cuenta ficticia al terminar: no ejecutarla mientras se usa esa cuenta en ChatGPT. El informe no contiene contraseñas, códigos o tokens y se guarda en output/plugin-preparation/review-live-results.json. Esta prueba HTTP no sustituye pruebas del modelo dentro de ChatGPT.

## Corrección detectada en navegador

Chrome impedía el retorno OAuth porque form-action solo permitía self. La primera autorización podía consumirse sin retornar; un segundo clic mostraba formulario inválido. El formulario ahora añade exclusivamente el callback registrado de su aplicación a CSP; gestión mantiene self, se rechazan retornos no registrados y se conservan PKCE, CSRF, validación de origen y cookies seguras. La prueba del navegador completó el retorno a ChatGPT tras la corrección.
