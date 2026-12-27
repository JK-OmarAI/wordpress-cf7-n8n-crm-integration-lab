import logging
import os
from threading import Event, Thread
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from datetime import datetime, timezone
from typing import List
from fastapi import FastAPI, HTTPException, status, Response, Query
from contextlib import asynccontextmanager

try:
    from . import sheets
    from .models import LeadCreate, LeadResponse, HealthResponse
    from .database import init_db, insert_lead, get_leads, get_lead_by_id, count_leads
except (ImportError, ValueError):
    import sheets
    from models import LeadCreate, LeadResponse, HealthResponse
    from database import init_db, insert_lead, get_leads, get_lead_by_id, count_leads

# Configure safe logging without PII leakage
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Mock-CRM] %(message)s"
)
logger = logging.getLogger("mock_crm")

@asynccontextmanager
async def lifespan(app):
    init_db()
    mirror = None
    stop = Event()
    if sheets.target():
        mirror = Thread(target=sheets.worker, args=(stop,), daemon=True)
        mirror.start()
    elif os.getenv("SHEETS_MODE", "off") != "off":
        logger.error("Sheets disabled due to invalid mode or sandbox ID")
    try:
        yield
    finally:
        if mirror:
            stop.set()
            mirror.join(timeout=3)


app = FastAPI(
    title="Mock CRM API",
    description="Local synthetic CRM backed by SQLite for PORTFOLIO-024",
    version="2.0.0",
    lifespan=lifespan,
)

fonts = Path(__file__).parent / "fonts"
if sheets.target() == "mock" and fonts.is_dir():
    app.mount("/fonts", StaticFiles(directory=fonts), name="fonts")


@app.get("/mock-sheet", response_class=HTMLResponse, include_in_schema=False)
def mock_sheet():
    if sheets.target() != "mock":
        raise HTTPException(status_code=404)
    if __package__:
        from .sheet_preview import preview
    else:
        from sheet_preview import preview
    return HTMLResponse(preview(), headers={"Cache-Control": "no-store",
                        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'"})


def mask_email(email: str) -> str:
    if "@" in email:
        user, domain = email.split("@", 1)
        masked_user = user[0] + "***" if len(user) > 0 else "***"
        return f"{masked_user}@{domain}"
    return "***"

@app.get("/health", response_model=HealthResponse)
def health():
    try:
        total = count_leads()
        return HealthResponse(
            status="healthy",
            database="connected",
            total_leads=total,
            timestamp=datetime.now(timezone.utc).isoformat()
        )
    except Exception as e:
        logger.error(f"Health check failed: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Database unreachable")

@app.post("/api/leads", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead(lead_in: LeadCreate, response: Response):
    try:
        result = insert_lead(lead_in.model_dump())
        if result.get("is_duplicate"):
            # Storage retains the first record. Only return it for the same normalized input.
            if any(result[key] != value for key, value in lead_in.model_dump().items()):
                raise HTTPException(status_code=409, detail="Submission ID already used for a different lead")
            response.status_code = status.HTTP_200_OK
            logger.info("Duplicate submission retained")
        else:
            logger.info("New synthetic record committed")
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error persisting lead: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Internal CRM persistence failure")

@app.get("/api/leads", response_model=List[LeadResponse])
def list_leads(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    return get_leads(limit=limit, offset=offset)

@app.get("/api/leads/{lead_id}", response_model=LeadResponse)
def read_lead(lead_id: int):
    lead = get_lead_by_id(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
