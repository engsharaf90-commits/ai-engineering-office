# AI ENGINEERING OFFICE — guide for Claude Code

Multi-agent engineering consultancy platform. The human CEO has final authority; AI employees prepare, the CEO approves.

## Layout
- `agents/*.yaml` — **source of truth** for the 19 AI employees (prompt, tools, permissions, KPIs). `agents/_shared/guardrails.md` is appended to every prompt.
- `.claude/agents/*.md` — GENERATED from the YAML (`cd backend && python -m app.cli gen-agents`). Never edit by hand; a test fails if stale.
- `backend/app/` — FastAPI + SQLAlchemy. Key modules: `orchestration/` (tasks state machine, queue, runner, Claude Agent SDK engine, office tools, command center), `governance/` (approval gates, prompt-injection guard), `knowledge/` (RAG, pgvector), `integrations/` (adapters; demo adapters are labelled), `workflows/engine.py`, `services/` (metrics, documents, approval executors), `reports/generator.py`.
- `workflows/*.yaml` — scheduled routines and pipelines. `templates/*.yaml` — document templates. `knowledge-base/` — seed KB docs.
- `frontend/` — Next.js + TypeScript + Tailwind executive dashboard (Arabic RTL / English).
- `tests/` — pytest suite (needs PostgreSQL with pgvector; DB `aioffice_test`).

## Rules when changing code
- Never add code paths that perform external side effects (send, publish, submit, pay, delete, share) outside `app/services/handlers.py` executors, which only run after CEO approval (`assert_approved`).
- Never fabricate metrics: return `kpi(None, ...)` ("no data") when a source is missing. Demo data must be flagged `is_demo` and prefixed `[DEMO]`.
- External content reaching an agent must go through `governance.injection.wrap_external`.
- New agent tool: add to `orchestration/tools.py` with `@tool`, then grant it in the agent YAML `tools:` list.
- Schema change: edit `models/entities.py`, then `cd backend && alembic revision --autogenerate -m "..." && alembic upgrade head`.

## Commands
- Tests: `pytest` (from repo root)
- API: `cd backend && uvicorn app.main:app --reload`
- Worker + scheduler: `cd backend && python -m app.worker`
- Bootstrap: `cd backend && alembic upgrade head && python -m app.cli init`
- Frontend: `cd frontend && npm run dev`

Progress and remaining work: see `IMPLEMENTATION_STATUS.md`.
