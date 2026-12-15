# Piloto local de Contacto con Clientes

Corte del 14 de diciembre de 2026. [Especificación](README.md) · [Plan](plan.md)

## Etapa 0 · Alcance comprobado en el entorno local

La consulta de diagnóstico es de solo lectura. Desde la raíz del repositorio, ejecutar `.venv/bin/python backend/scripts/contact_readiness.py`. No imprime nombres, teléfonos, correos, credenciales ni contenido de mensajes.

| Indicador | Resultado |
|---|---:|
| Clientes activos identificados con póliza elegible | 768 |
| Pólizas GMM / Vida | 1,876 / 542 |
| Teléfono principal normalizable / campo de correo con dirección aparente | 60 / 322 |
| Teléfonos y campos de correo repetidos en el directorio completo | 4 / 43 |
| Seguimientos de Cobranza visibles con alcance central / total | 34 / 41 |
| Cuentas de correo configuradas / con verificación SMTP registrada | 4 / 3 |
| Cuentas cuyo usuario coincide con la dirección remitente | 3 |
| Administrativos con permiso de Contacto en la copia local | 0 de 16 |

Los datos cambian con las bases. Un campo con formato reconocible no acredita que el canal funcione. Los siete seguimientos fuera de alcance permanecen intactos en Cobranza. No se probaron envíos ni conexiones reales. El canal de WhatsApp está en modo de prueba y su configuración está incompleta.

Para el piloto se usa la intersección del alcance de Clientes, MetLife y las bases de Renovaciones de Vida y GMM. Se requieren cliente identificado y activo, póliza vinculada, ramo concordante, ausencia de discrepancia de RFC cuando está disponible y clave 16200, 18412 o 73640. La clave 16190 figura como excepción de envío en Renovaciones, sin transferencia de propiedad. Se excluyen las 234 referencias detectadas para esa clave. SURA y AARCO quedan fuera hasta validar su asignación directa. Operaciones debe confirmar el alcance antes de abrir el piloto.

## Etapa 1 · Qué se puede probar

1. Tras instalar el código y aplicar la migración, en Accesos elegir un administrativo con lectura de Clientes y alcance MetLife. Asignar Lectura u Operación en Contacto con Clientes según su función. Columna del directorio **Permiso_Contacto**. Sin permiso explícito el módulo no aparece. Agentes sin acceso. No se han editado usuarios reales.
2. Entrar a **Contacto con Clientes** en /contacto. Buscar por texto, póliza o cliente. Filtrar por responsable, área, canal, sentido y fechas de Ciudad de México. El nombre abre la cronología del cliente.
3. Abrir un cliente elegible en Clientes o la Bitácora de una póliza MetLife. Usar **Historial de contacto** para consultar el mismo registro. El enlace solo aparece si hay alcance.
4. Con Operación, registrar una llamada con fecha, sentido, área, motivo, resultado y notas. Se exige una póliza elegible para separar asuntos de carteras mixtas. El próximo paso es solo una nota hasta la etapa 3. Los registros manuales no envían comunicaciones.
5. Verificar con datos de prueba que un correo de renovación aceptado para un cliente y destinatario registrado queda visible. Los envíos a agentes, prospectadores, internos o de usuarios ajenos al piloto quedan fuera. Se guardan nombres de adjuntos de renovación. El archivo original continúa en su fuente.

La Bitácora se consulta directamente por ID estable de evento y clave de aseguradora, ramo y póliza. Los avisos con destinatario se contrastan con el directorio actual. Si cambia ese dato, pueden dejar de aparecer en esta vista aunque sigan en la Bitácora. Las nuevas llamadas y renovaciones se guardan en contact_events. La vista siempre vuelve a comprobar la elegibilidad vigente.

## Despliegue y reversión

La base SQLite local quedó en 20261214_0029. Se verificó la integridad de la copia de seguridad en .runtime/contact-backups/before-0029.db, excluida de Git. Se ensayó subida, reversión y nueva subida en una copia temporal. No se hizo despliegue remoto. En otro entorno verificar la base destino y el respaldo, aplicar Alembic hasta 20261214_0029 antes de arrancar los procesos actualizados. Para pausar retirar el permiso y conservar los datos. No degradar una base con historial nuevo, porque la migración inversa elimina la tabla.

Pendientes de validación externa en etapas posteriores quedan la elegibilidad de la línea general, la cobertura de Muse, el acceso a Gmail y la aprobación del tratamiento de datos. El piloto no sincroniza esas fuentes, no opera IA ni genera pendientes. Los ensayos de navegador usaron datos simulados. Las pruebas de API usaron una base aislada.
