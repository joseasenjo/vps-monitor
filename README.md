# vps-monitor

Monitor pequeño para un servidor Linux (VPS) con Docker. Solo Python 3 y su biblioteca estándar: sin dependencias, sin base de datos que instalar, sin agente externo.

## Qué mide

- CPU (carga), memoria, disco e inodos, con historial de 30 días.
- Procesos que más consumen y carpetas que más ocupan.
- Estado de servicios (`systemctl`), unidades fallidas y contenedores Docker (estado, reinicios, CPU y memoria).
- Paquetes instalados, actualizados o eliminados en las últimas 24 h, actualizaciones pendientes y reinicio pendiente.
- Intentos fallidos de SSH e IP bloqueadas por fail2ban.
- Caducidad de certificados de tus dominios, sincronización del reloj y antigüedad de la última copia de seguridad.

## Alertas

Avisa por Telegram y/o correo **solo cuando aparece un problema y cuando se resuelve** (sin repetir cada minuto), y envía un resumen diario a las 08:00. Las alertas son opcionales: sin configurar, el panel funciona igual.

## Seguridad y disponibilidad

- **Acceso SSH nuevo:** avisa cuando alguien entra con éxito desde una IP nunca vista (la primera ejecución memoriza las IP de los últimos 30 días y no avisa).
- **Latido externo:** si configuras `VPSMON_HEARTBEAT_URL` (por ejemplo un check gratuito de healthchecks.io), el servidor lo visita cada minuto y ese servicio te avisa cuando **deja** de llegar, es decir, cuando el servidor se cae del todo, algo que el propio monitor no puede detectar.

## Panel

Página de solo lectura que escucha únicamente en `127.0.0.1:8590`. Se consulta con un túnel SSH:

```
ssh -L 8590:127.0.0.1:8590 usuario@servidor
```

y luego `http://127.0.0.1:8590`. Desde ahí puedes elegir el periodo (24 h, 7 o 30 días), **descargar un informe** de estado en texto o **imprimirlo como PDF**, y, si configuras `VPSMON_PEERS`, cambiar entre varios servidores (cada uno con su propio panel, alcanzado por un túnel SSH local; solo se aceptan direcciones `127.0.0.1`). No hay inicio de sesión porque no es accesible desde fuera; si algún día lo publicas, ponlo detrás de un proxy con autenticación.

## Instalación

En el servidor, como root, desde la carpeta del repositorio:

```
sudo bash deploy/install.sh
```

Después edita `/etc/vps-monitor/config.env` (permisos 600) para activar alertas, dominios o la vigilancia de copias. Los secretos se escriben ahí, en el servidor; nunca en el repositorio.

Recolecta como root (necesita leer Docker y fail2ban); el panel corre como usuario temporal sin privilegios y con la base de datos en solo lectura.

## Pruebas

```
python -m unittest discover -s tests -t .
```

Las pruebas usan datos ficticios y no tocan el sistema.

## Licencia

MIT: puedes usarlo, copiarlo y modificarlo libremente, también en empresas. Ver [LICENSE](LICENSE).

## Límites

- Pensado para un servidor con Ubuntu/Debian y systemd.
- No sustituye a un sistema de monitorización externo: si el servidor se cae del todo, no puede avisarte. Para eso conviene un comprobador externo (por ejemplo un servicio gratuito de «uptime»).
- No hace copias de seguridad; solo vigila que existan.
