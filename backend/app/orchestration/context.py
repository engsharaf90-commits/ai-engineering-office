"""Execution context shared by agent tools during one agent run."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.models import Agent, Task


@dataclass
class ToolContext:
    db: Session
    agent: Agent
    task: Task | None = None
    run_id: int | None = None
    chat_session_id: int | None = None
    # collected during the run
    submitted: dict[str, Any] | None = None
    delegated_task_ids: list[int] = field(default_factory=list)
    tool_log: list[dict[str, Any]] = field(default_factory=list)
    approvals_requested: list[int] = field(default_factory=list)
    escalated: bool = False
    review_decisions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def actor(self) -> str:
        return f"agent:{self.agent.id}"
