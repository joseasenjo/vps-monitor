"""Configuración: variables de entorno (en el servidor, desde /etc/vps-monitor/config.env)."""
import os

DEFAULTS = {
    "VPSMON_DB": "/var/lib/vps-monitor/metrics.db",
    "VPSMON_SERVICES": "ssh,ufw,fail2ban,docker,caddy,unattended-upgrades",
    "VPSMON_DOMAINS": "",            # dominios cuyo certificado se vigila, separados por comas
    "VPSMON_BACKUP_MARKER": "",      # fichero que la copia nocturna toca al terminar
    "VPSMON_BACKUP_MAX_HOURS": "30",
    "VPSMON_DISK_WARN": "80",        # % de disco
    "VPSMON_MEM_WARN": "90",         # % de memoria usada
    "VPSMON_LOAD_WARN": "2.0",       # carga por núcleo (5 min)
    "VPSMON_CERT_WARN_DAYS": "14",
    "VPSMON_RETENTION_DAYS": "30",
    "VPSMON_HEARTBEAT_URL": "",      # URL de «latido» (p. ej. healthchecks.io): se avisa si DEJA de llegar
    "VPSMON_PEERS": "",              # otros servidores: nombre=http://127.0.0.1:8591,otro=http://...
    "VPSMON_BIND": "127.0.0.1",
    "VPSMON_PORT": "8590",
    "VPSMON_TELEGRAM_TOKEN": "",     # secretos: los escribe el usuario en el servidor
    "VPSMON_TELEGRAM_CHAT": "",
    "VPSMON_SMTP_HOST": "",
    "VPSMON_SMTP_PORT": "587",
    "VPSMON_SMTP_USER": "",
    "VPSMON_SMTP_PASS": "",
    "VPSMON_MAIL_FROM": "",
    "VPSMON_MAIL_TO": "",
}


def load(env=None):
    env = os.environ if env is None else env
    cfg = {k: env.get(k, v) for k, v in DEFAULTS.items()}
    cfg["services"] = [s.strip() for s in cfg["VPSMON_SERVICES"].split(",") if s.strip()]
    cfg["domains"] = [s.strip() for s in cfg["VPSMON_DOMAINS"].split(",") if s.strip()]
    peers = {}
    for item in cfg["VPSMON_PEERS"].split(","):
        name, _, url = item.strip().partition("=")
        if name and url.startswith(("http://127.0.0.1:", "http://localhost:")):  # solo locales (túneles)
            peers[name.strip()] = url.strip().rstrip("/")
    cfg["peers"] = peers
    return cfg
