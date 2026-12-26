'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { summarize, snapshot } = require('./n8n_diagnostics.cjs');
const workflow = require('../n8n/workflow.json');
const node = type => workflow.nodes.find(n => n.type === 'n8n-nodes-base.' + type);
const validate = new Function('$input', '$env', node('code').parameters.jsCode);
const secret = 'synthetic-configured-key-2026';
const lead = {
    submission_id: 'cf7_synthetic_fixture', full_name: ' Test Fixture ',
    email: 'FIXTURE@example.invalid', service_required: 'Automation',
    message: 'Synthetic fixture only',
};
function invoke(header, configured, body = lead) {
    return validate({ first: () => ({ json: { headers: header, body } }) }, configured)[0].json;
}

test('configured synthetic secret authenticates and normalizes the lead', () => {
    const result = invoke({'x-webhook-secret': secret}, {WEBHOOK_SECRET: secret});
    assert.equal(result.status_code, 200);
    assert.equal(result.auth_ok, true);
    assert.equal(result.valid_schema, true);
    assert.equal(result.lead.email, 'fixture@example.invalid');
    assert.equal(result.lead.full_name, 'Test Fixture');
    assert.equal(result.lead.submission_id, lead.submission_id);
    assert.ok(!JSON.stringify(result).includes(secret));
});
test('missing credential is rejected without exposing configuration', () => {
    const result = invoke({}, {WEBHOOK_SECRET: secret});
    assert.equal(result.status_code, 401);
    assert.equal(result.auth_ok, false);
    assert.equal(result.valid_schema, false);
    assert.ok(!JSON.stringify(result).includes(secret));
});
test('wrong credential is rejected; no fixed default can authorize it', () => {
    const result = invoke({'x-webhook-secret': 'wrong-fixture'}, {WEBHOOK_SECRET: secret});
    assert.equal(result.status_code, 401);
    assert.equal(result.auth_ok, false);
    assert.equal(result.valid_schema, false);
});
test('empty or missing runtime configuration fails closed', () => {
    for (const config of [{}, {WEBHOOK_SECRET: ''}, {WEBHOOK_SECRET: undefined}]) {
        const result = invoke({'x-webhook-secret': secret}, config);
        assert.equal(result.status_code, 503);
        assert.equal(result.auth_ok, false);
        assert.equal(result.valid_schema, false);
    }
});
test('denied access to the environment fails closed', () => {
    const unavailable = new Proxy({}, {get() { throw Error('Synthetic access denial'); }});
    const result = invoke({'x-webhook-secret': secret}, unavailable);
    assert.equal(result.status_code, 503);
    assert.equal(result.valid_schema, false);
});
test('invalid schema and invalid email stay rejected', () => {
    const config = {WEBHOOK_SECRET: secret}, headers = {'x-webhook-secret': secret};
    assert.equal(invoke(headers, config, {...lead, message: ''}).status_code, 400);
    assert.equal(invoke(headers, config, {...lead, email: 'invalid'}).status_code, 400);
});
test('IF v2 filter uses strict boolean logic and routes errors away from CRM', () => {
    const gate = node('if');
    assert.equal(gate.typeVersion, 2);
    const conditions = gate.parameters.conditions;
    assert.equal(conditions.combinator, 'and');
    assert.equal(conditions.options.typeValidation, 'strict');
    assert.equal(conditions.options.version, 1);
    assert.equal(conditions.conditions.length, 1);
    const cond = conditions.conditions[0];
    assert.deepEqual(cond.operator, {type: 'boolean', operation: 'true', singleValue: true});
    const evaluate = new Function('$json', 'return ' + cond.leftValue.slice(3, -2));
    assert.equal(evaluate({auth_ok: true, valid_schema: true}), true);
    for (const state of [{auth_ok: false, valid_schema: false}, {auth_ok: true, valid_schema: false}, {auth_ok: 'true', valid_schema: true}, {}])
        assert.equal(evaluate(state), false);
    const branches = workflow.connections[gate.name].main;
    assert.equal(branches[0][0].node, 'Mock CRM Dispatch');
    assert.equal(branches[1][0].node, 'Respond Validation Error');
});
test('CRM non-success HTTP responses are not suppressed', () => {
    const http = node('httpRequest');
    assert.equal(http.parameters.url, 'http://mock-crm:8000/api/leads');
    assert.equal(http.parameters.options.response.response.neverError, false);
});
test('SMTP uses plain text with actual identifier line breaks', () => {
    const p = node('emailSend').parameters;
    assert.equal(p.emailFormat, 'text');
    assert.ok(!p.text.includes('\\n'));
    assert.ok(p.text.split('\n').some(line => line.startsWith('Submission ID:')));
    assert.ok(p.text.split('\n').some(line => line.startsWith('CRM ID:')));
});
test('diagnostic flatted metadata extracts node and error without leaking details', () => {
    const data = JSON.stringify([
        {resultData: '1', unrelated: '7'},
        {error: '2', lastNodeExecuted: '3'},
        {node: '4', name: '5', message: '6'},
        'Validation Passed?', {name: '3'}, 'NodeOperationError',
        'Invalid conditions: synthetic-secret-do-not-output', {headers: {'x-webhook-secret': 'never-output'}},
    ]);
    const result = summarize({id: 3, status: 'error', data});
    assert.equal(result.node, 'Validation Passed?');
    assert.equal(result.error_type, 'NodeOperationError');
    assert.match(result.error_summary, /^FILTER_ERROR/);
    assert.ok(!JSON.stringify(result).includes('synthetic-secret'));
    assert.ok(!JSON.stringify(result).includes('never-output'));
});
test('diagnostic supports plain metadata and withholds unknown errors and node names', () => {
    const data = JSON.stringify({resultData: {lastNodeExecuted: 'private-node-secret', error: {
        name: 'private-error-secret', message: 'private-message-secret',
    }}});
    const result = summarize({id: 4, status: 'error', data});
    assert.equal(result.node, null);
    assert.equal(result.error_type, null);
    assert.match(result.error_summary, /^UNCLASSIFIED/);
    assert.ok(!JSON.stringify(result).includes('private-'));
});
test('diagnostic snapshots bounded webhook rows from a temporary read-only SQLite database', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'crm-diag-'));
    try {
        const filename = path.join(dir, 'fixture.db');
        const db = new DatabaseSync(filename);
        db.exec('CREATE TABLE execution_entity(id INTEGER, status TEXT, mode TEXT); CREATE TABLE execution_data(executionId INTEGER, data TEXT);');
        const entity = db.prepare('INSERT INTO execution_entity VALUES(?,?,?)');
        const data = db.prepare('INSERT INTO execution_data VALUES(?,?)');
        entity.run(1, 'success', 'webhook');
        entity.run(2, 'error', 'webhook');
        entity.run(3, 'error', 'manual');
        data.run(2, JSON.stringify({resultData:{lastNodeExecuted:'Send Mailpit Notification',error:{name:'NodeApiError',message:'ECONNREFUSED synthetic-secret'}}}));
        db.close();
        const rows = snapshot(filename, 1);
        assert.equal(rows.length, 1);
        assert.equal(rows[0].execution_id, '2');
        assert.equal(rows[0].node, 'Send Mailpit Notification');
        assert.match(rows[0].error_summary, /^CONNECTION_REFUSED/);
        assert.ok(!JSON.stringify(rows).includes('synthetic-secret'));
    } finally {
        fs.rmSync(dir, {recursive: true, force: true});
    }
});

test('published workflow gate accepts exact parameters and rejects IF drift', () => {
    const {execFileSync} = require('node:child_process');
    const source = fs.readFileSync(path.join(__dirname, 'e2e_cf7.py'), 'utf8');
    const probe = source.match(/PUBLISHED_WORKFLOW_PROBE = r"""([\s\S]*?)"""/)[1];
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'crm-workflow-gate-'));
    try {
        const filename = path.join(dir, 'fixture.db');
        const db = new DatabaseSync(filename);
        db.exec('CREATE TABLE workflow_entity(active INTEGER,activeVersionId TEXT); CREATE TABLE workflow_history(versionId TEXT,nodes TEXT,connections TEXT);');
        db.prepare('INSERT INTO workflow_entity VALUES(1,?)').run('fixture');
        db.prepare('INSERT INTO workflow_history VALUES(?,?,?)').run('fixture', JSON.stringify(workflow.nodes), JSON.stringify(workflow.connections));
        const args = ['-e', probe, filename, path.join(__dirname, '..', 'n8n', 'workflow.json')];
        const env = {...process.env, CRM_API_URL: 'http://mock-crm:8000'};
        assert.equal(execFileSync(process.execPath, args, {env, encoding:'utf8'}).trim(), 'local');
        const drifted = JSON.parse(JSON.stringify(workflow.nodes));
        drifted.find(n=>n.type==='n8n-nodes-base.if').parameters.conditions.combinator='or';
        db.prepare('UPDATE workflow_history SET nodes=?').run(JSON.stringify(drifted));
        assert.throws(() => execFileSync(process.execPath, args, {env, encoding:'utf8',stdio:'pipe'}), err => err.status===1);
        db.close();
    } finally {
        fs.rmSync(dir, {recursive: true, force: true});
    }
});

test('Compose requires the same nonempty configured webhook secret in both services', () => {
    const compose = fs.readFileSync(path.join(__dirname, '..', 'docker-compose.yml'), 'utf8');
    const required = '${WEBHOOK_SECRET:?Set WEBHOOK_SECRET in .env}';
    assert.ok(compose.includes('CF7_LAB_WEBHOOK_SECRET: "' + required + '"'));
    assert.ok(compose.includes('- "WEBHOOK_SECRET=' + required + '"'));
    assert.ok(!compose.includes('WEBHOOK_SECRET:-'));
});
