"""Human approval gates. Side-effecting actions are only executed from here, after a CEO decision.

Code-enforced: integrations expose side-effecting methods that require an `approval` argument whose status is
APPROVED and whose action matches; agents can only *request* approvals.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import audit, notify, publish
from app.models import Approval, Task, User
from app.models.enums import ApprovalStatus, GateType, TaskStatus

log = logging.getLogger(__name__)

# action name -> (gate type, executor)
_EXECUTORS: dict[str, tuple[str, Callable[[Session, Approval, dict[str, Any]], dict[str, Any]]]] = {}

ACTION_GATES: dict[str, str] = {
    "send_email": GateType.EXTERNAL_EMAIL,
    "publish_content": GateType.SOCIAL_PUBLISH,
    "submit_tender": GateType.TENDER_SUBMISSION,
    "financial_commitment": GateType.FINANCIAL_COMMITMENT,
    "contractual_decision": GateType.CONTRACTUAL,
    "launch_paid_campaign": GateType.PAID_ADS,
    "issue_client_deliverable": GateType.CLIENT_DELIVERABLE,
    "release_safety_critical": GateType.SAFETY_CRITICAL,
    "delete_document": GateType.PERMANENT_DELETION,
    "share_external": GateType.EXTERNAL_SHARE,
    "approve_task_deliverable": GateType.DELIVERABLE_SIGNOFF,
    "approve_profile_update": GateType.CLIENT_DELIVERABLE,
    "desktop_modification": GateType.DESKTOP_MODIFICATION,
}


class ApprovalError(RuntimeError):
    pass


def executor(action: str):
    def deco(fn):
        _EXECUTORS[action] = (ACTION_GATES[action], fn)
        return fn

    return deco


def request_approval(
    db: Session,
    *,
    action: str,
    params: dict[str, Any],
    title: str,
    summary: str = "",
    requested_by: str,
    task_id: int | None = None,
    project_id: int | None = None,
    risk_notes: str | None = None,
) -> Approval:
    if action not in ACTION_GATES:
        raise ApprovalError(f"Unknown approval action {action}")
    appr = Approval(
        gate_type=ACTION_GATES[action], title=title, summary=summary, requested_by=requested_by,
        action={"action": action, "params": params}, task_id=task_id, project_id=project_id,
        risk_notes=risk_notes, status=ApprovalStatus.PENDING,
    )
    db.add(appr)
    db.flush()
    audit(db, "agent" if not requested_by.startswith("user:") else "user", requested_by, "approval.requested",
          "approval", appr.id, gate=appr.gate_type, requested_action=action)
    notify(db, "approval", f"Approval needed: {title}", summary[:500], link=f"/approvals?id={appr.id}",
           severity="warning")
    publish("approval_requested", approval_id=appr.id, gate=appr.gate_type, title=title, requested_by=requested_by)
    return appr


def assert_approved(approval: Approval | None, action: str) -> None:
    """Guard used by integration adapters before any side effect."""
    if approval is None or approval.status != ApprovalStatus.APPROVED or approval.action.get("action") != action:
        raise ApprovalError(f"Action '{action}' requires an approved CEO approval")


def decide(db: Session, approval: Approval, user: User, decision: str, note: str | None = None,
           ip: str | None = None) -> Approval:
    """decision: approve | reject | revise (revise = reject and send the task back for revision)."""
    if decision not in ("approve", "reject", "revise"):
        raise ApprovalError("decision must be approve, reject or revise")
    approve = decision == "approve"
    if approval.status != ApprovalStatus.PENDING:
        raise ApprovalError(f"Approval {approval.id} is already {approval.status}")
    if user.role != "ceo":
        raise ApprovalError("Only the CEO can decide approvals")
    approval.status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
    approval.decided_by = user.id
    approval.decided_at = datetime.now(timezone.utc)
    approval.decision_note = note
    db.flush()
    audit(db, "user", user.id, f"approval.{decision}", "approval", approval.id,
          ip=ip, gate=approval.gate_type, note=note)
    publish("approval_decided", approval_id=approval.id, status=approval.status)
    if approve:
        execute(db, approval)
    else:
        _on_rejected(db, approval, note, revise=decision == "revise")
    return approval


def execute(db: Session, approval: Approval) -> Approval:
    from app.services import handlers  # noqa: F401  (registers executors)

    action = approval.action.get("action")
    params = approval.action.get("params", {})
    entry = _EXECUTORS.get(action)
    if entry is None:
        approval.status = ApprovalStatus.FAILED
        approval.execution_result = {"error": f"No executor for {action}"}
        return approval
    try:
        with db.begin_nested():
            result = entry[1](db, approval, params)
        approval.status = ApprovalStatus.EXECUTED
        approval.execution_result = result
    except Exception as exc:  # noqa: BLE001
        log.exception("approval execution failed")
        approval.status = ApprovalStatus.FAILED
        approval.execution_result = {"error": str(exc)}
        notify(db, "approval", f"Approved action failed: {approval.title}", str(exc), severity="critical",
               link=f"/approvals?id={approval.id}")
    approval.executed_at = datetime.now(timezone.utc)
    audit(db, "system", "approvals", "approval.executed", "approval", approval.id, status=approval.status,
          result=approval.execution_result)
    db.flush()
    return approval


def _on_rejected(db: Session, approval: Approval, note: str | None, revise: bool = False) -> None:
    from app.orchestration.tasks import add_event, transition

    if approval.task_id:
        task = db.get(Task, approval.task_id)
        if task and task.status == TaskStatus.CEO_APPROVAL:
            if revise:
                transition(db, task, TaskStatus.REVISION, "ceo", note or "CEO requested revision")
                task.queued = True
            else:
                transition(db, task, TaskStatus.REJECTED, "ceo", note or "Rejected by CEO")
        elif task:
            add_event(db, task, "ceo", "approval_rejected", f"CEO rejected: {approval.title}. {note or ''}")
    from app.services import handlers  # noqa: F401  (ensure rejection hooks are registered)

    hook = handlers.REJECTION_HOOKS.get(approval.action.get("action"))
    if hook:
        hook(db, approval)
