# Architecture

```
 Browser (CEO / team)                                   External services (only after CEO approval
  Next.js dashboard  ──/api (rewrite)──►  FastAPI  ◄──►   for any write): Gmail, Drive, Calendar,
  Arabic RTL / English, SSE live events     │              YouTube, LinkedIn, Facebook, tender feeds,
                                            │              Autodesk APS, web research
                     ┌──────────────────────┼─────────────────────────┐
                     │                      │                         │
               PostgreSQL 16           Redis 7                 Worker process
               + pgvector         (event bus + rate          (python -m app.worker)
   tasks, agents, approvals,       limiting)                 ├─ queue loop: claims tasks
   audit, KB chunks (vectors),                               │  (FOR UPDATE SKIP LOCKED) and
   documents, CRM, tenders…                                  │  runs agents via Claude Agent SDK
                                                             └─ APScheduler (persistent job store,
                                                                office timezone) → workflows/*.yaml
```

## Task lifecycle

`NEW → ASSIGNED → IN_PROGRESS → INTERNAL_REVIEW → (REVISION ↺) → CEO_APPROVAL → COMPLETED`,
plus `BLOCKED`, `OVERDUE`, `REJECTED`, `CANCELLED`. Allowed transitions live in
`backend/app/orchestration/tasks.py` (`TRANSITIONS`); every change writes a `TaskEvent` and publishes a live event.

1. **Command Center** (`orchestration/command.py`) routes a CEO instruction (Arabic or English): direct to a named
   agent, a data answer (overdue tasks, pending approvals), the morning briefing, or — by default — to the
   **Project Manager**, who decomposes and delegates.
2. **Worker** claims runnable tasks and calls `runner.run_task`: builds the prompt (role + guardrails + task +
   memory + knowledge-base prefetch), runs the Claude Agent SDK with the agent's office tools only
   (`orchestration/tools.py`, exposed as an in-process MCP server), records tokens/cost in `AgentRun`.
3. Agents work through tools: delegate, message colleagues, search the KB, calculate (with cited inputs),
   generate documents, register CRM leads/tenders, draft emails/content, and `submit_deliverable`.
4. **Internal review**: the reviewer (by default the agent's manager) runs in review mode and approves, requests a
   revision (max 3, then BLOCKED for the CEO) or rejects.
5. **CEO gates** (`governance/approvals.py`): anything with an external effect becomes an `Approval`. Only the CEO
   can decide; on approval the matching executor in `services/handlers.py` runs (`assert_approved`).
6. When all subtasks finish, the parent is woken to consolidate and report back to the Command Center thread.

## Workflows

`workflows/*.yaml` define **scheduled routines** (morning briefing, end-of-day report, maintenance) and
**pipelines** (engineering, tender, marketing, business development) whose stages become chained tasks with
dependencies and approval gates. The CEO can enable/disable, change the cron, or run them from **Automation**.

## Knowledge base

Documents are chunked and embedded (offline feature-hashing by default, 384-dim, optional Voyage), stored in
pgvector, and searched with hybrid scoring. Every KB document is versioned (`supersedes`), carries a category,
confidentiality and optional project, and agents only retrieve what their permissions allow. Answers cite
`[KB-id: title vN]`.

## Guards on every agent run

Automation kill-switch, agent paused flag, daily budget (API-key mode), per-run budget and turn caps, Redis rate
limit, concurrency semaphore, retries with backoff then BLOCKED, stale-claim recovery, and the worker holds the
queue entirely when no AI engine is signed in.
