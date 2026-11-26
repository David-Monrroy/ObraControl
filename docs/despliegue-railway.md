# ObraControl en Railway

## Acceso

- Aplicación: https://obracontrol-production-b2447801.up.railway.app/
- Cuenta de alojamiento autorizada: **sistemas.lavaservi@gmail.com**.
- Proyecto: **obracontrol-angie**. Un servicio **obracontrol** y un volumen de 0,5 GB.
- Usuario inicial de la aplicación: **admin**.
- La contraseña actual está en `backups/acceso_railway.txt`, fuera del paquete publicado. Es la contraseña de ObraControl, no la de Railway.
- Para cambiarla, ingresa a `/admin/password_change/` después de iniciar sesión.

Se utiliza el crédito de prueba de la cuenta: al desplegar, Railway confirmó 5 USD y 30 días, sin tarjeta ni suscripción de pago. La prueba y el plan Free tienen límites; no equivalen a alojamiento gratuito ilimitado. Según [las condiciones de Railway](https://docs.railway.com/pricing/free-plan), cuando termina la prueba puede ser necesario seleccionar Free y volver a desplegar; Free incluye un cupo mensual y detiene los servicios al agotarlo. Revisa el panel de Railway para el saldo y las condiciones vigentes. No se contrató un plan de pago.

## Configuración aplicada

El modo local continúa usando `obra_control.settings`. El despliegue selecciona `obra_control.settings_production` y conserva la lógica, los modelos y las fórmulas existentes.

- Docker con Python 3.11, Gunicorn y WhiteNoise para estilos, scripts e imágenes.
- Un proceso de servidor con dos hilos y una sola réplica, apropiado para este despliegue pequeño con SQLite.
- Sesión obligatoria para consultar o modificar obras, espacios, estimaciones y reportes.
- HTTPS, cookies seguras, validación CSRF y `DEBUG=False`.
- Secretos y credenciales de arranque en variables de Railway, sin incluirlos en el código.
- Comprobación pública de disponibilidad en `/salud/`, sin datos de obras.
- Suspensión por inactividad activada para reducir consumo.
- Dominio HTTPS generado por Railway; no se necesita GitHub ni dominio comprado.

La configuración del servicio se guardó mediante la API de Railway; no depende de los archivos `railway.json` obsoletos. Los identificadores públicos del despliegue están en `deployment/railway-target.json`; no son credenciales.

## Datos y copias

Se copió la base de datos local mediante la API de respaldo de SQLite, con verificación de integridad. Se conservaron 2 obras, 2 espacios, 5 superficies y 3 estimaciones, además de sus materiales, descuentos y consumos.

La base activa está en **`/data/db.sqlite3`**, dentro del volumen persistente. La copia inicial del paquete solo se restaura cuando ese archivo no existe; un despliegue posterior no lo reemplaza. Las migraciones se ejecutan al iniciar, y el usuario propietario se crea únicamente cuando no existe un superusuario activo. Su contraseña no se restablece en cada actualización.

Al iniciar se crea una copia diaria en `/data/backups/`, conservando hasta siete archivos. Estas copias ayudan a restaurar versiones previas, pero comparten el volumen: para protegerse ante la eliminación del volumen o del proyecto también conviene descargarlas a otro lugar.

Los datos de internet y los datos locales **son independientes** desde el despliegue. Trabajar en el sitio publicado no modifica `db.sqlite3` del computador, y editar localmente no sincroniza automáticamente esos cambios.

No elimines el volumen si necesitas conservar los registros. Para crecer a varias réplicas o más concurrencia, planifica una migración a PostgreSQL.

## Actualizar desde esta carpeta

1. Confirma la cuenta con `railway whoami --json`; debe ser `sistemas.lavaservi@gmail.com`.
2. Ejecuta las pruebas y prepara un paquete limpio:

```powershell
.\.venv\Scripts\python.exe manage.py test --noinput
.\.venv\Scripts\python.exe deployment\prepare.py
```

El segundo comando devuelve una carpeta nueva en `backups/railway-package-...`. Incluye solo el código necesario y una copia inicial consistente de la base local. Excluye credenciales, otras copias, el entorno virtual y documentos de trabajo.

3. Sustituye `<carpeta-del-paquete>` por la ruta devuelta y publica en este servicio:

```powershell
railway up "<carpeta-del-paquete>" --path-as-root --no-gitignore --project 48ca960f-9978-4ef2-b84f-75ca8e7f7184 --environment baaf1dde-38a6-426d-ab72-7a9f8158bafe --service b0a0b3f8-3a1d-497b-a822-bfb9a62e3c94 --detach --json
```

Usa `--no-gitignore` únicamente sobre el paquete limpio preparado por el script. No publiques la carpeta completa con esa opción: contiene documentos y copias privadas.

4. Revisa el estado con `railway deployment list --service obracontrol --json` y comprueba el inicio de sesión y la descarga Excel. La interfaz de Railway también muestra el estado y los registros de ejecución.

## Verificación realizada

- 143 pruebas generales correctas, incluidas siete de acceso y arranque en producción.
- Comprobación de producción de Django sin errores ni advertencias.
- Apertura en Chrome de la dirección pública: ingreso, cierre de sesión, obras, espacios, superficies, estimaciones y reportes.
- Excel publicado con tres hojas y cantidades estimadas/utilizadas coincidentes con la base local; filtros verificados.
- Estilos, imagen del resumen y presentación móvil comprobados.
- Reinicio del servicio realizado: el acceso, los registros y las cantidades del Excel se conservaron y volvieron a verificarse.
- Base de datos local sin modificaciones durante la exportación y las pruebas del sitio publicado.

## Actualización de totales por tipo

Los totales de superficies se agrupan por **tipo y unidad**: Paredes, Pisos y Cielos rasos. Cada grupo aplica únicamente los descuentos de sus superficies. Los registros antiguos de Otros elementos siguen separados y las mediciones pendientes continúan excluidas. Esta separación también se aplica al resumen de superficies del Excel, respetando los mismos filtros y su alcance anterior.

La actualización no requiere migraciones. Pasaron 152 pruebas generales y cuatro comprobaciones en Chrome, incluidas vistas de computador y móvil, descuentos, pisos divididos, múltiples actividades y conservación de desplegables. El Excel de tres hojas se abrió correctamente en Microsoft Excel. Se compararon las huellas de los registros de negocio y las credenciales antes y después del despliegue para confirmar que no se reemplazaron ni alteraron.
