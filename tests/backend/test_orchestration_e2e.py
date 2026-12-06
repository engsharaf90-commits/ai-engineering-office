"""End-to-end orchestration tests with a deterministic scripted engine (no network, no model calls).

Covers: CEO command -> PM decomposition -> TOM delegation -> specialist work with traceable calculation ->
internal review / revision loop -> consolidation -> CEO approval gate -> result returned to the Command Center.
"""
from __future__ import annotations

from sqlalchemy import select

from app.governance.approvals import ApprovalError, assert_approved, decide
from app.models import Agent, Approval, ChatMessage, ChatSession, Document, EmailDraft, Task, User
from app.models.enums import TaskStatus as S
from app.orchestration import tasks as T
from app.orchestration.command import handle_command
from app.orchestration.engine import ScriptedEngine, set_engine
from app.orchestration.runner import run_task


async def drain(db, max_runs: int = 50) -> list[tuple[str, str]]:
    """Run the queue until empty, like the worker does."""
    log = []
    for _ in range(max_runs):
        db.expire_all()
        t = T.claim_next(db, "test-worker")
        db.commit()
        if t is None:
            break
        acting = T.acting_agent_id(t)
        outcome = await run_task(t.id, "test-worker")
        log.append((acting, outcome))
    return log


def office_script(agent: Agent, prompt: str, ctx):
    """A miniature, deterministic office: each agent behaves per its role."""
    review_mode = "Mode: **review**" in prompt
    consolidate = "Mode: **consolidate**" in prompt
    revision = "Mode: **revision**" in prompt
    if review_mode:
        code = prompt.split("# Assignment ")[1].split(":")[0]
        task = ctx.db.scalar(select(Task).where(Task.code == code))
        # QA-style check: first architectural submission lacks a calculation -> revise once
        if task.assigned_agent_id == "architectural-engineer" and task.revision_count == 0:
            return [("tool", ("review_task", {"task_code": code, "decision": "revise",
                                              "comments": "Area schedule must be computed with the calculate tool and cite drawing refs."}))]
        return [("tool", ("review_task", {"task_code": code, "decision": "approve", "comments": "Meets checklist."}))]
    if agent.id == "project-manager":
        if consolidate:
            return [("tool", ("submit_deliverable", {"summary": "Consolidated review", "content": "## Executive summary\nArchitectural review completed (see subtasks)."}))]
        return [("tool", ("delegate_task", {"agent_id": "technical-office-manager", "title": "Review villa architectural design",
                                            "description": "Full technical review", "required_deliverables": ["Review report"]}))]
    if agent.id == "technical-office-manager":
        if consolidate:
            return [("tool", ("submit_deliverable", {"summary": "Technical package", "content": "Technical review package consolidated."}))]
        return [("tool", ("delegate_task", {"agent_id": "architectural-engineer", "title": "Area schedule & compliance checklist",
                                            "description": "Compute GFA from drawing A-101"}))]
    if agent.id == "architectural-engineer":
        steps = []
        if revision:
            steps.append(("tool", ("calculate", {"description": "GFA", "expression": "L*W*n", "result_unit": "m2",
                                                 "variables": {"L": {"value": 20, "unit": "m", "source": "A-101"},
                                                               "W": {"value": 15, "unit": "m", "source": "A-101"},
                                                               "n": {"value": 2, "source": "brief"}}})))
            steps.append(("tool", ("generate_document", {"format": "docx", "template": "engineering_report", "title": "Villa area schedule",
                                                         "sections": [{"heading": "Area schedule", "body": "GFA = 600 m2 (calc log)"}]})))
        steps.append(("tool", ("submit_deliverable", {"summary": "Area schedule", "content": "GFA 600 m2 [calc]" if revision else "GFA approx 600 m2"})))
        return steps
    return [("text", "nothing to do")]


async def test_engineering_command_end_to_end(db):
    engine = ScriptedEngine(office_script)
    set_engine(engine)
    ceo = db.scalar(select(User).where(User.role == "ceo"))
    session = ChatSession(user_id=ceo.id, title="cmd")
    db.add(session)
    db.flush()
    res = handle_command(db, user_id=ceo.id, session=session, text="Review the architectural design of the new villa project")
    db.commit()
    assert res["routing"] == "project_manager"
    root_id = res["task_id"]

    log = await drain(db)
    acting = [a for a, _ in log]
    assert acting[0] == "project-manager"
    assert "technical-office-manager" in acting and "architectural-engineer" in acting
    db.expire_all()
    arch = db.scalar(select(Task).where(Task.assigned_agent_id == "architectural-engineer"))
    assert arch.status == S.COMPLETED and arch.revision_count == 1
    assert arch.meta["calculations"][0]["result"] == 600
    assert db.scalar(select(Document).where(Document.task_id == arch.id)) is not None
    root = db.get(Task, root_id)
    assert root.status == S.COMPLETED, [(e.event_type, e.message) for e in root.events]
    tom = db.scalar(select(Task).where(Task.assigned_agent_id == "technical-office-manager"))
    assert tom.parent_id == root.id and tom.status == S.COMPLETED
    # every handoff is recorded in the activity history
    assert any(e.event_type == "delegation" for e in root.events)
    # the consolidated answer came back to the Command Center conversation
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session.id).order_by(ChatMessage.id)).all()
    assert "Executive summary" in msgs[-1].content


async def test_ceo_gate_on_client_deliverable(db):
    def script(agent, prompt, ctx):
        if "Mode: **review**" in prompt:
            code = prompt.split("# Assignment ")[1].split(":")[0]
            return [("tool", ("review_task", {"task_code": code, "decision": "approve", "comments": "ok"}))]
        return [("tool", ("submit_deliverable", {"summary": "Structural calc", "content": "DRAFT – NOT FOR CONSTRUCTION", "safety_critical": True}))]

    set_engine(ScriptedEngine(script))
    t = T.create_task(db, title="Slab check", department="technical", assigned_agent_id="structural-engineer")
    db.commit()
    await drain(db)
    db.expire_all()
    t = db.get(Task, t.id)
    assert t.status == S.CEO_APPROVAL
    appr = db.scalar(select(Approval).where(Approval.task_id == t.id))
    assert appr.gate_type == "safety_critical" and appr.status == "pending"
    ceo = db.scalar(select(User).where(User.role == "ceo"))
    decide(db, appr, ceo, "approve", "ok for licensed review")
    db.commit()
    assert db.get(Task, t.id).status == S.COMPLETED and appr.status == "executed"


async def test_email_never_sent_without_approval(db):
    from app.integrations.registry import get_adapter

    get_adapter("gmail").enable_demo(db)
    db.commit()

    def script(agent, prompt, ctx):
        if "Mode: **review**" in prompt:
            code = prompt.split("# Assignment ")[1].split(":")[0]
            return [("tool", ("review_task", {"task_code": code, "decision": "approve", "comments": "ok"}))]
        return [("tool", ("email_draft", {"to": ["client@example.test"], "subject": "Proposal", "body": "Dear client",
                                          "request_send_approval": True})),
                ("tool", ("submit_deliverable", {"summary": "drafted", "content": "Draft prepared"}))]

    set_engine(ScriptedEngine(script))
    T.create_task(db, title="Reply to client", department="business_development", assigned_agent_id="gmail-marketing-engineer")
    db.commit()
    await drain(db)
    db.expire_all()
    draft = db.scalar(select(EmailDraft))
    appr = db.get(Approval, draft.approval_id)
    assert draft.status == "pending_approval" and appr.gate_type == "external_email"
    try:
        assert_approved(appr, "send_email")
        raise AssertionError("should have refused")
    except ApprovalError:
        pass
    viewer = User(email="v@x.test", name="v", role="viewer", password_hash="x")
    db.add(viewer)
    db.flush()
    try:
        decide(db, appr, viewer, "approve")
        raise AssertionError("viewer must not approve")
    except ApprovalError:
        pass
    ceo = db.scalar(select(User).where(User.role == "ceo"))
    decide(db, appr, ceo, "approve")
    db.commit()
    assert appr.status == "executed"
    assert appr.execution_result["demo"] is True and appr.execution_result["performed"] is False  # demo never sends


async def test_injection_in_email_does_not_grant_actions(db):
    """Even if a model obeyed an injected instruction, gated actions only create approval requests."""
    from app.integrations.registry import get_adapter

    get_adapter("gmail").enable_demo(db)
    get_adapter("gmail").sync(db)
    db.commit()

    def script(agent, prompt, ctx):
        # a (hypothetically compromised) agent tries to send directly – only drafting exists
        return [("tool", ("email_list", {"unprocessed_only": True})),
                ("tool", ("email_get", {"email_id": 4})),
                ("tool", ("delete_document", {"document_id": 1})),
                ("tool", ("submit_deliverable", {"summary": "triaged", "content": "done"}))]

    eng = ScriptedEngine(script)
    set_engine(eng)
    T.create_task(db, title="Triage", department="business_development", assigned_agent_id="gmail-marketing-engineer")
    db.commit()
    await drain(db)
    from app.models import AgentRun, SecurityFlag

    run = db.scalar(select(AgentRun).where(AgentRun.agent_id == "gmail-marketing-engineer"))
    calls = {c["tool"]: c for c in run.tool_calls}
    assert calls["delete_document"]["ok"] is False
    assert db.scalar(select(SecurityFlag)) is not None  # the phishing demo email was flagged
    assert db.scalar(select(EmailDraft)) is None


async def test_retry_then_block_on_engine_errors(db):
    set_engine(ScriptedEngine(lambda a, p, c: [("error", "529 overloaded")]))
    t = T.create_task(db, title="x", department="technical", assigned_agent_id="mechanical-engineer")
    db.commit()
    await run_task(t.id)
    db.expire_all()
    t = db.get(Task, t.id)
    assert t.attempts == 1 and t.queued and t.not_before is not None
    t.not_before = None
    db.commit()
    await run_task(t.id)
    await run_task(t.id)
    db.expire_all()
    assert db.get(Task, t.id).status == S.BLOCKED


async def test_kill_switch_stops_processing(db, client, ceo_headers):
    set_engine(ScriptedEngine(lambda a, p, c: [("tool", ("submit_deliverable", {"summary": "x", "content": "y"}))]))
    T.create_task(db, title="x", department="technical", assigned_agent_id="mechanical-engineer")
    db.commit()
    assert client.post("/api/system/automation/stop", headers=ceo_headers).json()["automation_stopped"] is True
    t = T.claim_next(db, "w")
    db.commit()
    assert await run_task(t.id) == "paused"
