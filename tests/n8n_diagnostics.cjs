'use strict';

// The diagnostic reader returns only allowlisted metadata. It never reads
// credential tables, traverses input/output payloads, or prints raw error text.
const KNOWN_NODES = new Set([
    'CF7 Webhook Trigger', 'Auth & Schema Validation', 'Validation Passed?',
    'Respond Validation Error', 'Mock CRM Dispatch',
    'Send Mailpit Notification', 'Respond Success',
]);
const KNOWN_STATUSES = new Set(['new', 'running', 'success', 'error', 'waiting', 'canceled', 'crashed']);
const KNOWN_ERRORS = new Set([
    'Error', 'TypeError', 'ReferenceError', 'NodeOperationError', 'NodeApiError',
    'ExpressionError', 'ApplicationError', 'WorkflowOperationError',
    'ExecutionError', 'TaskRunnerError', 'ResponseError',
]);

function classify(text) {
    if (/access to env|environment variable.*(?:denied|blocked|not allowed)|env access/i.test(text))
        return 'ENV_ACCESS_DENIED: environment access rejected';
    if (/webhook authentication|unauthorized|invalid or missing.*secret/i.test(text))
        return 'AUTH_REJECTED: authentication refused';
    if (/ECONNREFUSED|connection refused/i.test(text))
        return 'CONNECTION_REFUSED: downstream connection refused';
    if (/ENOTFOUND|EAI_AGAIN|getaddrinfo/i.test(text))
        return 'DNS_FAILURE: downstream hostname resolution failed';
    if (/ETIMEDOUT|timeout|timed out/i.test(text))
        return 'TIMEOUT: execution or downstream request timed out';
    if (/conditions|filter.*(?:invalid|error)|type validation/i.test(text))
        return 'FILTER_ERROR: condition configuration or type mismatch';
    if (/credential|authentication|SMTP.*(?:auth|login)/i.test(text))
        return 'CREDENTIAL_ERROR: service authentication or credential configuration';
    const http = text.match(/\b(?:HTTP|status(?: code)?)[ :]+([45]\d\d)\b/i);
    if (http) return 'HTTP_ERROR: downstream HTTP ' + http[1];
    if (/invalid email|email.*invalid|recipient/i.test(text))
        return 'EMAIL_ERROR: email or recipient validation failed';
    if (/undefined|null|not a function|not defined/i.test(text))
        return 'EXPRESSION_ERROR: missing or invalid expression value';
    return 'UNCLASSIFIED: raw error text withheld; inspect failed node locally';
}

function summarize(row) {
    const result = {
        execution_id: /^\d+$/.test(String(row.id)) ? String(row.id) : null,
        status: KNOWN_STATUSES.has(row.status) ? row.status : 'unknown',
        node: null,
        error_type: null,
        error_summary: null,
    };
    if (!row.data) return result;
    try {
        const stored = JSON.parse(row.data);
        // n8n serializes execution data using a flatted reference array. Read
        // only the few metadata paths needed here, not run inputs or outputs.
        const ref = value => Array.isArray(stored) && typeof value === 'string'
            && /^\d+$/.test(value) && Number(value) < stored.length
            ? stored[Number(value)] : value;
        const root = Array.isArray(stored) ? stored[0] : stored;
        const details = ref(root?.resultData) || {};
        let error = ref(details.error) || {};
        const last = ref(details.lastNodeExecuted);
        let node = ref(ref(error.node)?.name);
        if (!KNOWN_NODES.has(node)) node = last;
        if (KNOWN_NODES.has(node)) result.node = node;
        // Some versions store an error on the last node rather than at root.
        if (!Object.keys(error).length && result.node) {
            const runs = ref(ref(details.runData)?.[result.node]);
            const lastRun = Array.isArray(runs) ? ref(runs[runs.length - 1]) : null;
            error = ref(lastRun?.error) || {};
        }
        const kind = ref(error.name) || ref(error.type);
        if (KNOWN_ERRORS.has(kind)) result.error_type = kind;
        const words = [ref(error.message), ref(error.description), kind]
            .filter(value => typeof value === 'string').join(' ');
        if (words || result.status === 'error') result.error_summary = classify(words);
    } catch (_) {
        result.error_summary = 'UNAVAILABLE: execution metadata not in an expected format';
    }
    return result;
}

function snapshot(dbPath, afterId) {
    if (!Number.isSafeInteger(afterId) || afterId < 0) throw Error('Invalid execution boundary');
    const { DatabaseSync } = require('node:sqlite');
    const db = new DatabaseSync(dbPath, { readOnly: true });
    try {
        const rows = db.prepare(
            "SELECT e.id,e.status,d.data FROM execution_entity e LEFT JOIN execution_data d ON d.executionId=e.id WHERE e.mode='webhook' AND e.id>? ORDER BY e.id DESC LIMIT 5"
        ).all(afterId);
        return rows.map(summarize);
    } finally {
        db.close();
    }
}

module.exports = { summarize, snapshot };
