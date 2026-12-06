"""Registry of all integration adapters."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.integrations.base import Adapter, IntegrationError
from app.integrations.google import CalendarAdapter, DriveAdapter, GmailAdapter, YouTubeAdapter
from app.integrations.other import (
    APSAdapter, OfficeFilesAdapter, PDFAdapter, TenderPortalsAdapter, WebResearchAdapter,
)
from app.integrations.social import FacebookAdapter, LinkedInAdapter

ADAPTERS: dict[str, Adapter] = {a.id: a for a in [
    GmailAdapter(), DriveAdapter(), CalendarAdapter(), LinkedInAdapter(), FacebookAdapter(), YouTubeAdapter(),
    OfficeFilesAdapter(), PDFAdapter(), APSAdapter(), TenderPortalsAdapter(), WebResearchAdapter(),
]}


def get_adapter(iid: str) -> Adapter:
    a = ADAPTERS.get(iid)
    if a is None:
        raise IntegrationError(f"Unknown integration {iid}")
    return a


def ensure_rows(db: Session) -> None:
    for a in ADAPTERS.values():
        a.record(db)
        if a.id == "web_research":
            a.set_status(db, "connected" if a.configured() else "not_configured")
    db.flush()


def platform_adapter(platform: str) -> Adapter:
    return get_adapter({"linkedin": "linkedin", "facebook": "facebook", "youtube": "youtube"}[platform])
