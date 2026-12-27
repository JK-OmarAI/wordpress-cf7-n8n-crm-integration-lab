import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from crm.app import app


class LocalContract(unittest.TestCase):
    def setUp(self):
        path = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, CRM_DATABASE_PATH=str(Path(path)/"crm.db"),
                                     SHEETS_MODE="off"))
        self.client = self.enterContext(TestClient(app))
        self.event = dict(submission_id="demo_001", full_name="Demo Record",
                          email="demo@example.invalid", service_required="Forms",
                          message="Test message")

    def test_api_round_trip(self):
        self.assertEqual(self.client.post("/api/leads", json=self.event).status_code,201)
        duplicate = self.client.post("/api/leads", json=self.event)
        self.assertTrue(duplicate.json()["is_duplicate"])
        self.assertEqual(self.client.get("/health").json()["total_leads"],1)
        self.assertEqual(self.client.get("/mock-sheet").status_code,404)

    def test_bounded_pages_and_blank_name(self):
        for suffix in ("?limit=-1","?limit=99999","?offset=-1"):
            self.assertEqual(self.client.get("/api/leads"+suffix).status_code,422)
        self.assertEqual(self.client.post("/api/leads", json=dict(self.event, full_name="   ")).status_code,422)

    def test_conflicting_submission_id_never_returns_other_contact_data(self):
        self.assertEqual(self.client.post("/api/leads", json=self.event).status_code, 201)
        changed = dict(self.event, email="other@example.invalid", message="Changed message")
        result = self.client.post("/api/leads", json=changed)
        self.assertEqual(result.status_code, 409)
        self.assertNotIn(self.event["email"], result.text)
        self.assertNotIn(changed["message"], result.text)
        self.assertEqual(self.client.get("/health").json()["total_leads"], 1)
        replay = self.client.post("/api/leads", json=dict(self.event, email=" DEMO@example.invalid "))
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["message"], self.event["message"])
