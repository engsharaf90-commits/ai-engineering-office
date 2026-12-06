"""Configurable workflows: scheduled office routines (data steps + agent tasks) and multi-stage pipelines."""
from __future__ import annotations

import logging
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_settings
from app.core.events import notify, publish
from app.integrations.base import IntegrationError
from app.integrations.registry import get_adapter
from app.models import (
    AgentRun, Approval, ContentItem, Email, Project, Task, Tender, Workflow, WorkflowRun,
)
from app.models.enums import TERMINAL_TASK_STATUSES, TaskStatus as S
from app.orchestration import tasks as T
from app.services import documents, metrics

log = logging.getLogger(__name__)
settings = get_settings()
WORKFLOWS_DIR = REPO_ROOT / "workflows"


def office_tz(db: Session) -> ZoneInfo:
    from app.orchestration.runner import get_setting

    return ZoneInfo(get_setting(db, "timezone", settings.default_timezone))


def sync_workflows(db: Session) -> list[Workflow]:
    out = []
    for p in sorted(WORKFLOWS_DIR.glob("*.yaml")):
        spec = yaml.safe_load(p.read_text(encoding="utf-8"))
        wf = db.get(Workflow, spec["id"])
        if wf is None:
            wf = Workflow(id=spec["id"], enabled=spec.get("enabled", True), cron=spec.get("cron"))
            db.add(wf)
        wf.name, wf.name_ar = spec["name"], spec.get("name_ar")
        wf.description, wf.kind = spec.get("description", ""), spec["kind"]
        if not wf.cron:
            wf.cron = spec.get("cron")
        wf.definition = spec
        out.append(wf)
    db.flush()
    return out


# ====================================================================== scheduled step handlers
def _step(name):
    def deco(fn):
        STEP_HANDLERS[name] = fn
        return fn

    return deco


STEP_HANDLERS: dict[str, Any] = {}


@_step("overdue_sweep")
def s_overdue(db: Session, step: dict, ctx: dict) -> dict:
    return {"marked_overdue": T.mark_overdue(db)}


@_step("recover_queue")
def s_recover(db: Session, step: dict, ctx: dict) -> dict:
    from app.orchestration.runner import recover_stale_claims

    return {"recovered": recover_stale_claims(db)}


@_step("sync_integrations")
def s_sync(db: Session, step: dict, ctx: dict) -> dict:
    res = {}
    for iid in step.get("integrations", []):
        a = get_adapter(iid)
        row = a.record(db)
        if row.status not in ("connected", "demo") or not row.enabled:
            res[iid] = f"skipped ({row.status})"
            continue
        try:
            with db.begin_nested():
                res[iid] = a.sync(db)
        except Exception as exc:  # noqa: BLE001
            a.log(db, "sync", str(exc), level="error")
            res[iid] = f"error: {exc}"
    return res


@_step("review_projects")
def s_projects(db: Session, step: dict, ctx: dict) -> dict:
    projects = db.scalars(select(Project).where(Project.status == "active")).all()
    summaries = [metrics.project_summary(db, p) for p in projects]
    lines = []
    for s in summaries:
        pr = s["progress"]
        planned = f"{pr['planned']}%" if pr["planned"] is not None else "no baseline"
        actual = f"{pr['actual']}%" if pr["actual"] is not None else "no tasks"
        lines.append(f"- **{s['code']} {s['name']}** — planned {planned}, actual {actual}"
                     + (f", ⚠️ {len(s['overdue'])} overdue" if s["overdue"] else ""))
    ctx["sections"].append({"heading": "Projects", "body": "\n".join(lines) or "No active projects."})
    return {"projects": len(summaries)}


@_step("pending_tasks")
def s_pending(db: Session, step: dict, ctx: dict) -> dict:
    open_ = [s.value for s in S if s not in TERMINAL_TASK_STATUSES]
    counts = dict(db.execute(select(Task.status, func.count()).where(Task.status.in_(open_)).group_by(Task.status)).all())
    overdue = db.scalars(select(Task).where(Task.status == S.OVERDUE).order_by(Task.due_date).limit(15)).all()
    blocked = db.scalars(select(Task).where(Task.status == S.BLOCKED).limit(10)).all()
    body = "Open tasks by status: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "none")
    rows = [[t.code, t.title, t.assigned_agent_id or "-", t.due_date.strftime("%Y-%m-%d") if t.due_date else "-", t.status]
            for t in overdue + blocked]
    ctx["sections"].append({"heading": "Overdue and At-risk", "body": body,
                            "table": {"columns": ["Task", "Title", "Owner", "Due", "Status"], "rows": rows} if rows else None})
    return {"open": sum(counts.values()), "overdue": len(overdue), "blocked": len(blocked)}


@_step("inbox_summary")
def s_inbox(db: Session, step: dict, ctx: dict) -> dict:
    gmail = get_adapter("gmail").record(db)
    total = db.scalar(select(func.count()).select_from(Email))
    if gmail.status not in ("connected", "demo") and not total:
        ctx["sections"].append({"heading": "Inbox", "body": "No data — Gmail is not connected."})
        return {"emails": None}
    unprocessed = db.scalar(select(func.count()).select_from(Email).where(Email.processed.is_(False)))
    urgent = db.scalars(select(Email).where(Email.urgency == "urgent", Email.received_at >= datetime.now(timezone.utc) - timedelta(days=2))).all()
    flagged = db.scalar(select(func.count()).select_from(Email).where(Email.injection_flagged.is_(True), Email.processed.is_(False)))
    body = f"- Unprocessed emails: {unprocessed}\n- Urgent (48h): {len(urgent)}" + (f"\n- ⚠️ Suspected prompt-injection emails: {flagged}" if flagged else "")
    if gmail.status == "demo":
        body += "\n- (Gmail in DEMO mode — demonstration data)"
    ctx["sections"].append({"heading": "Inbox", "body": body})
    ctx["unprocessed_emails"] = unprocessed
    return {"unprocessed": unprocessed}


@_step("tender_deadlines")
def s_tenders(db: Session, step: dict, ctx: dict) -> dict:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(Tender).where(Tender.submission_deadline.between(now, now + timedelta(days=step.get("days", 14))),
                                           Tender.status.notin_(["submitted", "won", "lost", "no_bid", "cancelled"]))
                      .order_by(Tender.submission_deadline)).all()
    tz = office_tz(db)
    ctx["sections"].append({"heading": "Tenders and Deadlines",
                            "body": "No tender deadlines in the window." if not rows else f"{len(rows)} tender deadline(s) upcoming.",
                            "table": {"columns": ["Tender", "Issuer", "Deadline", "Status"],
                                      "rows": [[("[DEMO] " if t.is_demo and not t.title.startswith("[DEMO]") else "") + t.title, t.issuer or "-",
                                                t.submission_deadline.astimezone(tz).strftime("%Y-%m-%d %H:%M"), t.status] for t in rows]} if rows else None})
    return {"upcoming": len(rows)}


@_step("scheduled_content")
def s_content(db: Session, step: dict, ctx: dict) -> dict:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(ContentItem).where(ContentItem.scheduled_at.between(now, now + timedelta(days=step.get("days", 2))))).all()
    ctx["sections"].append({"heading": "Marketing", "body": f"{len(rows)} content item(s) scheduled in the next {step.get('days', 2)} days." if rows else "No content scheduled.",
                            "table": {"columns": ["When", "Platform", "Title", "Status"],
                                      "rows": [[c.scheduled_at.astimezone(office_tz(db)).strftime("%a %H:%M"), c.platform, c.title, c.status] for c in rows]} if rows else None})
    return {"scheduled": len(rows)}


@_step("pending_approvals")
def s_approvals(db: Session, step: dict, ctx: dict) -> dict:
    rows = db.scalars(select(Approval).where(Approval.status == "pending").order_by(Approval.id)).all()
    ctx["sections"].append({"heading": "Pending CEO Approvals",
                            "body": "\n".join(f"- #{a.id} [{a.gate_type}] {a.title}" for a in rows) or "Nothing awaiting your approval."})
    return {"pending": len(rows)}


@_step("ai_operations")
def s_ai(db: Session, step: dict, ctx: dict) -> dict:
    k = metrics.executive_kpis(db)
    body = (f"- AI runs/tokens today: {k['ai_tokens_today']['note']}, {k['ai_tokens_today']['value']} tokens\n"
            f"- AI cost today: ${k['ai_cost_today_usd']['value']}\n- AI cost (30 days): ${k['ai_cost_30d_usd']['value']}")
    ctx["sections"].append({"heading": "AI Operations and Cost", "body": body})
    return {"cost_today": k["ai_cost_today_usd"]["value"]}


@_step("day_performance")
def s_day(db: Session, step: dict, ctx: dict) -> dict:
    start = datetime.now(office_tz(db)).replace(hour=0, minute=0, second=0, microsecond=0)
    done = db.scalars(select(Task).where(Task.completed_at >= start)).all()
    k = metrics.executive_kpis(db)
    dept = k["department_performance"]["value"] or []
    ctx["sections"].append({"heading": "Today's Output", "body": f"{len(done)} task(s) completed today.",
                            "table": {"columns": ["Task", "Title", "By"], "rows": [[t.code, t.title, t.assigned_agent_id] for t in done]} if done else None})
    ctx["sections"].append({"heading": "Department Performance", "body": "" if dept else "No task data.",
                            "table": {"columns": ["Department", "Completed", "Open", "Overdue", "On-time %"],
                                      "rows": [[d["department"], d["completed"], d["open"], d["overdue"],
                                                d["on_time_rate"] if d["on_time_rate"] is not None else "no data"] for d in dept]} if dept else None})
    return {"completed_today": len(done)}


@_step("compose_briefing")
def s_compose(db: Session, step: dict, ctx: dict) -> dict:
    tz = office_tz(db)
    title = f"{step.get('title', 'Briefing')} — {datetime.now(tz):%A %d %B %Y}"
    md = [f"# {title}", f"_Generated from live system data at {datetime.now(tz):%H:%M %Z}. Missing data is shown as 'no data'._", ""]
    for sec in ctx["sections"]:
        md.append(f"## {sec['heading']}")
        if sec.get("body"):
            md.append(sec["body"])
        t = sec.get("table")
        if t:
            md.append("| " + " | ".join(t["columns"]) + " |")
            md.append("|" + "---|" * len(t["columns"]))
            md += ["| " + " | ".join(str(c) for c in r) + " |" for r in t["rows"]]
        md.append("")
    ctx["markdown"] = "\n".join(md)
    out: dict[str, Any] = {}
    if step.get("document"):
        doc = documents.generate_and_store(db, fmt=step["document"], template="executive_briefing", title=title,
                                           sections=[s for s in ctx["sections"]], lang="en", created_by="system:workflow",
                                           category="report")
        out["document_id"] = doc.id
        ctx["document_id"] = doc.id
    notify(db, "briefing", title, "Your briefing is ready.", link=f"/documents?id={out.get('document_id', '')}", severity="success")
    return out


@_step("agent_task")
def s_agent_task(db: Session, step: dict, ctx: dict) -> dict:
    when = step.get("when")
    if when == "unprocessed_emails" and not ctx.get("unprocessed_emails"):
        return {"skipped": "no unprocessed emails"}
    t = T.create_task(db, title=step["title"], description=step.get("description", ""), department=_dept(db, step["agent"]),
                      assigned_agent_id=step["agent"], created_by=f"workflow:{ctx['workflow_id']}", source="workflow",
                      workflow_run_id=ctx["run_id"], due_date=datetime.now(timezone.utc) + timedelta(hours=step.get("due_in_hours", 8)))
    return {"task": t.code}


def _dept(db: Session, agent_id: str) -> str:
    from app.models import Agent

    a = db.get(Agent, agent_id)
    return a.department if a else "project_management"


# ====================================================================== run
def run_workflow(db: Session, workflow_id: str, trigger: str = "manual", params: dict[str, Any] | None = None) -> WorkflowRun:
    wf = db.get(Workflow, workflow_id)
    if wf is None:
        raise ValueError(f"Unknown workflow {workflow_id}")
    run = WorkflowRun(workflow_id=wf.id, trigger=trigger, context=params or {})
    db.add(run)
    db.flush()
    publish("workflow_run", workflow_id=wf.id, run_id=run.id, status="running")
    from app.orchestration.runner import automation_stopped

    if trigger == "schedule" and (automation_stopped(db) or not wf.enabled):
        run.status, run.finished_at = "skipped", datetime.now(timezone.utc)
        return run
    try:
        if wf.kind == "pipeline":
            run.output = start_pipeline(db, wf, run, params or {})
            run.status = "succeeded"
        else:
            ctx: dict[str, Any] = {"sections": [], "workflow_id": wf.id, "run_id": run.id}
            failures = 0
            steps_log = []
            for step in wf.definition.get("steps", []):
                handler = STEP_HANDLERS.get(step["type"])
                entry = {"type": step["type"], "at": datetime.now(timezone.utc).isoformat()}
                try:
                    with db.begin_nested():
                        entry["result"] = handler(db, step, ctx) if handler else {"error": "unknown step"}
                    entry["ok"] = handler is not None
                except Exception as exc:  # noqa: BLE001 - failure handling: continue with remaining steps
                    failures += 1
                    entry.update(ok=False, error=str(exc), trace=traceback.format_exc()[-1500:])
                    log.exception("workflow step failed")
                steps_log.append(entry)
            run.steps = steps_log
            run.output = {"markdown": ctx.get("markdown"), "document_id": ctx.get("document_id")}
            run.status = "succeeded" if failures == 0 else "partial"
            if failures:
                notify(db, "workflow", f"Workflow '{wf.name}' had {failures} failed step(s)", link=f"/automation?run={run.id}",
                       severity="warning")
    except Exception as exc:  # noqa: BLE001
        run.status, run.error = "failed", str(exc)
        notify(db, "workflow", f"Workflow '{wf.name}' failed", str(exc), link=f"/automation?run={run.id}", severity="critical")
    run.finished_at = datetime.now(timezone.utc)
    wf.last_run_at = run.finished_at
    db.flush()
    publish("workflow_run", workflow_id=wf.id, run_id=run.id, status=run.status)
    return run


def start_pipeline(db: Session, wf: Workflow, run: WorkflowRun, params: dict[str, Any]) -> dict[str, Any]:
    spec = wf.definition
    missing = [p for p in spec.get("params", []) if p in ("title",) and not params.get(p)]
    if missing:
        raise ValueError(f"Missing parameters: {missing}")
    fmt = {k: params.get(k, "") for k in spec.get("params", [])}
    fmt.setdefault("description", params.get("description", ""))
    due = datetime.now(timezone.utc) + timedelta(days=float(params.get("due_in_days") or 7))
    stages = spec["stages"]
    parent = T.create_task(db, title=f"{wf.name}: {fmt['title']}", description=params.get("description", ""),
                           department="project_management", project_id=params.get("project_id"),
                           created_by=params.get("created_by", "ceo"), source="workflow", enqueue=False,
                           workflow_run_id=run.id, due_date=due, meta={"pipeline": wf.id})
    T.transition(db, parent, S.ASSIGNED, "system", "Pipeline container")
    parent.assigned_agent_id = "project-manager"
    parent.queued = False
    parent.meta = {**parent.meta, "pipeline_container": True}
    prev = None
    created = []
    span = len(stages)
    for i, st in enumerate(stages):
        stage_due = datetime.now(timezone.utc) + (due - datetime.now(timezone.utc)) * (i + 1) / span
        t = T.create_task(
            db, title=st["title"].format(**fmt), description=st["description"].format(**fmt),
            department=_dept(db, st["agent"]), assigned_agent_id=st["agent"], parent_id=parent.id,
            project_id=params.get("project_id"), depends_on=[prev.id] if prev else None,
            requires_ceo_approval=bool(st.get("ceo_approval")), approval_requirements=st.get("gates", []),
            created_by=f"workflow:{wf.id}", source="workflow", workflow_run_id=run.id, due_date=stage_due,
            meta={"pipeline": wf.id, "stage": st["key"]},
        )
        created.append(t.code)
        prev = t
    return {"parent": parent.code, "stages": created}
