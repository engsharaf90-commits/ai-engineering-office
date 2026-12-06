# Setup & operations

## 1. Configure

```bash
cp .env.example .env
python -c "import secrets;print(secrets.token_urlsafe(48))"   # → SECRET_KEY
```
Set `BOOTSTRAP_CEO_PASSWORD` (or leave empty to get a generated one printed once in the API log).

## 2. Run with Docker (recommended)

```bash
docker compose up -d --build
docker compose logs -f api        # first start: migrations, agents, workflows, knowledge base seed
```
Dashboard http://localhost:3000 · API docs http://localhost:8000/api/docs.

## 3. Connect the AI engine — free

The agents run on the Claude Agent SDK. The free way is to sign in with your Claude plan (Pro or Max);
usage then counts against the plan's limits instead of an API bill.

```bash
docker compose run --rm worker python -m app.cli claude-token
```
Open the link it prints, sign in, copy the token into `.env` as `CLAUDE_CODE_OAUTH_TOKEN=...`, then
`docker compose up -d`. Check with `docker compose exec worker python -m app.cli engine-status`.
(Without Docker: `cd backend && python -m app.cli claude-token`.)

Paid alternative: set `ANTHROPIC_API_KEY` instead (the daily and per-run budgets then apply in dollars).

## 4. First steps in the dashboard

1. **Settings → My account**: change the CEO password. **Settings → Users**: add team members (admin/manager/viewer).
2. **Company Profile**: add verified sections and reference projects (agents never invent these).
3. **Tenders → Approved rate card**: add your hourly rates (fees are never computed without them).
4. **Knowledge Base**: upload the codes, standards, SOPs and project documents you are licensed to use.
5. **Integrations**: connect Gmail/Drive/Calendar/YouTube (Google OAuth), LinkedIn/Facebook (tokens), tender
   RSS feeds; or keep the clearly-labelled demo data while you explore.
6. **Command Center**: give instructions in Arabic or English.

## Operations

| Task | Command |
|---|---|
| Logs | `docker compose logs -f api worker` |
| Stop everything | `docker compose down` (data kept in volumes `pgdata`, `storage`) |
| Backup database | `docker compose exec db pg_dump -U aioffice aioffice > backup.sql` |
| Run a workflow now | `docker compose exec worker python -m app.cli run-workflow daily_morning_briefing` |
| Demo data on/off | `docker compose exec api python -m app.cli demo off` |
| Regenerate agent files after editing YAML | `cd backend && python -m app.cli gen-agents && python -m app.cli init` |
| Tests (local) | `pytest` (needs PostgreSQL+pgvector with DB `aioffice_test`) |

## Exposing beyond your computer

Set `ENVIRONMENT=production` (the API refuses to start with example secrets), put a TLS reverse proxy in front of
port 3000, set `CORS_ORIGINS` and `GOOGLE_REDIRECT_URI` to your domain, and change `POSTGRES_PASSWORD`.
