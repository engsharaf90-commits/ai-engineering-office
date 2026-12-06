"""Executes queued tasks with the AI engine: context building, guard rails (kill switch, budgets, rate limits),
usage/cost accounting, retries and lifecycle routing."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.events import notify, publish
from app.knowledge import kb
from app.models import Agent, AgentMemory, AgentRun, ChatMessage, Project, Setting, Task
from app.models.enums import TaskStatus as S
from app.orchestration import lifecycle
from app.orchestration import tasks as T
from app.orchestration.context import ToolContext
from app.orchestration.engine import get_engine
from app.orchestration.registry import model_for
from app.orchestration.tools import describe_for_prompt

log = logging.getLogger(__name__)
settings = get_settings()


# ---------------------------------------------------------------- guards
def get_setting(db: Session, key: str, default=None):
    s = db.get(Setting, key)
    return s.value if s is not None else default


def automation_stopped(db: Session) -> bool:
    return bool(get_setting(db, "automation_stopped", False))


def spend_today(db: Session) -> float:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(AgentRun.started_at >= start)))


def rate_limited(agent_id: str) -> bool:
    try:
        r = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1)
        key = f"aieo:rate:{int(time.time() // 60)}"
        n = r.incr(key)
        r.expire(key, 90)
        return n > settings.agent_rate_limit_per_minute
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- prompt building
def build_prompt(db: Session, task: Task, agent: Agent, mode: str) -> str:
    project = db.get(Project, task.project_id) if task.project_id else None
    memories = db.scalars(select(AgentMemory).where(AgentMemory.agent_id == agent.id)
                          .order_by(AgentMemory.importance.desc(), AgentMemory.id.desc()).limit(8)).all()
    hits = []
    try:
        hits = kb.search(db, f"{task.title}\n{task.description}", agent=agent, project_id=task.project_id, k=3)
    except Exception:  # noqa: BLE001
        log.debug("kb prefetch failed", exc_info=True)
    lines = [f"# Assignment {task.code}: {task.title}", "",
             f"Mode: **{mode}**  |  Priority: {task.priority}  |  Due: {task.due_date:%Y-%m-%d %H:%M %Z}" if task.due_date
             else f"Mode: **{mode}**  |  Priority: {task.priority}  |  Due: not set"]
    if project:
        lines += [f"Project: {project.code} — {project.name} ({project.kind}, {project.status})"]
    lines += ["", "## Instructions", task.description or "(no further description)"]
    if task.required_deliverables:
        lines += ["", "## Required deliverables"] + [f"- {d}" for d in task.required_deliverables]
    if task.approval_requirements:
        lines += ["", "## Approval gates that apply", ", ".join(task.approval_requirements)]
    if mode == "revision" and task.review_notes:
        lines += ["", "## Reviewer comments to address", task.review_notes, "", "## Your previous submission",
                  (task.output or "")[:8000]]
    if mode == "consolidate":
        children = db.scalars(select(Task).where(Task.parent_id == task.id).order_by(Task.id)).all()
        lines += ["", "## Subtask results to consolidate"]
        for c in children:
            lines += [f"### {c.code} {c.title} — {c.status} (by {c.assigned_agent_id})", (c.output or "(no output)")[:8000]]
    if mode == "review":
        lines += ["", f"## Deliverable submitted by {task.assigned_agent_id} for your review",
                  (task.output or "")[:20000], "",
                  "Review it now and record your decision with `review_task` (approve / revise with itemised "
                  "comments / reject). Check traceability of numbers (see the task's calculation log via "
                  "get_task_context), citations, completeness and safety-critical marking."]
    if memories:
        lines += ["", "## Your memory (most important)"] + [f"- ({m.kind}) {m.content[:300]}" for m in memories]
    if hits:
        lines += ["", "## Possibly relevant knowledge (search for more with search_knowledge)"] + \
                 [f"- {h.citation()}: {h.content[:400]}" for h in hits]
    lines += ["", "## Your office tools", describe_for_prompt(agent.tools or []), "",
              "Work through the system tools. Finish by calling `submit_deliverable` (or, if you delegated work, "
              "end your turn after delegating; you will be woken to consolidate). Never claim that a gated action "
              "has been performed."]
    return "\n".join(lines)


def _mode(task: Task) -> str:
    st = T.effective_status(task)
    if st == S.INTERNAL_REVIEW:
        return "review"
    if (task.meta or {}).get("consolidate"):
        return "consolidate"
    if st == S.REVISION:
        return "revision"
    return "work"


# ---------------------------------------------------------------- execution
async def run_task(task_id: int, worker_id: str = "worker") -> str:
    db = SessionLocal()
    try:
        return await _run_task(db, task_id, worker_id)
    finally:
        db.close()


async def _run_task(db: Session, task_id: int, worker_id: str) -> str:
    task = db.get(Task, task_id)
    if task is None:
        return "missing"
    acting_id = T.acting_agent_id(task)
    agent = db.get(Agent, acting_id) if acting_id else None
    if agent is None:
        T.release(db, task, requeue=False)
        db.commit()
        return "no_agent"
    if automation_stopped(db) or agent.status != "active":
        T.release(db, task, requeue=True, delay_seconds=60)
        db.commit()
        return "paused"
    if spend_today(db) >= settings.daily_budget_usd:
        T.release(db, task, requeue=True, delay_seconds=3600)
        notify(db, "budget", "Daily AI budget reached", f"Runs paused until budget resets (limit ${settings.daily_budget_usd}).",
               severity="warning", link="/settings")
        db.commit()
        return "budget"
    if rate_limited(agent.id):
        T.release(db, task, requeue=True, delay_seconds=30)
        db.commit()
        return "rate_limited"

    mode = _mode(task)
    if mode in ("work", "revision") and T.effective_status(task) in (S.ASSIGNED, S.REVISION):
        T.transition(db, task, S.IN_PROGRESS, f"agent:{agent.id}",
                     "Started revision" if mode == "revision" else "Work started")
    engine = get_engine()
    model = model_for(agent)
    run = AgentRun(agent_id=agent.id, task_id=task.id, purpose=mode, engine=engine.name, model=model, status="running")
    db.add(run)
    task.queued = False  # consumed; tools / routing re-queue it when more work is needed
    db.commit()
    publish("agent_status", agent_id=agent.id, status="working", task_id=task.id, code=task.code, mode=mode)

    ctx = ToolContext(db=db, agent=agent, task=task, run_id=run.id)
    prompt = build_prompt(db, task, agent, mode)
    result = await engine.run(agent=agent, ctx=ctx, prompt=prompt, model=model, max_turns=settings.agent_max_turns,
                              budget_usd=settings.agent_task_budget_usd)
    db.refresh(task)
    run.finished_at = datetime.now(timezone.utc)
    run.input_tokens, run.output_tokens = result.input_tokens, result.output_tokens
    run.cache_read_tokens, run.cache_write_tokens = result.cache_read_tokens, result.cache_write_tokens
    run.cost_usd, run.num_turns, run.session_id = result.cost_usd, result.num_turns, result.session_id
    run.tool_calls = ctx.tool_log[-200:]
    task.cost_usd = (task.cost_usd or 0) + result.cost_usd

    if result.is_error and not (ctx.submitted or ctx.delegated_task_ids or ctx.review_decisions):
        run.status, run.error = "error", result.error
        task.attempts += 1
        task.last_error = result.error
        T.add_event(db, task, "system", "run_error", result.error or "error", attempt=task.attempts)
        if result.retryable and task.attempts <= settings.agent_run_retries:
            T.release(db, task, requeue=True, delay_seconds=min(60 * 2 ** task.attempts, 1800))
            outcome = "retry"
        else:
            T.release(db, task, requeue=False)
            if T.effective_status(task) not in (S.BLOCKED,):
                T.transition(db, task, S.BLOCKED, "system", f"AI run failed: {result.error}")
            notify(db, "task", f"{task.code} blocked: AI run failed", result.error or "", link=f"/tasks?code={task.code}",
                   severity="critical")
            outcome = "failed"
    else:
        run.status = "success" if not result.is_error else "partial"
        run.error = result.error
        task.claimed_by = task.claimed_at = None
        outcome = lifecycle.finalize_run(db, task, ctx, result.text, review_mode=(mode == "review"))
    db.commit()
    publish("agent_status", agent_id=agent.id, status="available", task_id=task.id, outcome=outcome)
    _report_to_command_center(db, task)
    db.commit()
    return outcome


def _report_to_command_center(db: Session, task: Task) -> None:
    """Post the consolidated result of a CEO command back into the Command Center conversation."""
    if not task.command_id or task.parent_id:
        return
    meta = task.meta or {}
    if meta.get("reported_status") == task.status:
        return
    cmd = db.get(ChatMessage, task.command_id)
    if cmd is None:
        return
    if task.status == S.COMPLETED:
        text = task.output or "(completed without output)"
    elif task.status == S.CEO_APPROVAL:
        text = (task.output or "") + "\n\n---\n**Awaiting your approval in the Approval Center.**"
    elif task.status == S.BLOCKED:
        text = f"⚠️ {task.code} is blocked: {task.blocked_reason or task.last_error or 'see task history'}"
    else:
        return
    db.add(ChatMessage(session_id=cmd.session_id, role="agent", agent_id=task.assigned_agent_id, content=text,
                       meta={"task_id": task.id, "task_code": task.code, "status": task.status}))
    task.meta = {**meta, "reported_status": task.status}
    publish("chat_message", session_id=cmd.session_id, task_id=task.id)


# ---------------------------------------------------------------- direct agent chat
async def chat_with_agent(db: Session, agent: Agent, session_id: int, user_text: str, history: list[ChatMessage],
                          resume: str | None) -> tuple[str, AgentRun]:
    engine = get_engine()
    model = model_for(agent)
    run = AgentRun(agent_id=agent.id, purpose="chat", engine=engine.name, model=model, status="running")
    db.add(run)
    db.commit()
    publish("agent_status", agent_id=agent.id, status="working", mode="chat")
    ctx = ToolContext(db=db, agent=agent, chat_session_id=session_id)
    convo = "\n".join(f"{'CEO' if m.role == 'user' else agent.name}: {m.content[:2000]}" for m in history[-10:])
    prompt = ("You are in a direct chat with the CEO. Answer directly and professionally. You may use read-only "
              "tools and create drafts. Formal work items should be created by the CEO as tasks.\n\n"
              + (f"Conversation so far:\n{convo}\n\n" if convo and not resume else "") + f"CEO: {user_text}")
    result = await engine.run(agent=agent, ctx=ctx, prompt=prompt, model=model, max_turns=12,
                              budget_usd=min(1.0, settings.agent_task_budget_usd), resume=resume)
    run.finished_at = datetime.now(timezone.utc)
    run.status = "error" if result.is_error else "success"
    run.error = result.error
    run.input_tokens, run.output_tokens, run.cost_usd = result.input_tokens, result.output_tokens, result.cost_usd
    run.session_id, run.num_turns, run.tool_calls = result.session_id, result.num_turns, ctx.tool_log
    db.commit()
    publish("agent_status", agent_id=agent.id, status="available")
    text = result.text if not result.is_error else f"⚠️ {result.error}"
    return text, run


def recover_stale_claims(db: Session) -> int:
    stale = datetime.now(timezone.utc) - timedelta(minutes=30)
    rows = db.scalars(select(Task).where(Task.claimed_by.isnot(None), Task.claimed_at < stale)).all()
    for t in rows:
        T.release(db, t, requeue=True)
    db.execute(AgentRun.__table__.update().where(AgentRun.status == "running", AgentRun.started_at < stale)
               .values(status="error", error="abandoned (worker restart)"))
    return len(rows)
