"""Recolección de métricas. Cada función devuelve datos simples y nunca lanza: si algo falla, devuelve None."""
import datetime
import os
import re
import shutil
import socket
import ssl
import subprocess
import time


def _run(cmd, timeout=20):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return out.stdout
    except Exception:
        return None


def parse_meminfo(text):
    vals = {}
    for line in text.splitlines():
        m = re.match(r"(\w+):\s+(\d+)", line)
        if m:
            vals[m.group(1)] = int(m.group(2)) * 1024
    total = vals.get("MemTotal", 0)
    avail = vals.get("MemAvailable", 0)
    swap_t, swap_f = vals.get("SwapTotal", 0), vals.get("SwapFree", 0)
    return {
        "total": total, "available": avail,
        "used_pct": round(100 * (total - avail) / total, 1) if total else None,
        "swap_total": swap_t, "swap_used": swap_t - swap_f,
    }


def parse_ps(text, limit=10):
    rows = []
    for line in text.splitlines()[1:limit + 1]:
        parts = line.split(None, 4)
        if len(parts) >= 5:
            rows.append({"pid": int(parts[0]), "cpu": float(parts[1]), "mem": float(parts[2]),
                         "user": parts[3], "cmd": parts[4][:80]})
    return rows


def parse_dpkg_log(text, since):
    """Paquetes instalados, actualizados o eliminados desde `since` (datetime)."""
    events = []
    for line in text.splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (install|upgrade|remove) (\S+) (\S+) (\S+)", line)
        if not m:
            continue
        when = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        if when >= since:
            events.append({"when": m.group(1), "action": m.group(2), "package": m.group(3).split(":")[0],
                           "version": m.group(5)})
    return events


def parse_docker_ps(text):
    out = []
    for line in text.splitlines():
        parts = line.split("|")
        if len(parts) >= 3:
            out.append({"name": parts[0], "status": parts[1], "restarts": int(parts[2] or 0)})
    return out


def cpu_and_load():
    try:
        l1, l5, l15 = os.getloadavg()
    except (OSError, AttributeError):  # AttributeError: Windows no tiene getloadavg
        return None
    return {"load1": l1, "load5": l5, "load15": l15, "cores": os.cpu_count() or 1}


def memory():
    try:
        with open("/proc/meminfo") as f:
            return parse_meminfo(f.read())
    except OSError:
        return None


def disk(path="/"):
    try:
        u = shutil.disk_usage(path)
        st = os.statvfs(path)
        inodes_used = st.f_files - st.f_ffree
        return {"total": u.total, "used": u.used, "free": u.free,
                "used_pct": round(100 * u.used / u.total, 1),
                "inodes_pct": round(100 * inodes_used / st.f_files, 1) if st.f_files else 0}
    except Exception:
        return None


def top_dirs(paths=("/var/lib/docker", "/var/log", "/home", "/opt", "/srv", "/var/lib/vps-monitor")):
    res = []
    for p in paths:
        if os.path.isdir(p):
            out = _run(["du", "-xsb", p], timeout=60)
            if out:
                res.append({"path": p, "bytes": int(out.split()[0])})
    return sorted(res, key=lambda r: -r["bytes"])


def top_processes(limit=10):
    out = _run(["ps", "-eo", "pid,%cpu,%mem,user,args", "--sort=-%cpu"])
    return parse_ps(out, limit) if out else None


def services(names):
    res = {}
    for n in names:
        out = _run(["systemctl", "is-active", n])
        res[n] = (out or "unknown").strip()
    failed = _run(["systemctl", "--failed", "--no-legend"])
    return {"state": res, "failed_units": [l.split()[0] for l in (failed or "").splitlines() if l.strip()]}


def docker():
    out = _run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.Status}}|{{.State}}"])
    if out is None:
        return None
    items = []
    for line in out.splitlines():
        name, status, state = (line.split("|") + ["", ""])[:3]
        r = _run(["docker", "inspect", "-f", "{{.RestartCount}}", name])
        items.append({"name": name, "status": status, "state": state,
                      "restarts": int((r or "0").strip() or 0)})
    stats = _run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"], timeout=30)
    usage = {}
    for line in (stats or "").splitlines():
        p = line.split("|")
        if len(p) == 3:
            usage[p[0]] = {"cpu": p[1], "mem": p[2]}
    for it in items:
        it.update(usage.get(it["name"], {}))
    return items


def ssh_security():
    failed = _run(["journalctl", "-u", "ssh", "--since", "24 hours ago", "--no-pager"], timeout=30)
    count = None
    if failed is not None:
        count = sum(1 for l in failed.splitlines() if "Failed" in l or "Invalid user" in l)
    f2b = _run(["fail2ban-client", "status", "sshd"])
    banned = None
    if f2b:
        m = re.search(r"Currently banned:\s+(\d+)", f2b)
        banned = int(m.group(1)) if m else None
    return {"failed_24h": count, "banned_now": banned}


def updates():
    out = _run(["apt", "list", "--upgradable"], timeout=60)
    pending = max(0, len(out.strip().splitlines()) - 1) if out else None
    return {"pending": pending, "reboot_required": os.path.exists("/var/run/reboot-required")}


def package_changes(hours=24):
    try:
        with open("/var/log/dpkg.log") as f:
            return parse_dpkg_log(f.read(), datetime.datetime.now() - datetime.timedelta(hours=hours))
    except OSError:
        return None


def time_sync():
    out = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    return None if out is None else out.strip() == "yes"


def cert_days(domain, timeout=8):
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((domain, 443), timeout=timeout) as s:
            with ctx.wrap_socket(s, server_hostname=domain) as t:
                exp = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
        return int((exp - time.time()) // 86400)
    except Exception:
        return None


def backup_age_hours(marker):
    if not marker:
        return None
    try:
        return round((time.time() - os.path.getmtime(marker)) / 3600, 1)
    except OSError:
        return -1  # el fichero no existe: se avisa


def collect(cfg, heavy=False):
    m = {"ts": int(time.time()), "heavy": heavy, "host": socket.gethostname(),
         "load": cpu_and_load(), "memory": memory(), "disk": disk(),
         "processes": top_processes(), "services": services(cfg["services"]),
         "docker": docker(), "time_sync": time_sync(),
         "backup_age_h": backup_age_hours(cfg["VPSMON_BACKUP_MARKER"])}
    if heavy:
        m.update({"top_dirs": top_dirs(), "ssh": ssh_security(), "updates": updates(),
                  "packages": package_changes(),
                  "certs": {d: cert_days(d) for d in cfg["domains"]}})
    return m
