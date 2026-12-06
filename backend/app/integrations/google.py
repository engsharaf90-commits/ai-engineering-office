"""Google Workspace adapters (Gmail, Drive, Calendar, YouTube) using official REST APIs with OAuth 2.0."""
from __future__ import annotations

import base64
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.governance.injection import scan
from app.integrations import demo_data
from app.integrations.base import Adapter, IntegrationError
from app.models import Approval, Email

settings = get_settings()
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


class GoogleAdapter(Adapter):
    auth = "oauth_google"

    def configured(self) -> bool:
        return bool(settings.google_client_id and settings.google_client_secret)

    def authorize_url(self, state: str) -> str:
        if not self.configured():
            raise IntegrationError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not set")
        q = {"client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
             "response_type": "code", "scope": " ".join(self.required_scopes), "access_type": "offline",
             "prompt": "consent", "include_granted_scopes": "true", "state": state}
        return f"{AUTH_URL}?{urllib.parse.urlencode(q)}"

    def exchange_code(self, db: Session, code: str) -> None:
        r = httpx.post(TOKEN_URL, data={"code": code, "client_id": settings.google_client_id,
                                        "client_secret": settings.google_client_secret,
                                        "redirect_uri": settings.google_redirect_uri, "grant_type": "authorization_code"},
                       timeout=30)
        if r.status_code != 200:
            raise IntegrationError(f"Token exchange failed: {r.text[:300]}")
        tok = r.json()
        tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
        self.save_credentials(db, tok, granted_scopes=tok.get("scope", "").split())
        self.set_status(db, "connected", error="")
        self.log(db, "connected", "OAuth authorisation completed")

    def _token(self, db: Session) -> str:
        creds = self.credentials(db)
        if not creds:
            raise IntegrationError(f"{self.name} not connected")
        if creds.get("expires_at", 0) < time.time():
            if not creds.get("refresh_token"):
                self.set_status(db, "error", "Token expired and no refresh token; reconnect")
                raise IntegrationError("Token expired; reconnect")
            r = httpx.post(TOKEN_URL, data={"client_id": settings.google_client_id,
                                            "client_secret": settings.google_client_secret,
                                            "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"},
                           timeout=30)
            if r.status_code != 200:
                self.set_status(db, "error", f"Refresh failed: {r.text[:200]}")
                raise IntegrationError("Token refresh failed; reconnect")
            new = r.json()
            creds.update(access_token=new["access_token"], expires_at=time.time() + int(new.get("expires_in", 3600)) - 60)
            self.save_credentials(db, creds)
        return creds["access_token"]

    def api(self, db: Session, method: str, url: str, **kw: Any) -> dict[str, Any]:
        r = httpx.request(method, url, headers={"Authorization": f"Bearer {self._token(db)}"}, timeout=60, **kw)
        if r.status_code == 401:
            self.set_status(db, "error", "Unauthorized — reconnect")
        if r.status_code >= 400:
            self.log(db, f"{method} {url.split('?')[0]}", f"{r.status_code}: {r.text[:500]}", level="error")
            raise IntegrationError(f"{self.name} API error {r.status_code}")
        return r.json() if r.content else {}

    def test(self, db: Session) -> dict[str, Any]:
        return {"ok": bool(self._token(db))}


# ====================================================================== Gmail
class GmailAdapter(GoogleAdapter):
    id, name, category = "gmail", "Gmail", "email"
    required_scopes = ["https://www.googleapis.com/auth/gmail.readonly",
                       "https://www.googleapis.com/auth/gmail.send", "openid", "email"]
    supports_demo = True
    description = "Reads authorised business mailbox; sends only CEO-approved drafts."
    docs_url = "https://developers.google.com/gmail/api"
    BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

    def test(self, db: Session) -> dict[str, Any]:
        prof = self.api(db, "GET", f"{self.BASE}/profile")
        self.record(db).account_label = prof.get("emailAddress")
        return {"ok": True, "account": prof.get("emailAddress"), "messages_total": prof.get("messagesTotal")}

    def sync(self, db: Session, max_messages: int = 50) -> dict[str, Any]:
        mode = self.ensure_usable(db)
        if mode == "demo":
            n = demo_data.seed_demo_emails(db)
            self.mark_synced(db)
            self.log(db, "sync", f"DEMO inbox refreshed ({n} new demo emails)")
            return {"synced": n, "demo": True}
        row = self.record(db)
        after = row.last_sync_at or (datetime.now(timezone.utc) - timedelta(days=7))
        q = f"after:{int(after.timestamp())} -in:chats"
        listing = self.api(db, "GET", f"{self.BASE}/messages", params={"q": q, "maxResults": max_messages})
        new = 0
        for ref in listing.get("messages", []):
            if db.scalar(select(Email.id).where(Email.source == "gmail", Email.external_id == ref["id"])):
                continue
            msg = self.api(db, "GET", f"{self.BASE}/messages/{ref['id']}", params={"format": "full"})
            db.add(self._to_email(msg))
            new += 1
        self.mark_synced(db)
        self.log(db, "sync", f"{new} new messages")
        return {"synced": new}

    @staticmethod
    def _to_email(msg: dict[str, Any]) -> Email:
        headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}

        def walk(part: dict[str, Any]) -> str:
            if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
                return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
            return "\n".join(filter(None, (walk(p) for p in part.get("parts", []) or [])))

        body = walk(msg.get("payload", {}))
        try:
            received = parsedate_to_datetime(headers.get("date", ""))
        except (TypeError, ValueError):
            received = datetime.fromtimestamp(int(msg.get("internalDate", 0)) / 1000, tz=timezone.utc)
        return Email(source="gmail", external_id=msg["id"], thread_id=msg.get("threadId"),
                     from_addr=headers.get("from", ""), to_addrs=[a.strip() for a in headers.get("to", "").split(",") if a.strip()],
                     subject=headers.get("subject", "")[:500], snippet=msg.get("snippet", ""), body_text=body[:100_000],
                     received_at=received, injection_flagged=scan(body).flagged)

    def send(self, db: Session, approval: Approval, *, to: list[str], cc: list[str], subject: str, body: str,
             thread_id: str | None = None) -> dict[str, Any]:
        from app.governance.approvals import assert_approved

        assert_approved(approval, "send_email")
        mode = self.ensure_usable(db)
        if mode == "demo":
            self.log(db, "send", f"DEMO: email NOT actually sent to {to}")
            return {"demo": True, "sent": False, "note": "Demo adapter — nothing was sent"}
        m = EmailMessage()
        m["To"], m["Subject"] = ", ".join(to), subject
        if cc:
            m["Cc"] = ", ".join(cc)
        m.set_content(body)
        payload: dict[str, Any] = {"raw": base64.urlsafe_b64encode(m.as_bytes()).decode()}
        if thread_id:
            payload["threadId"] = thread_id
        res = self.api(db, "POST", f"{self.BASE}/messages/send", json=payload)
        self.log(db, "send", f"Sent '{subject}' to {to} (approval #{approval.id})")
        return {"sent": True, "id": res.get("id")}


# ====================================================================== Drive
class DriveAdapter(GoogleAdapter):
    id, name, category = "google_drive", "Google Drive", "files"
    required_scopes = ["https://www.googleapis.com/auth/drive.file", "https://www.googleapis.com/auth/drive.metadata.readonly"]
    description = "Lists/uploads company files; external sharing only via CEO approval."
    docs_url = "https://developers.google.com/drive/api"
    BASE = "https://www.googleapis.com/drive/v3"

    def sync(self, db: Session) -> dict[str, Any]:
        self.ensure_usable(db)
        files = self.api(db, "GET", f"{self.BASE}/files", params={"pageSize": 50, "fields": "files(id,name,mimeType,modifiedTime,webViewLink)"})
        self.mark_synced(db)
        self.record(db).config = {**(self.record(db).config or {}), "recent_files": files.get("files", [])[:50]}
        return {"synced": len(files.get("files", []))}

    def share_external(self, db: Session, approval: Approval, file_id: str, email: str, role: str = "reader") -> dict:
        from app.governance.approvals import assert_approved

        assert_approved(approval, "share_external")
        self.ensure_usable(db)
        res = self.api(db, "POST", f"{self.BASE}/files/{file_id}/permissions",
                       json={"type": "user", "role": role, "emailAddress": email})
        self.log(db, "share", f"Shared {file_id} with {email} (approval #{approval.id})")
        return {"shared": True, "permission_id": res.get("id")}


# ====================================================================== Calendar
class CalendarAdapter(GoogleAdapter):
    id, name, category = "google_calendar", "Google Calendar", "calendar"
    required_scopes = ["https://www.googleapis.com/auth/calendar.events"]
    description = "Reads the CEO's calendar for briefings; adds internal deadline reminders."
    docs_url = "https://developers.google.com/calendar/api"
    BASE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"

    def upcoming(self, db: Session, days: int = 1) -> list[dict[str, Any]]:
        self.ensure_usable(db)
        now = datetime.now(timezone.utc)
        res = self.api(db, "GET", self.BASE, params={"timeMin": now.isoformat(), "timeMax": (now + timedelta(days=days)).isoformat(),
                                                     "singleEvents": "true", "orderBy": "startTime", "maxResults": 50})
        self.mark_synced(db)
        return [{"summary": e.get("summary"), "start": e.get("start"), "end": e.get("end")} for e in res.get("items", [])]

    def sync(self, db: Session) -> dict[str, Any]:
        return {"synced": len(self.upcoming(db, 7))}


# ====================================================================== YouTube
class YouTubeAdapter(GoogleAdapter):
    id, name, category = "youtube", "YouTube Data API", "social"
    required_scopes = ["https://www.googleapis.com/auth/youtube.readonly"]
    supports_demo = True
    description = "Channel statistics for performance analysis. Video upload is a manual, CEO-approved step."
    docs_url = "https://developers.google.com/youtube/v3"

    def sync(self, db: Session) -> dict[str, Any]:
        mode = self.ensure_usable(db)
        if mode == "demo":
            self.log(db, "sync", "DEMO adapter: no real channel statistics")
            return {"demo": True}
        res = self.api(db, "GET", "https://www.googleapis.com/youtube/v3/channels", params={"part": "statistics,snippet", "mine": "true"})
        stats = (res.get("items") or [{}])[0].get("statistics", {})
        row = self.record(db)
        row.config = {**(row.config or {}), "channel_stats": stats, "stats_at": datetime.now(timezone.utc).isoformat()}
        self.mark_synced(db)
        return {"synced": 1, "stats": stats}

    def publish(self, db: Session, approval: Approval, item) -> dict[str, Any]:
        from app.governance.approvals import assert_approved

        assert_approved(approval, "publish_content")
        mode = self.ensure_usable(db)
        if mode == "demo":
            return {"demo": True, "published": False, "note": "Demo adapter — nothing was published"}
        return {"published": False, "manual_action_required":
                "YouTube publishing requires uploading the produced video file in YouTube Studio. Script, title, "
                "description and tags are approved and ready."}


def new_state() -> str:
    return secrets.token_urlsafe(24)


def parse_from(addr: str) -> tuple[str, str]:
    return parseaddr(addr)
