# Aplicación de respuestas de contacto

La encuesta conserva las respuestas y no cambia automáticamente el directorio. La aplicación revisada se realiza mediante `services.agent_contact_updates.apply_response` con un perfil que tenga operación en Agentes y Campañas.

- Solo respuestas reales y enviadas de `agent-contact-v1`; no se aplican pruebas internas.
- Identidad por la clave de invitación y RFC de la entrega original, con una única coincidencia actual en TAIICO. No cruza por nombre.
- El teléfono se guarda en la base canónica de Agentes mediante su actualización normal, con versión del archivo y fingerprint de fila.
- Consentimiento de WhatsApp, disponibilidad del canal, teléfono y fecha de respuesta quedan trazados en AgentAction (`agent_contact_survey_applied`). La referencia de respuesta es un hash, no el enlace portador de la encuesta.
- La repetición de la misma respuesta no vuelve a escribir. Una respuesta anterior no reemplaza una respuesta posterior ya aplicada.
- La preferencia general de comunicaciones permanece intacta y prevalece sobre el consentimiento específico. Cambiar posteriormente el teléfono invalida el consentimiento para el número anterior.
- Agentes muestra el dato de WhatsApp sin permitir reautorizarlo desde un simple clic. No se envía ningún mensaje como parte de esta aplicación.

Aplicación del 16/11/2026: respaldo del directorio, resultado individual y verificación en `.runtime/backups/contact-campaign-20261116/`. La ejecución se protege con un bloqueo local y deja un registro por respuesta; si se interrumpe después de guardar el teléfono, puede reanudarse para completar su evidencia sin duplicar la aplicación.
