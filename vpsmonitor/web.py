"""Panel de solo lectura. Escucha solo en 127.0.0.1 por defecto; no ejecuta nada ni escribe datos."""
import json
import sqlite3
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import report, store

PAGE = """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>vps-monitor</title>
<style>
body{font:15px system-ui,sans-serif;margin:0;background:#f6f7f9;color:#1c2330}
header{background:#1c2330;color:#fff;padding:14px 20px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.tools{margin-left:auto;display:flex;gap:8px;align-items:center}.tools a,.tools button,.tools select{font:inherit;font-size:13px;padding:4px 10px;border-radius:6px;border:1px solid #fff5;background:#fff1;color:#fff;text-decoration:none;cursor:pointer}
.tools option{color:#000}
@media print{.tools{display:none}header{background:none;color:#000}body{background:#fff;color:#000}}main{padding:16px 20px;max-width:1100px;margin:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.card{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 3px #0002}
.big{font-size:28px;font-weight:600}.ok{color:#1a7f37}.bad{color:#b42318}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden}
td,th{padding:6px 10px;text-align:left;border-bottom:1px solid #eee;font-size:14px}
h2{margin:22px 0 8px;font-size:16px}svg{width:100%;height:50px}
summary{margin:22px 0 8px;font-size:16px;font-weight:600;cursor:pointer;user-select:none}
summary::marker{color:#2f6fed}summary span{font-weight:400;opacity:.7;font-size:14px}details table{margin-top:8px}
footer{text-align:center;padding:24px 20px;font-size:13px;opacity:.65}.stale{color:#f5a524}
@media(prefers-color-scheme:dark){body{background:#12161d;color:#e6e9ef}.card,table{background:#1b212b}td,th{border-color:#2a3240}}
</style><header><b>vps-monitor</b> <span id="when"></span>
<span class="tools"><select id="srv" hidden aria-label="Servidor"></select>
<select id="rng" aria-label="Periodo"><option value="24">24 h</option><option value="168">7 días</option><option value="720">30 días</option></select>
<a id="rep" href="report.txt" download="informe-servidor.txt">Descargar informe</a><button id="prt">Imprimir / PDF</button></span></header><main>
<div id="alerts"></div><div class="grid" id="cards"></div>
<h2>Evolución</h2><div class="grid" id="spark"></div>
<h2>Servicios</h2><table id="svc"></table>
<h2>Contenedores</h2><table id="dock"></table>
<details class="fold"><summary>Procesos con más CPU <span id="procn"></span></summary><table id="proc"></table></details>
<details class="fold"><summary>Carpetas que más ocupan <span id="dirsn"></span></summary><table id="dirs"></table></details>
<details id="pk" class="fold"><summary>Paquetes cambiados (24 h) <span id="pkgn"></span></summary><table id="pkgs"></table></details></main>
<footer>vps-monitor · Designed by jlasenjo · Jose Luis Asenjo</footer>
<script>
const $=id=>document.getElementById(id);let base='',hours=24;
function el(t,txt,cls){const e=document.createElement(t);e.textContent=txt??'—';if(cls)e.className=cls;return e}
function rows(tb,head,data){tb.replaceChildren();const h=document.createElement('tr');head.forEach(x=>h.append(el('th',x)));tb.append(h);
 data.forEach(r=>{const tr=document.createElement('tr');r.forEach(c=>tr.append(el('td',c)));tb.append(tr)})}
function gb(n){return n==null?'—':(n/1073741824).toFixed(1)+' GB'}
function card(t,v,sub,bad){const c=document.createElement('div');c.className='card';c.append(el('div',t));c.append(el('div',v,'big '+(bad?'bad':'ok')));c.append(el('div',sub));$('cards').append(c)}
function spark(t,pts){const c=document.createElement('div');c.className='card';
 const v=pts.map(p=>p[1]).filter(x=>x!=null),last=v.length?v[v.length-1]:null;
 c.append(el('div',t+(last==null?'':' · ahora '+last.toFixed(1)+' · máx '+Math.max(...v).toFixed(1))));
 const max=Math.max(1,...pts.map(p=>p[1]||0)),n=pts.length||1;
 const s=pts.map((p,i)=>(i/Math.max(1,n-1)*300).toFixed(1)+','+(48-(p[1]||0)/max*46).toFixed(1)).join(' ');
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 300 50');svg.setAttribute('preserveAspectRatio','none');
 const pl=document.createElementNS(ns,'polyline');pl.setAttribute('points',s);pl.setAttribute('fill','none');pl.setAttribute('stroke','#2f6fed');pl.setAttribute('stroke-width','1.5');
 svg.append(pl);c.append(svg);$('spark').append(c)}
async function load(){
 $('rep').href=base+'report.txt';
 const m=await (await fetch(base+'api/latest')).json();const h=await (await fetch(base+'api/history?hours='+hours)).json();
 if(!m||!m.ts){$('when').textContent='sin datos todavía';return}
 const age=Math.round((Date.now()/1000-m.ts)/60);
 $('when').textContent=' · '+new Date(m.ts*1000).toLocaleString()+(age>3?' · ¡datos de hace '+age+' min!':'');
 $('when').className=age>3?'stale':'';
 $('cards').replaceChildren();$('spark').replaceChildren();
 const a=await (await fetch(base+'api/alerts')).json();$('alerts').replaceChildren();
 Object.values(a).forEach(x=>{const d=el('div','⚠ '+x,'card bad');d.style.marginBottom='8px';$('alerts').append(d)});
 const d=m.disk||{},me=m.memory||{},l=m.load||{};
 card('Disco',d.used_pct+' %',gb(d.used)+' de '+gb(d.total),d.used_pct>=80);
 card('Memoria',me.used_pct+' %',gb(me.total-me.available)+' de '+gb(me.total),me.used_pct>=90);
 card('Carga (1/5/15 min)',(l.load1||0).toFixed(2),[l.load5,l.load15].map(x=>(x||0).toFixed(2)).join(' / ')+' · '+l.cores+' núcleos',false);
 if(m.ssh)card('SSH 24 h',m.ssh.failed_24h,m.ssh.banned_now+' IP bloqueadas ahora',false);
 if(m.updates)card('Actualizaciones',m.updates.pending,m.updates.reboot_required?'REINICIO PENDIENTE':'sin reinicio pendiente',m.updates.reboot_required);
 spark('Carga',h.map(p=>[p.ts,p.cpu_load]));spark('Memoria %',h.map(p=>[p.ts,p.mem_pct]));spark('Disco %',h.map(p=>[p.ts,p.disk_pct]));
 rows($('svc'),['Servicio','Estado'],Object.entries((m.services||{}).state||{}));
 rows($('dock'),['Nombre','Estado','Reinicios','CPU','Memoria'],(m.docker||[]).map(c=>[c.name,c.status,c.restarts,c.cpu,c.mem]));
 rows($('proc'),['PID','Usuario','CPU %','Mem %','Comando'],(m.processes||[]).map(p=>[p.pid,p.user,p.cpu,p.mem,p.cmd]));
 rows($('dirs'),['Ruta','Tamaño'],(m.top_dirs||[]).map(x=>[x.path,gb(x.bytes)]));
 rows($('pkgs'),['Hora','Acción','Paquete','Versión'],(m.packages||[]).map(p=>[p.when,p.action,p.package,p.version]));
 $('pkgn').textContent='('+(m.packages||[]).length+')';
 $('procn').textContent='('+(m.processes||[]).length+')';
 $('dirsn').textContent='('+(m.top_dirs||[]).length+')';
}
$('rng').onchange=e=>{hours=+e.target.value;load()};
$('srv').onchange=e=>{base=e.target.value;load()};
$('prt').onclick=()=>window.print();
window.onbeforeprint=()=>document.querySelectorAll('details.fold').forEach(d=>d.open=true);
(async()=>{try{const p=await (await fetch('api/peers')).json();
 if(p.length){const s=$('srv');s.hidden=false;s.append(new Option('Este servidor',''));p.forEach(n=>s.append(new Option(n,'peer/'+n+'/')))}}catch(e){}
 load();setInterval(load,60000)})();
</script></html>"""


def make_handler(db_path, peers=None):
    peers = peers or {}

    class H(BaseHTTPRequestHandler):
        def _send(self, body, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            path = url.path.rstrip("/") or "/"
            query = urllib.parse.parse_qs(url.query)
            if path == "/":
                return self._send(PAGE.encode(), "text/html; charset=utf-8")
            if path == "/api/peers":
                return self._send(json.dumps(sorted(peers)).encode(), "application/json")
            if path.startswith("/peer/"):  # proxy a otro panel, solo de los configurados y solo lectura
                _, _, name, *rest = path.split("/")
                sub = "/" + "/".join(rest)
                if name not in peers or sub not in ("/api/latest", "/api/history", "/api/alerts", "/report.txt"):
                    return self._send(b"not found", "text/plain", 404)
                try:
                    target = peers[name] + sub + ("?" + url.query if url.query else "")
                    with urllib.request.urlopen(target, timeout=6) as r:
                        return self._send(r.read(), r.headers.get("Content-Type", "application/json"))
                except Exception:
                    return self._send(b"{}", "application/json", 502)
            try:
                db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
            except sqlite3.Error:
                return self._send(b"{}", "application/json", 503)
            try:
                if path == "/api/latest":
                    data = store.latest(db) or {}
                elif path == "/api/history":
                    try:
                        hours = min(max(int(query.get("hours", ["24"])[0]), 1), 24 * 30)
                    except ValueError:
                        hours = 24
                    data = store.history(db, hours)
                elif path == "/report.txt":
                    m = store.latest(db)
                    if not m:
                        return self._send(b"sin datos", "text/plain; charset=utf-8", 503)
                    text = report.build(m, [v[1] for v in store.active_alerts(db).values()])
                    return self._send(text.encode(), "text/plain; charset=utf-8")
                elif path == "/api/alerts":
                    data = {k: v[1] for k, v in store.active_alerts(db).items()}
                else:
                    return self._send(b"not found", "text/plain", 404)
            except sqlite3.Error:
                data = {}
            finally:
                db.close()
            self._send(json.dumps(data).encode(), "application/json")

        def log_message(self, *a):
            pass
    return H


def serve(cfg):
    srv = ThreadingHTTPServer((cfg["VPSMON_BIND"], int(cfg["VPSMON_PORT"])), make_handler(cfg["VPSMON_DB"], cfg["peers"]))
    srv.serve_forever()
