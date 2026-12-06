"""Tasks (Kanban/Gantt), projects, command center & agent chat, approval center."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.common import audit_user, get_or_404, to_dict
from app.core.db import SessionLocal, get_db
from app.core.events import publish
from app.core.security import get_current_user, require_ceo, require_manager
from app.governance.approvals import ApprovalError, decide
from app.models import (
    Agent, AgentMessage, AgentRun, Approval, ChatMessage, ChatSession, Document, Project, Task, User,
)
from app.models.enums import TERMINAL_TASK_STATUSES, TaskStatus as S
from app.orchestration import tasks as T
from app.orchestration.command import handle_command
from app.services import metrics

router = APIRouter()


# ====================================================================== tasks
def task_dict(t: Task, full: bool = False) -> dict[str, Any]:
    d = to_dict(t, exclude=set() if full else {"output", "description"})
    d["depends_on"] = [x.id for x in t.depends_on]
    d["depends_on_codes"] = [x.code for x in t.depends_on]
    return d


@router.get("/tasks")
def list_tasks(status: str | None = None, agent_id: str | None = None, department: str | None = None,
               project_id: int | None = None, parent_id: int | None = None, top_level: bool = False, q: str | None = None,
               code: str | None = None, limit: int = 300, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    qry = select(Task)
    if status:
        qry = qry.where(Task.status.in_(status.split(",")))
    if agent_id:
        qry = qry.where(Task.assigned_agent_id == agent_id)
    if department:
        qry = qry.where(Task.department == department)
    if project_id:
        qry = qry.where(Task.project_id == project_id)
    if parent_id:
        qry = qry.where(Task.parent_id == parent_id)
    if top_level:
        qry = qry.where(Task.parent_id.is_(None))
    if code:
        qry = qry.where(Task.code == code)
    if q:
        qry = qry.where(or_(Task.title.ilike(f"%{q}%"), Task.code.ilike(f"%{q}%")))
    return [task_dict(t) for t in db.scalars(qry.order_by(Task.id.desc()).limit(limit))]


@router.get("/tasks/{task_id}")
def get_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    t = get_or_404(db, Task, task_id)
    children = db.scalars(select(Task).where(Task.parent_id == t.id).order_by(Task.id)).all()
    docs = db.scalars(select(Document).where(Document.task_id == t.id, Document.deleted.is_(False))).all()
    runs = db.scalars(select(AgentRun).where(AgentRun.task_id == t.id).order_by(AgentRun.id)).all()
    msgs = db.scalars(select(AgentMessage).where(AgentMessage.task_id == t.id).order_by(AgentMessage.id)).all()
    approvals = db.scalars(select(Approval).where(Approval.task_id == t.id)).all()
    return {**task_dict(t, full=True), "events": [to_dict(e) for e in t.events], "subtasks": [task_dict(c) for c in children],
            "documents": [to_dict(d) for d in docs], "runs": [to_dict(r) for r in runs],
            "messages": [to_dict(m) for m in msgs], "approvals": [to_dict(a) for a in approvals],
            "parent": task_dict(db.get(Task, t.parent_id)) if t.parent_id else None}


class TaskIn(BaseModel):
    title: str
    description: str = ""
    department: str | None = None
    assigned_agent_id: str | None = None
    reviewer_agent_id: str | None = None
    project_id: int | None = None
    priority: str = "normal"
    start_date: datetime | None = None
    due_date: datetime | None = None
    required_deliverables: list[str] = []
    approval_requirements: list[str] = []
    requires_ceo_approval: bool = False
    depends_on: list[int] = []


@router.post("/tasks")
def create_task(body: TaskIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    dept = body.department
    if body.assigned_agent_id:
        a = get_or_404(db, Agent, body.assigned_agent_id)
        dept = dept or a.department
    t = T.create_task(db, title=body.title, description=body.description, department=dept or "project_management",
                      assigned_agent_id=body.assigned_agent_id, reviewer_agent_id=body.reviewer_agent_id,
                      project_id=body.project_id, priority=body.priority, start_date=body.start_date, due_date=body.due_date,
                      required_deliverables=body.required_deliverables, approval_requirements=body.approval_requirements,
                      requires_ceo_approval=body.requires_ceo_approval, depends_on=body.depends_on,
                      created_by=f"user:{user.id}", source="manual")
    audit_user(db, request, user, "task.created", "task", t.code)
    db.commit()
    return task_dict(t, full=True)


class TaskPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: str | None = None
    due_date: datetime | None = None
    start_date: datetime | None = None
    progress: int | None = None
    assigned_agent_id: str | None = None
    reviewer_agent_id: str | None = None
    project_id: int | None = None


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    t = get_or_404(db, Task, task_id)
    data = body.model_dump(exclude_unset=True)
    actor = f"user:{user.id}"
    if "assigned_agent_id" in data and data["assigned_agent_id"] != t.assigned_agent_id:
        T.assign(db, t, data.pop("assigned_agent_id"), actor)
    for k, v in data.items():
        setattr(t, k, v)
    if data:
        T.add_event(db, t, actor, "updated", ", ".join(data), **{k: str(v) for k, v in data.items()})
    audit_user(db, request, user, "task.updated", "task", t.code, fields=list(data))
    db.commit()
    return task_dict(t, full=True)


class TransitionIn(BaseModel):
    to: str
    message: str = ""


@router.post("/tasks/{task_id}/transition")
def task_transition(task_id: int, body: TransitionIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_manager)):
    t = get_or_404(db, Task, task_id)
    if body.to == S.COMPLETED and t.status == S.CEO_APPROVAL:
        raise HTTPException(400, "Use the Approval Center to approve deliverables awaiting CEO approval")
    try:
        T.transition(db, t, body.to, f"user:{user.id}", body.message)
    except T.InvalidTransition as exc:
        raise HTTPException(400, str(exc))
    if body.to in (S.ASSIGNED, S.REVISION, S.IN_PROGRESS) and t.assigned_agent_id:
        t.queued = True  # (re)start the agent
        t.attempts = 0
    audit_user(db, request, user, "task.transition", "task", t.code, to=body.to)
    db.commit()
    return task_dict(t, full=True)


@router.post("/tasks/{task_id}/comment")
def task_comment(task_id: int, body: TransitionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    t = get_or_404(db, Task, task_id)
    T.add_event(db, t, f"user:{user.id}", "comment", body.message)
    db.commit()
    return {"ok": True}


@router.get("/kanban")
def kanban(department: str | None = None, project_id: int | None = None, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    q = select(Task).where(Task.status != S.CANCELLED)
    if department:
        q = q.where(Task.department == department)
    if project_id:
        q = q.where(Task.project_id == project_id)
    cols = [S.NEW, S.ASSIGNED, S.IN_PROGRESS, S.INTERNAL_REVIEW, S.REVISION, S.CEO_APPROVAL, S.BLOCKED, S.OVERDUE, S.COMPLETED, S.REJECTED]
    board: dict[str, list] = {c.value: [] for c in cols}
    for t in db.scalars(q.order_by(Task.due_date.asc().nulls_last()).limit(600)):
        board.setdefault(t.status, []).append(task_dict(t))
    board[S.COMPLETED] = board[S.COMPLETED][-40:]
    return board


@router.get("/gantt")
def gantt(project_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(Task).where(Task.status != S.CANCELLED, Task.due_date.isnot(None))
    if project_id:
        q = q.where(Task.project_id == project_id)
    rows = db.scalars(q.order_by(Task.start_date.asc().nulls_last(), Task.id).limit(300)).all()
    return [{"id": t.id, "code": t.code, "title": t.title, "status": t.status, "progress": t.progress,
             "start": (t.start_date or t.created_at).isoformat(), "end": t.due_date.isoformat(),
             "agent_id": t.assigned_agent_id, "parent_id": t.parent_id, "depends_on": [d.id for d in t.depends_on]}
            for t in rows]


# ====================================================================== projects
class ProjectIn(BaseModel):
    code: str
    name: str
    kind: str = "engineering"
    status: str = "active"
    description: str = ""
    location: str | None = None
    client_id: int | None = None
    start_date: date | None = None
    due_date: date | None = None
    confidentiality: str = "internal"
    access_departments: list[str] | None = None
    contract_value: float | None = None
    currency: str = "AED"
    milestones: list[dict[str, Any]] = []


@router.get("/projects")
def list_projects(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [{**to_dict(p), "summary": metrics.project_summary(db, p)} for p in db.scalars(select(Project).order_by(Project.id.desc()))]


@router.get("/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = get_or_404(db, Project, project_id)
    return {**to_dict(p), "summary": metrics.project_summary(db, p)}


@router.post("/projects")
def create_project(body: ProjectIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    p = Project(**body.model_dump())
    db.add(p)
    audit_user(db, request, user, "project.created", "project", body.code)
    db.commit()
    return to_dict(p)


@router.patch("/projects/{project_id}")
def update_project(project_id: int, body: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    p = get_or_404(db, Project, project_id)
    data = ProjectIn(**{**to_dict(p), **body}).model_dump()
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return to_dict(p)


# ====================================================================== chat (Command Center & direct agent chat)
@router.get("/chat/sessions")
def chat_sessions(agent_id: str | None = None, command_center: bool = False, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    q = select(ChatSession).where(ChatSession.user_id == user.id)
    if command_center:
        q = q.where(ChatSession.agent_id.is_(None))
    elif agent_id:
        q = q.where(ChatSession.agent_id == agent_id)
    return [to_dict(s) for s in db.scalars(q.order_by(ChatSession.updated_at.desc()).limit(50))]


class SessionIn(BaseModel):
    agent_id: str | None = None
    title: str = "New conversation"


@router.post("/chat/sessions")
def new_session(body: SessionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if body.agent_id:
        get_or_404(db, Agent, body.agent_id)
    s = ChatSession(agent_id=body.agent_id, user_id=user.id, title=body.title)
    db.add(s)
    db.commit()
    return to_dict(s)


@router.get("/chat/sessions/{session_id}/messages")
def chat_messages(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = get_or_404(db, ChatSession, session_id)
    if s.user_id != user.id:
        raise HTTPException(403)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id).order_by(ChatMessage.id)).all()
    return [to_dict(m) for m in msgs]


class ChatIn(BaseModel):
    content: str
    project_id: int | None = None
    attachments: list[int] = []


async def _agent_reply(session_id: int, agent_id: str, text: str, pending_id: int) -> None:
    from app.orchestration.runner import chat_with_agent

    db = SessionLocal()
    try:
        s = db.get(ChatSession, session_id)
        agent = db.get(Agent, agent_id)
        history = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id, ChatMessage.status == "done")
                             .order_by(ChatMessage.id)).all()
        if agent.status != "active":
            reply, run = f"{agent.name} is paused by the CEO.", None
        else:
            reply, run = await chat_with_agent(db, agent, session_id, text, history[:-1], s.sdk_session_id)
            if run and run.session_id:
                s.sdk_session_id = run.session_id
        m = db.get(ChatMessage, pending_id)
        m.content, m.status = reply, "done"
        m.meta = {**(m.meta or {}), "run_id": run.id if run else None}
        db.commit()
        publish("chat_message", session_id=session_id)
    finally:
        db.close()


@router.post("/chat/sessions/{session_id}/messages")
def post_message(session_id: int, body: ChatIn, background: BackgroundTasks, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    s = get_or_404(db, ChatSession, session_id)
    if s.user_id != user.id:
        raise HTTPException(403)
    if not body.content.strip():
        raise HTTPException(400, "Empty message")
    if s.title == "New conversation":
        s.title = body.content.strip()[:80]
    if s.agent_id is None:
        if user.role not in ("ceo", "admin", "manager"):
            raise HTTPException(403, "Only managers can issue commands")
        result = handle_command(db, user_id=user.id, session=s, text=body.content, project_id=body.project_id,
                                attachments=body.attachments)
        db.commit()
        return result
    db.add(ChatMessage(session_id=s.id, role="user", content=body.content))
    pending = ChatMessage(session_id=s.id, role="agent", agent_id=s.agent_id, content="…", status="pending")
    db.add(pending)
    db.commit()
    background.add_task(_agent_reply, s.id, s.agent_id, body.content, pending.id)
    return {"pending_message_id": pending.id}


# ====================================================================== approvals
@router.get("/approvals")
def list_approvals(status: str | None = "pending", gate: str | None = None, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    q = select(Approval)
    if status and status != "all":
        q = q.where(Approval.status == status)
    if gate:
        q = q.where(Approval.gate_type == gate)
    return [to_dict(a) for a in db.scalars(q.order_by(Approval.id.desc()).limit(300))]


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = get_or_404(db, Approval, approval_id)
    task = db.get(Task, a.task_id) if a.task_id else None
    return {**to_dict(a), "task": task_dict(task, full=True) if task else None}


class DecisionIn(BaseModel):
    decision: str  # approve | reject | revise
    note: str | None = None


@router.post("/approvals/{approval_id}/decide")
def decide_approval(approval_id: int, body: DecisionIn, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_ceo)):
    a = get_or_404(db, Approval, approval_id)
    try:
        decide(db, a, user, body.decision, body.note, ip=request.client.host if request.client else None)
    except ApprovalError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    task = db.get(Task, a.task_id) if a.task_id else None
    if task is not None:
        from app.orchestration.runner import _report_to_command_center

        _report_to_command_center(db, task)
        db.commit()
    return to_dict(a)
