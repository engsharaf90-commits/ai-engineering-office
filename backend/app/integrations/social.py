"""LinkedIn and Facebook adapters (official APIs, token-based connection)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.integrations.base import Adapter, IntegrationError
from app.models import Approval, ContentItem


class TokenAdapter(Adapter):
    auth = "token"
    token_fields: list[str] = ["access_token"]

    def configured(self) -> bool:
        return True  # tokens are supplied by the CEO in Integration Settings

    def connect_token(self, db: Session, values: dict[str, str]) -> dict[str, Any]:
        missing = [f for f in self.token_fields if not values.get(f)]
        if missing:
            raise IntegrationError(f"Missing fields: {missing}")
        self.save_credentials(db, {k: values[k] for k in self.token_fields})
        try:
            info = self.test(db)
        except Exception as exc:  # noqa: BLE001
            self.set_status(db, "error", str(exc))
            self.log(db, "connect", f"Validation failed: {exc}", level="error")
            raise IntegrationError(f"Validation failed: {exc}") from exc
        self.set_status(db, "connected", error="")
        self.log(db, "connected", "Token validated")
        return info

    def _get(self, db: Session, url: str, **params: Any) -> dict[str, Any]:
        tok = self.credentials(db).get("access_token")
        r = httpx.get(url, params=params, headers={"Authorization": f"Bearer {tok}"}, timeout=30)
        if r.status_code >= 400:
            raise IntegrationError(f"{r.status_code}: {r.text[:300]}")
        return r.json()


class LinkedInAdapter(TokenAdapter):
    id, name, category = "linkedin", "LinkedIn (Community Management API)", "social"
    required_scopes = ["w_organization_social", "r_organization_social", "rw_organization_admin"]
    token_fields = ["access_token", "organization_urn"]
    supports_demo = True
    description = "Publishes CEO-approved posts to the company page via LinkedIn's approved Posts API."
    docs_url = "https://learn.microsoft.com/linkedin/marketing/community-management/shares/posts-api"

    def test(self, db: Session) -> dict[str, Any]:
        info = self._get(db, "https://api.linkedin.com/v2/userinfo")
        self.record(db).account_label = info.get("name") or self.credentials(db).get("organization_urn")
        return {"ok": True}

    def publish(self, db: Session, approval: Approval, item: ContentItem) -> dict[str, Any]:
        from app.governance.approvals import assert_approved

        assert_approved(approval, "publish_content")
        if self.ensure_usable(db) == "demo":
            self.log(db, "publish", f"DEMO: post '{item.title}' NOT published")
            return {"demo": True, "published": False}
        c = self.credentials(db)
        body = {"author": c["organization_urn"], "commentary": item.body, "visibility": "PUBLIC",
                "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
        r = httpx.post("https://api.linkedin.com/rest/posts", json=body, timeout=30,
                       headers={"Authorization": f"Bearer {c['access_token']}", "LinkedIn-Version": "202601",
                                "X-Restli-Protocol-Version": "2.0.0"})
        if r.status_code >= 400:
            self.log(db, "publish", f"{r.status_code}: {r.text[:500]}", level="error")
            raise IntegrationError(f"LinkedIn publish failed ({r.status_code})")
        self.log(db, "publish", f"Published '{item.title}' (approval #{approval.id})")
        return {"published": True, "external_id": r.headers.get("x-restli-id")}


class FacebookAdapter(TokenAdapter):
    id, name, category = "facebook", "Facebook Page (Graph API)", "social"
    required_scopes = ["pages_manage_posts", "pages_read_engagement", "read_insights"]
    token_fields = ["access_token", "page_id"]
    supports_demo = True
    description = "Publishes CEO-approved posts to the business page and reads Page insights."
    docs_url = "https://developers.facebook.com/docs/pages-api"
    GRAPH = "https://graph.facebook.com/v21.0"

    def test(self, db: Session) -> dict[str, Any]:
        c = self.credentials(db)
        info = self._get(db, f"{self.GRAPH}/{c['page_id']}", fields="name,followers_count", access_token=c["access_token"])
        self.record(db).account_label = info.get("name")
        return {"ok": True, "page": info.get("name")}

    def publish(self, db: Session, approval: Approval, item: ContentItem) -> dict[str, Any]:
        from app.governance.approvals import assert_approved

        assert_approved(approval, "publish_content")
        if self.ensure_usable(db) == "demo":
            self.log(db, "publish", f"DEMO: post '{item.title}' NOT published")
            return {"demo": True, "published": False}
        c = self.credentials(db)
        r = httpx.post(f"{self.GRAPH}/{c['page_id']}/feed", data={"message": item.body, "access_token": c["access_token"]}, timeout=30)
        if r.status_code >= 400:
            self.log(db, "publish", f"{r.status_code}: {r.text[:500]}", level="error")
            raise IntegrationError(f"Facebook publish failed ({r.status_code})")
        self.log(db, "publish", f"Published '{item.title}' (approval #{approval.id})")
        return {"published": True, "external_id": r.json().get("id")}

    def sync(self, db: Session) -> dict[str, Any]:
        """Pull engagement for published items (real data only)."""
        if self.ensure_usable(db) == "demo":
            return {"demo": True}
        c = self.credentials(db)
        n = 0
        for item in db.query(ContentItem).filter(ContentItem.platform == "facebook", ContentItem.external_id.isnot(None)):
            data = self._get(db, f"{self.GRAPH}/{item.external_id}", fields="reactions.summary(true),comments.summary(true),shares",
                             access_token=c["access_token"])
            reactions = data.get("reactions", {}).get("summary", {}).get("total_count", 0)
            comments = data.get("comments", {}).get("summary", {}).get("total_count", 0)
            shares = data.get("shares", {}).get("count", 0)
            item.metrics = {"reactions": reactions, "comments": comments, "shares": shares,
                            "engagement": reactions + comments + shares}
            item.metrics_updated_at = datetime.now(timezone.utc)
            n += 1
        self.mark_synced(db)
        return {"synced": n}
