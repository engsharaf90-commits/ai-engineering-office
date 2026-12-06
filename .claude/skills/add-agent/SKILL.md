---
name: add-agent
description: Add or change an AI employee of the AI Engineering Office (prompt, tools, permissions, KPIs). Use when asked to create a new agent role or modify an existing one.
---
1. Edit or create `agents/<id>.yaml` (copy an existing agent of the same department). Required keys: id, code, name,
   name_ar, position, position_ar, department, reports_to, model_tier, description, responsibilities, tools,
   permissions {kb_categories, max_confidentiality, can_delegate_to, integrations}, kpis, deliverables, system_prompt.
2. Only grant tools that exist in `backend/app/orchestration/tools.py` (`TOOLS`). New tool → add it there with `@tool`
   first. Never add a tool that performs an external side effect; those go through `request_approval` + an executor.
3. If the agent should receive delegated work, add its id to the manager's `permissions.can_delegate_to`.
4. Regenerate and sync: `cd backend && python -m app.cli gen-agents && python -m app.cli init`.
5. Run `pytest` (a test fails if `.claude/agents/*.md` are stale) and update `documentation/agents.md`.
