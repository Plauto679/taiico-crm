# Preparación final — 9 de diciembre de 2026

## Video

Original conservado: `~/Downloads/Screen Recording 2026-12-09 at 13.32.13.mov` (16:32.85, H.264, sin audio).

Copia: `output/plugin-preparation/taiico-demo-revision-2026-12-09.mp4` (aproximadamente 1:37). Conserva los segmentos originales 15–44, 72–115, 163–175 y 320–335 segundos, en orden y a velocidad normal. Excluye esperas largas, formulario final y barras del navegador; no añade respuestas ni resultados. Se verificó decodificación completa y fotogramas de consultas, restricciones y reconexión. Se comprobó reproducción en QuickTime de la primera copia antes de ajustar el tramo final. Trazabilidad y hashes: `output/plugin-preparation/video-review/review.json`.

Cobertura: consultas reales con cuenta sintética, restricciones de escritura/credenciales y mensaje de reconexión tras revocar. El clic de revocación en Mis conexiones ocurrió en otra pestaña y no quedó visible en la grabación. La captura separada y los registros documentan ese paso; no presentarlos como parte filmada. El inicio de sesión completo tampoco queda documentado en esta copia.

Video publicado con autorización en TAIICO: https://taiico-crm.com/static/taiico-review-2b7e0deeaaacb0d7b7a0dcb2c11932d1/index.html

Se comprobó HTTP 200 sin cookies, hash idéntico al MP4 local, solicitudes parciales HTTP 206 y reproducción en navegador. Página no listada con meta robots noindex/nofollow/noarchive; cualquiera con el enlace puede abrirla. La URL ya está en review.demo_recording_url del ZIP. Se retiró una primera copia al detectar un tramo ajeno de la ventana de trabajo; su antigua URL devuelve 404. El original permanece local.

## Paquete preparado

- Identidad conservada: dev-6b197c1ba3348191bcabba94ee0646d9, versión pública borrador 1.0.1.
- Publicador Alberto Alfaro Mendoza; México; sin compras ni pagos.
- Soporte: alberto.alfaro@taiico.com. Responsable: T&M2, LIFE ADVISORS, AGENTE DE SEGUROS SA DE CV.
- Logo y cinco casos positivos/tres negativos incluidos; cuenta sintética independiente del Excel de producción.
- Sitio, soporte, aviso y términos respondieron HTTP 200 al verificarlos.
- ZIP permite solamente plugin.json, mcp.json y assets/taiico-logo.png. No contiene la cuenta ni su contraseña.
- Generador admite `--verified-demo-url` para incorporar una URL HTTPS estable después de comprobar acceso anónimo. Sin URL sigue siendo borrador.

## Acceso del revisor — cargar únicamente en campos privados del portal

Usar las credenciales de `.runtime/mcp/review/reviewer-credentials.txt`. Nunca copiarlas al manifiesto, descripción pública, video o chat.

Texto de instrucciones sin secretos:

> Connect TAIICO CRM using OAuth from ChatGPT. Enter the dedicated reviewer credentials on the TAIICO authorization page and authorize all five read-only scopes. This account uses isolated synthetic data, has no access to production customers and requires no email code or registration. Run the supplied December 2026 test cases. Revoke access at https://taiico-crm.com/api/external/connections and retry a fresh query to verify reconnection is required. Reconnect with the same reviewer credentials for subsequent tests. The account cannot sign in to the normal production CRM login.

## Lo que aún debe verificarse

1. Completado: URL anónima del video verificada y ZIP regenerado.
2. iOS/Android reales: localizar el plugin, autorizar en navegador móvil, volver a ChatGPT, consultar datos ficticios y revocar. Las pruebas responsive no sustituyen estas pruebas. Registrar resultados por dispositivo; no afirmar compatibilidad móvil verificada antes de ejecutarlas.
3. Portal: identidad y dominio, carga como borrador, importación de metadatos, configuración OAuth y conexión del servidor exacto, escaneo y ejecución de los ocho casos contra la versión guardada. La extensión OAuth necesita validación específica del portal porque el esquema MCP genérico 1.0.0 rechaza extensions.
4. Declaraciones legales y de políticas por el publicador autorizado. Cargar credenciales en campos privados.
5. Revisar errores del portal y enviar solamente cuando no queden bloqueos. Envío a revisión y publicación son acciones distintas.

Estado: video alojado y verificado; paquete borrador con URL de demo. No enviado ni publicado en el directorio.
