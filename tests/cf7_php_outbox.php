<?php
// Exercise the actual plugin PHP with synthetic WordPress and HTTP boundaries.
define('ABSPATH', __DIR__ . '/');
define('DB_NAME', 'outbox_fixture');

function plugin_dir_path($file) { return dirname($file) . '/'; }
function add_action(...$args) {}
function add_filter(...$args) {}
function register_activation_hook(...$args) {}
function register_deactivation_hook(...$args) {}
function wp_json_encode($value) { return json_encode($value, JSON_THROW_ON_ERROR); }
function current_time(...$args) { return '2026-12-26 00:00:00'; }
function get_option($name) {
    return [
        'cf7_n8n_webhook_url' => 'http://n8n:5678/webhook/cf7-intake',
        'cf7_n8n_webhook_secret' => 'synthetic-test-value',
    ][$name];
}

final class WP_Error {
    public function get_error_message() { return 'Synthetic connection refused'; }
}

function is_wp_error($response) { return $response instanceof WP_Error; }
function wp_remote_retrieve_response_code($response) { return $response['code']; }
function wp_remote_retrieve_body($response) { return $response['body']; }

function require_check($condition, $message) {
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function wp_remote_post($url, $options) {
    global $replies, $payload, $wpdb;
    require_check($wpdb->locked && $wpdb->row->status === 'PENDING', 'HTTP called before durable pending write');
    require_check($url === 'http://n8n:5678/webhook/cf7-intake', 'Unexpected webhook target');
    require_check($options['redirection'] === 0, 'Webhook redirects allowed');
    require_check($options['headers']['X-Submission-ID'] === $payload['submission_id'], 'Request ID changed');
    require_check(json_decode($options['body'], true) === $payload, 'Stored payload changed');
    require_check(count($replies) > 0, 'Unexpected HTTP attempt');
    $reply = array_shift($replies);
    if ($reply instanceof Throwable) {
        throw $reply;
    }
    return $reply;
}

// Capture the plugin's database writes without a running WordPress database.
final class FixtureWpdb {
    public $prefix = 'wp_';
    public $row;
    public $locked = false;
    public $fail_insert = false;

    public function query($query) {
        [$sql, $args] = $query;
        require_check(str_contains($sql, 'ON DUPLICATE KEY UPDATE'), 'Insert is not idempotent');
        if ($this->fail_insert) {
            return false;
        }
        if ($this->row) {
            return 0;
        }
        $this->row = (object) ['id' => 1, 'submission_id' => $args[0], 'payload' => $args[1],
                               'status' => 'PENDING', 'retry_count' => 0];
        return 1;
    }

    public function prepare($sql, ...$args) {
        return [$sql, $args];
    }

    public function get_var($query) {
        if (str_contains($query[0], 'GET_LOCK')) {
            require_check(!$this->locked, 'Lock already held');
            $this->locked = true;
        } else {
            require_check($this->locked && str_contains($query[0], 'RELEASE_LOCK'), 'Unexpected lock query');
            $this->locked = false;
        }
        return '1';
    }

    public function get_row($query) {
        require_check($this->locked && $query[1] === [$this->row->submission_id], 'Unexpected selected ID');
        return clone $this->row;
    }

    public function get_col($query) {
        [$sql, [$args]] = $query;
        require_check(str_contains($sql, 'AND submission_id = %s'), 'Retry scope is not limited to one ID');
        require_check($args === [5, $this->row->submission_id], 'Unexpected retry filter arguments');
        require_check($this->row->status === 'PENDING', 'Non-pending row selected for retry');
        return [$this->row->submission_id];
    }

    public function update($table, $data, $where) {
        $expected = ['id' => 1, 'status' => 'PENDING', 'retry_count' => $this->row->retry_count];
        require_check($this->locked && $table === 'wp_cf7_n8n_outbox' && $where === $expected, 'Unexpected retry update');
        $this->row = (object) ($data + (array) $this->row);
        return 1;
    }
}

function ack($id, $lead_id) {
    return ['code' => 200, 'body' => wp_json_encode([
        'status' => 'COMMITTED', 'submission_id' => $id, 'lead_id' => $lead_id,
    ])];
}

$wpdb = new FixtureWpdb();
require __DIR__ . '/../wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php';
$plugin = CF7_N8N_Integration::get_instance();
$id = 'cf7_' . bin2hex(random_bytes(16));
$payload = ['submission_id' => $id, 'full_name' => 'Synthetic PHP fixture'];
$valid = ack($id, 1);
$wrong_id = ack('cf7_' . bin2hex(random_bytes(16)), 1);
$missing_lead = ack($id, null);

foreach ([
    'matching commit' => [$valid, true, 'DELIVERED'],
    'wrong submission ID' => [$wrong_id, false, 'PENDING'],
    'missing lead ID' => [$missing_lead, false, 'PENDING'],
    'connection refusal' => [new WP_Error(), false, 'PENDING'],
] as $name => [$response, $expected_result, $expected_status]) {
    $wpdb->row = null;
    $replies = [$response];
    require_check($plugin->dispatch_or_enqueue($payload) === $expected_result, "Dispatch result: $name");
    require_check($wpdb->row->status === $expected_status, "Dispatch outbox state: $name");
    require_check($replies === [], "Dispatch did not consume exactly one reply: $name");
    echo "PASS PHP dispatch: $name\n";
}

$wpdb->row = null;
$wpdb->fail_insert = true;
require_check(!$plugin->dispatch_or_enqueue($payload) && !$wpdb->row, 'Send attempted after storage failure');
$wpdb->fail_insert = false;
echo "PASS PHP storage failure prevents dispatch\n";

$interrupted = new RuntimeException('Synthetic process interruption during HTTP');
$replies = [$interrupted];
try {
    $plugin->dispatch_or_enqueue($payload);
    throw new RuntimeException('Expected interruption');
} catch (RuntimeException $error) {
    require_check($error === $interrupted, 'Unexpected dispatch exception');
}
require_check($wpdb->row->status === 'PENDING' && !$wpdb->locked, 'Interrupted dispatch lost queued work');
echo "PASS PHP interrupted dispatch leaves pending work\n";

foreach ([
    'wrong submission ID' => [$wrong_id, 'PENDING'],
    'missing lead ID' => [$missing_lead, 'PENDING'],
    'matching commit' => [$valid, 'DELIVERED'],
] as $name => [$response, $expected_status]) {
    $replies = [$response];
    $plugin->process_outbox($id);
    require_check($wpdb->row->status === $expected_status, "Retry outbox state: $name");
    require_check($wpdb->row->submission_id === $id && $replies === [], "Retry request changed: $name");
    echo "PASS PHP targeted retry: $name\n";
}

$replay = array_replace($payload, ['full_name' => 'Different replay payload']);
require_check($plugin->dispatch_or_enqueue($replay), 'Delivered replay was rejected');
require_check(json_decode($wpdb->row->payload, true) === $payload, 'Replay replaced the stored payload');
echo "PASS PHP delivered replay keeps its payload and skips HTTP\n";
