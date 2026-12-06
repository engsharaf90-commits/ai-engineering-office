"""Management commands.

python -m app.cli init            # sync agents/workflows/integrations, defaults, CEO user, seed knowledge base
python -m app.cli gen-agents      # regenerate .claude/agents/*.md from agents/*.yaml
python -m app.cli create-user EMAIL NAME ROLE
python -m app.cli run-workflow ID
python -m app.cli demo on|off     # enable/disable clearly-labelled demo adapters (gmail, tenders, social)
python -m app.cli claude-token    # FREE AI: sign in with your Claude plan and print a token for CLAUDE_CODE_OAUTH_TOKEN
python -m app.cli engine-status   # show whether the AI engine is signed in
"""
from __future__ import annotations

import secrets
import sys

import yaml
from sqlalchemy import select

from app.core.config import REPO_ROOT, get_settings
from app.core.db import session_scope
from app.core.security import hash_password
from app.integrations.registry import ADAPTERS, ensure_rows
from app.knowledge import kb
from app.models import KnowledgeDoc, Setting, User
from app.orchestration.registry import sync_agents, write_claude_agent_files
from app.workflows.engine import sync_workflows

settings = get_settings()
DEFAULT_SETTINGS = {
    "timezone": settings.default_timezone,
    "automation_stopped": False,
    "company_name": "AI ENGINEERING OFFICE",
    "default_language": "ar",
    "youtube_publishing_authorised": False,
    "daily_budget_usd": settings.daily_budget_usd,
}


def seed_knowledge(db) -> int:
    n = 0
    for path in sorted((REPO_ROOT / "knowledge-base").rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta, body = {}, text
        if text.startswith("---"):
            _, fm, body = text.split("---", 2)
            meta = yaml.safe_load(fm) or {}
        title = meta.get("title", path.stem)
        source = f"knowledge-base/{path.relative_to(REPO_ROOT / 'knowledge-base')}"
        existing = db.scalar(select(KnowledgeDoc).where(KnowledgeDoc.source == source, KnowledgeDoc.status == "approved"))
        if existing and existing.content == body.strip():
            continue
        kb.ingest(db, title=title, content=body.strip(), category=meta.get("category", "sops"), source=source,
                  confidentiality=meta.get("confidentiality", "internal"), supersedes=existing)
        n += 1
    return n


def init() -> None:
    with session_scope() as db:
        agents = sync_agents(db)
        wfs = sync_workflows(db)
        ensure_rows(db)
        for k, v in DEFAULT_SETTINGS.items():
            if db.get(Setting, k) is None:
                db.add(Setting(key=k, value=v))
        if not db.scalar(select(User).where(User.role == "ceo")):
            pwd = settings.bootstrap_ceo_password or secrets.token_urlsafe(12)
            db.add(User(email=settings.bootstrap_ceo_email, name="CEO", role="ceo", password_hash=hash_password(pwd), locale="ar"))
            print(f"Created CEO account {settings.bootstrap_ceo_email}" +
                  ("" if settings.bootstrap_ceo_password else f" with generated password: {pwd}  (change it after first login)"))
        n = seed_knowledge(db)
        print(f"Synced {len(agents)} agents, {len(wfs)} workflows, {len(ADAPTERS)} integrations; {n} knowledge docs ingested.")
    write_claude_agent_files()


def demo(on: bool) -> None:
    with session_scope() as db:
        for iid in ("gmail", "tender_portals", "linkedin", "facebook", "youtube"):
            a = ADAPTERS[iid]
            row = a.record(db)
            if on and row.status in ("not_configured", "revoked", "error"):
                a.enable_demo(db)
            elif not on and row.status == "demo":
                row.status, row.mode, row.account_label = "not_configured", "live", None
        print("demo adapters", "enabled" if on else "disabled")


def claude_token() -> None:
    """Runs the Claude Code CLI bundled with claude-agent-sdk: `claude setup-token`.

    It opens a browser sign-in for your Claude Pro/Max plan and prints a long-lived token. Put it in .env as
    CLAUDE_CODE_OAUTH_TOKEN=... and restart the worker. Usage then counts against your plan limits (no API bill).
    """
    import os
    import shutil
    from pathlib import Path

    import claude_agent_sdk

    bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
    exe = str(bundled) if bundled.exists() else shutil.which("claude")
    if not exe:
        print("Claude Code CLI not found. Install it from https://claude.com/claude-code and run: claude setup-token")
        sys.exit(1)
    os.execv(exe, [exe, "setup-token"])


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "help"
    if cmd == "init":
        init()
    elif cmd == "gen-agents":
        for p in write_claude_agent_files():
            print(p.relative_to(REPO_ROOT))
    elif cmd == "create-user":
        email, name, role = argv[1:4]
        pwd = secrets.token_urlsafe(12)
        with session_scope() as db:
            db.add(User(email=email, name=name, role=role, password_hash=hash_password(pwd)))
        print(f"User {email} created with password {pwd}")
    elif cmd == "run-workflow":
        from app.workflows.engine import run_workflow

        with session_scope() as db:
            run = run_workflow(db, argv[1], trigger="manual")
            print(run.status, run.output.get("markdown") or run.output)
    elif cmd == "demo":
        demo(argv[1] == "on")
    elif cmd == "claude-token":
        claude_token()
    elif cmd == "engine-status":
        from app.orchestration.engine import engine_auth_mode, get_engine

        e = get_engine()
        print(f"engine={e.name} available={e.available} auth={engine_auth_mode()}")
        if not e.available:
            print(getattr(e, "reason", ""))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
