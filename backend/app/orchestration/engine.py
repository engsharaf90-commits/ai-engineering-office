"""AI engines. The production engine is the Claude Agent SDK; others exist for honest degradation and testing.

* ClaudeAgentSDKEngine – runs an agent with its system prompt, model tier, permitted office tools (in-process MCP
  server "office") and permitted built-in tools (e.g. WebSearch/WebFetch only). File-system/shell tools are never
  enabled for office agents.
* UnavailableEngine – used when no API key / engine is configured: runs fail with a clear reason (tasks become
  BLOCKED), nothing is simulated.
* ScriptedEngine – deterministic engine for automated tests only.
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings
from app.models import Agent
from app.orchestration.context import ToolContext
from app.orchestration.tools import TOOLS, run_tool, to_json

BLOCKING_TOOLS = {"autocad_command", "revit_command"}
log = logging.getLogger(__name__)
settings = get_settings()
EFFORT_BY_TIER = {"high": "high", "balanced": "medium", "low": "low"}


@dataclass
class EngineResult:
    text: str = ""
    is_error: bool = False
    error: str | None = None
    retryable: bool = False
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    num_turns: int = 0
    session_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class AIEngine:
    name = "base"

    @property
    def available(self) -> bool:
        return True

    async def run(self, *, agent: Agent, ctx: ToolContext, prompt: str, model: str, max_turns: int,
                  budget_usd: float, resume: str | None = None) -> EngineResult:
        raise NotImplementedError


class UnavailableEngine(AIEngine):
    name = "unavailable"

    def __init__(self, reason: str):
        self.reason = reason

    @property
    def available(self) -> bool:
        return False

    async def run(self, **kw: Any) -> EngineResult:
        return EngineResult(is_error=True, error=self.reason, retryable=False)


class ClaudeAgentSDKEngine(AIEngine):
    name = "claude_agent_sdk"

    def _server(self, ctx: ToolContext):
        from claude_agent_sdk import create_sdk_mcp_server, tool

        sdk_tools = []
        for name in ctx.agent.tools or []:
            spec = TOOLS.get(name)
            if spec is None:
                continue

            def make(n: str):
                async def handler(args: dict[str, Any]) -> dict[str, Any]:
                    if n in BLOCKING_TOOLS:  # waits for the desktop bridge: keep the event loop free
                        out = await asyncio.to_thread(run_tool, ctx, n, args)
                    else:
                        out = run_tool(ctx, n, args)
                    return {"content": [{"type": "text", "text": to_json(out)}], "is_error": "error" in out}

                return handler

            sdk_tools.append(tool(spec.name, spec.description, spec.schema)(make(name)))
        return create_sdk_mcp_server(name="office", version="1.0.0", tools=sdk_tools)

    async def run(self, *, agent: Agent, ctx: ToolContext, prompt: str, model: str, max_turns: int,
                  budget_usd: float, resume: str | None = None) -> EngineResult:
        from claude_agent_sdk import (
            AssistantMessage, ClaudeAgentOptions, ClaudeSDKError, ResultMessage, TextBlock, query,
        )

        builtin = list((agent.permissions or {}).get("builtin_tools", []))
        allowed = [f"mcp__office__{t}" for t in agent.tools or [] if t in TOOLS] + builtin
        workdir = tempfile.mkdtemp(prefix=f"aieo-{agent.id}-")  # isolated, empty cwd
        env = {}
        if settings.anthropic_api_key:
            env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key
        elif settings.claude_code_oauth_token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = settings.claude_code_oauth_token
        options = ClaudeAgentOptions(
            system_prompt=agent.system_prompt,
            model=model,
            tools=builtin,  # restricts built-in tools: no Bash/Read/Write/Edit for office agents
            allowed_tools=allowed,
            disallowed_tools=["Bash", "Write", "Edit", "Read", "Glob", "Grep", "NotebookEdit", "Task"],
            mcp_servers={"office": self._server(ctx)},
            permission_mode="dontAsk",
            max_turns=max_turns,
            max_budget_usd=budget_usd,
            cwd=workdir,
            setting_sources=[],  # do not load user/project Claude settings into office agents
            env=env,
            effort=EFFORT_BY_TIER.get(agent.model_tier, "medium"),
            resume=resume,
            user=f"aieo-{agent.id}",
        )
        res = EngineResult(model=model)
        texts: list[str] = []
        try:
            async for msg in query(prompt=prompt, options=options):
                if isinstance(msg, AssistantMessage):
                    for block in msg.content:
                        if isinstance(block, TextBlock):
                            texts.append(block.text)
                elif isinstance(msg, ResultMessage):
                    usage = msg.usage or {}
                    res.input_tokens = int(usage.get("input_tokens", 0) or 0)
                    res.output_tokens = int(usage.get("output_tokens", 0) or 0)
                    res.cache_read_tokens = int(usage.get("cache_read_input_tokens", 0) or 0)
                    res.cache_write_tokens = int(usage.get("cache_creation_input_tokens", 0) or 0)
                    res.cost_usd = float(msg.total_cost_usd or 0.0)
                    res.num_turns = msg.num_turns
                    res.session_id = msg.session_id
                    if msg.is_error:
                        res.is_error = True
                        res.error = "; ".join(msg.errors or []) or msg.subtype
                        status = getattr(msg, "api_error_status", None)
                        res.retryable = status in (429, 500, 502, 503, 529) or msg.subtype == "error_during_execution"
                    if msg.result:
                        texts.append(msg.result) if not texts or texts[-1] != msg.result else None
        except ClaudeSDKError as exc:
            res.is_error, res.error, res.retryable = True, f"{type(exc).__name__}: {exc}", True
        except Exception as exc:  # noqa: BLE001
            log.exception("agent run crashed")
            res.is_error, res.error, res.retryable = True, f"{type(exc).__name__}: {exc}", True
        res.text = texts[-1] if texts else ""
        return res


Script = Callable[[Agent, str, ToolContext], list[tuple[str, Any]]]


class ScriptedEngine(AIEngine):
    """Test-only engine: a script returns steps [("tool", (name, args)), ("text", "...")]."""

    name = "scripted"

    def __init__(self, script: Script):
        self.script = script
        self.calls: list[dict[str, Any]] = []

    async def run(self, *, agent: Agent, ctx: ToolContext, prompt: str, model: str, max_turns: int,
                  budget_usd: float, resume: str | None = None) -> EngineResult:
        self.calls.append({"agent": agent.id, "prompt": prompt})
        text = ""
        for kind, payload in self.script(agent, prompt, ctx):
            if kind == "tool":
                name, args = payload
                run_tool(ctx, name, args)
            elif kind == "text":
                text = payload
            elif kind == "error":
                return EngineResult(is_error=True, error=payload, retryable=True, model=model)
        return EngineResult(text=text, model=model, input_tokens=100, output_tokens=50, cost_usd=0.0, num_turns=1)


_engine: AIEngine | None = None


def subscription_login_available() -> bool:
    """True when the Claude Code CLI on this machine is signed in with a Claude plan (Pro/Max/Team).
    Agent SDK usage then draws from the plan's limits instead of pay-as-you-go API billing."""
    from pathlib import Path

    home = Path.home()
    return (bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or get_settings().claude_code_oauth_token)
            or (home / ".claude" / ".credentials.json").exists())


def engine_auth_mode() -> str:
    if settings.ai_engine == "disabled":
        return "disabled"
    if settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY"):
        return "api_key"
    if settings.ai_engine == "claude_agent_sdk" or subscription_login_available():
        return "subscription"
    return "none"


def get_engine() -> AIEngine:
    global _engine
    if _engine is not None:
        return _engine
    mode = engine_auth_mode()
    if mode == "disabled":
        _engine = UnavailableEngine("AI engine disabled in settings (AI_ENGINE=disabled).")
    elif mode in ("api_key", "subscription"):
        _engine = ClaudeAgentSDKEngine()
    else:
        _engine = UnavailableEngine(
            "AI engine not signed in. Free option: run `python -m app.cli claude-token` (Docker: `docker compose run "
            "--rm worker python -m app.cli claude-token`), sign in with your Claude plan, put the printed token in .env "
            "as CLAUDE_CODE_OAUTH_TOKEN and restart. Usage counts against your plan limits. "
            "Paid option: set ANTHROPIC_API_KEY in .env.")
    return _engine


def set_engine(engine: AIEngine | None) -> None:
    global _engine
    _engine = engine
