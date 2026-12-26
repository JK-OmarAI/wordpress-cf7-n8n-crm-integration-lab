<?php
/**
 * Plugin Name: Contact Form 7 to n8n Reliable Intake & Outbox
 * Plugin URI:  https://github.com/om192/portfolio-024-wordpress-cf7-n8n-lab
 * Description: Robust, authenticated webhook integration from Contact Form 7 to n8n with an idempotency gate, local outbox, and scheduled retry worker.
 * Version:     1.0.0
 * Author:      First Dollar OS Labs
 * Author URI:  https://github.com/om192
 * License:     GPL-2.0-or-later
 * Text Domain: cf7-n8n-integration
 */

if (!defined('ABSPATH')) {
    exit; // Exit if accessed directly
}

define('CF7_N8N_VERSION', '1.0.0');
define('CF7_N8N_PLUGIN_DIR', plugin_dir_path(__FILE__));

class CF7_N8N_Integration {
    private static $instance = null;
    private $table_name;

    public static function get_instance() {
        if (null === self::$instance) {
            self::$instance = new self();
        }
        return self::$instance;
    }

    private function __construct() {
        global $wpdb;
        $this->table_name = $wpdb->prefix . 'cf7_n8n_outbox';

        register_activation_hook(__FILE__, array($this, 'activate'));
        register_deactivation_hook(__FILE__, array($this, 'deactivate'));

        // Contact Form 7 submission hook
        add_action('wpcf7_before_send_mail', array($this, 'intercept_submission_id'), 10, 3);
        add_action('wpcf7_before_send_mail', array($this, 'handle_cf7_submission'), 20, 2);

        // Outbox retry cron schedule
        add_filter('cron_schedules', array($this, 'add_cron_interval'));
        add_action('cf7_n8n_process_outbox_cron', array($this, 'process_outbox'));

        // Admin settings
        add_action('admin_menu', array($this, 'add_admin_menu'));
        add_action('admin_init', array($this, 'register_settings'));

        // Route internal WordPress mail to Mailpit container
        add_action('phpmailer_init', array($this, 'configure_smtp'));
    }

    public function configure_smtp($phpmailer) {
        $phpmailer->isSMTP();
        $phpmailer->Host = 'mailpit';
        $phpmailer->Port = 1025;
        $phpmailer->SMTPAuth = false;
        $phpmailer->SMTPSecure = '';
    }

    public function activate() {
        global $wpdb;
        $charset_collate = $wpdb->get_charset_collate();

        $sql = "CREATE TABLE IF NOT EXISTS {$this->table_name} (
            id BIGINT(20) UNSIGNED NOT NULL AUTO_INCREMENT,
            submission_id VARCHAR(128) NOT NULL,
            payload LONGTEXT NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
            retry_count INT(11) NOT NULL DEFAULT 0,
            last_error TEXT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL,
            PRIMARY KEY (id),
            UNIQUE KEY uk_submission_id (submission_id),
            KEY idx_status (status)
        ) $charset_collate;";

        require_once(ABSPATH . 'wp-admin/includes/upgrade.php');
        dbDelta($sql);

        // Default settings
        if (!get_option('cf7_n8n_webhook_url')) {
            update_option('cf7_n8n_webhook_url', 'http://n8n:5678/webhook/cf7-intake');
        }
        if (!get_option('cf7_n8n_webhook_secret')) {
            update_option('cf7_n8n_webhook_secret', wp_generate_password(32, false));
        }

        // Schedule cron
        if (!wp_next_scheduled('cf7_n8n_process_outbox_cron')) {
            wp_schedule_event(time(), 'every_minute', 'cf7_n8n_process_outbox_cron');
        }
    }

    public function deactivate() {
        $timestamp = wp_next_scheduled('cf7_n8n_process_outbox_cron');
        if ($timestamp) {
            wp_unschedule_event($timestamp, 'cf7_n8n_process_outbox_cron');
        }
    }

    public function add_cron_interval($schedules) {
        $schedules['every_minute'] = array(
            'interval' => 60,
            'display'  => __('Every Minute', 'cf7-n8n-integration')
        );
        return $schedules;
    }

    /**
     * Intercept and inject unique submission_id into WPCF7 submission
     */
    public function intercept_submission_id($contact_form, &$abort, $submission) {
        if (!$submission) {
            return;
        }
        $data = $submission->get_posted_data();
        if (empty($data['submission_id'])) {
            $uuid = 'cf7_' . wp_generate_uuid4();
            $_POST['submission_id'] = $uuid;
            if (method_exists($submission, 'add_posted_data_field')) {
                $submission->add_posted_data_field('submission_id', $uuid);
            }
        }
    }

    /**
     * Handle completed Contact Form 7 submission
     */
    public function handle_cf7_submission($contact_form, &$abort = false) {
        if ($abort) {
            return;
        }
        $submission = WPCF7_Submission::get_instance();
        $posted_data = $submission ? $submission->get_posted_data() : array();

        // Extract and sanitize standard lead fields
        $submission_id = !empty($posted_data['submission_id']) 
            ? sanitize_text_field($posted_data['submission_id']) 
            : (!empty($_POST['submission_id']) ? sanitize_text_field($_POST['submission_id']) : 'cf7_' . wp_generate_uuid4());

        $service_raw = $posted_data['service-required'] ?? $posted_data['service_required'] ?? $_POST['service-required'] ?? null;
        if (is_array($service_raw)) {
            $service_raw = reset($service_raw);
        }
        $service_required = !empty($service_raw) ? sanitize_text_field($service_raw) : 'n8n Workflow Automation';

        $lead_payload = array(
            'submission_id'    => $submission_id,
            'full_name'        => sanitize_text_field($posted_data['your-name'] ?? $posted_data['full_name'] ?? $_POST['your-name'] ?? ''),
            'email'            => sanitize_email($posted_data['your-email'] ?? $posted_data['email'] ?? $_POST['your-email'] ?? ''),
            'phone'            => sanitize_text_field($posted_data['your-phone'] ?? $posted_data['phone'] ?? $_POST['your-phone'] ?? ''),
            'company'          => sanitize_text_field($posted_data['your-company'] ?? $posted_data['company'] ?? $_POST['your-company'] ?? ''),
            'service_required' => $service_required,
            'message'          => sanitize_textarea_field($posted_data['your-message'] ?? $posted_data['message'] ?? $_POST['your-message'] ?? ''),
            'source_form_id'   => $contact_form ? $contact_form->id() : 4,
            'submitted_at'     => current_time('mysql', 1)
        );

        if (!$this->persist($lead_payload)) {
            $abort = true;
            return;
        }
        $this->deliver($submission_id);
    }

    private function committed($response, $submission_id) {
        if (is_wp_error($response) || !in_array(wp_remote_retrieve_response_code($response), array(200, 201, 202), true)) {
            return false;
        }
        $body = json_decode(wp_remote_retrieve_body($response), true);
        return ($body['status'] ?? null) === 'COMMITTED'
            && ($body['submission_id'] ?? null) === $submission_id
            && is_int($body['lead_id'] ?? null) && $body['lead_id'] > 0;
    }

    private function persist($payload) {
        global $wpdb;
        $id = $payload['submission_id'];
        $body = wp_json_encode($payload);
        if (!is_string($id) || $id === '' || strlen($id) > 128 || $body === false) {
            return false;
        }
        $now = current_time('mysql', 1);
        // Commit the first payload for this ID before any HTTP attempt.
        return $wpdb->query($wpdb->prepare(
            "INSERT INTO {$this->table_name} (submission_id, payload, status, created_at, updated_at)
             VALUES (%s, %s, 'PENDING', %s, %s)
             ON DUPLICATE KEY UPDATE submission_id = submission_id",
            $id, $body, $now, $now
        )) !== false;
    }

    public function dispatch_or_enqueue($payload) {
        return $this->persist($payload) && $this->deliver($payload['submission_id']);
    }

    private function deliver($submission_id) {
        global $wpdb;
        // A connection-scoped lock serializes dispatch and retry for the same row.
        // If PHP exits, the database releases the lock and the pending row remains.
        $lock = hash('sha256', DB_NAME . ':' . $this->table_name . ':' . strtolower($submission_id));
        if ((string) $wpdb->get_var($wpdb->prepare('SELECT GET_LOCK(%s, 0)', $lock)) !== '1') {
            return false;
        }

        try {
            $item = $wpdb->get_row($wpdb->prepare(
                "SELECT id, submission_id, payload, status, retry_count FROM {$this->table_name} WHERE submission_id = %s",
                $submission_id
            ));
            if (!$item || $item->status !== 'PENDING' || (int) $item->retry_count >= 5) {
                return $item && $item->status === 'DELIVERED';
            }

            $response = wp_remote_post(get_option('cf7_n8n_webhook_url'), array(
                'headers' => array(
                    'Content-Type'    => 'application/json',
                    'X-Webhook-Secret' => get_option('cf7_n8n_webhook_secret'),
                    'X-Submission-ID' => $item->submission_id,
                    'User-Agent'      => 'WordPress-CF7-n8n/' . CF7_N8N_VERSION,
                ),
                'body'        => $item->payload,
                'timeout'     => 5,
                'redirection' => 0,
                'blocking'    => true,
            ));

            $delivered = $this->committed($response, $item->submission_id);
            $attempts = (int) $item->retry_count + 1;
            $error = null;
            if (!$delivered) {
                $error = is_wp_error($response)
                    ? $response->get_error_message()
                    : 'Unexpected acknowledgement, HTTP ' . wp_remote_retrieve_response_code($response);
            }
            $changed = $wpdb->update($this->table_name, array(
                'status'      => $delivered ? 'DELIVERED' : ($attempts >= 5 ? 'FAILED' : 'PENDING'),
                'retry_count' => $attempts,
                'last_error'  => $error === null ? null : substr($error, 0, 500),
                'updated_at'  => current_time('mysql', 1),
            ), array('id' => $item->id, 'status' => 'PENDING', 'retry_count' => $item->retry_count));
            return $delivered && $changed === 1;
        } finally {
            $wpdb->get_var($wpdb->prepare('SELECT RELEASE_LOCK(%s)', $lock));
        }
    }

    public function process_outbox($only_id = null) {
        global $wpdb;
        $sql = "SELECT submission_id FROM {$this->table_name} WHERE status = 'PENDING' AND retry_count < %d";
        $args = array(5);
        if ($only_id !== null && $only_id !== '') {
            $sql .= " AND submission_id = %s";
            $args[] = $only_id;
        }
        foreach ($wpdb->get_col($wpdb->prepare($sql . " ORDER BY id ASC LIMIT 20", $args)) as $id) {
            $this->deliver($id);
        }
    }

    public function add_admin_menu() {
        add_submenu_page(
            'wpcf7',
            __('n8n Webhook Outbox', 'cf7-n8n-integration'),
            __('n8n Outbox', 'cf7-n8n-integration'),
            'manage_options',
            'cf7-n8n-outbox',
            array($this, 'render_admin_page')
        );
    }

    public function register_settings() {
        register_setting('cf7_n8n_options_group', 'cf7_n8n_webhook_url');
        register_setting('cf7_n8n_options_group', 'cf7_n8n_webhook_secret');
    }

    public function render_admin_page() {
        global $wpdb;
        $items = $wpdb->get_results("SELECT * FROM {$this->table_name} ORDER BY id DESC LIMIT 50");
        ?>
        <div class="wrap">
            <h1><?php _e('Contact Form 7 → n8n Integration & Outbox', 'cf7-n8n-integration'); ?></h1>
            <form method="post" action="options.php">
                <?php settings_fields('cf7_n8n_options_group'); ?>
                <table class="form-table">
                    <tr>
                        <th scope="row"><?php _e('n8n Webhook URL', 'cf7-n8n-integration'); ?></th>
                        <td><input type="text" name="cf7_n8n_webhook_url" value="<?php echo esc_attr(get_option('cf7_n8n_webhook_url')); ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><?php _e('Webhook Secret Key', 'cf7-n8n-integration'); ?></th>
                        <td><input type="password" name="cf7_n8n_webhook_secret" value="<?php echo esc_attr(get_option('cf7_n8n_webhook_secret')); ?>" class="regular-text" /></td>
                    </tr>
                </table>
                <?php submit_button(); ?>
            </form>

            <h2><?php _e('Recent Outbox Submissions', 'cf7-n8n-integration'); ?></h2>
            <table class="widefat fixed striped">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Submission ID</th>
                        <th>Status</th>
                        <th>Retries</th>
                        <th>Last Error</th>
                        <th>Created At</th>
                    </tr>
                </thead>
                <tbody>
                    <?php if (empty($items)): ?>
                        <tr><td colspan="6"><?php _e('No submissions recorded yet.', 'cf7-n8n-integration'); ?></td></tr>
                    <?php else: foreach ($items as $item): ?>
                        <tr>
                            <td><?php echo esc_html($item->id); ?></td>
                            <td><code><?php echo esc_html($item->submission_id); ?></code></td>
                            <td><strong><?php echo esc_html($item->status); ?></strong></td>
                            <td><?php echo esc_html($item->retry_count); ?></td>
                            <td><?php echo esc_html($item->last_error ?? '—'); ?></td>
                            <td><?php echo esc_html($item->created_at); ?></td>
                        </tr>
                    <?php endforeach; endif; ?>
                </tbody>
            </table>
        </div>
        <?php
    }
}

add_action('plugins_loaded', array('CF7_N8N_Integration', 'get_instance'));
