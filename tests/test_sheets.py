"""Synthetic SQLite integration and offline Sheets v4 contract tests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from crm import database, sheets
from crm.sheet_preview import preview


class SheetsTests(unittest.TestCase):
    def test_mock_conflict_after_lost_ack_preserves_foreign_row(self):
        database.insert_lead(self.lead)
        write = sheets.mock_write

        def lost(*args):
            write(*args)
            raise TimeoutError()

        with patch.object(sheets, 'mock_write', lost):
            self.assertTrue(sheets.process_one())
        self.assertEqual(self.jobs(), [('PENDING', 1, 'TRANSPORT')])
        self.sql("""UPDATE mock_sheet SET cells='["another-lead"]' WHERE row_number=2""")
        self.clock.return_value += 6
        self.assertTrue(sheets.process_one())
        self.assertEqual(self.jobs(), [('FAILED', 2, 'ROW_OCCUPIED')])
        self.assertEqual(self.sql('SELECT * FROM mock_sheet'), [(2, '["another-lead"]')])
        self.https.assert_not_called()

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, CRM_DATABASE_PATH=str(Path(tmp) / "crm.db"),
                                     SHEETS_MODE="mock", SHEETS_SANDBOX_ID="test_doc_123"))
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.clock = self.enterContext(patch("crm.sheets.time.time", return_value=1000))
        self.lead = dict(submission_id="cf7_original", full_name="Demo <script>",
                         email="demo@example.invalid", phone="+123", company="@demo",
                         service_required="Forms", message=" \t=1+2")
        database.init_db()

    def sql(self, sql):
        with closing(database.get_connection()) as db, db:
            return [tuple(row) for row in db.execute(sql)]

    def jobs(self):
        return self.sql("SELECT state, attempts, error FROM sheet_jobs")

    def test_off_and_invalid_config_never_enqueue_or_backfill(self):
        for mode in ("off", "invalid", "sandbox"):
            with patch.dict(os.environ, SHEETS_MODE=mode, SHEETS_SANDBOX_ID="../"):
                lead = dict(self.lead, submission_id="cf7_" + mode)
                database.insert_lead(lead)
            self.assertTrue(database.insert_lead(lead)["is_duplicate"])
        self.assertFalse(sheets.process_one())
        self.assertEqual(self.jobs(), [])
        self.https.assert_not_called()

    def test_queue_and_crm_rollback_together(self):
        self.sql("CREATE TRIGGER reject BEFORE INSERT ON sheet_jobs BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            database.insert_lead(self.lead)
        self.assertEqual(database.count_leads(), 0)

    def test_normal_duplicate_original_and_preview(self):
        database.insert_lead(self.lead)
        self.assertTrue(sheets.process_one())
        self.assertTrue(database.insert_lead(dict(self.lead, message="Changed"))["is_duplicate"])
        self.assertFalse(sheets.process_one())
        [(row, payload)] = self.sql("SELECT * FROM mock_sheet")
        self.assertEqual(row, 2)
        self.assertEqual(json.loads(payload)[5:], ["'+123", "'@demo", "Forms", "' \t=1+2"])
        self.assertEqual(database.get_lead_by_id(1)["message"], self.lead["message"])
        self.assertIn("Demo &lt;script&gt;", preview())
        self.assertNotIn("<script>", preview())
        self.https.assert_not_called()

    def test_formula_prefixes(self):
        for prefix in ("", " ", "\t", "\r\n", "\u200b\ufeff", "\x00 \u00a0"):
            for operator in "=+-@＝＋－＠":
                value = prefix + operator + "1"
                self.assertEqual(sheets.safe_cell(value), "'" + value)
        self.assertEqual(sheets.safe_cell(None), "")
        self.assertEqual(sheets.safe_cell("A+B"), "A+B")

    def test_parallel_intake_and_workers(self):
        leads = [dict(self.lead, submission_id=f"cf7_demo_{i}") for i in range(12)]
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(database.insert_lead, leads * 4))
            writes = list(pool.map(lambda _: sheets.process_one(), range(24)))
        self.assertEqual(sum(not item["is_duplicate"] for item in results), 12)
        self.assertEqual(sum(writes), 12)
        self.assertEqual(self.jobs(), [("DELIVERED", 1, None)] * 12)
        self.assertEqual(database.count_leads(), 12)
        self.assertEqual({json.loads(r[0])[0] for r in self.sql("SELECT cells FROM mock_sheet")},
                         {item["submission_id"] for item in leads})

    def test_transient_backoff_and_recovery(self):
        database.insert_lead(self.lead)
        for attempt, status in enumerate((429, 503), start=1):
            self.sql(f"INSERT OR REPLACE INTO mock_fault VALUES (1,{status})")
            self.assertTrue(sheets.process_one())
            self.assertEqual(self.jobs(), [("PENDING", attempt, f"HTTP_{status}")])
            self.assertFalse(sheets.process_one())
            self.assertFalse(self.sql("SELECT * FROM mock_sheet"))
            [(due,)] = self.sql("SELECT due FROM sheet_jobs")
            self.assertGreaterEqual(due, self.clock.return_value + 2 ** (attempt + 1))
            self.clock.return_value = due
        self.sql("DELETE FROM mock_fault")
        self.assertTrue(sheets.process_one())
        self.assertEqual(self.jobs(), [("DELIVERED", 3, None)])

    def test_timeout_after_write_and_restart(self):
        database.insert_lead(self.lead)
        write = sheets.mock_write

        def lost(*args):
            write(*args)
            raise TimeoutError()

        with patch.object(sheets, "mock_write", lost):
            sheets.process_one()
        self.assertEqual(self.jobs(), [("PENDING", 1, "TRANSPORT")])
        first = self.sql("SELECT * FROM mock_sheet")
        self.assertEqual(len(first), 1)
        self.clock.return_value += 6
        database.init_db()
        sheets.process_one()
        self.assertEqual(first, self.sql("SELECT * FROM mock_sheet"))
        self.assertEqual(self.jobs(), [("DELIVERED", 2, None)])

    def test_crashed_worker_lease(self):
        database.insert_lead(self.lead)
        sheets.claim("mock", self.clock.return_value)
        self.assertFalse(sheets.process_one())
        self.clock.return_value += sheets.LEASE_SECONDS
        self.assertTrue(sheets.process_one())
        self.assertEqual(self.jobs(), [("DELIVERED", 2, None)])

    def test_exhaustion_and_no_revival_by_replay(self):
        database.insert_lead(self.lead)
        self.sql("INSERT INTO mock_fault VALUES (1,503)")
        for _ in range(6):
            self.assertTrue(sheets.process_one())
            self.clock.return_value += 100
        database.insert_lead(self.lead)
        self.assertFalse(sheets.process_one())
        self.assertEqual(self.jobs(), [("FAILED", 6, "HTTP_503")])

    def sandbox(self):
        os.environ["SHEETS_MODE"] = "sandbox"
        self.enterContext(patch.object(Path, "read_text", return_value="synthetic"))
        database.insert_lead(self.lead)
        return self.https.return_value

    def test_google_contract_no_network(self):
        client = self.sandbox()
        response = client.getresponse.return_value
        response.status = 200
        response.read.side_effect = [b'{"range":"Leads!A2:I2"}',
                                     b'{"spreadsheetId":"test_doc_123","updatedRange":"Leads!A2:I2","updatedCells":9}']
        sheets.process_one()
        self.assertEqual(self.jobs(), [("DELIVERED", 1, None)])
        self.https.assert_called_with("sheets.googleapis.com", timeout=8)
        read, write = client.request.call_args_list
        self.assertEqual(read.args[0], "GET")
        self.assertEqual(write.args[:2], ("PUT", "/v4/spreadsheets/test_doc_123/values/Leads%21A2%3AI2?valueInputOption=RAW"))
        self.assertEqual(json.loads(write.args[2])["values"][0][-1], "' \t=1+2")

    def test_wrong_ack_then_readback_without_second_put(self):
        client = self.sandbox()
        response = client.getresponse.return_value
        response.status = 200
        cells = [sheets.safe_cell(database.get_lead_by_id(1)[k]) for k in sheets.FIELDS]
        response.read.side_effect = [b'{"range":"Leads!A2:I2"}', b'{}',
                                     json.dumps({"range": "Leads!A2:I2", "values": [cells]})]
        sheets.process_one()
        self.assertEqual(self.jobs(), [("PENDING", 1, "INVALID_ACK")])
        self.clock.return_value += 6
        sheets.process_one()
        self.assertEqual(self.jobs(), [("DELIVERED", 2, None)])
        self.assertEqual([c.args[0] for c in client.request.call_args_list], ["GET", "PUT", "GET"])

    def test_quota_hint_and_unauthorized(self):
        client = self.sandbox()
        response = client.getresponse.return_value
        response.status = 429
        response.getheader.return_value = "120"
        sheets.process_one()
        self.assertEqual(self.sql("SELECT due FROM sheet_jobs"), [(1120,)])
        self.clock.return_value = 1120
        response.status = 403
        sheets.process_one()
        self.assertEqual(self.jobs(), [("FAILED", 2, "HTTP_403")])
        self.assertFalse(sheets.process_one())

    def test_destination_pinned_and_occupied_row_protected(self):
        client = self.sandbox()
        with patch.dict(os.environ, SHEETS_SANDBOX_ID="different_doc_123"):
            self.assertFalse(sheets.process_one())
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"range":"Leads!A2:I2","values":[["other"]]}'
        sheets.process_one()
        self.assertEqual(self.jobs(), [("FAILED", 1, "ROW_OCCUPIED")])
        self.assertEqual(client.request.call_count, 1)

    def test_sandbox_rejects_non_fixture_domain(self):
        self.lead["email"] = "demo@other.invalid"
        self.sandbox()
        sheets.process_one()
        self.assertEqual(self.jobs(), [("FAILED", 1, "SYNTHETIC_EMAIL_REQUIRED")])
        self.https.assert_not_called()

    def test_expired_last_claim_needs_review(self):
        database.insert_lead(self.lead)
        for _ in range(sheets.MAX_ATTEMPTS):
            self.assertIsNotNone(sheets.claim("mock", self.clock.return_value))
            self.clock.return_value += sheets.LEASE_SECONDS
        self.assertFalse(sheets.process_one())
        self.assertEqual(self.jobs(), [("FAILED", sheets.MAX_ATTEMPTS, "LEASE_EXPIRED")])

    def test_stale_worker_cannot_replace_newer_delivery(self):
        database.insert_lead(self.lead)
        write = sheets.mock_write

        def delayed(*args):
            self.clock.return_value += sheets.LEASE_SECONDS
            with patch.object(sheets, "mock_write", write):
                self.assertTrue(sheets.process_one())
            raise TimeoutError()

        with patch.object(sheets, "mock_write", delayed):
            self.assertTrue(sheets.process_one())
        self.assertEqual(self.jobs(), [("DELIVERED", 2, None)])
        self.assertEqual(len(self.sql("SELECT * FROM mock_sheet")), 1)

    def test_missing_sandbox_token_does_not_send_any_request(self):
        os.environ["SHEETS_MODE"] = "sandbox"
        database.insert_lead(self.lead)
        with patch.object(Path, "read_text", side_effect=FileNotFoundError()):
            sheets.process_one()
        self.assertEqual(self.jobs(), [("FAILED", 1, "TOKEN_FILE")])
        self.https.assert_not_called()

    def test_empty_state_and_failed_preview(self):
        self.assertIn("No mock jobs yet", preview())
        database.insert_lead(self.lead)
        with patch.object(sheets, "mock_write", side_effect=sheets.DeliveryError("CONFIG")):
            sheets.process_one()
        self.assertIn("FAILED</b>", preview())
        self.assertIn("CONFIG", preview())
