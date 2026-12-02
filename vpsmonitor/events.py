"""Eventos puntuales: accesos SSH correctos desde IP nueva y latido externo."""
import re
import subprocess
import time
import urllib.request

LOGIN_RE = re.compile(r"Accepted (\w[\w-]*) for (\S+) from (\S+) port")


def parse_logins(text):
    """Lista de (usuario, ip, método) de las líneas «Accepted ... for X from IP»."""
    return [(m.group(2), m.group(3), m.group(1)) for m in LOGIN_RE.finditer(text)]


def _journal(since):
    try:
        out = subprocess.run(["journalctl", "-u", "ssh", "--since", since, "--no-pager"],
                             capture_output=True, text=True, timeout=30)
        return out.stdout
    except Exception:
        return None


def check_ssh_logins(db, notify, cfg, journal=_journal, now=None):
    """Avisa de accesos desde una IP nunca vista. La primera vez solo memoriza las IP de los últimos 30 días."""
    now = int(now or time.time())
    db.execute("CREATE TABLE IF NOT EXISTS known_ips(ip TEXT PRIMARY KEY, user TEXT, first_seen INTEGER)")
    row = db.execute("SELECT v FROM meta WHERE k='ssh_cursor'").fetchone()
    first_run = row is None
    text = journal("30 days ago" if first_run else f"@{int(row[0])}")
    if text is None:
        return []
    new = []
    for user, ip, method in parse_logins(text):
        if db.execute("SELECT 1 FROM known_ips WHERE ip=?", (ip,)).fetchone():
            continue
        db.execute("INSERT INTO known_ips VALUES (?,?,?)", (ip, user, now))
        new.append((user, ip, method))
    db.execute("INSERT OR REPLACE INTO meta VALUES ('ssh_cursor', ?)", (str(now),))
    db.commit()
    if new and not first_run:
        lines = [f"🔑 Acceso SSH correcto de «{u}» desde una IP nueva: {ip} ({m})" for u, ip, m in new]
        notify(cfg, "vps-monitor: acceso SSH nuevo", "\n".join(lines))
        return new
    return []


def heartbeat(url, opener=urllib.request.urlopen):
    """Avisa a un servicio externo de que seguimos vivos. Devuelve True si respondió."""
    if not url:
        return False
    try:
        opener(url, timeout=10).read()
        return True
    except Exception:
        return False
