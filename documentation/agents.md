# AI employees

The source of truth for every employee is `agents/<id>.yaml` (system prompt, tools, permissions, KPIs,
deliverables). `agents/_shared/guardrails.md` is appended to every prompt. After editing a YAML file run
`cd backend && python -m app.cli gen-agents` (regenerates `.claude/agents/*.md`; a test fails if they are stale)
and `python -m app.cli init` (syncs the database; agent status such as *paused* is preserved).

| Code | ID | Name | Position | Department | Reports to | Model tier | Tools |
|---|---|---|---|---|---|---|---|
| AGENT-01 | technical-office-manager | Eng. Omar Al-Rashid | Technical Office Manager | technical | project-manager | high | 17 |
| AGENT-02.1 | architectural-engineer | Eng. Sara Khoury | Senior Architectural Engineer | technical | technical-office-manager | balanced | 13 |
| AGENT-02.2 | structural-engineer | Eng. Tariq Nasser | Structural Engineer | technical | technical-office-manager | high | 13 |
| AGENT-02.3 | mechanical-engineer | Eng. Hadi Saleh | Mechanical Engineer | technical | technical-office-manager | balanced | 13 |
| AGENT-02.4 | electrical-engineer | Eng. Rania Fawzi | Electrical Engineer | technical | technical-office-manager | high | 13 |
| AGENT-02.5 | plumbing-fire-engineer | Eng. Yousef Karim | Plumbing & Firefighting Engineer | technical | technical-office-manager | high | 13 |
| AGENT-02.6 | bim-coordinator | Eng. Nadia Aziz | BIM Coordinator | technical | technical-office-manager | balanced | 13 |
| AGENT-02.7 | quantity-surveyor | Eng. Faisal Hamdan | Quantity Surveyor | technical | technical-office-manager | balanced | 13 |
| AGENT-02.8 | specifications-engineer | Eng. Mona Ibrahim | Specifications Engineer | technical | technical-office-manager | balanced | 13 |
| AGENT-02.9 | qaqc-engineer | Eng. Bilal Mustafa | QA/QC Engineer | technical | technical-office-manager | high | 14 |
| AGENT-02.10 | document-controller | Huda Rahman | Document Controller | technical | technical-office-manager | balanced | 13 |
| AGENT-03 | marketing-manager | Dina Mourad | Marketing Manager | marketing | project-manager | high | 20 |
| AGENT-04 | linkedin-marketing-engineer | Karim Aziz | LinkedIn Marketing Engineer | marketing | marketing-manager | balanced | 18 |
| AGENT-05 | facebook-marketing-engineer | Mariam Saeed | Facebook Marketing Engineer | marketing | marketing-manager | balanced | 18 |
| AGENT-06 | gmail-marketing-engineer | Ahmed Fathi | Gmail Marketing Engineer | business_development | marketing-manager | balanced | 21 |
| AGENT-07 | company-profile-engineer | Noor Al-Hassan | Company Profile Development Engineer | business_development | marketing-manager | balanced | 16 |
| AGENT-08 | tender-engineer | Eng. Samir Qasim | Tender & Proposal Engineer | business_development | project-manager | high | 21 |
| AGENT-09 | youtube-marketing-engineer | Ziad Hamdi | YouTube Marketing Engineer | marketing | marketing-manager | balanced | 18 |
| AGENT-10 | project-manager | Layla Haddad | Project Manager | project_management | CEO | high | 18 |

## Reporting lines

- CEO (human) → **Project Manager** (central coordinator: receives instructions, decomposes, delegates, consolidates).
- Project Manager → **Technical Office Manager** → 10 discipline engineers (all technical work is reviewed by the TOM).
- Project Manager → **Marketing Manager** → LinkedIn, Facebook, YouTube, Gmail Marketing and Company Profile engineers.
- Project Manager → **Tender & Proposal Engineer**.

## Model tiers

| Tier | Default model | Used for |
|---|---|---|
| high | `claude-opus-5-5` | complex engineering, management, reviews |
| balanced | `claude-sonnet-5-5` | standard professional work |
| low | `claude-haiku-5-5` | classification, summaries, routine operations |

The CEO can override the model per agent (API `PATCH /api/agents/{id}`).

## Permissions

Each agent has `permissions.kb_categories`, `max_confidentiality`, `can_delegate_to` and `integrations`.
Tools check these on every call; an agent cannot read knowledge or documents above its clearance, cannot delegate
outside its list and cannot touch integrations it was not granted.
