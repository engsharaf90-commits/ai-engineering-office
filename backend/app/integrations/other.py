"""Autodesk Platform Services, tender portal feeds, and local capabilities (Office files, PDF, web research)."""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations import demo_data
from app.integrations.base import Adapter, IntegrationError
from app.models import Tender

settings = get_settings()


class APSAdapter(Adapter):
    id, name, category = "autodesk_aps", "Autodesk Platform Services (Revit/AutoCAD/BIM)", "bim"
    auth = "client_credentials"
    required_scopes = ["data:read", "bucket:read", "viewables:read"]
    description = ("Model Derivative metadata/properties for Revit and DWG models; clash results via ACC Model "
                   "Coordination when a container is configured. Requires APS_CLIENT_ID/SECRET.")
    docs_url = "https://aps.autodesk.com/developer/documentation"

    def configured(self) -> bool:
        return bool(settings.aps_client_id and settings.aps_client_secret)

    def _token(self, db: Session) -> str:
        creds = self.credentials(db)
        if creds.get("expires_at", 0) > time.time():
            return creds["access_token"]
        if not self.configured():
            raise IntegrationError("APS_CLIENT_ID / APS_CLIENT_SECRET not set")
        r = httpx.post("https://developer.api.autodesk.com/authentication/v2/token",
                       data={"grant_type": "client_credentials", "scope": " ".join(self.required_scopes)},
                       auth=(settings.aps_client_id, settings.aps_client_secret), timeout=30)
        if r.status_code != 200:
            self.set_status(db, "error", r.text[:300])
            raise IntegrationError(f"APS auth failed {r.status_code}")
        tok = r.json()
        self.save_credentials(db, {"access_token": tok["access_token"], "expires_at": time.time() + tok["expires_in"] - 60},
                              granted_scopes=self.required_scopes)
        return tok["access_token"]

    def test(self, db: Session) -> dict[str, Any]:
        self._token(db)
        self.set_status(db, "connected", "")
        return {"ok": True}

    def model_properties(self, db: Session, urn: str) -> dict[str, Any]:
        h = {"Authorization": f"Bearer {self._token(db)}"}
        base = f"https://developer.api.autodesk.com/modelderivative/v2/designdata/{urn}"
        meta = httpx.get(f"{base}/metadata", headers=h, timeout=60).json()
        views = meta.get("data", {}).get("metadata", [])
        if not views:
            return {"views": [], "note": "Model not translated yet"}
        props = httpx.get(f"{base}/metadata/{views[0]['guid']}/properties", headers=h, timeout=120).json()
        self.log(db, "model_properties", urn)
        return {"views": views, "properties": props.get("data", {}).get("collection", [])[:500]}


class TenderPortalsAdapter(Adapter):
    """Reads public tender notices from RSS/Atom feeds the CEO configures (e.g. official procurement portals
    that publish feeds). No scraping of portals that prohibit it; no login-protected portals."""

    id, name, category = "tender_portals", "Public tender platforms (feeds)", "tenders"
    auth = "feeds"
    supports_demo = True
    description = "Configure official public RSS/Atom feed URLs in config.feeds; notices are registered as 'identified'."

    def configured(self) -> bool:
        return True

    def feeds(self, db: Session) -> list[str]:
        return list((self.record(db).config or {}).get("feeds", []))

    def test(self, db: Session) -> dict[str, Any]:
        if not self.feeds(db):
            raise IntegrationError("No feeds configured")
        for url in self.feeds(db):
            httpx.get(url, timeout=20).raise_for_status()
        self.set_status(db, "connected", "")
        return {"ok": True, "feeds": len(self.feeds(db))}

    def sync(self, db: Session) -> dict[str, Any]:
        row = self.record(db)
        if row.status == "demo":
            n = demo_data.seed_demo_tenders(db)
            self.mark_synced(db)
            self.log(db, "sync", f"DEMO tenders refreshed ({n} new)")
            return {"synced": n, "demo": True}
        if not self.feeds(db):
            raise IntegrationError("No tender feeds configured")
        new = 0
        for url in self.feeds(db):
            try:
                r = httpx.get(url, timeout=30, follow_redirects=True)
                r.raise_for_status()
                root = ET.fromstring(r.content)
            except Exception as exc:  # noqa: BLE001
                self.log(db, "sync", f"{url}: {exc}", level="error")
                continue
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for it in items[:100]:
                def g(tag: str) -> str:
                    el = it.find(tag)
                    if el is None:
                        el = it.find(f"{{http://www.w3.org/2005/Atom}}{tag}")
                    return (el.text or "").strip() if el is not None and el.text else (el.get("href", "") if el is not None else "")

                link, title = g("link"), g("title")
                if not title or db.scalar(select(Tender.id).where(Tender.url == link)):
                    continue
                pub = g("pubDate") or g("updated")
                try:
                    published = parsedate_to_datetime(pub) if pub else None
                except (TypeError, ValueError):
                    published = None
                db.add(Tender(title=title[:400], url=link[:600], platform=url.split("/")[2], status="identified",
                              notes=(g("description") or g("summary"))[:4000] +
                              (f"\nPublished: {published.isoformat()}" if published else "")))
                new += 1
        self.mark_synced(db)
        self.log(db, "sync", f"{new} new notices")
        return {"synced": new}


class LocalAdapter(Adapter):
    local = True

    def test(self, db: Session) -> dict[str, Any]:
        return {"ok": True, "local": True}


class OfficeFilesAdapter(LocalAdapter):
    id, name, category = "office_files", "Microsoft Office files (DOCX/XLSX/PPTX)", "documents"
    description = "Local generation and reading of Word, Excel and PowerPoint files (python-docx/openpyxl/python-pptx)."


class PDFAdapter(LocalAdapter):
    id, name, category = "pdf", "PDF processing", "documents"
    description = "Local PDF text extraction (pypdf) and PDF report generation (ReportLab)."


class WebResearchAdapter(Adapter):
    id, name, category = "web_research", "Web research (Claude WebSearch/WebFetch)", "research"
    description = "Approved web research through the Claude Agent SDK's built-in WebSearch/WebFetch tools, for permitted agents only."

    def configured(self) -> bool:
        return bool(settings.anthropic_api_key)

    def test(self, db: Session) -> dict[str, Any]:
        ok = self.configured()
        self.set_status(db, "connected" if ok else "not_configured")
        return {"ok": ok}


def now() -> datetime:
    return datetime.now(timezone.utc)
