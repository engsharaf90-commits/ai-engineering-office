"""Agent registry: loads agent specs from /agents/*.yaml (source of truth), syncs them to the database and
generates Claude Code subagent files in .claude/agents/."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_settings
from app.models import Agent

AGENTS_DIR = REPO_ROOT / "agents"
CLAUDE_AGENTS_DIR = REPO_ROOT / ".claude" / "agents"
GUARDRAILS_FILE = AGENTS_DIR / "_shared" / "guardrails.md"


@lru_cache
def guardrails() -> str:
    return GUARDRAILS_FILE.read_text(encoding="utf-8")


def load_specs() -> list[dict[str, Any]]:
    specs = []
    for path in sorted(AGENTS_DIR.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        spec["_file"] = path.name
        specs.append(spec)
    validate_specs(specs)
    return sorted(specs, key=lambda s: s.get("sort_order", 100))


def validate_specs(specs: list[dict[str, Any]]) -> None:
    ids = {s["id"] for s in specs}
    required = {"id", "code", "name", "position", "department", "model_tier", "system_prompt", "tools", "permissions"}
    for s in specs:
        missing = required - s.keys()
        if missing:
            raise ValueError(f"{s.get('_file')}: missing {missing}")
        if s.get("reports_to") and s["reports_to"] not in ids:
            raise ValueError(f"{s['id']}: reports_to unknown agent {s['reports_to']}")
        for d in s["permissions"].get("can_delegate_to", []):
            if d not in ids:
                raise ValueError(f"{s['id']}: can_delegate_to unknown agent {d}")
        if s["model_tier"] not in ("high", "balanced", "low"):
            raise ValueError(f"{s['id']}: bad model_tier")


def full_system_prompt(spec_prompt: str) -> str:
    return spec_prompt.strip() + "\n\n" + guardrails()


def model_for(agent: Agent) -> str:
    s = get_settings()
    if agent.model_override:
        return agent.model_override
    return {"high": s.model_high, "balanced": s.model_balanced, "low": s.model_low}[agent.model_tier]


def sync_agents(db: Session) -> list[Agent]:
    """Upsert all agent specs into the DB. Runtime state (status, model_override) is preserved."""
    specs = load_specs()
    out = []
    # first pass without reports_to (FK ordering), second pass sets it
    for s in specs:
        prompt = full_system_prompt(s["system_prompt"])
        version = hashlib.sha256(prompt.encode()).hexdigest()[:12]
        agent = db.get(Agent, s["id"]) or Agent(id=s["id"], status="active")
        agent.code = s["code"]
        agent.name = s["name"]
        agent.name_ar = s.get("name_ar")
        agent.position = s["position"]
        agent.position_ar = s.get("position_ar")
        agent.department = s["department"]
        agent.model_tier = s["model_tier"]
        agent.description = s.get("description", "")
        agent.system_prompt = prompt
        agent.prompt_version = version
        agent.responsibilities = s.get("responsibilities", [])
        agent.tools = s["tools"]
        agent.permissions = {**s["permissions"], "builtin_tools": s.get("builtin_tools", [])}
        agent.kpis = s.get("kpis", [])
        agent.deliverables = s.get("deliverables", [])
        agent.sort_order = s.get("sort_order", 100)
        agent.avatar = f"/avatars/{s['id']}.svg"
        db.add(agent)
        out.append(agent)
    db.flush()
    for s in specs:
        db.get(Agent, s["id"]).reports_to = s.get("reports_to")
    db.flush()
    return out


def write_claude_agent_files(target: Path = CLAUDE_AGENTS_DIR) -> list[Path]:
    """Generate .claude/agents/<id>.md (Claude Code subagent format) from the YAML specs."""
    target.mkdir(parents=True, exist_ok=True)
    tier_alias = {"high": "opus", "balanced": "sonnet", "low": "haiku"}
    written = []
    for s in load_specs():
        tools = [f"mcp__office__{t}" for t in s["tools"]] + s.get("builtin_tools", [])
        desc = (s.get("description") or s["position"]).replace("\n", " ")
        front = (
            "---\n"
            f"name: {s['id']}\n"
            f"description: {s['position']} ({s['code']}). {desc}\n"
            f"tools: {', '.join(tools)}\n"
            f"model: {tier_alias[s['model_tier']]}\n"
            "---\n\n"
            f"<!-- GENERATED from agents/{s['_file']} by `python -m app.cli gen-agents`. Do not edit by hand. -->\n\n"
        )
        path = target / f"{s['id']}.md"
        path.write_text(front + full_system_prompt(s["system_prompt"]), encoding="utf-8")
        written.append(path)
    return written
