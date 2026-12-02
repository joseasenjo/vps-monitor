"""Reglas de alerta y envío (Telegram y/o correo). Solo avisa al aparecer y al resolverse un problema."""
import json
import smtplib
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage

from . import store


def gb(n):
    return f"{n / 1024 ** 3:.1f} GB"


def evaluate(m, cfg):
    """Devuelve {clave: mensaje} con los problemas activos."""
    p = {}
    d = m.get("disk")
    if d and d["used_pct"] >= float(cfg["VPSMON_DISK_WARN"]):
        p["disk"] = f"Disco al {d['used_pct']} % (libres {gb(d['free'])})"
    if d and d["inodes_pct"] >= 90:
        p["inodes"] = f"Inodos al {d['inodes_pct']} %"
    mem = m.get("memory")
    if mem and mem["used_pct"] is not None and mem["used_pct"] >= float(cfg["VPSMON_MEM_WARN"]):
        p["memory"] = f"Memoria al {mem['used_pct']} %"
    ld = m.get("load")
    if ld and ld["load5"] / ld["cores"] >= float(cfg["VPSMON_LOAD_WARN"]):
        p["load"] = f"Carga alta: {ld['load5']:.2f} en {ld['cores']} núcleos"
    sv = m.get("services") or {}
    for name, state in (sv.get("state") or {}).items():
        if state != "active":
            p[f"service:{name}"] = f"Servicio {name}: {state}"
    for u in sv.get("failed_units") or []:
        p[f"failed:{u}"] = f"Unidad fallida: {u}"
    for c in m.get("docker") or []:
        if c.get("state") not in ("running",):
            p[f"container:{c['name']}"] = f"Contenedor {c['name']}: {c.get('status')}"
        elif c.get("restarts", 0) >= 3:
            p[f"restarts:{c['name']}"] = f"Contenedor {c['name']} reiniciado {c['restarts']} veces"
    if m.get("time_sync") is False:
        p["time"] = "Reloj sin sincronizar"
    up = m.get("updates") or {}
    if up.get("reboot_required"):
        p["reboot"] = "Reinicio pendiente por actualizaciones"
    for dom, days in (m.get("certs") or {}).items():
        if days is None:
            p[f"cert:{dom}"] = f"No se pudo leer el certificado de {dom}"
        elif days <= int(cfg["VPSMON_CERT_WARN_DAYS"]):
            p[f"cert:{dom}"] = f"Certificado de {dom} caduca en {days} días"
    age = m.get("backup_age_h")
    if age is not None:
        if age < 0:
            p["backup"] = "No existe el marcador de la copia de seguridad"
        elif age > float(cfg["VPSMON_BACKUP_MAX_HOURS"]):
            p["backup"] = f"La última copia tiene {age} h"
    return p


def send(cfg, subject, body):
    """Envía por los canales configurados. Devuelve la lista de canales que funcionaron."""
    ok = []
    if cfg["VPSMON_TELEGRAM_TOKEN"] and cfg["VPSMON_TELEGRAM_CHAT"]:
        try:
            data = urllib.parse.urlencode({"chat_id": cfg["VPSMON_TELEGRAM_CHAT"],
                                           "text": f"{subject}\n{body}"}).encode()
            urllib.request.urlopen(
                f"https://api.telegram.org/bot{cfg['VPSMON_TELEGRAM_TOKEN']}/sendMessage", data, timeout=15)
            ok.append("telegram")
        except Exception:
            pass
    if cfg["VPSMON_SMTP_HOST"] and cfg["VPSMON_MAIL_TO"]:
        try:
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = subject, cfg["VPSMON_MAIL_FROM"], cfg["VPSMON_MAIL_TO"]
            msg.set_content(body)
            with smtplib.SMTP(cfg["VPSMON_SMTP_HOST"], int(cfg["VPSMON_SMTP_PORT"]), timeout=20) as s:
                s.starttls()
                if cfg["VPSMON_SMTP_USER"]:
                    s.login(cfg["VPSMON_SMTP_USER"], cfg["VPSMON_SMTP_PASS"])
                s.send_message(msg)
            ok.append("correo")
        except Exception:
            pass
    return ok


def process(db, m, cfg, notify=send):
    """Compara con el estado guardado y avisa solo de lo nuevo y de lo resuelto."""
    now = evaluate(m, cfg)
    before = store.active_alerts(db)
    new = {k: v for k, v in now.items() if k not in before}
    gone = {k: before[k][1] for k in before if k not in now}
    lines = [f"⚠ {v}" for v in new.values()] + [f"✔ Resuelto: {v}" for v in gone.values()]
    if lines:
        notify(cfg, "vps-monitor", "\n".join(lines))
    for k, v in new.items():
        db.execute("INSERT OR REPLACE INTO alerts VALUES (?,?,?)", (k, int(time.time()), v))
    for k in gone:
        db.execute("DELETE FROM alerts WHERE key=?", (k,))
    db.commit()
    return {"new": list(new), "resolved": list(gone), "active": list(now)}


def daily_summary(m):
    d, mem, ld = m.get("disk") or {}, m.get("memory") or {}, m.get("load") or {}
    lines = ["Resumen diario del servidor",
             f"Disco: {d.get('used_pct')} %  Memoria: {mem.get('used_pct')} %  Carga 5 min: {ld.get('load5')}"]
    ssh = m.get("ssh") or {}
    lines.append(f"SSH: {ssh.get('failed_24h')} intentos fallidos en 24 h, {ssh.get('banned_now')} IP bloqueadas")
    up = m.get("updates") or {}
    lines.append(f"Actualizaciones pendientes: {up.get('pending')}")
    pk = m.get("packages") or []
    lines.append(f"Paquetes cambiados en 24 h: {len(pk)}")
    for c in m.get("docker") or []:
        lines.append(f"Contenedor {c['name']}: {c.get('status')}")
    return "\n".join(lines)
