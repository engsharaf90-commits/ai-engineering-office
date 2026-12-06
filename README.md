# AI ENGINEERING OFFICE — المكتب الهندسي الذكي

A multi-agent engineering consultancy platform. **AI employees prepare — the human CEO approves.**
19 AI employees (technical office, marketing, business development, tenders, project management) work from a
persistent task queue, cite an internal knowledge base, and hand every external action (email, publishing,
tender submission, payments, contracts, client deliverables, safety-critical results, deletions, external
sharing) to the CEO's Approval Center.

> **العربية:** منصة لمكتب استشارات هندسية يعمل فيه 19 موظفاً ذكياً. الموظفون يجهّزون العمل، والرئيس التنفيذي
> وحده يعتمد أي إجراء خارجي. دليل التشغيل المبسّط بالعربية: [documentation/setup-ar.md](documentation/setup-ar.md)

## What's inside

| Area | Where |
|---|---|
| 19 AI employees (prompt, tools, permissions, KPIs) | `agents/*.yaml` (source of truth) → generated `.claude/agents/*.md` |
| Orchestration: task lifecycle, queue, runner, reviews, delegation | `backend/app/orchestration/` |
| Approval gates, prompt-injection guard | `backend/app/governance/` |
| Knowledge base (RAG, versioning, citations, permissions) | `backend/app/knowledge/`, seed docs in `knowledge-base/` |
| Integrations (Gmail, Drive, Calendar, YouTube, LinkedIn, Facebook, tender feeds, Autodesk APS, Office/PDF, web) | `backend/app/integrations/` — see [documentation/integrations.md](documentation/integrations.md) |
| Scheduled routines & pipelines | `workflows/*.yaml`, engine in `backend/app/workflows/` |
| Document templates (DOCX/XLSX/PPTX/PDF, Arabic RTL) | `templates/*.yaml`, `backend/app/reports/` |
| Executive dashboard (21 screens, Arabic RTL / English, dark/light) | `frontend/` (Next.js + TypeScript + Tailwind) |
| Tests | `tests/` (pytest; PostgreSQL + pgvector) |
| Progress | [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) |

## Quick start (Docker — free)

```bash
cp .env.example .env            # set SECRET_KEY and BOOTSTRAP_CEO_PASSWORD
docker compose up -d --build
# Free AI: sign in with your Claude plan (no API bill; usage counts against your plan limits)
docker compose run --rm worker python -m app.cli claude-token
#   → paste the printed token into .env as CLAUDE_CODE_OAUTH_TOKEN, then:
docker compose up -d
```

Open **http://localhost:3000** and sign in as `ceo@office.local` with your `BOOTSTRAP_CEO_PASSWORD`
(if left empty, a generated password is printed once in `docker compose logs api`).
API docs: http://localhost:8000/api/docs. All ports bind to `127.0.0.1` only.

Without an AI sign-in the whole office still works (tasks, approvals, CRM, documents, reports, workflows); AI tasks
simply wait in the queue and the dashboard shows a clear "AI engine is not connected" banner.

## Quick start (without Docker)

Requirements: Python 3.12+, Node 20+, PostgreSQL 16 with pgvector, Redis 7.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
cp .env.example .env
cd backend && alembic upgrade head && python -m app.cli init
uvicorn app.main:app --reload          # API on :8000
python -m app.worker                   # in another terminal: queue worker + scheduler
cd ../frontend && npm install && npm run dev   # dashboard on :3000
```

## Costs

Everything is free by default: local run, Claude **plan** sign-in for AI, offline embeddings, Google/LinkedIn/Facebook
APIs (free tiers). Paid options are off unless you turn them on: Anthropic API key (pay-per-use), Voyage embeddings,
Autodesk APS, and paid ad campaigns (which also always need CEO approval).

## Safety rules built into the code

- External side effects only run in `backend/app/services/handlers.py` executors, after CEO approval.
- KPIs are never fabricated: a missing source shows **"No data"**, never zero. Demo data is labelled **[DEMO]**.
- External content (emails, web pages, documents, tender notices) is wrapped as untrusted data and scanned for prompt
  injection; it can never override instructions or authorise actions.
- Engineering calculations require cited inputs; fees only use the CEO-approved rate card; reference projects and
  qualifications only come from verified records.
- CEO controls: pause any agent, disable any workflow, revoke any integration, **Stop all automation** (top bar).

## Documentation

- [Architecture](documentation/architecture.md)
- [Setup & operations](documentation/setup.md) · [دليل التشغيل بالعربية](documentation/setup-ar.md)
- [AI employees](documentation/agents.md)
- [Integrations](documentation/integrations.md)
- [Security & governance](documentation/security.md)
