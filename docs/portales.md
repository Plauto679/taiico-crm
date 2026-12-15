# Portales

En **Accesos**, el permiso de Lectura permite a un administrativo consultar todas las cuentas y mostrar una contraseña por 20 segundos. Operación permite además agregar, editar, eliminar y habilitar automatizaciones. El directorio es global y no se divide por promotoría. Mientras no exista la columna `Permiso_Portales`, solo los administradores centrales reciben Operación. Los perfiles de agente no pueden abrir el módulo.

Cada automatización tiene una cuenta designada. MetLife Agentes permite habilitar Cobranza y Renovaciones por separado. MetLife anterior y SURA tienen acceso para Renovaciones. MetLife Cotizaciones queda en uso manual hasta instalar e integrar su adaptador. Agregar una cuenta adicional no le concede acceso automático a ningún proceso.

En **Página web** guarda la dirección HTTPS de inicio de sesión sin credenciales ni enlaces temporales. Pulsa el dominio en la tarjeta para abrirlo en otra pestaña. Modificar el enlace de uso manual no cambia el destino de los agentes.

El formulario guarda datos sin iniciar sesión en la aseguradora. Si cambia el usuario del portal, cierra la sesión anterior en Chrome antes del siguiente trabajo de MetLife. Deshabilitar el agente impide nuevas ejecuciones, incluso con una sesión persistente. No interrumpe trabajos que ya comenzaron.

## Instalación y recuperación

1. Desde la raíz del proyecto y con el entorno Python activado, ejecuta `python -m alembic upgrade head`.
2. En instalaciones con datos anteriores, ejecuta una sola vez `python backend/scripts/import_portales.py`. Importa pares completos desde el entorno, verifica el descifrado y conserva cuentas existentes. No lo programes como tarea periódica porque podría volver a crear cuentas eliminadas.
3. Respalda la llave de cifrado por separado de la base de datos en un gestor de secretos. De forma predeterminada se crea en `local-secrets/portales.key`. Si hay varios servidores, configura la misma llave Fernet en `PORTAL_ENCRYPTION_KEY` para la API, la importación y los trabajos. Cambiar la llave sin volver a cifrar deja las cuentas ilegibles.
4. Tras verificar los valores importados, retira los pares de usuario y contraseña anteriores del entorno. Reinicia los procesos con la nueva versión. Conserva las variables de programación y los selectores de los portales.

La API registra las consultas de contraseña y los cambios en Logs sin registrar el contenido del formulario. Los adaptadores resuelven los secretos dentro del servidor. No se deben incluir en instrucciones de modelos ni en respuestas de herramientas de IA.
