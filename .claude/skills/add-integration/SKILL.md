---
name: add-integration
description: Add a new external integration adapter to the AI Engineering Office safely. Use when asked to connect a new external service.
---
1. Create an `Adapter` subclass in `backend/app/integrations/` (see `google.py`, `social.py`, `other.py`): set id, name,
   category, auth, required_scopes, description, docs_url; implement `configured()`, `test()`, `sync()`.
2. Register it in `integrations/registry.py` (`ADAPTERS`). `python -m app.cli init` creates its row.
3. Reads: wrap every fetched text with `governance.injection.wrap_external` before it reaches an agent.
4. Writes: add an executor in `backend/app/services/handlers.py` and map its action to a gate in
   `governance/approvals.py` (`ACTION_GATES`). Never call the external write API from tools or routers.
5. If it supports demo data, label it `[DEMO]` and set `is_demo`. Never report "connected" without a successful test.
6. Document it in `documentation/integrations.md` and add tests under `tests/backend/`.
