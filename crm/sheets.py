"""Optional, single-destination Sheets outbox. No provider I/O in intake."""
from contextlib import closing
import http.client
import json
import logging
from pathlib import Path
import random
import re
import sqlite3
import time
import unicodedata
from urllib.parse import quote

if __package__:
    from .database import get_connection, target
else:
    from database import get_connection, target

FIELDS = ("submission_id", "id", "created_at", "full_name", "email",
          "phone", "company", "service_required", "message")
MAX_ATTEMPTS = 6
LEASE_SECONDS = 60


def safe_cell(value):
    """Preserve CRM originals. Guard exported text even with invisible prefixes."""
    text = "" if value is None else str(value)
    for char in text:
        if char.isspace() or unicodedata.category(char) in ("Cc", "Cf"):
            continue
        if unicodedata.normalize("NFKC", char) in ("=", "+", "-", "@"):
            return "'" + text
        break
    return text


class DeliveryError(Exception):
    def __init__(self, reason, transient=False, delay=0):
        super().__init__(reason)
        self.reason, self.transient, self.delay = reason, transient, delay


def mock_write(row, cells):
    # A separate commit models the remote write surviving a lost acknowledgement.
    with closing(get_connection()) as db, db:
        fault = db.execute("SELECT status FROM mock_fault WHERE id=1").fetchone()
        if fault:
            check_status(fault[0])
        db.execute("""INSERT INTO mock_sheet(row_number, cells) VALUES (?, ?)
                      ON CONFLICT(row_number) DO NOTHING""",
                   (row, json.dumps(cells)))
        # Retried acknowledgements may only confirm the very same row.
        saved = db.execute("SELECT cells FROM mock_sheet WHERE row_number=?", (row,)).fetchone()
        if json.loads(saved[0]) != list(cells):
            raise DeliveryError("ROW_OCCUPIED")


def check_status(status, retry_after=""):
    if status != 200:
        delay = int(retry_after) if re.fullmatch(r"[0-9]{1,8}", retry_after or "") else 0
        raise DeliveryError(f"HTTP_{status}", status in (408, 429, 500, 502, 503, 504), delay)


def google_request(method, path, token, body=None):
    connection = http.client.HTTPSConnection("sheets.googleapis.com", timeout=8)
    try:
        connection.request(method, path, body, {
            "Authorization": "Bearer " + token, "Content-Type": "application/json"})
        response = connection.getresponse()
        check_status(response.status, response.getheader("Retry-After"))
        result = json.loads(response.read(65536))
        if not isinstance(result, dict):
            raise DeliveryError("INVALID_RESPONSE")
        return result
    finally:
        connection.close()


def sandbox_write(doc, row, cells):
    if not cells[4].lower().endswith("@example.invalid"):
        raise DeliveryError("SYNTHETIC_EMAIL_REQUIRED")
    # Only use a deliberately mounted, short-lived sandbox token. No redirects.
    try:
        token = Path("/run/secrets/sheets_sandbox_token").read_text("ascii").strip()
    except (OSError, UnicodeError):
        raise DeliveryError("TOKEN_FILE") from None
    if not token or not token.isprintable():
        raise DeliveryError("TOKEN_FILE")
    area = f"Leads!A{row}:I{row}"
    path = f"/v4/spreadsheets/{doc}/values/{quote(area, safe='')}"
    existing = google_request("GET", path + "?valueRenderOption=FORMULA", token)
    if existing.get("range") != area:
        raise DeliveryError("WRONG_RANGE")
    if existing.get("values"):
        if existing["values"] == [cells]:
            return
        raise DeliveryError("ROW_OCCUPIED")
    result = google_request("PUT", path + "?valueInputOption=RAW", token,
                            json.dumps({"majorDimension": "ROWS", "values": [cells]}))
    if (result.get("spreadsheetId"), result.get("updatedRange"), result.get("updatedCells")) != (
            doc, area, len(cells)):
        raise DeliveryError("INVALID_ACK", True)


def claim(destination, now):
    with closing(get_connection()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""UPDATE sheet_jobs SET state='FAILED', error='LEASE_EXPIRED'
                      WHERE target=? AND state='WRITING' AND due<=? AND attempts>=?""",
                   (destination, now, MAX_ATTEMPTS))
        job = db.execute("""SELECT lead_id, attempts FROM sheet_jobs
                            WHERE target=? AND state IN ('PENDING','WRITING') AND due<=?
                            ORDER BY due, lead_id LIMIT 1""", (destination, now)).fetchone()
        if job is None:
            return None
        db.execute("""UPDATE sheet_jobs SET state='WRITING', attempts=attempts+1, due=?
                      WHERE lead_id=?""", (now + LEASE_SECONDS, job["lead_id"]))
        lead = db.execute("SELECT * FROM leads WHERE id=?", (job["lead_id"],)).fetchone()
        return lead, job["attempts"] + 1


def process_one():
    destination = target()
    job = destination and claim(destination, time.time())
    if not job:
        return False
    lead, attempt = job
    row = lead["id"] + 1  # Reserve row 1 for headers, never append on retry.
    cells = [safe_cell(lead[key]) for key in FIELDS]
    failure = None
    try:
        if destination == "mock":
            mock_write(row, cells)
        else:
            sandbox_write(destination.split(":", 1)[1], row, cells)
    except DeliveryError as exc:
        failure = exc
    except (OSError, http.client.HTTPException, sqlite3.OperationalError):
        failure = DeliveryError("TRANSPORT", True)
    except (ValueError, TypeError):
        failure = DeliveryError("INVALID_RESPONSE")

    state, error, due = "DELIVERED", None, 0
    if failure:
        error = failure.reason
        state = "FAILED"
        if failure.transient and attempt < MAX_ATTEMPTS:
            state = "PENDING"
            delay = max(failure.delay, min(64, 4 * 2 ** (attempt - 1)) + random.random())
            due = time.time() + delay
    with closing(get_connection()) as db, db:
        # Fence stale workers after a lease expires or a process restarts.
        db.execute("""UPDATE sheet_jobs SET state=?, error=?, due=?
                      WHERE lead_id=? AND state='WRITING' AND attempts=?""",
                   (state, error, due, lead["id"], attempt))
    return True


def worker(stop):
    while not stop.is_set():
        try:
            busy = process_one()
        except Exception as exc:
            logging.error("Sheets worker failed (%s), lease recovery enabled", type(exc).__name__)
            busy = False
        stop.wait(1.1 if busy else 2)
