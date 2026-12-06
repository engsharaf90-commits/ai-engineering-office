# Integrations

Adapter code lives in `backend/app/integrations/` (one class per service, registered in `registry.py`).
Setup instructions for each service, costs and safety rules: [../documentation/integrations.md](../documentation/integrations.md).

Rules: reads are wrapped as untrusted external content; writes only happen through CEO-approved executors in
`backend/app/services/handlers.py`; demo data is always labelled `[DEMO]`; credentials are stored encrypted.
