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
const stable = value => Array.isArray(value) ? value.map(stable)
    : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(k => [k, stable(value[k])]))
    : value;
const shape = list => list.map(n => [n.name, n.type, n.typeVersion, !!n.disabled, stable(n.parameters || {})])
    .sort(([a], [b]) => a.localeCompare(b));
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


def request(port, path, body=None, headers=None, timeout=12):
    # Loopback sockets only. No proxy, redirect following or implicit retries.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET" if body is None else "POST", path, body, headers or {})
        response = conn.getresponse()
        check(response.status == 200, f"{port}: HTTP {response.status}")
        return response.read().decode()
    finally:
        conn.close()


def wait_ready(port=5678, path="/healthz/readiness"):
    deadline = time.monotonic() + 30
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            request(port, path, timeout=min(remaining, 3))
            return
        except (OSError, http.client.HTTPException, AssertionError):
            time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise RuntimeError(f"Service readiness timeout on port {port}")


def preflight():
    import os
    endpoint = os.environ.get("DOCKER_HOST") or docker(
        "context", "inspect", "-f", "{{.Endpoints.docker.Host}}")
    check(endpoint.startswith(("npipe:////./pipe/", "unix:///")), "Local Docker context required")
    for name, ports in [(WP, (8088,)), (N8N, (5678,)), (CRM, (8000,)),
                        (MAIL, (1025, 8025)), ("cf7_lab_mariadb", ())]:
        fmt = '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'
        check(Path(docker("inspect", "-f", fmt, name)).resolve() == ROOT, "Wrong lab: " + name)
        check(docker("inspect", "-f", "{{.State.Running}}", name) == "true", name + " offline")
        bindings = [line.split(" -> ")[-1] for line in docker("port", name).splitlines()]
        check(sorted(bindings) == sorted(f"127.0.0.1:{port}" for port in ports), "Unexpected binding")
    mount_probe = '{{range .Mounts}}{{if and (eq .Destination "/data") .RW}}{{.Name}}{{end}}{{end}}'
    check(docker("inspect", "-f", mount_probe, MAIL) == "cf7_lab_mailpit_data"
          and json.loads(docker("inspect", "-f", "{{json .Config.Cmd}}", MAIL))
          == ["--database", "/data/mailpit.db"], "BLOCKED: SMTP fault requires a persistent Mailpit inbox")
    check(docker("exec", N8N, "node", "-e", PUBLISHED_WORKFLOW_PROBE,
                 "/home/node/.n8n/database.sqlite", "/home/node/workflow.json") == "local",
          "Published workflow mismatch")
    check(wp('echo (int)(get_option("cf7_n8n_webhook_url")==="http://n8n:5678/webhook/cf7-intake"'
             ' && class_exists("CF7_N8N_Integration") && class_exists("WPCF7_ContactForm"));') == "1",
          "Wrong WP webhook or missing plugin")
    mode = docker("exec", CRM, "python", "-c",
                  "import os; print(os.getenv('SHEETS_MODE','off'))")
    check(mode in ("off", "mock"), "Live runner requires off or local mock mode")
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


def submit(name, expected_status="mail_sent"):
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
                               {"Content-Type": "multipart/form-data; boundary=" + boundary,
                                "User-Agent": "BLACKWALL-CRM-Lab-E2E/1.0"}))
    check(result["status"] == expected_status, "Unexpected CF7 status: " + result["status"])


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
    return [m["ID"] for m in (data["messages"] or []) if m["Subject"] == "New Lead Captured: " + name]


def crm_id(name, sid):
    rows = leads(name, sid)
    check(len(rows) == 1 and rows[0][1:] == [sid, name], "CRM correlation/count failed")
    return rows[0][0]


def verify(name, sid):
    lead_id = crm_id(name, sid)
    for _ in range(10):
        ids = notifications(name)
        if ids:
            break
        time.sleep(0.5)
    check(len(ids) == 1, "Missing or extra n8n mail")
    mid = ids[0]
    text = json.loads(request(8025, "/api/v1/message/" + mid))["Text"]
    identifiers = [line.strip() for line in text.splitlines()
                   if line.lstrip().startswith(("Submission ID:", "CRM ID:"))]
    check(sorted(identifiers) == sorted([f"Submission ID: {sid}", f"CRM ID: {lead_id}"]),
          "Mail did not match CRM event")
    print("CRM", lead_id, "Mailpit", mid, flush=True)
    return lead_id, ids


def retry(name, sid):
    wp(f'CF7_N8N_Integration::get_instance()->process_outbox("{sid}");')
    check(event(name, "DELIVERED") == sid, "Recovery changed key")


def latest_webhook_execution():
    probe = """
const db = new (require('node:sqlite').DatabaseSync)('/home/node/.n8n/database.sqlite', {readOnly:true});
const run = db.prepare("SELECT id, status FROM execution_entity WHERE mode='webhook' ORDER BY id DESC LIMIT 1").get();
console.log(JSON.stringify(run || null));
"""
    return json.loads(docker("exec", N8N, "node", "-e", probe))


def smtp_failure(name, previous_name, previous_mail):
    before = latest_webhook_execution()
    try:
        docker("stop", "-t", "8", MAIL)
        check(docker("inspect", "-f", "{{.State.Running}}", MAIL) == "false", "SMTP outage not proven")
        submit(name, expected_status="mail_failed")
        sid = event(name, "PENDING")
        committed_id = crm_id(name, sid)
        # A stopped SMTP container can leave DNS or socket resolution in flight.
        # Require a terminal error before restoring Mailpit, even on a slow host.
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            execution = latest_webhook_execution()
            if (execution and (before is None or execution["id"] != before["id"])
                    and execution["status"] == "error"):
                break
            time.sleep(0.5)
        else:
            raise AssertionError("n8n SMTP outage execution did not reach an error state")
    finally:
        docker("start", MAIL)
        wait_ready(8025, "/api/v1/messages?limit=1")
    check(notifications(previous_name) == previous_mail, "Existing Mailpit evidence was lost")
    check(not notifications(name), "Unexpected notification during SMTP outage")
    retry(name, sid)
    check(verify(name, sid)[0] == committed_id, "SMTP recovery changed the CRM ID")


def capture_diagnostic(state, error, output=None):
    # Capture only allowlisted metadata; never print raw n8n execution data.
    report = {"stage": state["stage"], "marker": state.get("marker"),
              "runner_error": type(error).__name__, "executions": []}
    if state.get("preflight_passed"):
        try:
            script = (ROOT / "tests" / "n8n_diagnostics.cjs").read_text(encoding="utf-8")
            script += "\nprocess.stdout.write(JSON.stringify(module.exports.snapshot(process.argv[1], Number(process.argv[2]))));"
            report["executions"] = json.loads(docker(
                "exec", N8N, "node", "-e", script,
                "/home/node/.n8n/database.sqlite", str(state["after_execution"])))
        except Exception:
            report["diagnostic_status"] = "UNAVAILABLE: execution metadata could not be collected"
    else:
        report["diagnostic_status"] = "PRECHECK_FAILED: no n8n database read"
    line = json.dumps(report, ensure_ascii=True)
    print("DIAGNOSTIC " + line, flush=True)
    if output is not None:
        output.write(line + "\n")
        output.flush()


def run(state=None, mock_sheets=False):
    if state is not None:
        state["stage"] = "preflight"
    preflight()
    if mock_sheets:
        mock_state("ready")
    if state is not None:
        before = latest_webhook_execution()
        state["after_execution"] = int(before["id"]) if before else 0
        state["preflight_passed"] = True
    normal, outage, smtp = ["PlanX" + uuid.uuid4().hex[:20] for _ in range(3)]
    print("Synthetic markers:", normal, outage, smtp, flush=True)
    if state is not None:
        state.update(stage="normal_submission", marker=normal)
    submit(normal)
    verify(normal, event(normal, "DELIVERED"))
    if state is not None:
        state.update(stage="n8n_outage", marker=outage)
    try:
        docker("stop", "-t", "8", N8N)
        check(docker("inspect", "-f", "{{.State.Running}}", N8N) == "false", "Outage not proven")
        submit(outage)
        sid = event(outage, "PENDING")
        check(not leads(outage, sid) and not notifications(outage), "Unexpected delivery during outage")
    finally:
        docker("start", N8N)
        wait_ready()
    if state is not None:
        state.update(stage="n8n_recovery", marker=outage)
    preflight()
    retry(outage, sid)
    first = verify(outage, sid)
    if state is not None:
        state.update(stage="duplicate_replay", marker=outage)
    # Replay the stored synthetic payload through the plugin, never write CRM rows directly.
    wp(f"""$p=$wpdb->get_var($wpdb->prepare("SELECT payload FROM wp_cf7_n8n_outbox WHERE submission_id=%s","{sid}"));
    if (!CF7_N8N_Integration::get_instance()->dispatch_or_enqueue(json_decode($p,true))) exit(1);""")
    check(event(outage, "DELIVERED") == sid, "Replay changed key")
    check(verify(outage, sid) == first, "Replay changed the CRM row or sent another notification")
    if state is not None:
        state.update(stage="smtp_failure_recovery", marker=smtp)
    smtp_failure(smtp, outage, first[1])
    print("PASS: CF7, duplicate replay, n8n outage/recovery and SMTP failure/recovery")
    return normal, outage, smtp


def mock_state(action="inspect"):
    # Run inside the lab CRM only. No fault-control endpoint is exposed.
    code = """
import database, json, os, sys
if os.getenv('SHEETS_MODE') != 'mock':
    raise SystemExit(2)
with database.get_connection() as db:
    action = sys.argv[1]
    if action in ('429','503'):
        db.execute('INSERT INTO mock_fault VALUES (1,?)', (int(action),))
    elif action == 'clear':
        db.execute('DELETE FROM mock_fault WHERE id=1')
    elif action == 'ready':
        if db.execute("SELECT 1 FROM sheet_jobs WHERE state!='DELIVERED'").fetchone():
            raise SystemExit(3)
        if db.execute('SELECT 1 FROM mock_fault').fetchone():
            raise SystemExit(4)
    rows = db.execute('''SELECT l.submission_id, j.state, j.attempts, j.error, m.cells
                         FROM sheet_jobs j JOIN leads l ON l.id=j.lead_id
                         LEFT JOIN mock_sheet m ON m.row_number=j.lead_id+1
                         WHERE j.target='mock' ORDER BY l.id DESC LIMIT 50''')
    print(json.dumps({sid:[state,n,error,json.loads(data) if data else None]
                      for sid,state,n,error,data in rows}))
"""
    return json.loads(docker("exec", CRM, "python", "-c", code, action))


def wait_sheet(sid, expected, attempts, error=None):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        job = mock_state().get(sid)
        # Multiple backoff intervals can elapse during slow Docker probes.
        if (job and job[0] == expected and job[2] == error
                and (job[1] == attempts if expected == "DELIVERED" and attempts == 1
                     else attempts <= job[1] <= 6)):
            print("Sheets mock", sid, expected, job[1], error or "", flush=True)
            return job[3]
        time.sleep(0.5)
    raise AssertionError(f"Unexpected Sheets state for {sid}: {job[:3] if job else None}")


def verify_mirror(name, attempts=1):
    sid = event(name, "DELIVERED")
    lead_id, ids = verify(name, sid)
    cells = wait_sheet(sid, "DELIVERED", attempts)
    check(cells and len(cells) == 9 and cells[:2] == [sid, str(lead_id)]
          and cells[3:5] == [name, name.lower() + "@example.invalid"], "Wrong mock row")
    return lead_id, ids


def sheets_matrix(markers, state):
    from concurrent.futures import ThreadPoolExecutor

    state["stage"] = "mock_correlation"
    for name in markers:
        verify_mirror(name)
    state["stage"] = "concurrent_submissions"
    batch = ["PlanX" + uuid.uuid4().hex[:20] for _ in range(3)]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(submit, batch))
    check(len({verify_mirror(name)[0] for name in batch}) == 3, "Concurrent lead collision")
    for status in ("429", "503"):
        state["stage"] = "mock_" + status
        name = "PlanX" + uuid.uuid4().hex[:20]
        state["marker"] = name
        mock_state("ready")
        mock_state(status)
        try:
            submit(name)
            sid = event(name, "DELIVERED")
            check(wait_sheet(sid, "PENDING", 1, "HTTP_" + status) is None,
                  "Unexpected write during mock fault")
            original = verify(name, sid)
        finally:
            mock_state("clear")
        check(verify_mirror(name, 2) == original, "Sheets recovery changed CRM or email")
    print("PASS: mock Sheets correlation, concurrency, quota and outage recovery")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirmed-local-routing", action="store_true")
    parser.add_argument("--allow-lab-n8n-restart", action="store_true")
    parser.add_argument("--allow-lab-mailpit-restart", action="store_true")
    parser.add_argument("--mock-sheets", action="store_true",
                        help="Also test concurrent submissions and fault the reserved local mock")
    parser.add_argument("--diagnostic-file", type=Path, help="New JSONL file outside the disposable lab for sanitized failure metadata")
    flags = parser.parse_args()
    if not (flags.confirmed_local_routing and flags.allow_lab_n8n_restart
            and flags.allow_lab_mailpit_restart):
        parser.error("BLOCKED: verify local routes and authorize both lab service interruptions")
    state = {"stage": "preflight", "preflight_passed": False, "after_execution": 0}
    output = flags.diagnostic_file.open("x", encoding="utf-8") if flags.diagnostic_file else None
    try:
        markers = run(state, flags.mock_sheets)
        if flags.mock_sheets:
            sheets_matrix(markers, state)
    except Exception as error:
        capture_diagnostic(state, error, output)
        raise
    finally:
        if output is not None:
            output.close()
