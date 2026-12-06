"""Task lifecycle state machine, task creation and the persistent task queue."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.events import publish
from app.models import Agent, Task, TaskEvent
from app.models.enums import TERMINAL_TASK_STATUSES, TaskStatus as S

TRANSITIONS: dict[str, set[str]] = {
    S.NEW: {S.ASSIGNED, S.BLOCKED, S.CANCELLED},
    S.ASSIGNED: {S.ASSIGNED, S.IN_PROGRESS, S.BLOCKED, S.CANCELLED, S.OVERDUE},
    S.IN_PROGRESS: {S.INTERNAL_REVIEW, S.CEO_APPROVAL, S.COMPLETED, S.BLOCKED, S.CANCELLED, S.OVERDUE, S.ASSIGNED},
    S.INTERNAL_REVIEW: {S.REVISION, S.CEO_APPROVAL, S.COMPLETED, S.REJECTED, S.CANCELLED, S.OVERDUE, S.BLOCKED},
    S.REVISION: {S.IN_PROGRESS, S.BLOCKED, S.CANCELLED, S.OVERDUE, S.ASSIGNED},
    S.CEO_APPROVAL: {S.COMPLETED, S.REVISION, S.REJECTED, S.CANCELLED},
    S.BLOCKED: {S.ASSIGNED, S.IN_PROGRESS, S.REVISION, S.CANCELLED, S.OVERDUE},
    S.OVERDUE: {S.ASSIGNED, S.IN_PROGRESS, S.INTERNAL_REVIEW, S.REVISION, S.CEO_APPROVAL, S.COMPLETED,
                S.BLOCKED, S.CANCELLED, S.REJECTED},
    S.COMPLETED: set(),
    S.REJECTED: {S.REVISION},  # CEO may reopen a rejected task for revision
    S.CANCELLED: set(),
}
RUNNABLE = {S.ASSIGNED, S.REVISION}
PRIORITY_RANK = {"critical": 0, "high": 1, "normal": 2, "low": 3}


class InvalidTransition(ValueError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def add_event(db: Session, task: Task, actor: str, event_type: str, message: str = "", **data: Any) -> TaskEvent:
    ev = TaskEvent(task_id=task.id, actor=actor, event_type=event_type, message=message, data=data)
    db.add(ev)
    db.flush()
    publish("task_event", task_id=task.id, code=task.code, event_type=event_type, actor=actor,
            message=message[:300], agent_id=task.assigned_agent_id, status=task.status)
    return ev


def transition(db: Session, task: Task, to: str, actor: str, message: str = "", **data: Any) -> Task:
    frm = task.status
    if to not in TRANSITIONS.get(frm, set()):
        raise InvalidTransition(f"{task.code}: {frm} -> {to} not allowed")
    if to == S.OVERDUE:
        task.meta = {**(task.meta or {}), "status_before_overdue": frm}
    task.status = to
    if to == S.IN_PROGRESS and not task.start_date:
        task.start_date = utcnow()
    if to == S.COMPLETED:
        task.progress = 100
        task.completed_at = utcnow()
        task.queued = False
    if to in (S.CANCELLED, S.REJECTED, S.BLOCKED, S.CEO_APPROVAL, S.INTERNAL_REVIEW):
        task.queued = False
    if to == S.BLOCKED:
        task.blocked_reason = message
    db.flush()
    ev = TaskEvent(task_id=task.id, actor=actor, event_type="status_change", from_status=frm, to_status=to,
                   message=message, data=data)
    db.add(ev)
    db.flush()
    publish("task_status", task_id=task.id, code=task.code, from_status=frm, to_status=to, actor=actor,
            agent_id=task.assigned_agent_id, title=task.title)
    if to in (S.COMPLETED, S.CANCELLED, S.REJECTED):
        _on_completed(db, task, actor)
    return task


def effective_status(task: Task) -> str:
    """For OVERDUE tasks, the underlying lifecycle state they were in."""
    if task.status == S.OVERDUE:
        return (task.meta or {}).get("status_before_overdue", S.ASSIGNED)
    return task.status


def create_task(
    db: Session,
    *,
    title: str,
    department: str,
    description: str = "",
    assigned_agent_id: str | None = None,
    reviewer_agent_id: str | None = None,
    project_id: int | None = None,
    parent_id: int | None = None,
    priority: str = "normal",
    due_date: datetime | None = None,
    start_date: datetime | None = None,
    required_deliverables: list[str] | None = None,
    approval_requirements: list[str] | None = None,
    requires_ceo_approval: bool = False,
    depends_on: list[int] | None = None,
    created_by: str = "ceo",
    source: str = "manual",
    enqueue: bool = True,
    meta: dict[str, Any] | None = None,
    workflow_run_id: int | None = None,
    command_id: int | None = None,
) -> Task:
    if priority not in PRIORITY_RANK:
        priority = "normal"
    task = Task(
        title=title[:300], department=department, description=description, project_id=project_id,
        parent_id=parent_id, priority=priority, due_date=due_date, start_date=start_date,
        required_deliverables=required_deliverables or [], approval_requirements=approval_requirements or [],
        requires_ceo_approval=requires_ceo_approval or bool(approval_requirements), created_by=created_by,
        source=source, meta=meta or {}, reviewer_agent_id=reviewer_agent_id, workflow_run_id=workflow_run_id,
        command_id=command_id, status=S.NEW,
    )
    db.add(task)
    db.flush()
    task.code = f"T-{task.id:05d}"
    if depends_on:
        deps = list(db.scalars(select(Task).where(Task.id.in_(depends_on))))
        task.depends_on = deps
    add_event(db, task, created_by, "created", f"Task created: {task.title}")
    if assigned_agent_id:
        assign(db, task, assigned_agent_id, created_by, enqueue=enqueue)
    return task


def assign(db: Session, task: Task, agent_id: str, actor: str, enqueue: bool = True) -> Task:
    agent = db.get(Agent, agent_id)
    if agent is None:
        raise ValueError(f"Unknown agent {agent_id}")
    task.assigned_agent_id = agent_id
    if not task.reviewer_agent_id and agent.reports_to:
        task.reviewer_agent_id = agent.reports_to
    if task.status in (S.NEW, S.ASSIGNED, S.BLOCKED, S.IN_PROGRESS, S.REVISION):
        transition(db, task, S.ASSIGNED, actor, f"Assigned to {agent.name} ({agent.position})", agent_id=agent_id)
    task.queued = enqueue
    db.flush()
    return task


def deps_satisfied(task: Task) -> bool:
    return all(d.status == S.COMPLETED for d in task.depends_on)


def acting_agent_id(task: Task) -> str | None:
    """Agent that should act on a queued task: the reviewer during internal review, else the assignee."""
    return task.reviewer_agent_id if effective_status(task) == S.INTERNAL_REVIEW else task.assigned_agent_id


def claim_next(db: Session, worker_id: str, paused_agents: set[str] | None = None) -> Task | None:
    """Claim the next runnable task. Uses SKIP LOCKED so multiple workers can run safely."""
    now = utcnow()
    stale = now - timedelta(minutes=30)
    prio = case(PRIORITY_RANK, value=Task.priority, else_=2)
    active = {a for (a,) in db.execute(select(Agent.id).where(Agent.status == "active"))} - (paused_agents or set())
    runnable = [S.ASSIGNED, S.REVISION, S.IN_PROGRESS, S.INTERNAL_REVIEW]
    candidates = db.scalars(
        select(Task)
        .where(
            Task.queued.is_(True),
            or_(Task.status.in_(runnable),
                and_(Task.status == S.OVERDUE,
                     Task.meta["status_before_overdue"].as_string().in_([str(x) for x in runnable]))),
            or_(Task.not_before.is_(None), Task.not_before <= now),
            or_(Task.claimed_by.is_(None), Task.claimed_at < stale),
        )
        .order_by(prio, Task.due_date.asc().nulls_last(), Task.id)
        .limit(50)
        .with_for_update(skip_locked=True)
    ).all()
    for task in candidates:
        if acting_agent_id(task) not in active:
            continue
        if effective_status(task) != S.INTERNAL_REVIEW and not deps_satisfied(task):
            continue
        task.claimed_by = worker_id
        task.claimed_at = now
        db.flush()
        return task
    return None


def release(db: Session, task: Task, *, requeue: bool, delay_seconds: int = 0) -> None:
    task.claimed_by = None
    task.claimed_at = None
    task.queued = requeue
    task.not_before = utcnow() + timedelta(seconds=delay_seconds) if delay_seconds else None
    db.flush()


def mark_overdue(db: Session) -> int:
    now = utcnow()
    open_statuses = [s for s in S if s not in TERMINAL_TASK_STATUSES and s not in (S.OVERDUE, S.CEO_APPROVAL)]
    tasks = db.scalars(select(Task).where(Task.due_date < now, Task.status.in_(open_statuses))).all()
    for t in tasks:
        transition(db, t, S.OVERDUE, "system", f"Due date {t.due_date:%Y-%m-%d %H:%M} passed")
    return len(tasks)


def _on_completed(db: Session, task: Task, actor: str) -> None:
    """When a subtask completes, wake its parent if all siblings are done (consolidation)."""
    if not task.parent_id:
        return
    parent = db.get(Task, task.parent_id)
    if parent is None or parent.status in TERMINAL_TASK_STATUSES:
        return
    open_children = db.scalar(
        select(func.count()).select_from(Task).where(
            Task.parent_id == parent.id, Task.status.notin_([S.COMPLETED, S.CANCELLED, S.REJECTED])
        )
    )
    add_event(db, parent, "system", "subtask_finished", f"Subtask {task.code} finished ({task.status})",
              subtask_id=task.id, remaining=open_children)
    if open_children == 0 and (parent.meta or {}).get("awaiting_subtasks"):
        parent.meta = {**parent.meta, "awaiting_subtasks": False, "consolidate": True}
        if parent.status == S.BLOCKED:
            transition(db, parent, S.IN_PROGRESS, "system", "All subtasks finished; ready to consolidate")
        parent.queued = True
        db.flush()
