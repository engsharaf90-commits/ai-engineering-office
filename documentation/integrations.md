# Integrations

The Integrations page shows the real state of every connector: **connected**, **demo** (clearly labelled sample
data), **not configured**, **error** or **revoked**. The system never pretends to be connected. Credentials are
stored encrypted (Fernet). The CEO can test, sync, revoke, enable or disable each one, and every call is logged.

| Integration | Auth | Reads | Writes (only after CEO approval) | Cost |
|---|---|---|---|---|
| Gmail | Google OAuth | authorised mailbox → triage, leads, tenders | send approved drafts | free |
| Google Drive | Google OAuth | files for the KB | external sharing | free |
| Google Calendar | Google OAuth | meetings for briefings | — | free |
| YouTube | Google OAuth | channel analytics | publish (also needs the "allow YouTube uploads" setting) | free |
| LinkedIn | access token + organization URN | page analytics | publish approved posts | free |
| Facebook | Page access token + page id | engagement | publish approved posts | free |
| Tender platforms | official RSS/Atom feeds you configure | new notices → registered as *identified* | — (submission is manual after approval) | free |
| Autodesk APS | client credentials | Revit/DWG model metadata, clashes | — | **paid, off by default** |
| Office files / PDF | local | DOCX, XLSX, PPTX, PDF text | generated documents | free |
| Web research | none | public pages (wrapped as untrusted content) | — | free |

## Google (Gmail, Drive, Calendar, YouTube)

1. In Google Cloud Console create a project → enable Gmail, Drive, Calendar and YouTube Data APIs.
2. OAuth consent screen (internal or testing) → OAuth client "Web application" with redirect URI
   `http://localhost:3000/api/integrations/google/callback`.
3. Put `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `.env`, restart, then **Integrations → Connect**.

## LinkedIn / Facebook

Create the app on the platform's developer portal, generate a token with posting/analytics scopes for your
company page, then **Integrations → Connect** and paste the token (and the organization URN / page id).

## Tender feeds

Only official public RSS/Atom feeds are read (no scraping of portals that prohibit it, no logins).
**Integrations → Public tender platforms → Feeds**, one URL per line.

## Adding an adapter

Subclass `Adapter` in `backend/app/integrations/`, register it in `registry.py`, keep every write behind an
approval executor in `services/handlers.py`, and wrap all fetched content with `governance.injection.wrap_external`.
