"""Uso: python -m vpsmonitor {collect [--heavy] | serve | daily | test-alert}"""
import sys

from . import alerts, collect, config, events, store, web


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cfg = config.load()
    cmd = argv[0]
    if cmd == "collect":
        heavy = "--heavy" in argv
        m = collect.collect(cfg, heavy=heavy)
        db = store.connect(cfg["VPSMON_DB"])
        store.save(db, m, int(cfg["VPSMON_RETENTION_DAYS"]))
        r = alerts.process(db, store.latest(db), cfg)
        print("alertas activas:", r["active"] or "ninguna")
        for u, ip, _ in events.check_ssh_logins(db, alerts.send, cfg):
            print("acceso SSH nuevo:", u, ip)
        if cfg["VPSMON_HEARTBEAT_URL"]:
            print("latido:", "ok" if events.heartbeat(cfg["VPSMON_HEARTBEAT_URL"]) else "fallo")
        return 0
    if cmd == "serve":
        web.serve(cfg)
        return 0
    if cmd == "daily":
        db = store.connect(cfg["VPSMON_DB"])
        m = store.latest(db)
        if not m:
            print("sin datos")
            return 1
        print("enviado por:", alerts.send(cfg, "vps-monitor: resumen diario", alerts.daily_summary(m)) or "ningún canal")
        return 0
    if cmd == "test-alert":
        print("enviado por:", alerts.send(cfg, "vps-monitor", "Aviso de prueba") or "ningún canal configurado")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
