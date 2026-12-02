import datetime
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from vpsmonitor import alerts, collect, config, store, web

MEMINFO = "MemTotal: 8000000 kB\nMemAvailable: 2000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n"
PS = "PID %CPU %MEM USER COMMAND\n12 55.0 3.1 root /usr/bin/python3 app.py\n7 1.0 0.2 www caddy run\n"
DPKG = ("2026-12-02 10:00:00 install curl:amd64 <none> 8.5.0\n"
        "2026-12-02 10:05:00 upgrade openssl:amd64 3.0.1 3.0.2\n"
        "2026-11-20 10:00:00 install old:amd64 <none> 1.0\n"
        "2026-12-02 10:06:00 status installed x:amd64 1\n")


def sample(**over):
    m = {"ts": 1_800_000_000, "heavy": False,
         "load": {"load1": 0.1, "load5": 0.1, "load15": 0.1, "cores": 4},
         "memory": {"total": 8, "available": 6, "used_pct": 25.0, "swap_total": 0, "swap_used": 0},
         "disk": {"total": 100, "used": 10, "free": 90, "used_pct": 10.0, "inodes_pct": 4.0},
         "services": {"state": {"ssh": "active"}, "failed_units": []},
         "docker": [], "time_sync": True, "backup_age_h": None}
    m.update(over)
    return m


class Parsers(unittest.TestCase):
    def test_meminfo(self):
        m = collect.parse_meminfo(MEMINFO)
        self.assertEqual(m["used_pct"], 75.0)

    def test_ps(self):
        rows = collect.parse_ps(PS)
        self.assertEqual(rows[0]["pid"], 12)
        self.assertEqual(rows[0]["cmd"], "/usr/bin/python3 app.py")

    def test_dpkg_filters_old_and_status(self):
        ev = collect.parse_dpkg_log(DPKG, datetime.datetime(2026, 12, 1))
        self.assertEqual([e["package"] for e in ev], ["curl", "openssl"])

    def test_collect_never_raises(self):
        cfg = config.load({})
        m = collect.collect(cfg)
        self.assertIn("ts", m)


class Rules(unittest.TestCase):
    cfg = config.load({})

    def test_healthy_has_no_alerts(self):
        self.assertEqual(alerts.evaluate(sample(), self.cfg), {})

    def test_disk_service_backup_cert(self):
        m = sample(disk={"total": 100, "used": 90, "free": 10, "used_pct": 90.0, "inodes_pct": 4.0},
                   services={"state": {"caddy": "failed"}, "failed_units": ["x.service"]},
                   backup_age_h=50.0, certs={"example.test": 3},
                   updates={"pending": 0, "reboot_required": True})
        keys = set(alerts.evaluate(m, self.cfg))
        self.assertEqual(keys, {"disk", "service:caddy", "failed:x.service", "backup", "cert:example.test", "reboot"})

    def test_container_restarts(self):
        m = sample(docker=[{"name": "a", "state": "running", "status": "Up", "restarts": 5},
                           {"name": "b", "state": "exited", "status": "Exited (1)", "restarts": 0}])
        self.assertEqual(set(alerts.evaluate(m, self.cfg)), {"restarts:a", "container:b"})


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "m.db")
        self.cfg = config.load({"VPSMON_DB": self.path})
        self.db = store.connect(self.path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_alert_only_when_new_and_when_resolved(self):
        sent = []
        notify = lambda cfg, s, b: sent.append(b)
        bad = sample(services={"state": {"ssh": "failed"}, "failed_units": []})
        alerts.process(self.db, bad, self.cfg, notify)
        alerts.process(self.db, bad, self.cfg, notify)      # sigue igual: no repite
        self.assertEqual(len(sent), 1)
        alerts.process(self.db, sample(), self.cfg, notify)  # resuelto: avisa una vez
        self.assertEqual(len(sent), 2)
        self.assertIn("Resuelto", sent[1])

    def test_latest_merges_heavy_and_retention(self):
        store.save(self.db, sample(ts=1_800_000_000, heavy=True, top_dirs=[{"path": "/var", "bytes": 5}]), 36500)
        store.save(self.db, sample(ts=1_800_000_060), 36500)
        m = store.latest(self.db)
        self.assertEqual(m["ts"], 1_800_000_060)
        self.assertEqual(m["top_dirs"][0]["path"], "/var")
        store.save(self.db, sample(ts=1_000_000_000), 36500)  # muestra antigua (año 2001)
        store.save(self.db, sample(ts=1_800_000_120), 30)     # retención 30 días: la antigua se borra
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM samples WHERE ts=1000000000").fetchone()[0], 0)

    def test_web_readonly_api(self):
        store.save(self.db, sample(ts=int(__import__("time").time())), 30)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(self.path))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            self.assertIn("vps-monitor", urllib.request.urlopen(base + "/").read().decode())
            self.assertEqual(json.load(urllib.request.urlopen(base + "/api/latest"))["disk"]["used_pct"], 10.0)
            self.assertEqual(len(json.load(urllib.request.urlopen(base + "/api/history"))), 1)
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + "/api/otro")
            self.assertEqual(e.exception.code, 404)
            with self.assertRaises(urllib.error.HTTPError) as e:   # no hay escritura
                urllib.request.urlopen(urllib.request.Request(base + "/", method="POST"))
            self.assertEqual(e.exception.code, 501)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
