"""Explicit live test for the already configured, local CF7 Docker lab only."""
import argparse
import http.client
import json
from pathlib import Path
import re
import subprocess
import time
import uuid
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
N8N = "cf7_lab_n8n"
WP = "cf7_lab_wordpress"
CRM = "cf7_lab_crm"
MAIL = "cf7_lab_mailpit"

# Published workflow metadata only. Never query credential data.
PUBLISHED_WORKFLOW_PROBE = r"""
const fs = require('node:fs');
const db = new (require('node:sqlite').DatabaseSync)(process.argv[1], {readOnly:true});
const sql = 'SELECT h.nodes, h.connections FROM workflow_entity e LEFT JOIN workflow_history h ON e.activeVersionId=h.versionId WHERE e.active=1';
const active = db.prepare(sql).all();
if (active.length !== 1 || !active[0].nodes || !active[0].connections) {
    console.log('Expected exactly one active workflow with a published version');
    process.exit(1);
}
const nodes = JSON.parse(active[0].nodes);
const reference = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const shape = list => list.map(n => [n.name, n.type, !!n.disabled]).sort();
const edges = connections => Object.entries(connections).sort(([a], [b]) => a.localeCompare(b));
const sameShape = JSON.stringify(shape(nodes)) === JSON.stringify(shape(reference.nodes));
const sameGraph = JSON.stringify(edges(JSON.parse(active[0].connections))) ===
    JSON.stringify(edges(reference.connections));
const node = (list, type) => list.find(n => n.type === 'n8n-nodes-base.' + type);
const validator = node(nodes, 'code')?.parameters?.jsCode;
const url = node(nodes, 'httpRequest')?.parameters?.url?.replace(/\s/g, '').replaceAll('"', "'");
const crmLocal = [
    'http://mock-crm:8000/api/leads',
    "={{($env.CRM_API_URL||'http://mock-crm:8000')+'/api/leads'}}",
].includes(url) && process.env.CRM_API_URL === 'http://mock-crm:8000';
const smtpLabel = node(nodes, 'emailSend')?.credentials?.smtp?.name === 'Mailpit Local SMTP';
if (!(sameShape && sameGraph && validator && validator === node(reference.nodes, 'code')?.parameters?.jsCode
      && node(nodes, 'webhook')?.parameters?.path === 'cf7-intake' && crmLocal && smtpLabel)) {
    console.log('Published CF7 workflow differs from the reviewed local flow');
    process.exit(1);
}
console.log('local');
"""


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


def docker(*args):
    run = subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    check(run.returncode == 0, "Docker failed: " + args[0])
    return run.stdout.strip()


def wp(code):
    return docker("exec", WP, "php", "-r",
                  'define("DISABLE_WP_CRON",true); require "wp-load.php"; global $wpdb; ' + code)


def request(port, path, body=None, headers=None):
    # Loopback sockets only. No proxy, redirect following or implicit retries.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=12)
    try:
        conn.request("GET" if body is None else "POST", path, body, headers or {})
        response = conn.getresponse()
        check(response.status == 200, f"{port}: HTTP {response.status}")
        return response.read().decode()
    finally:
        conn.close()


def wait_ready():
    for _ in range(30):
        try:
            request(5678, "/healthz/readiness")
            return
        except (OSError, http.client.HTTPException, AssertionError):
            time.sleep(1)
    raise RuntimeError("n8n readiness timeout")


def preflight():
    import os
    endpoint = os.environ.get("DOCKER_HOST") or docker(
        "context", "inspect", "-f", "{{.Endpoints.docker.Host}}")
    check(endpoint.startswith(("npipe:////./pipe/", "unix:///")), "Local Docker context required")
    for name, port in [(WP, 8088), (N8N, 5678), (CRM, 8000), (MAIL, 8025),
                       (MAIL, 1025), ("cf7_lab_mariadb", None)]:
        fmt = '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'
        check(Path(docker("inspect", "-f", fmt, name)).resolve() == ROOT, "Wrong lab: " + name)
        check(docker("inspect", "-f", "{{.State.Running}}", name) == "true", name + " offline")
        if port:
            check(f"127.0.0.1:{port}" in docker("port", name).split(), "Unexpected binding")
    check(docker("exec", N8N, "node", "-e", PUBLISHED_WORKFLOW_PROBE,
                 "/home/node/.n8n/database.sqlite", "/home/node/workflow.json") == "local",
          "Published workflow mismatch")
    check(wp('echo (int)(get_option("cf7_n8n_webhook_url")==="http://n8n:5678/webhook/cf7-intake"'
             ' && class_exists("CF7_N8N_Integration") && class_exists("WPCF7_ContactForm"));') == "1",
          "Wrong WP webhook or missing plugin")
    wait_ready()
    request(8000, "/health")
    check(json.loads(request(8025, "/api/v1/messages?limit=1"))["total"] < 490,
          "Insufficient Mailpit headroom")


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        name = data.get("name", "")
        if tag == "input" and name.startswith("_wpcf7"):
            check(name not in self.fields, "Ambiguous CF7 form")
            self.fields[name] = data.get("value", "")


def submit(name):
    form = Form()
    form.feed(request(8088, "/?doing_wp_cron=1"))
    fields = form.fields
    form_id = fields["_wpcf7"]
    check(form_id.isdigit() and fields["_wpcf7_unit_tag"], "No CF7 form")
    fields.update({"your-name": name, "your-email": name.lower()+"@example.invalid",
                   "your-message": "Synthetic local test " + name,
                   "your-company": "Local Lab", "service-required": "n8n Workflow Automation"})
    boundary = uuid.uuid4().hex
    body = "".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                   for k, v in fields.items()) + f"--{boundary}--\r\n"
    path = f"/?rest_route=/contact-form-7/v1/contact-forms/{form_id}/feedback&doing_wp_cron=1"
    result = json.loads(request(8088, path, body.encode(),
                               {"Content-Type": "multipart/form-data; boundary=" + boundary}))
    check(result["status"] == "mail_sent", "CF7 rejected submission: " + result["status"])


def event(name, expected):
    check(re.fullmatch("PlanX[a-f0-9]{20}", name), "Invalid marker")
    rows = json.loads(wp(f"""echo json_encode($wpdb->get_results($wpdb->prepare(
      "SELECT submission_id,status FROM wp_cf7_n8n_outbox WHERE JSON_UNQUOTE(JSON_EXTRACT(payload, %s))=%s",
      "$.full_name", "{name}")));"""))
    check(len(rows) == 1 and rows[0]["status"] == expected, "Unexpected outbox: " + expected)
    sid = rows[0]["submission_id"]
    check(re.fullmatch("cf7_[a-f0-9-]{36}", sid), "Invalid submission ID")
    print(name, sid, expected, flush=True)
    return sid


def leads(name, sid):
    code = """import sqlite3,os,sys,json
db=sqlite3.connect("file:"+os.environ["CRM_DATABASE_PATH"]+"?mode=ro",uri=True)
print(json.dumps(db.execute("SELECT id,submission_id,full_name FROM leads WHERE submission_id=? OR full_name=?",sys.argv[1:]).fetchall()))"""
    return json.loads(docker("exec", CRM, "python", "-c", code, sid, name))


def notifications(name):
    data = json.loads(request(8025, "/api/v1/search?query=subject:" + name))
    return [m["ID"] for m in data["messages"] if m["Subject"] == "New Lead Captured: " + name]


def verify(name, sid, previous=None):
    rows = leads(name, sid)
    check(len(rows) == 1 and rows[0][1:] == [sid, name], "CRM correlation/count failed")
    lead_id = rows[0][0]
    if previous:
        check(lead_id == previous[0], "CRM ID changed on replay")
    for _ in range(10):
        ids = notifications(name)
        if len(ids) >= (2 if previous else 1):
            break
        time.sleep(0.5)
    fresh = set(ids) - (set(previous[1]) if previous else set())
    check(len(fresh) == 1 and len(ids) == (2 if previous else 1), "Missing or extra n8n mail")
    mid = fresh.pop()
    text = json.loads(request(8025, "/api/v1/message/" + mid))["Text"]
    identifiers = [line.strip() for line in text.splitlines()
                   if line.lstrip().startswith(("Submission ID:", "CRM ID:"))]
    check(sorted(identifiers) == sorted([f"Submission ID: {sid}", f"CRM ID: {lead_id}"]),
          "Mail did not match CRM event")
    print("CRM", lead_id, "Mailpit", mid, flush=True)
    return lead_id, ids


def run():
    preflight()
    normal, outage = ["PlanX" + uuid.uuid4().hex[:20] for _ in range(2)]
    print("Synthetic markers:", normal, outage, flush=True)
    submit(normal)
    verify(normal, event(normal, "DELIVERED"))
    try:
        docker("stop", "-t", "8", N8N)
        check(docker("inspect", "-f", "{{.State.Running}}", N8N) == "false", "Outage not proven")
        submit(outage)
        sid = event(outage, "PENDING")
        check(not leads(outage, sid) and not notifications(outage), "Unexpected delivery during outage")
    finally:
        docker("start", N8N)
        wait_ready()
    preflight()
    wp(f'CF7_N8N_Integration::get_instance()->process_outbox("{sid}");')
    check(event(outage, "DELIVERED") == sid, "Recovery changed key")
    first = verify(outage, sid)
    # Replay the stored synthetic payload through the plugin, never write CRM rows directly.
    wp(f"""$p=$wpdb->get_var($wpdb->prepare("SELECT payload FROM wp_cf7_n8n_outbox WHERE submission_id=%s","{sid}"));
    if (!CF7_N8N_Integration::get_instance()->dispatch_or_enqueue(json_decode($p,true))) exit(1);""")
    check(event(outage, "DELIVERED") == sid, "Replay changed key")
    verify(outage, sid, first)
    print("PASS: CF7, n8n outage/recovery, one CRM row per key and correlated Mailpit notifications")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirmed-local-routing", action="store_true")
    parser.add_argument("--allow-lab-n8n-restart", action="store_true")
    flags = parser.parse_args()
    if not (flags.confirmed_local_routing and flags.allow_lab_n8n_restart):
        parser.error("BLOCKED: verify published workflow and effective local SMTP routing first")
    run()
