"""Seed the CF7 demo after initial WordPress installation on a fresh lab."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = r"""
define('DISABLE_WP_CRON', true);
require 'wp-load.php';
require_once ABSPATH . 'wp-admin/includes/plugin.php';

$integration = 'cf7-n8n-integration/cf7-n8n-integration.php';
if (is_plugin_active($integration) && !get_option('cf7_lab_seeded')) {
    fwrite(STDERR, "This site already has an independently configured integration.\n");
    exit(1);
}
$secret = getenv('CF7_LAB_WEBHOOK_SECRET');
if ($secret === false || $secret === '') {
    fwrite(STDERR, "Missing local Compose webhook configuration.\n");
    exit(1);
}
update_option('cf7_lab_seeded', 1);
foreach (array('contact-form-7/wp-contact-form-7.php', $integration) as $plugin) {
    $result = activate_plugin($plugin);
    if (is_wp_error($result)) {
        fwrite(STDERR, "Plugin activation failed.\n");
        exit(1);
    }
}
WPCF7_ContactForm::register_post_type();
$saved_form = get_page_by_path('lead-intake-form', OBJECT, WPCF7_ContactForm::post_type);
$form = $saved_form ? WPCF7_ContactForm::get_instance($saved_form)
                    : WPCF7_ContactForm::get_template(array('title' => 'Lead Intake Form'));
$form->set_properties(array(
    'form' => stream_get_contents(STDIN),
    'mail' => array(
        'active' => true,
        'sender' => 'CF7 Lab <wordpress@example.invalid>',
        'recipient' => 'lab-inbox@example.invalid',
        'subject' => 'WordPress lead capture: [your-name]',
        'body' => "[your-name]\n[your-email]\n[your-message]",
        'additional_headers' => '',
        'attachments' => '',
        'use_html' => false,
        'exclude_blank' => false,
    ),
));
$form_id = $form->save();
if (!$form_id) {
    fwrite(STDERR, "Could not save the lab form.\n");
    exit(1);
}
update_option('cf7_lab_form_id', $form_id);
update_option('cf7_n8n_webhook_url', 'http://n8n:5678/webhook/cf7-intake');
update_option('cf7_n8n_webhook_secret', $secret);
CF7_N8N_Integration::get_instance()->activate();
switch_theme('cf7-lab-theme');
global $wpdb;
$table = $wpdb->prefix . 'cf7_n8n_outbox';
if ($wpdb->get_var($wpdb->prepare('SHOW TABLES LIKE %s', $wpdb->esc_like($table))) !== $table) {
    fwrite(STDERR, "Outbox table is missing.\n");
    exit(1);
}
echo "Local CF7 form ready: " . $form_id . PHP_EOL;
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh-lab", action="store_true",
                        help="confirm this is a newly installed, dedicated local demo")
    if not parser.parse_args().fresh_lab:
        parser.error("only use this seed on a fresh dedicated lab")
    template = (ROOT / "wordpress" / "cf7-form-template.html").read_bytes()
    run = subprocess.run(
        ["docker", "compose", "exec", "-T", "wordpress", "php", "-r", BOOTSTRAP],
        cwd=ROOT, input=template, capture_output=True, timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not run.returncode and run.stdout.startswith(b"Local CF7 form ready: "):
        print(run.stdout.decode().strip())
        return 0
    print("WordPress seed failed. Confirm initial WordPress installation and a fresh lab.")
    return run.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
