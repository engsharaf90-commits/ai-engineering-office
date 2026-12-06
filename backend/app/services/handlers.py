"""Executors run after CEO approval, and hooks run after rejection. Each executor reports truthfully whether the
external effect happened, happened in DEMO mode, or requires a manual step."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import audit, publish
from app.governance.approvals import ApprovalError, executor
from app.integrations.base import IntegrationError
from app.integrations.registry import get_adapter, platform_adapter
from app.models import (
    Approval, BridgeCommand, Campaign, CompanyProfile, ContentItem, Document, Email, EmailDraft, Task, Tender,
)
from app.models.enums import TaskStatus as S
from app.services.storage import storage

REQUIRED_PARAMS = {
    "send_email": ("draft_id", EmailDraft), "publish_content": ("content_id", ContentItem),
    "submit_tender": ("tender_id", Tender), "launch_paid_campaign": ("campaign_id", Campaign),
    "issue_client_deliverable": ("task_id", Task), "release_safety_critical": ("task_id", Task),
    "approve_task_deliverable": ("task_id", Task), "delete_document": ("document_id", Document),
    "share_external": ("document_id", Document), "approve_profile_update": ("section_id", CompanyProfile),
    "desktop_modification": ("command_id", BridgeCommand),
}


def validate_action_params(db: Session, action: str, params: dict[str, Any]) -> dict[str, Any]:
    req = REQUIRED_PARAMS.get(action)
    if req:
        key, model = req
        if key not in params:
            raise ValueError(f"{action} requires params.{key}")
        if db.get(model, int(params[key])) is None:
            raise ValueError(f"{model.__name__} {params[key]} not found")
        params[key] = int(params[key])
    if action == "share_external" and not params.get("email"):
        raise ValueError("share_external requires params.email")
    if action in ("financial_commitment", "contractual_decision") and not params.get("description"):
        raise ValueError(f"{action} requires params.description")
    return params


def _manual(note: str, **extra: Any) -> dict[str, Any]:
    return {"performed": False, "manual_action_required": note, **extra}


@executor("send_email")
def _send_email(db: Session, appr: Approval, p: dict) -> dict:
    d = db.get(EmailDraft, p["draft_id"])
    thread = None
    if d.reply_to_email_id:
        e = db.get(Email, d.reply_to_email_id)
        thread = e.thread_id if e else None
    gmail = get_adapter("gmail")
    try:
        res = gmail.send(db, appr, to=d.to, cc=d.cc, subject=d.subject, body=d.body, thread_id=thread)
    except IntegrationError as exc:
        d.status = "approved"
        return _manual(f"Gmail not available ({exc}). Draft approved — send it manually.", draft_id=d.id)
    if res.get("sent"):
        d.status, d.sent_at, d.external_id = "sent", datetime.now(timezone.utc), res.get("id")
    else:
        d.status = "approved"
    return {"performed": bool(res.get("sent")), **res}


@executor("publish_content")
def _publish(db: Session, appr: Approval, p: dict) -> dict:
    item = db.get(ContentItem, p["content_id"])
    if item.platform not in ("linkedin", "facebook", "youtube"):
        item.status = "approved"
        return _manual(f"No publishing integration for {item.platform}; content approved for manual publishing.")
    try:
        res = platform_adapter(item.platform).publish(db, appr, item)
    except IntegrationError as exc:
        item.status = "approved"
        return _manual(f"{item.platform} not available ({exc}). Content approved — publish manually.")
    if res.get("published"):
        item.status, item.published_at, item.external_id = "published", datetime.now(timezone.utc), res.get("external_id")
    else:
        item.status = "approved"
    publish("content_status", content_id=item.id, status=item.status)
    return {"performed": bool(res.get("published")), **res}


@executor("submit_tender")
def _submit_tender(db: Session, appr: Approval, p: dict) -> dict:
    t = db.get(Tender, p["tender_id"])
    t.status = "submitted"
    t.notes = (t.notes or "") + f"\nSubmission authorised by CEO on {datetime.now(timezone.utc):%Y-%m-%d} (approval #{appr.id})."
    return _manual("Upload the approved submission package on the tender portal (portal submission is not automated).",
                   tender_id=t.id)


@executor("launch_paid_campaign")
def _launch_campaign(db: Session, appr: Approval, p: dict) -> dict:
    c = db.get(Campaign, p["campaign_id"])
    c.status = "active"
    return _manual("Campaign budget approved. Create the ad set in the platform's ads manager (ad buying is not automated).",
                   campaign_id=c.id, budget=c.budget)


def _complete_task(db: Session, appr: Approval, p: dict, doc_status: str) -> dict:
    from app.orchestration.tasks import transition

    t = db.get(Task, p["task_id"])
    if t.status != S.CEO_APPROVAL:
        raise ApprovalError(f"Task {t.code} is {t.status}, not awaiting CEO approval")
    transition(db, t, S.COMPLETED, "ceo", f"Approved by CEO (approval #{appr.id})")
    for doc_id in (t.meta or {}).get("document_ids", []) + [d.id for d in db.query(Document).filter_by(task_id=t.id)]:
        doc = db.get(Document, doc_id)
        if doc:
            doc.status = doc_status
    return {"performed": True, "task": t.code}


@executor("approve_task_deliverable")
def _approve_deliverable(db: Session, appr: Approval, p: dict) -> dict:
    return _complete_task(db, appr, p, "approved")


@executor("issue_client_deliverable")
def _issue_client(db: Session, appr: Approval, p: dict) -> dict:
    return {**_complete_task(db, appr, p, "issued"), "note": "Approved for issue to client. Transmit via Document Control."}


@executor("release_safety_critical")
def _release_safety(db: Session, appr: Approval, p: dict) -> dict:
    res = _complete_task(db, appr, p, "approved")
    res["note"] = "Released as DRAFT for licensed engineer review. Not for construction until stamped."
    return res


@executor("delete_document")
def _delete_document(db: Session, appr: Approval, p: dict) -> dict:
    doc = db.get(Document, p["document_id"])
    keys = [v.storage_key for v in doc.versions]
    title = doc.title
    db.delete(doc)
    db.flush()
    for k in keys:
        storage().delete(k)
    audit(db, "user", "ceo", "document.permanently_deleted", "document", p["document_id"], title=title, files=len(keys))
    return {"performed": True, "deleted_versions": len(keys)}


@executor("share_external")
def _share(db: Session, appr: Approval, p: dict) -> dict:
    doc = db.get(Document, p["document_id"])
    drive_id = (doc.tags or []) and next((t[6:] for t in doc.tags if t.startswith("drive:")), None)
    if not drive_id:
        return _manual(f"Document '{doc.title}' is not stored in Google Drive; download it and share manually with {p['email']}.")
    try:
        return {"performed": True, **get_adapter("google_drive").share_external(db, appr, drive_id, p["email"])}
    except IntegrationError as exc:
        return _manual(f"Google Drive not available ({exc}); share manually.")


@executor("financial_commitment")
def _financial(db: Session, appr: Approval, p: dict) -> dict:
    return {"performed": False, "recorded_decision": "approved", "note": "CEO decision recorded; execute through finance."}


@executor("contractual_decision")
def _contract(db: Session, appr: Approval, p: dict) -> dict:
    return {"performed": False, "recorded_decision": "approved", "note": "CEO decision recorded; sign through legal process."}


@executor("approve_profile_update")
def _profile(db: Session, appr: Approval, p: dict) -> dict:
    sec = db.get(CompanyProfile, p["section_id"])
    sec.status = "approved"
    sec.verified = True
    return {"performed": True, "section": sec.key, "version": sec.version}


# ---------------------------------------------------------------- rejection hooks
def _rej_email(db: Session, appr: Approval) -> None:
    d = db.get(EmailDraft, appr.action["params"]["draft_id"])
    if d:
        d.status = "rejected"


def _rej_content(db: Session, appr: Approval) -> None:
    c = db.get(ContentItem, appr.action["params"]["content_id"])
    if c:
        c.status = "rejected"


def _rej_campaign(db: Session, appr: Approval) -> None:
    c = db.get(Campaign, appr.action["params"]["campaign_id"])
    if c:
        c.status = "planned"


def _rej_profile(db: Session, appr: Approval) -> None:
    s = db.get(CompanyProfile, appr.action["params"]["section_id"])
    if s:
        s.status = "rejected"


def _rej_tender(db: Session, appr: Approval) -> None:
    t = db.get(Tender, appr.action["params"]["tender_id"])
    if t:
        t.status = "under_review"


@executor("desktop_modification")
def _desktop(db: Session, appr: Approval, p: dict) -> dict:
    from app.services import bridge

    cmd = db.get(BridgeCommand, p["command_id"])
    bridge.release(db, cmd)
    audit(db, "user", "ceo", "bridge.command_released", "bridge_command", cmd.id, command=cmd.action, app=cmd.app)
    return {"performed": False, "queued_on_desktop_bridge": cmd.id,
            "note": "Released to the desktop bridge; it runs on a copy of the drawing/model when the PC is online."}


def _rej_desktop(db: Session, appr: Approval) -> None:
    cmd = db.get(BridgeCommand, appr.action["params"]["command_id"])
    if cmd and cmd.status == "awaiting_approval":
        cmd.status, cmd.finished_at = "rejected", datetime.now(timezone.utc)


REJECTION_HOOKS = {"send_email": _rej_email, "publish_content": _rej_content, "launch_paid_campaign": _rej_campaign,
                   "approve_profile_update": _rej_profile, "submit_tender": _rej_tender,
                   "desktop_modification": _rej_desktop}
