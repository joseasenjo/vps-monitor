#!/bin/bash
# Instala vps-monitor en /opt/vps-monitor. Ejecutar como root desde la carpeta del repositorio.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
command -v python3 >/dev/null || { echo "Falta python3"; exit 1; }

install -d -m 0755 /opt/vps-monitor /var/lib/vps-monitor /etc/vps-monitor
rm -rf /opt/vps-monitor/vpsmonitor
cp -r "$SRC/vpsmonitor" /opt/vps-monitor/
find /opt/vps-monitor -name __pycache__ -prune -exec rm -rf {} +

if [ ! -f /etc/vps-monitor/config.env ]; then
  install -m 0600 "$SRC/deploy/config.env.example" /etc/vps-monitor/config.env
  echo "Creado /etc/vps-monitor/config.env (edítalo para activar alertas)."
fi

for u in collect.service collect.timer heavy.service heavy.timer daily.service daily.timer web.service; do
  install -m 0644 "$SRC/deploy/vps-monitor-$u" /etc/systemd/system/vps-monitor-$u
done
systemctl daemon-reload

# Primera medicion antes de arrancar el panel (crea la base de datos)
(cd /opt/vps-monitor && set -a && . /etc/vps-monitor/config.env && set +a && \
  python3 -m vpsmonitor collect --heavy)

systemctl enable --now vps-monitor-collect.timer vps-monitor-heavy.timer vps-monitor-daily.timer vps-monitor-web.service
echo "Listo. Panel en http://127.0.0.1:8590 (usa un tunel SSH: ssh -L 8590:127.0.0.1:8590 usuario@servidor)"
