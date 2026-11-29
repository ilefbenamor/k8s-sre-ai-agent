#!/usr/bin/env python3
"""Tableau de bord de supervision (lecture seule) : alertes + actions de l'agent."""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
KUBECONFIG = os.environ.get("DASH_KUBECONFIG", os.path.join(BASE, "kubeconfig-agent.yaml"))
AUDIT = os.environ.get("DASH_AUDIT", os.path.join(BASE, "audit.log"))
PORT = int(os.environ.get("DASH_PORT", "8081"))
NS = "default"

LINE = re.compile(r"^\[(.*?)\] ACTION: (.*?) \| STATUS: (.*?) \| DETAILS: (.*)$")
SECRET = re.compile(
    r"(gsk_[A-Za-z0-9]+|sk-or-[A-Za-z0-9_-]+|AIza[0-9A-Za-z_-]{20,}"
    r"|ghp_[A-Za-z0-9]+|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_.-]+)"
)
BAD_REASONS = {
    "CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "OOMKilled",
    "CreateContainerConfigError", "Error", "RunContainerError",
}


def mask(text):
    return SECRET.sub("[masque]", text or "")


def kget(resource):
    """Retourne (json, erreur). Utilise l'identite restreinte ai-agent."""
    try:
        r = subprocess.run(
            ["kubectl", "--kubeconfig", KUBECONFIG, "get", resource, "-n", NS, "-o", "json"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode != 0:
            return None, mask(r.stderr.strip())[:200]
        return json.loads(r.stdout), None
    except Exception as exc:  # noqa: BLE001
        return None, mask(str(exc))[:200]


def pod_info(pod):
    st = pod.get("status", {})
    meta = pod.get("metadata", {})
    reason = st.get("phase", "?")
    restarts = 0
    for cs in st.get("containerStatuses") or []:
        restarts += cs.get("restartCount", 0)
        waiting = cs.get("state", {}).get("waiting")
        if waiting and waiting.get("reason"):
            reason = waiting["reason"]
        last = cs.get("lastState", {}).get("terminated")
        if last and last.get("reason") == "OOMKilled" and not cs.get("ready"):
            reason = "OOMKilled"
    ready = any(
        c.get("type") == "Ready" and c.get("status") == "True"
        for c in st.get("conditions") or []
    )
    terminating = bool(meta.get("deletionTimestamp"))
    if terminating:
        reason = "Terminating"
    problem = False
    if not terminating and st.get("phase") != "Succeeded":
        problem = (reason in BAD_REASONS) or (reason == "Pending") or (not ready)
    return {
        "name": meta.get("name", "?"), "status": reason,
        "ready": ready, "restarts": restarts, "problem": problem,
    }


def collect_state():
    errors, alerts, pods = [], [], []

    data, err = kget("pods")
    if err:
        errors.append("pods: " + err)
    else:
        for item in data.get("items", []):
            info = pod_info(item)
            pods.append(info)
            if info["problem"]:
                detail = "statut %s, pret=%s, redemarrages=%d" % (
                    info["status"], "oui" if info["ready"] else "non", info["restarts"])
                alerts.append({"kind": "Pod", "name": info["name"], "detail": detail})

    data, err = kget("endpoints")
    if err:
        errors.append("endpoints: " + err)
    else:
        for item in data.get("items", []):
            name = item.get("metadata", {}).get("name", "?")
            if name == "kubernetes":
                continue
            has_addr = any(s.get("addresses") for s in item.get("subsets") or [])
            if not has_addr:
                alerts.append({"kind": "Service", "name": name,
                               "detail": "aucun Endpoint disponible (selecteur ou pods ?)"})

    data, err = kget("pvc")
    if err:
        errors.append("pvc: " + err)
    else:
        for item in data.get("items", []):
            if item.get("status", {}).get("phase") == "Pending":
                alerts.append({"kind": "PVC", "name": item["metadata"]["name"],
                               "detail": "en attente de liaison (StorageClass ?)"})

    netpols = []
    data, err = kget("networkpolicies")
    if err:
        errors.append("networkpolicies: " + err)
    else:
        netpols = [i["metadata"]["name"] for i in data.get("items", [])]

    return {"pods": pods, "alerts": alerts, "netpols": netpols, "errors": errors}


def read_audit(limit=60):
    rows = []
    try:
        with open(AUDIT, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-300:]
    except FileNotFoundError:
        return rows
    for raw in lines:
        raw = raw.rstrip("\n")
        if not raw.strip():
            continue
        m = LINE.match(raw)
        if m:
            ts, action, status, details = m.groups()
        else:
            ts, action, status, details = "", "?", "?", raw
        rows.append({
            "time": ts[:19].replace("T", " "),
            "action": mask(action), "status": mask(status),
            "details": mask(details)[:300],
        })
    return rows[-limit:][::-1]


_cache = {"t": 0.0, "data": None}
_lock = threading.Lock()


def get_state():
    with _lock:
        if time.time() - _cache["t"] > 2 or _cache["data"] is None:
            state = collect_state()
            state["audit"] = read_audit()
            state["updated"] = time.strftime("%H:%M:%S")
            _cache["data"], _cache["t"] = state, time.time()
        return _cache["data"]


PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Supervision SRE - CCDAD</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--tx:#1b1f24;--mut:#667;--ok:#1a7f37;--ko:#cf222e;--wa:#9a6700;--bd:#d8dce2}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1d2127;--tx:#e6e8eb;--mut:#9aa3ad;--ok:#3fb950;--ko:#ff7b72;--wa:#e3b341;--bd:#323943}}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--tx)}
header{padding:14px 20px;border-bottom:1px solid var(--bd);display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}
h1{font-size:18px;margin:0}h2{font-size:15px;margin:0 0 10px}
.mut{color:var(--mut);font-size:13px}
main{padding:16px 20px;display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(340px,1fr))}
.card{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:14px;overflow-x:auto}
.wide{grid-column:1/-1}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--bd);vertical-align:top}
.ok{color:var(--ok);font-weight:600}.ko{color:var(--ko);font-weight:600}.wa{color:var(--wa);font-weight:600}
.big{font-size:28px;font-weight:700}
.det{font-family:ui-monospace,monospace;font-size:12px;word-break:break-all}
</style></head><body>
<header><h1>Supervision SRE - CCDAD-Corp</h1>
<span class="mut">Lecture seule - actualisation 3 s - derniere mise a jour : <span id="upd">-</span></span></header>
<main>
<section class="card"><h2>Etat global</h2><div id="global" class="big">-</div><div id="counts" class="mut"></div><div id="errs" class="ko"></div></section>
<section class="card"><h2>Alertes actives</h2><div id="alerts"></div></section>
<section class="card"><h2>Pods (namespace default)</h2><div id="pods"></div></section>
<section class="card wide"><h2>Journal d'audit de l'agent (le plus recent en haut)</h2><div id="audit"></div></section>
</main>
<script>
function el(tag, text, cls){var e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function table(headers, rows){
  var t=el('table'),h=el('tr');
  headers.forEach(function(x){h.appendChild(el('th',x));});t.appendChild(h);
  rows.forEach(function(r){var tr=el('tr');r.forEach(function(c){
    var td=el('td');
    if(c&&typeof c==='object'){td.textContent=c.t;td.className=c.c||'';}else{td.textContent=c;}
    tr.appendChild(td);});t.appendChild(tr);});
  return t;
}
function statusClass(s){
  s=(s||'').toUpperCase();
  if(['SUCCESS','PASSED','APPLIED','OK'].indexOf(s)>=0)return 'ok';
  if(['FAILED','BLOCKED','REFUSED','DENIED','ERROR'].indexOf(s)>=0)return 'ko';
  return 'wa';
}
function fill(id,node){var c=document.getElementById(id);c.replaceChildren(node);}
async function refresh(){
  try{
    var r=await fetch('/api/state');var d=await r.json();
    document.getElementById('upd').textContent=d.updated;
    var n=d.alerts.length;
    var g=document.getElementById('global');
    g.textContent=n===0?'Sain':n+' alerte(s)';g.className='big '+(n===0?'ok':'ko');
    document.getElementById('counts').textContent=d.pods.length+' pod(s), '+d.netpols.length+' NetworkPolicy';
    document.getElementById('errs').textContent=d.errors.join(' | ');
    fill('alerts',n===0?el('div','Aucune alerte','mut'):table(['Type','Objet','Detail'],d.alerts.map(function(a){return [{t:a.kind,c:'ko'},a.name,a.detail];})));
    fill('pods',d.pods.length===0?el('div','Aucun pod','mut'):table(['Pod','Statut','Pret','Redem.'],d.pods.map(function(p){
      return [p.name,{t:p.status,c:p.problem?'ko':'ok'},p.ready?'oui':'non',String(p.restarts)];})));
    fill('audit',d.audit.length===0?el('div','Journal vide : lancez l agent','mut'):table(['Heure','Action','Statut','Details'],d.audit.map(function(a){
      var det=el('span',a.details,'det');
      return [a.time,a.action,{t:a.status,c:statusClass(a.status)},{t:a.details,c:'det'}];})));
  }catch(e){document.getElementById('errs').textContent='Serveur injoignable';}
}
refresh();setInterval(refresh,3000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/api/state":
            body = json.dumps(get_state(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif self.path in ("/", "/index.html"):
            body = PAGE.encode("utf-8")
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence
        pass


if __name__ == "__main__":
    print("Tableau de bord : http://127.0.0.1:%d  (Ctrl+C pour arreter)" % PORT)
    print("kubeconfig : %s" % KUBECONFIG)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
