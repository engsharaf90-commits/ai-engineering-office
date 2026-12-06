---
name: run-office
description: Start, check or troubleshoot the AI Engineering Office locally (API, worker, dashboard, AI engine sign-in).
---
- Docker: `docker compose up -d --build`; logs `docker compose logs -f api worker`; dashboard http://localhost:3000.
- Without Docker: PostgreSQL+pgvector and Redis running, then `cd backend && alembic upgrade head && python -m app.cli init`,
  `uvicorn app.main:app --reload`, `python -m app.worker`, and `cd frontend && npm run dev`.
- AI engine: `python -m app.cli engine-status`. Free sign-in: `python -m app.cli claude-token` → put the token in `.env`
  as `CLAUDE_CODE_OAUTH_TOKEN` → restart the worker. Tasks wait in the queue while the engine is unavailable.
- Health: `GET /api/system/health`. Tests: `pytest` from the repo root (DB `aioffice_test`).
