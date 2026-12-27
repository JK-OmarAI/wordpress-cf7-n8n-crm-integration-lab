"""No sockets, Docker processes, service writes or real messages."""
import unittest
from unittest.mock import patch

import sys
from pathlib import Path

for location in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(location) not in sys.path:
        sys.path.insert(0, str(location))

import e2e_cf7 as live
from crm.database import mask_email


class EvidenceTests(unittest.TestCase):
    def test_sheet_probe_accepts_elapsed_retries_but_requires_expected_fault(self):
        with patch.object(live, "mock_state", side_effect=[
                {"sid": ["PENDING", 1, "HTTP_503", None]},
                {"sid": ["PENDING", 2, "HTTP_429", None]}]) as query, \
                patch.object(live.time, "sleep"), patch("builtins.print"):
            self.assertIsNone(live.wait_sheet("sid", "PENDING", 1, "HTTP_429"))
            self.assertEqual(query.call_count, 2)

    def test_diagnostic_after_preflight_writes_sanitized_report(self):
        from io import StringIO
        import json
        output = StringIO()
        state = {"stage": "normal_submission", "marker": "PlanX" + "a" * 20,
                 "preflight_passed": True, "after_execution": 3}
        fixture = [{"execution_id": "4", "status": "error", "node": "Validation Passed?",
                    "error_summary": "FILTER_ERROR: condition configuration or type mismatch"}]
        with patch.object(live, "docker", return_value=json.dumps(fixture)) as docker, patch("builtins.print"):
            live.capture_diagnostic(state, RuntimeError("never-record-this-detail"), output)
        report = json.loads(output.getvalue())
        self.assertEqual(report["executions"], fixture)
        self.assertEqual(report["stage"], "normal_submission")
        self.assertEqual(docker.call_args.args[-1], "3")
        self.assertNotIn("never-record-this-detail", output.getvalue())

    def test_diagnostic_failed_preflight_never_queries_docker(self):
        from io import StringIO
        import json
        output = StringIO()
        with patch.object(live, "docker") as docker, patch("builtins.print"):
            live.capture_diagnostic({"stage": "preflight", "preflight_passed": False},
                                    AssertionError("sanitized"), output)
        docker.assert_not_called()
        self.assertIn("PRECHECK_FAILED", json.loads(output.getvalue())["diagnostic_status"])

    def test_cf7_submission_identifies_test_client(self):
        html = '<input name="_wpcf7" value="4"><input name="_wpcf7_unit_tag" value="wpcf7-f4-o1">'
        with patch.object(live, "request", side_effect=[html, '{"status":"mail_sent"}']) as request:
            live.submit("PlanX" + "a" * 20)
        post_args = request.call_args.args
        self.assertEqual(post_args[0], 8088)
        self.assertEqual(post_args[3].get("User-Agent"), "BLACKWALL-CRM-Lab-E2E/1.0")
        self.assertTrue(post_args[3]["Content-Type"].startswith("multipart/form-data; boundary="))

    def test_cf7_still_rejects_spam_response(self):
        html = '<input name="_wpcf7" value="4"><input name="_wpcf7_unit_tag" value="wpcf7-f4-o1">'
        with patch.object(live, "request", side_effect=[html, '{"status":"spam"}']):
            with self.assertRaisesRegex(AssertionError, "Unexpected CF7 status: spam"):
                live.submit("PlanX" + "b" * 20)

    def test_mask(self):
        self.assertEqual(mask_email("fixture@example.invalid"), "f***@example.invalid")

    def test_mail_offline_fails(self):
        with patch.object(live, "request", side_effect=ConnectionRefusedError):
            with self.assertRaises(ConnectionRefusedError):
                live.notifications("PlanX")

    def test_mail_missing_fails(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"]]), \
             patch.object(live, "notifications", return_value=[]), patch.object(live.time, "sleep"):
            with self.assertRaisesRegex(AssertionError, "Missing"):
                live.verify("name", "key")

    def test_unrelated_mail_fails(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"]]), \
             patch.object(live, "notifications", return_value=["mail"]), \
             patch.object(live, "request", return_value='{"Text":"CRM ID: 10 unrelated"}'):
            with self.assertRaisesRegex(AssertionError, "match"):
                live.verify("name", "key")

    def test_duplicate_rows_fail(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"], [2, "key", "name"]]):
            with self.assertRaisesRegex(AssertionError, "count"):
                live.verify("name", "key")

    def test_outage_failure_still_restores(self):
        with patch("builtins.print"), patch.object(live, "preflight"), patch.object(live, "submit", side_effect=[None, OSError]), \
             patch.object(live, "event"), patch.object(live, "verify"), \
             patch.object(live, "docker", return_value="false") as cli, patch.object(live, "wait_ready"):
            with self.assertRaises(OSError):
                live.run()
            cli.assert_called_with("start", live.N8N)

    def test_wrong_crm_id_prefix_fails(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"]]), \
             patch.object(live, "notifications", return_value=["mail"]), \
             patch.object(live, "request", return_value='{"Text":"Submission ID: key\\nCRM ID: 10"}'):
            with self.assertRaisesRegex(AssertionError, "match"):
                live.verify("name", "key")

    def test_notification_ids_must_match_entire_lines(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"]]), \
             patch.object(live, "notifications", return_value=["mail"]), \
             patch.object(live, "request", return_value='{"Text":"Submission ID: key\\nCRM ID: 1.5"}'):
            with self.assertRaisesRegex(AssertionError, "match"):
                live.verify("name", "key")

    def test_notification_with_exact_ids_passes(self):
        with patch.object(live, "leads", return_value=[[1, "key", "name"]]), \
             patch.object(live, "notifications", return_value=["mail"]), \
             patch.object(live, "request", return_value='{"Text":"Submission ID: key\\r\\nCRM ID: 1"}'), \
             patch("builtins.print"):
            self.assertEqual(live.verify("name", "key"), (1, ["mail"]))

    def test_smtp_failure_restores_mailpit_if_submission_raises(self):
        with patch.object(live, "latest_webhook_execution", return_value=None), \
             patch.object(live, "docker", return_value="false") as cli, \
             patch.object(live, "submit", side_effect=OSError), patch.object(live, "wait_ready"):
            with self.assertRaises(OSError):
                live.smtp_failure("smtp", "previous", ["old"])
            cli.assert_called_with("start", live.MAIL)

    def test_smtp_still_running_times_out_and_restores_mailpit(self):
        with patch.object(live, "latest_webhook_execution",
                          side_effect=[None, {"id": 3, "status": "running"}]), \
                patch.object(live, "docker", return_value="false") as cli, \
                patch.object(live, "submit"), patch.object(live, "event", return_value="key"), \
                patch.object(live, "crm_id", return_value=1), patch.object(live, "wait_ready"), \
                patch.object(live.time, "monotonic", side_effect=[0, 1, 151]), \
                patch.object(live.time, "sleep"):
            with self.assertRaisesRegex(AssertionError, "did not reach an error"):
                live.smtp_failure("smtp", "previous", ["old"])
            cli.assert_called_with("start", live.MAIL)

    def test_smtp_failure_requires_same_crm_id_after_retry(self):
        execution = {"id": 3, "status": "error"}
        with patch.object(live, "latest_webhook_execution", side_effect=[None, execution]), \
             patch.object(live, "docker", return_value="false"), patch.object(live, "submit"), \
             patch.object(live, "event", return_value="key"), patch.object(live, "crm_id", return_value=1), \
             patch.object(live, "wait_ready"), patch.object(live, "notifications", side_effect=[["old"], []]), \
             patch.object(live, "retry") as retry, patch.object(live, "verify", return_value=(2, ["new"])):
            with self.assertRaisesRegex(AssertionError, "changed the CRM ID"):
                live.smtp_failure("smtp", "previous", ["old"])
            retry.assert_called_once_with("smtp", "key")
