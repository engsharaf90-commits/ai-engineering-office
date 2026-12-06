"""Auth, dashboard, agents/org chart, notifications, activity, search, settings, audit, SSE events."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.common import audit_user, get_or_404, to_dict
from app.core.config import get_settings
from app.core.db import get_db
from app.core.events import publish, subscribe
from app.core.security import (
    create_access_token, get_current_user, hash_password, require_admin, require_ceo, verify_password,
)
from app.knowledge import kb
from app.models import (
    Agent, AgentMemory, AgentMessage, AgentRun, AuditLog, Client, Document, Notification, Project, SecurityFlag,
    Setting, Task, TaskEvent, Tender, User,
)
from app.models.enums import TERMINAL_TASK_STATUSES
from app.orchestration.engine import engine_auth_mode, get_engine
from app.services import metrics

router = APIRouter()
settings = get_settings()


# ====================================================================== auth
class LoginIn(BaseModel):
    email: str
    password: str


# Simple in-process brute-force protection for the login endpoint.
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_SECONDS = 600
_FAILED_LOGINS: dict[str, list[float]] = {}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    key = f"{ip}|{body.email.lower()}"
    now_ts = time.time()
    recent = [t for t in _FAILED_LOGINS.get(key, []) if now_ts - t < LOGIN_WINDOW_SECONDS]
    if len(recent) >= LOGIN_MAX_FAILURES:
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        _FAILED_LOGINS[key] = [*recent, now_ts]
        raise HTTPException(401, "Invalid email or password")
    _FAILED_LOGINS.pop(key, None)
    audit_user(db, request, user, "auth.login")
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": to_dict(user)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return to_dict(user)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10)


@router.post("/auth/change-password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    audit_user(db, request, user, "auth.password_changed")
    db.commit()
    return {"ok": True}


class PrefsIn(BaseModel):
    locale: str | None = None
    name: str | None = None


@router.patch("/auth/me")
def update_me(body: PrefsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.locale in ("ar", "en"):
        user.locale = body.locale
    if body.name:
        user.name = body.name
    db.commit()
    return to_dict(user)


# ====================================================================== dashboard & activity
@router.get("/dashboard/kpis")
def dashboard_kpis(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return metrics.executive_kpis(db)


@router.get("/activity")
def activity(limit: int = 60, agent_id: str | None = None, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    q = select(TaskEvent, Task).join(Task, Task.id == TaskEvent.task_id)
    if agent_id:
        q = q.where(or_(TaskEvent.actor == f"agent:{agent_id}", Task.assigned_agent_id == agent_id))
    events = db.execute(q.order_by(TaskEvent.id.desc()).limit(limit)).all()
    msgs_q = select(AgentMessage)
    if agent_id:
        msgs_q = msgs_q.where(or_(AgentMessage.from_agent == agent_id, AgentMessage.to_agent == agent_id))
    msgs = db.scalars(msgs_q.order_by(AgentMessage.id.desc()).limit(limit)).all()
    runs_q = select(AgentRun)
    if agent_id:
        runs_q = runs_q.where(AgentRun.agent_id == agent_id)
    runs = db.scalars(runs_q.order_by(AgentRun.id.desc()).limit(limit)).all()
    return {
        "events": [{**to_dict(e), "task_code": t.code, "task_title": t.title, "agent_id": t.assigned_agent_id} for e, t in events],
        "messages": [to_dict(m) for m in msgs],
        "runs": [to_dict(r, exclude={"tool_calls"}, extra={"tool_count": len(r.tool_calls or [])}) for r in runs],
    }


@router.get("/events")
async def events_stream(request: Request, user: User = Depends(get_current_user)):
    async def gen():
        yield "retry: 5000\n\n"
        async for item in subscribe():
            if await request.is_disconnected():
                break
            yield f"data: {item}\n\n" if item else ": keepalive\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ====================================================================== agents
def _current_assignment(db: Session, agent_id: str) -> dict | None:
    t = db.scalar(select(Task).where(Task.assigned_agent_id == agent_id, Task.status.in_(["IN_PROGRESS", "REVISION"]))
                  .order_by(Task.updated_at.desc()))
    if t is None:
        t = db.scalar(select(Task).where(Task.assigned_agent_id == agent_id,
                                         Task.status.notin_([s.value for s in TERMINAL_TASK_STATUSES]))
                      .order_by(Task.due_date.asc().nulls_last()))
    return {"id": t.id, "code": t.code, "title": t.title, "status": t.status} if t else None


def agent_card(db: Session, a: Agent) -> dict[str, Any]:
    open_count = db.scalar(select(func.count()).select_from(Task).where(
        Task.assigned_agent_id == a.id, Task.status.notin_([s.value for s in TERMINAL_TASK_STATUSES])))
    done = db.scalar(select(func.count()).select_from(Task).where(Task.assigned_agent_id == a.id, Task.status == "COMPLETED"))
    return to_dict(a, exclude={"system_prompt"}, extra={
        "availability": metrics.availability(db, a), "current_assignment": _current_assignment(db, a.id),
        "open_tasks": open_count, "completed_tasks": done})


@router.get("/agents")
def list_agents(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [agent_card(db, a) for a in db.scalars(select(Agent).order_by(Agent.sort_order))]


@router.get("/agents/org-chart")
def org_chart(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    agents = {a.id: agent_card(db, a) for a in db.scalars(select(Agent).order_by(Agent.sort_order))}

    def node(aid: str) -> dict:
        a = agents[aid]
        return {**a, "children": [node(c) for c, x in agents.items() if x["reports_to"] == aid]}

    roots = [node(aid) for aid, a in agents.items() if not a["reports_to"]]
    return {"id": "ceo", "name": "CEO", "name_ar": "الرئيس التنفيذي", "position": "Chief Executive Officer (human)",
            "position_ar": "الرئيس التنفيذي (بشري)", "children": roots}


@router.get("/agents/{agent_id}")
def agent_profile(agent_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = get_or_404(db, Agent, agent_id)
    tasks = db.scalars(select(Task).where(Task.assigned_agent_id == agent_id).order_by(Task.id.desc()).limit(200)).all()
    terminal = {s.value for s in TERMINAL_TASK_STATUSES}
    docs = db.scalars(select(Document).where(Document.owner_agent_id == agent_id, Document.deleted.is_(False))
                      .order_by(Document.id.desc()).limit(50)).all()
    memory = db.scalars(select(AgentMemory).where(AgentMemory.agent_id == agent_id).order_by(AgentMemory.id.desc()).limit(100)).all()
    timeline = db.scalars(select(TaskEvent).where(TaskEvent.actor == f"agent:{agent_id}").order_by(TaskEvent.id.desc()).limit(50)).all()
    tsk = lambda t: {"id": t.id, "code": t.code, "title": t.title, "status": t.status, "priority": t.priority,  # noqa: E731
                     "progress": t.progress, "due_date": t.due_date.isoformat() if t.due_date else None,
                     "completed_at": t.completed_at.isoformat() if t.completed_at else None}
    reports_to = db.get(Agent, a.reports_to) if a.reports_to else None
    return {
        **agent_card(db, a),
        "system_prompt": a.system_prompt if user.role in ("ceo", "admin") else None,
        "model": a.model_override or {"high": settings.model_high, "balanced": settings.model_balanced, "low": settings.model_low}[a.model_tier],
        "reports_to_agent": {"id": reports_to.id, "name": reports_to.name, "position": reports_to.position} if reports_to else None,
        "direct_reports": [{"id": r.id, "name": r.name, "position": r.position} for r in db.scalars(select(Agent).where(Agent.reports_to == agent_id))],
        "pending_tasks": [tsk(t) for t in tasks if t.status not in terminal],
        "completed": [tsk(t) for t in tasks if t.status == "COMPLETED"],
        "task_history": [tsk(t) for t in tasks],
        "documents": [to_dict(d) for d in docs],
        "memory": [to_dict(m) for m in memory],
        "timeline": [to_dict(e) for e in timeline],
        "kpis": metrics.agent_kpis(db, a),
    }


class AgentPatch(BaseModel):
    model_override: str | None = None
    model_tier: str | None = None


@router.patch("/agents/{agent_id}")
def patch_agent(agent_id: str, body: AgentPatch, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    a = get_or_404(db, Agent, agent_id)
    if body.model_tier in ("high", "balanced", "low"):
        a.model_tier = body.model_tier
    a.model_override = body.model_override or None
    audit_user(db, request, user, "agent.updated", "agent", agent_id, **body.model_dump())
    db.commit()
    return agent_card(db, a)


@router.post("/agents/{agent_id}/pause")
def pause_agent(agent_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    return pause_resume(agent_id, "pause", request, db, user)


@router.post("/agents/{agent_id}/resume")
def resume_agent(agent_id: str, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    return pause_resume(agent_id, "resume", request, db, user)


def pause_resume(agent_id: str, action: str, request: Request, db: Session, user: User):
    a = get_or_404(db, Agent, agent_id)
    a.status = "paused" if action == "pause" else "active"
    audit_user(db, request, user, f"agent.{action}", "agent", agent_id)
    publish("agent_status", agent_id=agent_id, status=a.status)
    db.commit()
    return agent_card(db, a)


class MemoryIn(BaseModel):
    content: str
    kind: str = "fact"
    importance: int = 3
    project_id: int | None = None


@router.post("/agents/{agent_id}/memory")
def add_memory(agent_id: str, body: MemoryIn, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    get_or_404(db, Agent, agent_id)
    m = AgentMemory(agent_id=agent_id, **body.model_dump())
    db.add(m)
    db.commit()
    return to_dict(m)


@router.delete("/agents/{agent_id}/memory/{memory_id}")
def delete_memory(agent_id: str, memory_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    m = get_or_404(db, AgentMemory, memory_id)
    if m.agent_id != agent_id:
        raise HTTPException(404)
    db.delete(m)
    audit_user(db, request, user, "agent.memory_deleted", "agent_memory", memory_id)
    db.commit()
    return {"ok": True}


# ====================================================================== notifications
@router.get("/notifications")
def notifications(unread: bool = False, limit: int = 50, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = select(Notification).where(or_(Notification.user_id.is_(None), Notification.user_id == user.id))
    if unread:
        q = q.where(Notification.read.is_(False))
    rows = db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()
    unread_count = db.scalar(select(func.count()).select_from(Notification).where(Notification.read.is_(False)))
    return {"items": [to_dict(n) for n in rows], "unread": unread_count}


@router.post("/notifications/read")
def mark_read(ids: list[int] | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = Notification.__table__.update().values(read=True)
    if ids:
        q = q.where(Notification.id.in_(ids))
    db.execute(q)
    db.commit()
    return {"ok": True}


# ====================================================================== search
@router.get("/search")
def global_search(q: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    like = f"%{q}%"
    res: dict[str, Any] = {
        "tasks": [{"id": t.id, "code": t.code, "title": t.title, "status": t.status}
                  for t in db.scalars(select(Task).where(or_(Task.title.ilike(like), Task.code.ilike(like))).limit(10))],
        "projects": [{"id": p.id, "code": p.code, "name": p.name}
                     for p in db.scalars(select(Project).where(or_(Project.name.ilike(like), Project.code.ilike(like))).limit(10))],
        "clients": [{"id": c.id, "name": c.name, "stage": c.stage} for c in db.scalars(select(Client).where(Client.name.ilike(like)).limit(10))],
        "tenders": [{"id": t.id, "title": t.title, "status": t.status}
                    for t in db.scalars(select(Tender).where(or_(Tender.title.ilike(like), Tender.reference.ilike(like))).limit(10))],
        "documents": [{"id": d.id, "title": d.title, "category": d.category}
                      for d in db.scalars(select(Document).where(Document.title.ilike(like), Document.deleted.is_(False)).limit(10))],
        "agents": [{"id": a.id, "name": a.name, "position": a.position}
                   for a in db.scalars(select(Agent).where(or_(Agent.name.ilike(like), Agent.position.ilike(like), Agent.name_ar.ilike(like))))],
    }
    try:
        res["knowledge"] = [h.as_dict() for h in kb.search(db, q, user_role=user.role, k=5)]
    except Exception:  # noqa: BLE001
        res["knowledge"] = []
    return res


# ====================================================================== settings, kill switch, users, audit
@router.get("/settings")
def get_settings_api(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    vals = {s.key: s.value for s in db.scalars(select(Setting))}
    engine = get_engine()
    return {"settings": vals, "engine": {"name": engine.name, "available": engine.available,
                                         "auth_mode": engine_auth_mode(),
                                         "reason": getattr(engine, "reason", None)},
            "models": {"high": settings.model_high, "balanced": settings.model_balanced, "low": settings.model_low},
            "limits": {"max_concurrent_agent_runs": settings.max_concurrent_agent_runs,
                       "agent_task_budget_usd": settings.agent_task_budget_usd,
                       "daily_budget_usd": settings.daily_budget_usd,
                       "agent_rate_limit_per_minute": settings.agent_rate_limit_per_minute}}


ALLOWED_SETTINGS = {"timezone", "company_name", "default_language", "youtube_publishing_authorised", "daily_budget_usd"}


@router.put("/settings")
def put_settings(values: dict[str, Any], request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    from zoneinfo import ZoneInfo

    for k, v in values.items():
        if k not in ALLOWED_SETTINGS:
            raise HTTPException(400, f"Setting {k} cannot be changed here")
        if k == "timezone":
            ZoneInfo(v)  # validate
        s = db.get(Setting, k) or Setting(key=k)
        s.value = v
        db.add(s)
    audit_user(db, request, user, "settings.updated", values=values)
    db.commit()
    return {"ok": True}


@router.post("/system/automation/{action}")
def kill_switch(action: str, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    """Stop or resume ALL automation (queue processing and scheduled workflows)."""
    if action not in ("stop", "resume"):
        raise HTTPException(404)
    s = db.get(Setting, "automation_stopped") or Setting(key="automation_stopped")
    s.value = action == "stop"
    db.add(s)
    audit_user(db, request, user, f"automation.{action}")
    publish("automation", stopped=s.value)
    db.commit()
    return {"automation_stopped": s.value}


@router.get("/users")
def list_users(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return [to_dict(u) for u in db.scalars(select(User))]


class UserIn(BaseModel):
    email: EmailStr
    name: str
    role: str = "viewer"
    password: str = Field(min_length=10)


@router.post("/users")
def create_user(body: UserIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    if body.role not in ("admin", "manager", "viewer"):
        raise HTTPException(400, "Role must be admin, manager or viewer")
    u = User(email=body.email, name=body.name, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    audit_user(db, request, user, "user.created", "user", body.email, role=body.role)
    db.commit()
    return to_dict(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, is_active: bool, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    u = get_or_404(db, User, user_id)
    if u.role == "ceo":
        raise HTTPException(400, "The CEO account cannot be deactivated")
    u.is_active = is_active
    audit_user(db, request, user, "user.updated", "user", user_id, is_active=is_active)
    db.commit()
    return to_dict(u)


@router.get("/audit")
def audit_log(limit: int = 200, action: str | None = None, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    return [to_dict(a) for a in db.scalars(q.order_by(AuditLog.id.desc()).limit(limit))]


@router.get("/security/flags")
def security_flags(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return [to_dict(f) for f in db.scalars(select(SecurityFlag).order_by(SecurityFlag.id.desc()).limit(200))]


@router.get("/system/health")
def health(db: Session = Depends(get_db)):
    from app.core.events import _redis

    db.execute(select(1))
    engine = get_engine()
    return {"status": "ok", "database": "ok", "redis": "ok" if _redis() else "unavailable",
            "ai_engine": engine.name, "ai_available": engine.available, "ai_auth_mode": engine_auth_mode(),
            "time": datetime.now(timezone.utc).isoformat()}


@router.get("/system/usage")
def usage(days: int = 30, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    by_day = db.execute(select(func.date_trunc("day", AgentRun.started_at).label("d"),
                               func.sum(AgentRun.input_tokens + AgentRun.output_tokens), func.sum(AgentRun.cost_usd), func.count())
                        .where(AgentRun.started_at >= since).group_by("d").order_by("d")).all()
    by_agent = db.execute(select(AgentRun.agent_id, func.sum(AgentRun.input_tokens + AgentRun.output_tokens),
                                 func.sum(AgentRun.cost_usd), func.count())
                          .where(AgentRun.started_at >= since).group_by(AgentRun.agent_id)).all()
    by_model = db.execute(select(AgentRun.model, func.sum(AgentRun.cost_usd), func.count())
                          .where(AgentRun.started_at >= since).group_by(AgentRun.model)).all()
    return {"by_day": [{"day": d.date().isoformat(), "tokens": int(t or 0), "cost_usd": float(c or 0), "runs": n} for d, t, c, n in by_day],
            "by_agent": [{"agent_id": a, "tokens": int(t or 0), "cost_usd": float(c or 0), "runs": n} for a, t, c, n in by_agent],
            "by_model": [{"model": m, "cost_usd": float(c or 0), "runs": n} for m, c, n in by_model],
            "note": "Under a Claude plan sign-in, cost figures are the SDK's API-equivalent estimate; usage is drawn from plan limits." if engine_auth_mode() == "subscription" else ""}
