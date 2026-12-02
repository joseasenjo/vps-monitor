"""Almacén SQLite: muestras en JSON + estado de las alertas."""
import json
import os
import sqlite3
import time


def connect(path):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS samples(ts INTEGER PRIMARY KEY, heavy INTEGER, data TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS alerts(key TEXT PRIMARY KEY, since INTEGER, message TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    return db


def save(db, metrics, retention_days):
    db.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?)",
               (metrics["ts"], 1 if metrics.get("heavy") else 0, json.dumps(metrics)))
    db.execute("DELETE FROM samples WHERE ts < ?", (int(time.time()) - retention_days * 86400,))
    db.commit()


def latest(db):
    """Última muestra ligera con los datos de la última muestra pesada encima."""
    light = db.execute("SELECT data FROM samples ORDER BY ts DESC LIMIT 1").fetchone()
    if not light:
        return None
    merged = json.loads(light[0])
    heavy = db.execute("SELECT data FROM samples WHERE heavy=1 ORDER BY ts DESC LIMIT 1").fetchone()
    if heavy:
        h = json.loads(heavy[0])
        for k in ("top_dirs", "ssh", "updates", "packages", "certs"):
            if k in h:
                merged[k] = h[k]
        merged["heavy_ts"] = h["ts"]
    return merged


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def history(db, hours=24, max_points=240):
    """Serie de carga, memoria y disco; si hay demasiados puntos, se promedian por tramos."""
    since = int(time.time()) - hours * 3600
    rows = db.execute("SELECT data FROM samples WHERE ts >= ? ORDER BY ts", (since,)).fetchall()
    pts = []
    for (d,) in rows:
        m = json.loads(d)
        pts.append({"ts": m["ts"],
                    "cpu_load": (m.get("load") or {}).get("load1"),
                    "mem_pct": (m.get("memory") or {}).get("used_pct"),
                    "disk_pct": (m.get("disk") or {}).get("used_pct")})
    if len(pts) <= max_points:
        return pts
    step = -(-len(pts) // max_points)
    out = []
    for i in range(0, len(pts), step):
        chunk = pts[i:i + step]
        out.append({"ts": chunk[-1]["ts"], **{k: _avg([p[k] for p in chunk])
                                                for k in ("cpu_load", "mem_pct", "disk_pct")}})
    return out


def active_alerts(db):
    return {k: (since, msg) for k, since, msg in db.execute("SELECT key, since, message FROM alerts")}
