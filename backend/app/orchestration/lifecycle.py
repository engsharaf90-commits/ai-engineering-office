"""Routing of task results through internal review and CEO approval (the handoff protocol)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.events import notify
from app.governance.approvals import request_approval
from app.models import Agent, Task
from app.models.enums import GateType, TaskStatus as S
from app.orchestration import tasks as T
from app.orchestration.context import ToolContext

MAX_REVISIONS = 3


def route_after_submission(db: Session, task: Task, actor: str, submitted: dict) -> None:
    """Store a submitted deliverable and move the task to the next stage."""
    task.output = submitted["content"]
    meta = dict(task.meta or {})
    meta.update(summary=submitted.get("summary"), document_ids=submitted.get("document_ids", []),
                safety_critical=submitted.get("safety_critical", False),
                client_facing=submitted.get("client_facing", False), open_items=submitted.get("open_items", []),
                consolidate=False)
    task.meta = meta
    task.progress = max(task.progress, 90)
    T.add_event(db, task, actor, "deliverable", submitted.get("summary") or "Deliverable submitted",
                document_ids=submitted.get("document_ids", []))
    if T.effective_status(task) != S.IN_PROGRESS:
        T.transition(db, task, S.IN_PROGRESS, actor, "Resuming")
    if task.reviewer_agent_id and task.reviewer_agent_id != task.assigned_agent_id:
        reviewer = db.get(Agent, task.reviewer_agent_id)
        T.transition(db, task, S.INTERNAL_REVIEW, actor, f"Submitted for internal review by {reviewer.name}")
        task.queued = True  # the reviewer agent picks it up
        db.flush()
        return
    _after_internal_approval(db, task, actor)


def _ceo_gate_action(task: Task) -> tuple[str, str] | None:
    meta = task.meta or {}
    gates = set(task.approval_requirements or [])
    if meta.get("safety_critical") or GateType.SAFETY_CRITICAL in gates:
        return "release_safety_critical", "Safety-critical engineering output"
    if meta.get("client_facing") or GateType.CLIENT_DELIVERABLE in gates:
        return "issue_client_deliverable", "Client-facing deliverable"
    if task.requires_ceo_approval or gates:
        return "approve_task_deliverable", "Deliverable sign-off"
    return None


def _after_internal_approval(db: Session, task: Task, actor: str) -> None:
    gate = _ceo_gate_action(task)
    if gate is None:
        T.transition(db, task, S.COMPLETED, actor, "Completed")
        return
    action, label = gate
    T.transition(db, task, S.CEO_APPROVAL, actor, f"{label}: awaiting CEO approval")
    meta = task.meta or {}
    request_approval(
        db, action=action, params={"task_id": task.id}, title=f"{label}: {task.code} {task.title}",
        summary=(meta.get("summary") or "") + "\n\n" + (task.output or "")[:3000], requested_by=actor,
        task_id=task.id, project_id=task.project_id,
        risk_notes="DRAFT – requires licensed engineer review before any construction use."
        if action == "release_safety_critical" else None,
    )


def apply_review(db: Session, task: Task, actor: str, decision: str, comments: str) -> None:
    T.add_event(db, task, actor, "review", comments, decision=decision)
    if decision == "approve":
        task.review_notes = comments
        _after_internal_approval(db, task, actor)
    elif decision == "revise":
        task.revision_count += 1
        task.review_notes = comments
        if task.revision_count > MAX_REVISIONS:
            T.transition(db, task, S.BLOCKED, actor, f"Exceeded {MAX_REVISIONS} revision cycles; needs manager attention")
            notify(db, "task", f"{task.code} stuck in revision loop", comments[:500], link=f"/tasks?code={task.code}",
                   severity="warning")
            return
        T.transition(db, task, S.REVISION, actor, "Revision requested", comments=comments)
        task.queued = True
    elif decision == "reject":
        T.transition(db, task, S.REJECTED, actor, comments)
    else:
        raise ValueError("decision must be approve, revise or reject")
    db.flush()


def finalize_run(db: Session, task: Task, ctx: ToolContext, final_text: str, *, review_mode: bool) -> str:
    """Decide the task's next state after an agent run. Returns a short outcome label."""
    if review_mode:
        if not ctx.review_decisions:
            # reviewer ended without calling review_task: treat as revision request with its text
            apply_review(db, task, ctx.actor, "revise", final_text or "Reviewer did not record a decision.")
            return "review_defaulted_revise"
        return "reviewed"
    if ctx.escalated:
        T.transition(db, task, S.BLOCKED, ctx.actor, (task.meta or {}).get("blocked_by_escalation", "Escalated"))
        return "blocked"
    if ctx.submitted:
        route_after_submission(db, task, ctx.actor, ctx.submitted)
        return "submitted"
    if ctx.delegated_task_ids:
        task.queued = False
        task.progress = max(task.progress, 20)
        T.add_event(db, task, ctx.actor, "waiting", f"Waiting for {len(ctx.delegated_task_ids)} subtask(s)")
        return "waiting_subtasks"
    if final_text.strip():
        route_after_submission(db, task, ctx.actor, {"summary": final_text.strip().splitlines()[0][:300],
                                                     "content": final_text})
        return "submitted_implicit"
    T.transition(db, task, S.BLOCKED, ctx.actor, "Agent produced no output")
    return "no_output"
