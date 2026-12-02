"""Informe de estado en texto plano (se descarga desde el panel; imprimible como PDF desde el navegador)."""
import datetime


def gb(n):
    return "—" if n is None else f"{n / 1024 ** 3:.1f} GB"


def build(m, active_alerts=None):
    when = datetime.datetime.fromtimestamp(m["ts"]).strftime("%d/%m/%Y %H:%M")
    d, mem, ld = m.get("disk") or {}, m.get("memory") or {}, m.get("load") or {}
    L = [f"INFORME DE ESTADO DEL SERVIDOR {m.get('host', '')}".strip(), f"Generado: {when}", ""]
    L.append("Problemas activos:" if active_alerts else "Problemas activos: ninguno")
    L += [f"  - {a}" for a in (active_alerts or [])]
    L += ["", "Recursos",
          f"  Disco: {d.get('used_pct')} % ({gb(d.get('used'))} de {gb(d.get('total'))}), inodos {d.get('inodes_pct')} %",
          f"  Memoria: {mem.get('used_pct')} % ({gb((mem.get('total') or 0) - (mem.get('available') or 0))}"
          f" de {gb(mem.get('total'))})",
          f"  Carga 1/5/15 min: {ld.get('load1')} / {ld.get('load5')} / {ld.get('load15')} ({ld.get('cores')} núcleos)"]
    sv = (m.get("services") or {}).get("state") or {}
    L += ["", "Servicios"] + [f"  {k}: {v}" for k, v in sv.items()]
    dk = m.get("docker")
    L += ["", "Contenedores" + ("" if dk else ": ninguno")]
    L += [f"  {c['name']}: {c.get('status')} (reinicios {c.get('restarts')})" for c in dk or []]
    ssh, up = m.get("ssh") or {}, m.get("updates") or {}
    L += ["", "Seguridad",
          f"  Intentos SSH fallidos en 24 h: {ssh.get('failed_24h')}  ·  IP bloqueadas ahora: {ssh.get('banned_now')}",
          f"  Actualizaciones pendientes: {up.get('pending')}  ·  Reinicio pendiente: "
          f"{'sí' if up.get('reboot_required') else 'no'}",
          f"  Reloj sincronizado: {'sí' if m.get('time_sync') else 'no'}"]
    L += ["", "Carpetas que más ocupan"] + [f"  {x['path']}: {gb(x['bytes'])}" for x in m.get("top_dirs") or []]
    pk = m.get("packages") or []
    L += ["", f"Paquetes cambiados en 24 h: {len(pk)}"] + [f"  {p['when']} {p['action']} {p['package']} {p['version']}"
                                                          for p in pk[:30]]
    L += ["", "Generado por vps-monitor · Designed by jlasenjo"]
    return "\n".join(L) + "\n"
