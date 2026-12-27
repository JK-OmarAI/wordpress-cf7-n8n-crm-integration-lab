import sqlite3
import os
import re
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

def target():
    mode = os.getenv("SHEETS_MODE", "off")
    if mode == "mock":
        return "mock"
    if mode == "sandbox":
        doc = os.getenv("SHEETS_SANDBOX_ID", "")
        if re.fullmatch(r"[a-zA-Z0-9_-]{10,128}", doc):
            return "sandbox:" + doc
    return None


def get_db_file() -> str:
    return os.environ.get("CRM_DATABASE_PATH", os.path.join(os.path.dirname(__file__), "crm_leads.sqlite3"))

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_file())
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT,
            company TEXT,
            service_required TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_submission_id ON leads(submission_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_leads_email ON leads(email)")
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS sheet_jobs (
            lead_id INTEGER PRIMARY KEY REFERENCES leads(id),
            target TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'PENDING',
            attempts INTEGER NOT NULL DEFAULT 0,
            due REAL NOT NULL DEFAULT 0,
            error TEXT
        );
        CREATE INDEX IF NOT EXISTS sheet_due ON sheet_jobs(target, state, due);
        CREATE TABLE IF NOT EXISTS mock_sheet (
            row_number INTEGER PRIMARY KEY, cells TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS mock_fault (
            id INTEGER PRIMARY KEY CHECK(id=1), status INTEGER CHECK(status IN (429, 503))
        );
    """)
    conn.commit()
    conn.close()

def insert_lead(lead_data: Dict[str, Any]) -> Dict[str, Any]:
    conn = get_connection()
    try:
        with conn:
            # Serialize the first insert and duplicate check across concurrent requests.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM leads WHERE submission_id = ?",
                               (lead_data["submission_id"],)).fetchone()
            if row:
                return dict(row, is_duplicate=True)
            cursor = conn.execute("""
                INSERT INTO leads (submission_id, full_name, email, phone, company,
                                   service_required, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (lead_data["submission_id"], lead_data["full_name"],
                  lead_data["email"].lower().strip(), lead_data.get("phone"),
                  lead_data.get("company"), lead_data["service_required"],
                  lead_data["message"], datetime.now(timezone.utc).isoformat()))
            lead_id = cursor.lastrowid
            destination = target()
            if destination:
                conn.execute("INSERT INTO sheet_jobs(lead_id, target) VALUES (?, ?)",
                             (lead_id, destination))
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            return dict(row, is_duplicate=False)
    finally:
        conn.close()


def get_leads(limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_lead_by_id(lead_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM leads WHERE id = ?", (lead_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def count_leads() -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM leads")
    count = cursor.fetchone()[0]
    conn.close()
    return count

def mask_email(email: str) -> str:
    if "@" in email:
        user, domain = email.split("@", 1)
        masked_user = user[0] + "***" if len(user) > 0 else "***"
        return f"{masked_user}@{domain}"
    return "***"
