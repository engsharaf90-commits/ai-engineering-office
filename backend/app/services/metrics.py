"""KPI computation from live data. Missing data is returned as {"value": None, "status": "no_data"} — never 0."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models import (
    Agent, AgentRun, Approval, Campaign, Client, ContentItem, Document, Email, EmailDraft, Integration, Project, Task,
    TaskEvent, Tender,
)
from app.models.enums import TERMINAL_TASK_STATUSES, TaskStatus as S

OPEN = [s.value for s in S if s not in TERMINAL_TASK_STATUSES]


def now() -> datetime:
    return datetime.now(timezone.utc)


def kpi(value: Any, note: str = "", source: str = "system", **extra: Any) -> dict[str, Any]:
    return {"value": value, "status": "no_data" if value is None else "ok", "note": note, "source": source, **extra}


# ---------------------------------------------------------------- projects
def project_progress(db: Session, p: Project) -> dict[str, Any]:
    tasks = db.scalars(select(Task).where(Task.project_id == p.id, Task.parent_id.is_(None),
                                          Task.status != S.CANCELLED)).all()
    actual = round(sum(t.progress for t in tasks) / len(tasks), 1) if tasks else None
    planned = None
    method = None
    if p.start_date and p.due_date and p.due_date > p.start_date:
        today = now().date()
        span = (p.due_date - p.start_date).days
        planned = round(min(max((today - p.start_date).days / span, 0), 1) * 100, 1)
        method = "linear between start and due date"
    if p.milestones:
        done = [m for m in p.milestones if m.get("planned_date") and m["planned_date"] <= now().date().isoformat()]
        if done and all("planned_percent" in m for m in done):
            planned = float(done[-1]["planned_percent"])
            method = "milestone baseline"
    return {"planned": planned, "actual": actual, "planned_method": method, "task_count": len(tasks),
            "actual_method": "average progress of top-level tasks" if tasks else None}


def project_summary(db: Session, p: Project) -> dict[str, Any]:
    counts = dict(db.execute(select(Task.status, func.count()).where(Task.project_id == p.id).group_by(Task.status)).all())
    overdue = db.scalars(select(Task).where(Task.project_id == p.id, Task.status == S.OVERDUE)).all()
    prog = project_progress(db, p)
    return {"id": p.id, "code": p.code, "name": p.name, "kind": p.kind, "status": p.status,
            "start": str(p.start_date) if p.start_date else None, "due": str(p.due_date) if p.due_date else None,
            "progress": prog, "variance": (round(prog["actual"] - prog["planned"], 1)
                                           if prog["actual"] is not None and prog["planned"] is not None else None),
            "tasks_by_status": counts, "overdue": [{"code": t.code, "title": t.title, "agent": t.assigned_agent_id,
                                                    "due": t.due_date.isoformat() if t.due_date else None} for t in overdue],
            "milestones": p.milestones}


# ---------------------------------------------------------------- agents
def agent_kpis(db: Session, agent: Agent) -> dict[str, Any]:
    aid = agent.id
    q = select(Task).where(Task.assigned_agent_id == aid)
    completed = db.scalars(q.where(Task.status == S.COMPLETED)).all()
    open_tasks = db.scalar(select(func.count()).select_from(Task).where(Task.assigned_agent_id == aid, Task.status.in_(OPEN)))
    with_due = [t for t in completed if t.due_date and t.completed_at]
    on_time = round(100 * sum(1 for t in with_due if t.completed_at <= t.due_date) / len(with_due), 1) if with_due else None
    cycles = [(t.completed_at - (t.start_date or t.created_at)).total_seconds() / 3600 for t in completed if t.completed_at]
    total_done = len(completed)
    revised = sum(1 for t in completed if t.revision_count > 0)
    runs = db.execute(select(func.count(), func.coalesce(func.sum(AgentRun.cost_usd), 0),
                             func.coalesce(func.sum(AgentRun.input_tokens + AgentRun.output_tokens), 0))
                      .where(AgentRun.agent_id == aid)).one()
    actor = f"agent:{aid}"
    values: dict[str, Any] = {
        "tasks_completed": total_done,
        "open_tasks": open_tasks,
        "on_time_rate": on_time,
        "avg_cycle_hours": round(sum(cycles) / len(cycles), 1) if cycles else None,
        "revision_rate": round(100 * revised / total_done, 1) if total_done else None,
        "overdue_open": db.scalar(select(func.count()).select_from(Task).where(Task.assigned_agent_id == aid, Task.status == S.OVERDUE)),
        "delegated_tasks": db.scalar(select(func.count()).select_from(Task).where(Task.created_by == actor)),
        "reviews_performed": db.scalar(select(func.count()).select_from(TaskEvent).where(TaskEvent.actor == actor, TaskEvent.event_type == "review")),
        "escalations": db.scalar(select(func.count()).select_from(TaskEvent).where(TaskEvent.actor == actor, TaskEvent.event_type == "escalation")),
        "documents_generated": db.scalar(select(func.count()).select_from(Document).where(Document.owner_agent_id == aid)),
        "content_created": db.scalar(select(func.count()).select_from(ContentItem).where(ContentItem.agent_id == aid)),
        "content_approved": db.scalar(select(func.count()).select_from(ContentItem).where(ContentItem.agent_id == aid, ContentItem.status.in_(["approved", "published"]))),
        "content_published": db.scalar(select(func.count()).select_from(ContentItem).where(ContentItem.agent_id == aid, ContentItem.status == "published")),
        "leads_registered": db.scalar(select(func.count()).select_from(Client).where(Client.owner_agent_id == aid)),
        "emails_classified": db.scalar(select(func.count()).select_from(Email).where(Email.processed.is_(True))) if aid == "gmail-marketing-engineer" else None,
        "drafts_created": db.scalar(select(func.count()).select_from(EmailDraft).where(EmailDraft.created_by == actor)),
        "tenders_flagged": db.scalar(select(func.count()).select_from(Email).where(Email.category == "tender_invitation")) if aid == "gmail-marketing-engineer" else None,
        "tenders_evaluated": db.scalar(select(func.count()).select_from(Tender).where(Tender.bid_decision.in_(["bid", "no_bid"]))) if aid == "tender-engineer" else None,
        "proposals_prepared": db.scalar(select(func.count()).select_from(Tender).where(Tender.status.in_(["under_review", "awaiting_ceo", "submitted", "won", "lost"]))) if aid == "tender-engineer" else None,
        "win_rate": proposal_success_rate(db)["value"] if aid == "tender-engineer" else None,
        "deadlines_missed": db.scalar(select(func.count()).select_from(Tender).where(Tender.submission_deadline < now(), Tender.status.in_(["identified", "evaluating", "bid", "preparing", "under_review", "awaiting_ceo"]))) if aid == "tender-engineer" else None,
        "engagement": None,
        "ai_runs": runs[0], "ai_cost_usd": round(float(runs[1]), 4), "ai_tokens": int(runs[2]),
    }
    eng = db.execute(select(ContentItem.metrics).where(ContentItem.agent_id == aid, ContentItem.metrics_updated_at.isnot(None))).scalars().all()
    if eng:
        values["engagement"] = sum(int(m.get("engagement", 0) or 0) for m in eng)
    defined = [{"key": k["key"], "label": k["label"], **kpi(values.get(k["key"]))} for k in agent.kpis or []]
    return {"defined": defined, "all": values}


def availability(db: Session, agent: Agent) -> str:
    if agent.status == "paused":
        return "paused"
    running = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.agent_id == agent.id, AgentRun.status == "running"))
    if running:
        return "working"
    queued = db.scalar(select(func.count()).select_from(Task).where(Task.assigned_agent_id == agent.id, Task.queued.is_(True)))
    return "queued" if queued else "available"


# ---------------------------------------------------------------- business
def proposal_success_rate(db: Session) -> dict[str, Any]:
    won = db.scalar(select(func.count()).select_from(Tender).where(Tender.status == "won"))
    lost = db.scalar(select(func.count()).select_from(Tender).where(Tender.status == "lost"))
    if won + lost == 0:
        return kpi(None, "No decided tenders yet")
    return kpi(round(100 * won / (won + lost), 1), f"{won} won / {won + lost} decided", unit="%")


def integration_connected(db: Session, iid: str) -> bool:
    i = db.get(Integration, iid)
    return bool(i and i.status in ("connected", "demo") and i.enabled)


def executive_kpis(db: Session) -> dict[str, Any]:
    t = now()
    active_projects = db.scalars(select(Project).where(Project.status == "active")).all()
    eng = [project_progress(db, p) for p in active_projects if p.kind == "engineering"]
    eng_actual = [e["actual"] for e in eng if e["actual"] is not None]
    pvsa = []
    for p in active_projects:
        pr = project_progress(db, p)
        pvsa.append({"code": p.code, "name": p.name, "planned": pr["planned"], "actual": pr["actual"]})
    dept_rows = db.execute(
        select(Task.department,
               func.count().filter(Task.status == S.COMPLETED),
               func.count().filter(Task.status.in_(OPEN)),
               func.count().filter(Task.status == S.OVERDUE),
               func.count().filter(and_(Task.status == S.COMPLETED, Task.due_date.isnot(None), Task.completed_at <= Task.due_date)),
               func.count().filter(and_(Task.status == S.COMPLETED, Task.due_date.isnot(None))))
        .group_by(Task.department)).all()
    departments = [{"department": d, "completed": c, "open": o, "overdue": ov,
                    "on_time_rate": round(100 * ot / due, 1) if due else None} for d, c, o, ov, ot, due in dept_rows]
    workload = [{"agent_id": a, "open": n} for a, n in db.execute(
        select(Task.assigned_agent_id, func.count()).where(Task.status.in_(OPEN), Task.assigned_agent_id.isnot(None))
        .group_by(Task.assigned_agent_id)).all()]
    active_tender_statuses = ["identified", "evaluating", "bid", "preparing", "under_review", "awaiting_ceo"]
    upcoming = db.scalars(select(Tender).where(Tender.status.in_(active_tender_statuses), Tender.submission_deadline >= t,
                                               Tender.submission_deadline <= t + timedelta(days=21))
                          .order_by(Tender.submission_deadline)).all()
    pipe = db.execute(select(func.sum(Client.estimated_value), func.sum(Client.estimated_value * func.coalesce(Client.probability, 0) / 100.0),
                             func.count(Client.estimated_value))
                      .where(Client.stage.in_(["lead", "qualified", "proposal", "negotiation"]))).one()
    gmail_on = integration_connected(db, "gmail")
    pending_emails = db.scalar(select(func.count()).select_from(Email).where(Email.processed.is_(False)))
    has_emails = db.scalar(select(func.count()).select_from(Email))
    camp = db.scalars(select(Campaign).where(Campaign.metrics_source.isnot(None))).all()
    content_with_metrics = db.scalars(select(ContentItem).where(ContentItem.metrics_updated_at.isnot(None))).all()
    day_start = t.replace(hour=0, minute=0, second=0, microsecond=0)
    ai_today = db.execute(select(func.coalesce(func.sum(AgentRun.input_tokens + AgentRun.output_tokens), 0),
                                 func.coalesce(func.sum(AgentRun.cost_usd), 0), func.count())
                          .where(AgentRun.started_at >= day_start)).one()
    ai_30 = db.execute(select(func.coalesce(func.sum(AgentRun.input_tokens + AgentRun.output_tokens), 0),
                              func.coalesce(func.sum(AgentRun.cost_usd), 0), func.count())
                       .where(AgentRun.started_at >= t - timedelta(days=30))).one()
    deliverables = dict(db.execute(select(Document.status, func.count()).where(Document.deleted.is_(False),
                                                                             Document.category.in_(["deliverable", "drawing", "report", "specification", "boq"]))
                                   .group_by(Document.status)).all())
    return {
        "as_of": t.isoformat(),
        "active_projects": kpi(len(active_projects)),
        "engineering_progress": kpi(round(sum(eng_actual) / len(eng_actual), 1) if eng_actual else None,
                                    "Average actual progress of active engineering projects" if eng_actual else "No active engineering projects with tasks", unit="%"),
        "planned_vs_actual": kpi(pvsa or None, "" if pvsa else "No active projects"),
        "deliverable_status": kpi(deliverables or None, "" if deliverables else "No engineering deliverables registered"),
        "overdue_tasks": kpi(db.scalar(select(func.count()).select_from(Task).where(Task.status == S.OVERDUE))),
        "department_performance": kpi(departments or None, "" if departments else "No tasks yet"),
        "agent_workload": kpi(workload),
        "active_tenders": kpi(db.scalar(select(func.count()).select_from(Tender).where(Tender.status.in_(active_tender_statuses)))),
        "upcoming_tender_deadlines": kpi([{"id": x.id, "title": x.title, "deadline": x.submission_deadline.isoformat(), "status": x.status} for x in upcoming]),
        "proposal_success_rate": proposal_success_rate(db),
        "potential_clients": kpi(db.scalar(select(func.count()).select_from(Client).where(Client.stage.in_(["lead", "qualified", "proposal", "negotiation"])))),
        "pipeline_value": kpi(round(pipe[0], 2) if pipe[2] else None,
                              "" if pipe[2] else "No opportunities with an estimated value",
                              weighted=round(pipe[1], 2) if pipe[2] and pipe[1] is not None else None, currency="AED"),
        "new_opportunities_30d": kpi(
            db.scalar(select(func.count()).select_from(Client).where(Client.created_at >= t - timedelta(days=30)))
            + db.scalar(select(func.count()).select_from(Tender).where(Tender.created_at >= t - timedelta(days=30)))),
        "pending_emails": kpi(pending_emails if (gmail_on or has_emails) else None,
                              "" if (gmail_on or has_emails) else "Gmail not connected", source="gmail"),
        "campaign_performance": kpi([{"name": c.name, "platform": c.platform, "metrics": c.metrics, "source": c.metrics_source} for c in camp] or None,
                                    "" if camp else "No campaign metrics — connect social/ads integrations", source="integrations"),
        "social_engagement": kpi(sum(int((c.metrics or {}).get("engagement", 0) or 0) for c in content_with_metrics) if content_with_metrics else None,
                                 "" if content_with_metrics else "No engagement data — publishing integrations not connected", source="integrations"),
        "pending_approvals": kpi(db.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending"))),
        "ai_tokens_today": kpi(int(ai_today[0]), f"{ai_today[2]} runs today"),
        "ai_cost_today_usd": kpi(round(float(ai_today[1]), 4), unit="USD"),
        "ai_tokens_30d": kpi(int(ai_30[0]), f"{ai_30[2]} runs in 30 days"),
        "ai_cost_30d_usd": kpi(round(float(ai_30[1]), 4), unit="USD"),
    }
