"""Data-driven report builders (no AI needed; figures come from live data)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, Project, Task
from app.services import documents, metrics


def project_progress_report(db: Session, p: Project, fmt: str, created_by: str) -> Document:
    s = metrics.project_summary(db, p)
    pr = s["progress"]
    fmtp = lambda v: "no data" if v is None else f"{v}%"  # noqa: E731
    tasks = db.scalars(select(Task).where(Task.project_id == p.id, Task.parent_id.is_(None)).order_by(Task.due_date)).all()
    docs = db.scalars(select(Document).where(Document.project_id == p.id, Document.deleted.is_(False))).all()
    sections = [
        {"heading": "Summary", "body": f"- Project: {p.code} {p.name}\n- Status: {p.status}\n- Start: {p.start_date or 'not set'}\n"
                                       f"- Due: {p.due_date or 'not set'}\n- Planned progress: {fmtp(pr['planned'])} ({pr['planned_method'] or 'no baseline'})\n"
                                       f"- Actual progress: {fmtp(pr['actual'])} ({pr['actual_method'] or 'no tasks'})\n"
                                       f"- Variance: {'no data' if s['variance'] is None else str(s['variance']) + ' pts'}"},
        {"heading": "Planned vs Actual Progress", "table": {"columns": ["Measure", "Value"],
                                                            "rows": [["Planned", fmtp(pr["planned"])], ["Actual", fmtp(pr["actual"])]]}},
        {"heading": "Milestones", "body": "" if p.milestones else "No milestones defined.",
         "table": {"columns": ["Milestone", "Planned date", "Planned %", "Status"],
                   "rows": [[m.get("name"), m.get("planned_date"), m.get("planned_percent"), m.get("status", "")] for m in p.milestones]} if p.milestones else None},
        {"heading": "Deliverables Status", "body": "" if tasks else "No tasks recorded.",
         "table": {"columns": ["Task", "Title", "Owner", "Status", "Progress", "Due"],
                   "rows": [[t.code, t.title, t.assigned_agent_id or "-", t.status, f"{t.progress}%", t.due_date.strftime("%Y-%m-%d") if t.due_date else "-"] for t in tasks]} if tasks else None},
        {"heading": "Overdue Items", "body": "\n".join(f"- {o['code']} {o['title']} (owner {o['agent']})" for o in s["overdue"]) or "None."},
        {"heading": "Documents", "body": "\n".join(f"- {d.title} — v{d.current_version} ({d.status})" for d in docs) or "No documents registered."},
    ]
    return documents.generate_and_store(db, fmt=fmt, template="progress_report", title=f"Progress Report — {p.code} {p.name}",
                                        sections=sections, lang="en", created_by=created_by, project_id=p.id, category="report")
