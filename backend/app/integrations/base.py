"""Integration adapter framework.

Status semantics (never pretend):
* connected      – real credentials present and last check succeeded
* demo           – clearly-labelled demonstration adapter; produces data flagged is_demo and never touches the outside world
* not_configured – no credentials; features depending on it show "no data"
* error/revoked/disabled
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import publish
from app.core.security import decrypt_json, encrypt_json
from app.models import Integration, IntegrationLog

log = logging.getLogger(__name__)


class IntegrationError(RuntimeError):
    pass


class Adapter:
    id: str = ""
    name: str = ""
    category: str = ""
    required_scopes: list[str] = []
    auth: str = "none"  # none | oauth_google | token | client_credentials | feeds
    supports_demo: bool = False
    description: str = ""
    docs_url: str = ""
    local: bool = False  # local capability (no external service), always available

    # ------------------------------------------------------------ persistence helpers
    def record(self, db: Session) -> Integration:
        row = db.get(Integration, self.id)
        if row is None:
            row = Integration(id=self.id, name=self.name, category=self.category,
                              required_scopes=self.required_scopes,
                              status="connected" if self.local else "not_configured")
            db.add(row)
            db.flush()
        return row

    def credentials(self, db: Session) -> dict[str, Any]:
        return decrypt_json(self.record(db).encrypted_credentials)

    def save_credentials(self, db: Session, creds: dict[str, Any], *, granted_scopes: list[str] | None = None,
                         account_label: str | None = None) -> None:
        row = self.record(db)
        row.encrypted_credentials = encrypt_json(creds)
        row.mode = "live"
        if granted_scopes is not None:
            row.granted_scopes = granted_scopes
        if account_label:
            row.account_label = account_label
        db.flush()

    def log(self, db: Session, action: str, message: str = "", level: str = "info") -> None:
        db.add(IntegrationLog(integration_id=self.id, action=action, message=message[:4000], level=level))
        if level == "error":
            row = self.record(db)
            row.last_error = message[:2000]
        publish("integration", integration=self.id, action=action, level=level)

    def set_status(self, db: Session, status: str, error: str | None = None) -> None:
        row = self.record(db)
        row.status = status
        if error is not None:
            row.last_error = error
        db.flush()

    def mark_synced(self, db: Session) -> None:
        self.record(db).last_sync_at = datetime.now(timezone.utc)

    def is_demo(self, db: Session) -> bool:
        row = self.record(db)
        return row.mode == "demo" and row.status == "demo"

    def is_live(self, db: Session) -> bool:
        row = self.record(db)
        return row.enabled and row.mode == "live" and row.status == "connected"

    def ensure_usable(self, db: Session) -> str:
        row = self.record(db)
        if not row.enabled:
            raise IntegrationError(f"{self.name} is disabled by the CEO")
        if row.status == "connected" and row.mode == "live":
            return "live"
        if row.status == "demo":
            return "demo"
        raise IntegrationError(f"{self.name} is not connected ({row.status})")

    # ------------------------------------------------------------ overridable
    def configured(self) -> bool:
        """Are the app-level credentials (client id/secret) available to start a connection?"""
        return self.local

    def test(self, db: Session) -> dict[str, Any]:
        return {"ok": self.local}

    def sync(self, db: Session) -> dict[str, Any]:
        return {"synced": 0}

    def enable_demo(self, db: Session) -> None:
        if not self.supports_demo:
            raise IntegrationError(f"{self.name} has no demo adapter")
        row = self.record(db)
        row.mode, row.status, row.account_label = "demo", "demo", "DEMONSTRATION DATA"
        self.log(db, "demo_enabled", "Demo adapter enabled — data is fictional and labelled DEMO")

    def revoke(self, db: Session) -> None:
        row = self.record(db)
        row.encrypted_credentials = None
        row.granted_scopes = []
        row.status = "revoked" if not self.local else "connected"
        row.mode = "live"
        self.log(db, "revoked", "Credentials revoked by CEO")

    def info(self, db: Session) -> dict[str, Any]:
        row = self.record(db)
        return {"id": self.id, "name": self.name, "category": self.category, "status": row.status, "mode": row.mode,
                "enabled": row.enabled, "required_scopes": self.required_scopes, "granted_scopes": row.granted_scopes,
                "account_label": row.account_label, "last_sync_at": row.last_sync_at, "last_error": row.last_error,
                "auth": self.auth, "supports_demo": self.supports_demo, "app_configured": self.configured(),
                "description": self.description, "docs_url": self.docs_url, "local": self.local,
                "config": row.config, "token_fields": getattr(self, "token_fields", None)}
