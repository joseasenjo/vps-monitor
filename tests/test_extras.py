import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from vpsmonitor import config, events, report, store, web
from tests.test_monitor import sample

JOURNAL1 = ("Dec 02 10:00:00 h sshd[1]: Accepted publickey for deploy from 203.0.113.5 port 5000 ssh2: ED25519 SHA256:x\n"
            "Dec 02 10:01:00 h sshd[2]: Failed password for root from 198.51.100.9 port 1 ssh2\n")
JOURNAL2 = ("Dec 03 09:00:00 h sshd[3]: Accepted publickey for deploy from 203.0.113.5 port 6000 ssh2: ED25519 SHA256:x\n"
            "Dec 03 09:05:00 h sshd[4]: Accepted publickey for root from 192.0.2.77 port 7000 ssh2: ED25519 SHA256:y\n")


class Events(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = store.connect(os.path.join(self.tmp.name, "m.db"))
        self.cfg = config.load({})

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_parse_logins_ignores_failures(self):
        self.assertEqual(events.parse_logins(JOURNAL1), [("deploy", "203.0.113.5", "publickey")])

    def test_first_run_seeds_without_alert_then_new_ip_alerts(self):
        sent = []
        notify = lambda cfg, s, b: sent.append(b)
        events.check_ssh_logins(self.db, notify, self.cfg, journal=lambda since: JOURNAL1)
        self.assertEqual(sent, [])                                   # primera vez: solo memoriza
        new = events.check_ssh_logins(self.db, notify, self.cfg, journal=lambda since: JOURNAL2)
        self.assertEqual([ip for _, ip, _ in new], ["192.0.2.77"])    # la IP conocida no avisa
        self.assertIn("192.0.2.77", sent[0])
        events.check_ssh_logins(self.db, notify, self.cfg, journal=lambda since: JOURNAL2)
        self.assertEqual(len(sent), 1)                               # no repite

    def test_journal_unavailable_is_safe(self):
        self.assertEqual(events.check_ssh_logins(self.db, lambda *a: None, self.cfg, journal=lambda s: None), [])

    def test_heartbeat(self):
        class R:
            def read(self): return b"OK"
        self.assertTrue(events.heartbeat("http://x", opener=lambda u, timeout: R()))
        self.assertFalse(events.heartbeat(""))

        def boom(u, timeout): raise OSError()
        self.assertFalse(events.heartbeat("http://x", opener=boom))


class Config(unittest.TestCase):
    def test_peers_only_local(self):
        cfg = config.load({"VPSMON_PEERS": "a=http://127.0.0.1:8591,b=http://evil.example.com/x,c=file:///etc/passwd"})
        self.assertEqual(cfg["peers"], {"a": "http://127.0.0.1:8591"})


class History(unittest.TestCase):
    def test_downsample_and_report(self):
        tmp = tempfile.TemporaryDirectory()
        db = store.connect(os.path.join(tmp.name, "m.db"))
        now = int(time.time())
        for i in range(1000):
            store.save(db, sample(ts=now - i * 60), 30)
        pts = store.history(db, 24 * 30, max_points=100)
        self.assertLessEqual(len(pts), 100)
        self.assertEqual(pts[0]["cpu_load"], 0.1)
        text = report.build(sample(host="srv1", ssh={"failed_24h": 3, "banned_now": 1}), ["Disco al 90 %"])
        self.assertIn("srv1", text)
        self.assertIn("Disco al 90 %", text)
        self.assertIn("Designed by jlasenjo", text)
        db.close()
        tmp.cleanup()


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


class Panels(unittest.TestCase):
    def test_report_history_hours_and_peer_proxy(self):
        tmp = tempfile.TemporaryDirectory()
        paths = []
        for name, load in (("a.db", 0.1), ("b.db", 0.9)):
            p = os.path.join(tmp.name, name)
            db = store.connect(p)
            m = sample(ts=int(time.time()), host=name)
            m["load"]["load1"] = load
            store.save(db, m, 30)
            db.close()
            paths.append(p)
        peer, peer_url = serve(web.make_handler(paths[1]))
        main, main_url = serve(web.make_handler(paths[0], {"b": peer_url}))
        try:
            self.assertIn("a.db", urllib.request.urlopen(main_url + "/report.txt").read().decode())
            self.assertEqual(json.load(urllib.request.urlopen(main_url + "/api/peers")), ["b"])
            self.assertEqual(json.load(urllib.request.urlopen(main_url + "/peer/b/api/latest"))["host"], "b.db")
            self.assertEqual(json.load(urllib.request.urlopen(main_url + "/api/history?hours=720"))[0]["cpu_load"], 0.1)
            self.assertEqual(json.load(urllib.request.urlopen(main_url + "/api/history?hours=abc"))[0]["cpu_load"], 0.1)
            for bad in ("/peer/zzz/api/latest", "/peer/b/etc/passwd", "/peer/b/api/latest/../../x"):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(main_url + bad)
                self.assertEqual(e.exception.code, 404, bad)
        finally:
            for s in (peer, main):
                s.shutdown()
                s.server_close()
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
