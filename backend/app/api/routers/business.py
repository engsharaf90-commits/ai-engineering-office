"""Tenders, rate cards, CRM, email, social content & campaigns, company profile."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import audit_user, get_or_404, to_dict
from app.core.db import get_db
from app.core.security import get_current_user, require_ceo, require_manager
from app.governance.approvals import request_approval
from app.integrations.base import IntegrationError
from app.integrations.registry import get_adapter
from app.models import (
    Campaign, Client, CompanyProfile, ContentItem, CrmActivity, Email, EmailDraft, RateCard, ReferenceProject, Tender, User,
)
from app.workflows.engine import run_workflow

router = APIRouter()


def _update(obj: Any, data: dict[str, Any], allowed: set[str]) -> None:
    for k, v in data.items():
        if k in allowed:
            setattr(obj, k, v)


# ====================================================================== tenders
class TenderIn(BaseModel):
    title: str
    reference: str | None = None
    issuer: str | None = None
    client_id: int | None = None
    country: str | None = None
    platform: str | None = None
    url: str | None = None
    category: str | None = None
    doc_type: str | None = None
    submission_deadline: datetime | None = None
    clarification_deadline: datetime | None = None
    estimated_value: float | None = None
    currency: str = "AED"
    notes: str = ""


TENDER_FIELDS = set(TenderIn.model_fields) | {"status", "bid_decision", "outcome_value"}


@router.get("/tenders")
def list_tenders(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(Tender)
    if status:
        q = q.where(Tender.status.in_(status.split(",")))
    return [to_dict(t) for t in db.scalars(q.order_by(Tender.submission_deadline.asc().nulls_last()))]


@router.get("/tenders/{tender_id}")
def get_tender(tender_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return to_dict(get_or_404(db, Tender, tender_id))


@router.post("/tenders")
def create_tender(body: TenderIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    t = Tender(**body.model_dump())
    db.add(t)
    audit_user(db, request, user, "tender.created", "tender", body.reference or body.title)
    db.commit()
    return to_dict(t)


@router.patch("/tenders/{tender_id}")
def update_tender(tender_id: int, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_manager)):
    t = get_or_404(db, Tender, tender_id)
    if body.get("status") in ("won", "lost", "submitted") and user.role != "ceo":
        raise HTTPException(403, "Only the CEO records submissions and outcomes")
    for k in ("submission_deadline", "clarification_deadline"):
        if body.get(k):
            body[k] = datetime.fromisoformat(body[k].replace("Z", "+00:00"))
    _update(t, body, TENDER_FIELDS)
    audit_user(db, request, user, "tender.updated", "tender", tender_id, fields=list(body))
    db.commit()
    return to_dict(t)


@router.post("/tenders/{tender_id}/start-workflow")
def start_tender_workflow(tender_id: int, due_in_days: float = 14, db: Session = Depends(get_db),
                          user: User = Depends(require_manager)):
    t = get_or_404(db, Tender, tender_id)
    run = run_workflow(db, "tender_workflow", trigger="manual",
                       params={"tender_id": t.id, "title": t.title, "description": t.notes or "", "due_in_days": due_in_days,
                               "created_by": f"user:{user.id}"})
    t.status = "evaluating"
    db.commit()
    return to_dict(run)


# ---------------------------------------------------------------- rate cards (approved pricing)
class RateIn(BaseModel):
    role: str
    discipline: str | None = None
    hourly_rate: float
    currency: str = "AED"
    notes: str = ""


@router.get("/rate-cards")
def rate_cards(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(r) for r in db.scalars(select(RateCard).order_by(RateCard.role))]


@router.post("/rate-cards")
def add_rate(body: RateIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    r = RateCard(**body.model_dump(), approved=True, approved_by=user.id, valid_from=date.today())
    db.add(r)
    audit_user(db, request, user, "rate_card.approved", "rate_card", body.role, rate=body.hourly_rate)
    db.commit()
    return to_dict(r)


@router.delete("/rate-cards/{rate_id}")
def delete_rate(rate_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    r = get_or_404(db, RateCard, rate_id)
    r.approved = False
    audit_user(db, request, user, "rate_card.withdrawn", "rate_card", rate_id)
    db.commit()
    return {"ok": True}


# ====================================================================== CRM
class ClientIn(BaseModel):
    name: str
    org_type: str = "developer"
    country: str | None = None
    city: str | None = None
    sector: str | None = None
    website: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    stage: str = "lead"
    source: str | None = None
    estimated_value: float | None = None
    currency: str = "AED"
    probability: int | None = None
    notes: str = ""
    next_follow_up: date | None = None
    consent_marketing: bool = False


@router.get("/crm/clients")
def list_clients(stage: str | None = None, q: str | None = None, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    qry = select(Client)
    if stage:
        qry = qry.where(Client.stage.in_(stage.split(",")))
    if q:
        qry = qry.where(Client.name.ilike(f"%{q}%"))
    return [to_dict(c) for c in db.scalars(qry.order_by(Client.id.desc()))]


@router.get("/crm/clients/{client_id}")
def get_client(client_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = get_or_404(db, Client, client_id)
    acts = db.scalars(select(CrmActivity).where(CrmActivity.client_id == client_id).order_by(CrmActivity.id.desc())).all()
    emails = db.scalars(select(Email).where(Email.client_id == client_id).order_by(Email.received_at.desc())).all()
    drafts = db.scalars(select(EmailDraft).where(EmailDraft.client_id == client_id)).all()
    return {**to_dict(c), "activities": [to_dict(a) for a in acts], "emails": [to_dict(e, exclude={"body_text"}) for e in emails],
            "drafts": [to_dict(d) for d in drafts]}


@router.post("/crm/clients")
def create_client(body: ClientIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = Client(**body.model_dump())
    db.add(c)
    db.flush()
    db.add(CrmActivity(client_id=c.id, kind="note", summary="Created manually", actor=f"user:{user.id}"))
    audit_user(db, request, user, "crm.client_created", "client", c.id)
    db.commit()
    return to_dict(c)


@router.patch("/crm/clients/{client_id}")
def update_client(client_id: int, body: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = get_or_404(db, Client, client_id)
    if body.get("stage") and body["stage"] != c.stage:
        db.add(CrmActivity(client_id=c.id, kind="stage_change", summary=f"{c.stage} → {body['stage']}", actor=f"user:{user.id}"))
    if body.get("next_follow_up"):
        body["next_follow_up"] = date.fromisoformat(body["next_follow_up"])
    _update(c, body, set(ClientIn.model_fields))
    db.commit()
    return to_dict(c)


@router.post("/crm/clients/{client_id}/activities")
def add_activity(client_id: int, body: dict[str, str], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    get_or_404(db, Client, client_id)
    a = CrmActivity(client_id=client_id, kind=body.get("kind", "note"), summary=body["summary"], actor=f"user:{user.id}")
    db.add(a)
    db.commit()
    return to_dict(a)


@router.post("/crm/clients/{client_id}/start-workflow")
def start_bd_workflow(client_id: int, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = get_or_404(db, Client, client_id)
    run = run_workflow(db, "business_development_workflow", trigger="manual",
                       params={"client_id": c.id, "title": c.name, "description": c.notes, "due_in_days": 5,
                               "created_by": f"user:{user.id}"})
    db.commit()
    return to_dict(run)


@router.get("/crm/pipeline")
def pipeline(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(select(Client.stage, func.count(), func.sum(Client.estimated_value)).group_by(Client.stage)).all()
    return [{"stage": s, "count": n, "value": float(v) if v is not None else None} for s, n, v in rows]


# ====================================================================== email
@router.get("/emails")
def list_emails(category: str | None = None, unprocessed: bool = False, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    q = select(Email)
    if category:
        q = q.where(Email.category == category)
    if unprocessed:
        q = q.where(Email.processed.is_(False))
    return [to_dict(e, exclude={"body_text"}) for e in db.scalars(q.order_by(Email.received_at.desc()).limit(300))]


@router.get("/emails/{email_id}")
def get_email(email_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return to_dict(get_or_404(db, Email, email_id))


@router.post("/emails/sync")
def sync_emails(db: Session = Depends(get_db), user: User = Depends(require_manager)):
    try:
        res = get_adapter("gmail").sync(db)
    except IntegrationError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return res


@router.post("/emails/triage")
def triage(db: Session = Depends(get_db), user: User = Depends(require_manager)):
    from app.orchestration.tasks import create_task

    t = create_task(db, title="Triage incoming emails", department="business_development",
                    description="Classify all unprocessed emails, register leads/tenders, notify the Tender Engineer, prepare reply drafts.",
                    assigned_agent_id="gmail-marketing-engineer", created_by=f"user:{user.id}")
    db.commit()
    return {"task": t.code}


@router.get("/email-drafts")
def list_drafts(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(EmailDraft)
    if status:
        q = q.where(EmailDraft.status == status)
    return [to_dict(d) for d in db.scalars(q.order_by(EmailDraft.id.desc()).limit(200))]


class DraftPatch(BaseModel):
    to: list[str] | None = None
    cc: list[str] | None = None
    subject: str | None = None
    body: str | None = None


@router.patch("/email-drafts/{draft_id}")
def edit_draft(draft_id: int, body: DraftPatch, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    d = get_or_404(db, EmailDraft, draft_id)
    if d.status not in ("draft", "rejected"):
        raise HTTPException(400, f"Draft is {d.status}")
    _update(d, body.model_dump(exclude_unset=True), {"to", "cc", "subject", "body"})
    d.status = "draft"
    db.commit()
    return to_dict(d)


@router.post("/email-drafts/{draft_id}/request-send")
def request_send(draft_id: int, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    d = get_or_404(db, EmailDraft, draft_id)
    if d.status not in ("draft", "rejected"):
        raise HTTPException(400, f"Draft is {d.status}")
    a = request_approval(db, action="send_email", params={"draft_id": d.id}, title=f"Send email: {d.subject}",
                         summary=f"To: {', '.join(d.to)}\n\n{d.body[:1500]}", requested_by=f"user:{user.id}")
    d.status, d.approval_id = "pending_approval", a.id
    db.commit()
    return to_dict(a)


# ====================================================================== content & campaigns
class ContentIn(BaseModel):
    platform: str
    kind: str = "post"
    title: str
    body: str = ""
    language: str = "en"
    media_notes: str = ""
    hashtags: list[str] = []
    scheduled_at: datetime | None = None
    campaign_id: int | None = None
    status: str = "idea"


@router.get("/content")
def list_content(platform: str | None = None, status: str | None = None, start: datetime | None = None,
                 end: datetime | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(ContentItem)
    if platform:
        q = q.where(ContentItem.platform == platform)
    if status:
        q = q.where(ContentItem.status.in_(status.split(",")))
    if start:
        q = q.where(ContentItem.scheduled_at >= start)
    if end:
        q = q.where(ContentItem.scheduled_at <= end)
    return [to_dict(c) for c in db.scalars(q.order_by(ContentItem.scheduled_at.asc().nulls_last(), ContentItem.id.desc()).limit(500))]


@router.post("/content")
def create_content(body: ContentIn, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = ContentItem(**body.model_dump())
    db.add(c)
    db.commit()
    return to_dict(c)


@router.patch("/content/{content_id}")
def update_content(content_id: int, body: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = get_or_404(db, ContentItem, content_id)
    if c.status in ("published", "awaiting_ceo") and set(body) - {"scheduled_at"}:
        raise HTTPException(400, f"Content is {c.status}; it cannot be edited")
    if body.get("status") in ("published", "approved"):
        raise HTTPException(400, "Publishing/approval goes through the Approval Center")
    if body.get("scheduled_at"):
        body["scheduled_at"] = datetime.fromisoformat(body["scheduled_at"].replace("Z", "+00:00"))
    _update(c, body, set(ContentIn.model_fields) | {"fact_check_notes"})
    db.commit()
    return to_dict(c)


@router.post("/content/{content_id}/request-publish")
def request_publish(content_id: int, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = get_or_404(db, ContentItem, content_id)
    if c.status in ("published", "awaiting_ceo"):
        raise HTTPException(400, f"Content is {c.status}")
    a = request_approval(db, action="publish_content", params={"content_id": c.id},
                         title=f"Publish on {c.platform}: {c.title}", summary=c.body[:2000], requested_by=f"user:{user.id}")
    c.status, c.approval_id = "awaiting_ceo", a.id
    db.commit()
    return to_dict(a)


@router.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(c) for c in db.scalars(select(Campaign).order_by(Campaign.id.desc()))]


class CampaignIn(BaseModel):
    name: str
    platform: str
    objective: str = ""
    start_date: date | None = None
    end_date: date | None = None
    paid: bool = False
    budget: float | None = None
    currency: str = "AED"
    kpi_targets: dict[str, Any] = {}


@router.post("/campaigns")
def create_campaign(body: CampaignIn, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    c = Campaign(**body.model_dump())
    db.add(c)
    db.flush()
    if c.paid:
        request_approval(db, action="launch_paid_campaign", params={"campaign_id": c.id}, title=f"Paid campaign: {c.name}",
                         summary=f"{c.objective}\nBudget: {c.budget} {c.currency}", requested_by=f"user:{user.id}")
        c.status = "awaiting_ceo"
    db.commit()
    return to_dict(c)


@router.post("/marketing/start-workflow")
def start_marketing(body: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    run = run_workflow(db, "marketing_workflow", trigger="manual",
                       params={"title": body["title"], "description": body.get("description", ""),
                               "due_in_days": body.get("due_in_days", 7), "created_by": f"user:{user.id}"})
    db.commit()
    return to_dict(run)


# ====================================================================== company profile
@router.get("/profile/sections")
def profile_sections(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(s) for s in db.scalars(select(CompanyProfile).order_by(CompanyProfile.sort_order, CompanyProfile.key,
                                                                          CompanyProfile.version.desc()))]


class SectionIn(BaseModel):
    key: str
    title_en: str
    title_ar: str | None = None
    body_en: str = ""
    body_ar: str = ""
    sort_order: int = 50


@router.post("/profile/sections")
def save_section(body: SectionIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    """CEO-authored sections are approved and verified immediately (new version)."""
    prev = db.scalar(select(CompanyProfile).where(CompanyProfile.key == body.key).order_by(CompanyProfile.version.desc()))
    s = CompanyProfile(**body.model_dump(), version=(prev.version + 1) if prev else 1, status="approved", verified=True)
    db.add(s)
    audit_user(db, request, user, "profile.section_saved", "profile", body.key)
    db.commit()
    return to_dict(s)


class RefIn(BaseModel):
    name: str
    client_name: str | None = None
    location: str | None = None
    sector: str | None = None
    services: list[str] = []
    year_completed: int | None = None
    value: float | None = None
    currency: str = "AED"
    area_sqm: float | None = None
    description_en: str = ""
    description_ar: str = ""


@router.get("/profile/reference-projects")
def refs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(r) for r in db.scalars(select(ReferenceProject).order_by(ReferenceProject.year_completed.desc().nulls_last()))]


@router.post("/profile/reference-projects")
def add_ref(body: RefIn, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    r = ReferenceProject(**body.model_dump(), verified=True)
    db.add(r)
    db.commit()
    return to_dict(r)


@router.delete("/profile/reference-projects/{ref_id}")
def del_ref(ref_id: int, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    db.delete(get_or_404(db, ReferenceProject, ref_id))
    db.commit()
    return {"ok": True}


@router.post("/profile/generate")
def generate_profile(fmt: str = "pptx", lang: str = "en", db: Session = Depends(get_db), user: User = Depends(require_manager)):
    from app.services.documents import generate_and_store

    latest: dict[str, CompanyProfile] = {}
    for s in db.scalars(select(CompanyProfile).where(CompanyProfile.status == "approved")
                        .order_by(CompanyProfile.sort_order, CompanyProfile.version.desc())):
        latest.setdefault(s.key, s)
    sections = [{"heading": (s.title_ar if lang == "ar" and s.title_ar else s.title_en),
                 "body": s.body_ar if lang == "ar" and s.body_ar else s.body_en} for s in latest.values()]
    refs_ = db.scalars(select(ReferenceProject).where(ReferenceProject.verified.is_(True))).all()
    if refs_:
        sections.append({"heading": "المشاريع المختارة" if lang == "ar" else "Selected Projects",
                         "table": {"columns": ["Project", "Client", "Location", "Services", "Year"],
                                   "rows": [[r.name, r.client_name or "", r.location or "", ", ".join(r.services), r.year_completed or ""] for r in refs_]}})
    if not sections:
        raise HTTPException(400, "No approved profile sections yet")
    doc = generate_and_store(db, fmt=fmt, template="company_profile", title="Company Profile" if lang == "en" else "ملف الشركة",
                             sections=sections, lang=lang, created_by=f"user:{user.id}", category="profile")
    db.commit()
    return to_dict(doc)
