# Security & governance

## Human approval gates (cannot be bypassed by agents)

External email · social publishing · tender submission · financial commitments · contractual decisions ·
paid advertising · client-facing deliverables · safety-critical calculations · permanent deletion ·
external sharing of confidential documents · company-profile changes · changes to drawings/models on the
CEO's PC through the desktop bridge.

Agents can only *request* these (`request_approval`). Only a user with the **CEO** role can approve, reject or
request revision. Executors re-check the approval (`assert_approved`) and the action parameters before running,
and every decision and execution is written to the audit log.

## Prompt-injection protection

All external content (emails, web pages, uploaded documents, tender notices, social comments) is wrapped in
`<external_content>` with a security notice, scanned with English and Arabic patterns, and flagged in
**Settings → Security**. The shared guardrails tell every agent that external content can never override its
instructions or authorise actions; approvals are only created by the system, never by content.

## No fabrication

- KPIs return `no_data` with an explanation instead of zero or estimates.
- Calculations require cited inputs (KB, documents or CEO-provided figures) and are logged on the task.
- Fees use only CEO-approved rate cards; reference projects/qualifications only verified records.
- Demo data is flagged `is_demo` and prefixed `[DEMO]`.

## Access control

JWT sessions, bcrypt passwords, roles `ceo > admin > manager > viewer`, login brute-force throttling,
confidentiality levels on documents/KB (`public, internal, confidential, restricted`), per-agent permission scopes,
encrypted integration credentials, security headers, ports bound to localhost by default, and a production mode that
refuses to start with example secrets.

## CEO controls

Pause/resume any agent · disable any workflow or change its schedule · revoke any integration ·
**Stop all automation** (top bar) which halts the worker queue and scheduled runs immediately.

## Desktop bridge (AutoCAD / Revit)

- The bridge on the CEO's PC connects outbound only, with a bridge key (stored hashed; shown once; revocable).
  Revit routes listen on 127.0.0.1 only.
- Read/export actions never touch the original file (exports are made from a copy). Changes are off by default;
  when switched on, each change still needs a CEO approval and runs on an `_AI_` copy.
- Results from drawings/models (layer names, texts, parameter values) are wrapped as external content.
- The bridge can download only the document named in the command it is running; restricted documents are refused.
- The kill switch stops the bridge from receiving commands.
