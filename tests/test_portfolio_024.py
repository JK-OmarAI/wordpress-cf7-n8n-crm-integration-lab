"""Offline integration of the Python outbox model with real temporary SQLite."""
from io import BytesIO
import json
import os
import tempfile
import unittest
from urllib.error import HTTPError
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch, MagicMock

# Support discovery from the parent workspace as well as the lab root.
import sys
if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crm.database import count_leads, get_lead_by_id, init_db, insert_lead
from wordpress.cf7_outbox_harness import WordPressCF7OutboxHarness


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, CRM_DATABASE_PATH=str(root / "crm.db")))
        init_db()
        self.box = WordPressCF7OutboxHarness(str(root / "outbox.db"), "http://127.0.0.1/", "fixture")
        self.lead = dict(submission_id=f"cf7_{uuid4()}", full_name="Lab Fixture",
                         email="fixture@example.invalid", message="Local only",
                         service_required="n8n Workflow Automation")
        self.http = self.enterContext(patch("urllib.request.urlopen"))

    def test_persistence_and_replay(self):
        first = insert_lead(self.lead)
        self.assertFalse(first["is_duplicate"])
        replay = insert_lead(self.lead)
        self.assertTrue(replay["is_duplicate"])
        self.assertEqual(first["id"], replay["id"])
        self.assertEqual(get_lead_by_id(first["id"])["full_name"], self.lead["full_name"])
        self.assertEqual(count_leads(), 1)

    def test_retry_limit(self):
        self.http.side_effect = ConnectionRefusedError()
        self.assertFalse(self.box.submit_cf7_form(self.lead)["success"])
        self.assertEqual(self.box.process_outbox(max_retries=2)[0]["status"], "FAILED")
        self.assertEqual(self.box.process_outbox(), [])
        self.assertEqual(count_leads(), 0)

    def test_recovery_via_worker(self):
        self.http.side_effect = ConnectionRefusedError()
        self.assertEqual(self.box.submit_cf7_form(self.lead)["status"], "PENDING")
        self.assertEqual(count_leads(), 0)

        self.http.side_effect = self.commit_response
        self.assertEqual(self.box.process_outbox()[0]["status"], "DELIVERED")
        self.assertEqual(self.box.process_outbox(), [])
        self.assertEqual(count_leads(), 1)
        self.assertEqual(self.http.call_count, 2)

    def commit_response(self, request, timeout):
        lead = insert_lead(json.loads(request.data))
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = json.dumps({
            "status": "COMMITTED", "lead_id": lead["id"],
            "submission_id": lead["submission_id"],
        }).encode()
        return response

    def test_crm_commit_before_smtp_failure_stays_pending_until_retry(self):
        def fail_after_commit(request, timeout):
            insert_lead(json.loads(request.data))
            response = HTTPError(request.full_url, 500, "Synthetic SMTP refusal", {}, BytesIO())
            self.addCleanup(response.close)
            raise response

        self.http.side_effect = fail_after_commit
        self.assertEqual(self.box.submit_cf7_form(self.lead)["status"], "PENDING")
        self.assertEqual(count_leads(), 1)
        first = insert_lead(self.lead)
        self.assertTrue(first["is_duplicate"])

        self.http.side_effect = self.commit_response
        self.assertEqual(self.box.process_outbox()[0]["status"], "DELIVERED")
        replay = insert_lead(self.lead)
        self.assertEqual(replay["id"], first["id"])
        self.assertEqual(count_leads(), 1)

    def test_wrong_ack_never_delivers(self):
        response = self.http.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"status":"COMMITTED","submission_id":"wrong","lead_id":1}'
        self.assertEqual(self.box.submit_cf7_form(self.lead)["status"], "PENDING")
        self.assertEqual(self.box.process_outbox()[0]["status"], "PENDING")

    def test_interruption_leaves_committed_outbox_row(self):
        self.http.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.box.submit_cf7_form(self.lead)
        row, = self.box.get_outbox_items()
        self.assertEqual(row["submission_id"], self.lead["submission_id"])
        self.assertEqual(row["status"], "PENDING")
        self.http.side_effect = self.commit_response
        self.assertEqual(self.box.process_outbox()[0]["status"], "DELIVERED")

    def test_slow_failure_cannot_reverse_a_parallel_ack(self):
        self.http.side_effect = TimeoutError()
        self.box.submit_cf7_form(self.lead)
        def delayed_failure(request, timeout):
            self.http.side_effect = self.commit_response
            self.assertEqual(self.box.process_outbox()[0]["status"], "DELIVERED")
            raise TimeoutError("late response")
        self.http.side_effect = delayed_failure
        observed = self.box.process_outbox()
        self.assertEqual(self.box.get_outbox_items()[0]["status"], "DELIVERED")
        self.assertEqual(observed[0]["status"], "DELIVERED")
        self.assertEqual(self.box.process_outbox(), [])
