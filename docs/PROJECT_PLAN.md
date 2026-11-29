# Storey: Project Plan

*Your data, beautifully told. Just ask.*

Version 1.3, 29 Nov 2026 (1.1: Valkey and asyncpg, ADR 0009; 1.2: licence policy scope, ADR 0011; 1.3: PII detection approach, ADR 0014). Owner: Rami. Domain: storey.ae

This is the source of truth for what we are building and why. Architecture decisions live in `docs/adr/`. When a decision here changes, update this file and add an ADR.

---

## 1. Vision

Storey lets people who don't write code turn their data into polished, website-quality dashboards and publish them to invited viewers or the public. Every published dashboard comes with a chat assistant that answers questions about that dashboard's data, and only from what the owner chose to expose.

## 2. Goals

- A non-technical user can go from an Excel file to a published, good-looking dashboard in under 30 minutes without help.
- Every number on the canvas and in the chat comes from one certified definition, so the two never disagree.
- Viewers can ask questions in plain English and get correct, explained answers, or a clear "I can't answer that".
- Privacy, compliance, data sovereignty and Responsible AI are designed in from the start, not added later.
- One codebase runs as hosted SaaS (UAE region) and, later, as a private deployment on customer infrastructure.

## 3. Non-goals for the MVP

- Live database connectors (files only for now)
- Languages other than English
- Building private or air-gapped deployment (we design for it but don't ship it yet)
- Mobile apps
- Real-time streaming data
- A general-purpose chatbot. The assistant answers data questions only.

## 4. First vertical

Real estate: developers, brokerages, property consultancies and market research firms. Typical dashboards are market reports, project sales performance, investor updates and portfolio views. Sample datasets, templates and demos all use real estate data. The architecture stays industry-agnostic.

## 5. Users and roles

| Role | What they do |
|---|---|
| Owner | Owns the workspace, manages members, billing, LLM providers and policies |
| Editor | Uploads data, defines metrics, builds and publishes dashboards |
| Steward | Reviews and verifies chat answers and metric definitions |
| Viewer | An invited person who views a published dashboard and can chat with it |
| Public | An anonymous visitor to a publicly published dashboard |

One person can hold several roles. In a solo workspace the Owner does everything.

## 6. Principles (non-negotiable, in priority order)

1. Privacy, compliance, sovereignty and Responsible AI come before features.
2. The semantic layer is the single source of truth. The canvas, the formula engine and the agent all compile through it. Nothing writes raw SQL around it.
3. The LLM never sees row-level data by default. It sees schema, metadata and aggregated results.
4. Public and viewer chat can only reach the published extract, never the raw data.
5. Architected to scale, built to scale only when a customer needs it.
6. Small, tested, reviewable steps. No feature is done without tests.
7. Permissive licences only (MIT, Apache 2.0, BSD) in anything we distribute. Build-only and test-only tools are out of scope; reviewed exceptions are listed in ADR 0011 and enforced in CI.

---

## 7. Functional requirements

Each requirement has an ID so tests, issues and commits can reference it.

### 7.1 Workspaces, auth and access

- **AUTH-1** Users sign in through OIDC (Keycloak). Email and password plus Google sign-in for the MVP. Enterprise SSO comes later through the same path.
- **AUTH-2** All data belongs to a workspace. No query, file or API call can cross workspaces.
- **AUTH-3** Role-based access as defined in section 5, enforced in the API layer, not only in the UI.
- **AUTH-4** Every chat and query runs with the identity of the person asking. There are no shared service accounts for user-facing queries.
- **AUTH-5** Every sensitive action is written to an append-only audit log: login, upload, publish, permission change, provider change, export, and every chat question and answer.

### 7.2 Data ingestion

- **ING-1** Upload CSV, TSV, Excel (.xlsx) and Parquet. JSON comes later.
- **ING-2** Files are converted to Parquet and stored as immutable snapshots, each with a timestamp, a SHA-256 hash of the source file, and a row count.
- **ING-3** Schema inference proposes column names, types, header row, and sheet or table boundaries for Excel. The user confirms or corrects them before the dataset becomes available.
- **ING-4** Excel edge cases handled: merged header rows, several tables on one sheet, dates stored as numbers, totals rows, mixed-type columns, empty rows and columns.
- **ING-5** Every column is classified on upload: `public`, `internal`, `confidential` or `restricted`, plus PII type where detected (name, email, phone, national ID, address and so on). The user can override the classification.
- **ING-6** Re-uploading creates a new snapshot. Dashboards point to the latest snapshot by default, and the owner can pin one.
- **ING-7** Size limits for the MVP: 200 MB per file, configurable per workspace.
- **ING-8** Uploaded files are virus-scanned and parsed in an isolated worker, never in the API process.

### 7.3 Semantic layer

- **SEM-1** A semantic model per workspace contains datasets, dimensions, measures, calculated fields and relationships (joins).
- **SEM-2** Measures have a name, description, aggregation, format (number, currency, percent), and an optional default time dimension.
- **SEM-3** Relationships are declared explicitly with keys and cardinality. The compiler refuses joins that would fan out measures.
- **SEM-4** The semantic layer compiles queries to SQL through SQLGlot. DuckDB is the default dialect, and the design allows other engines later.
- **SEM-5** Every metric definition is versioned. Changing a measure shows which dashboards and verified questions it affects.
- **SEM-6** Certified status: a measure can be Draft or Certified. Only a Steward or Owner can certify.

### 7.4 Formula language

- **FRM-1** Excel-like syntax: `=[Net Revenue] / [Units Sold]`, `=IF([Status]="Sold", [Price], 0)`.
- **FRM-2** Two kinds of formula, decided by the compiler:
  - **Calculated column** (row level): no aggregate functions.
  - **Measure** (aggregate): uses aggregate functions. Bare row-level references outside an aggregate are rejected with a clear message.
- **FRM-3** MVP functions:
  - Math: `+ - * /`, `ROUND`, `ABS`, `DIVIDE` (safe divide returning blank on zero), `MIN`, `MAX`
  - Logic: `IF`, `IFS`, `AND`, `OR`, `NOT`, `ISBLANK`
  - Aggregates: `SUM`, `AVERAGE`, `COUNT`, `COUNTDISTINCT`, `MIN`, `MAX`, `MEDIAN`
  - Text: `CONCAT`, `LEFT`, `RIGHT`, `UPPER`, `LOWER`, `TRIM`, `LEN`
  - Date: `YEAR`, `QUARTER`, `MONTH`, `DAY`, `DATEDIFF`, `TODAY`
- **FRM-4** Formulas are parsed with Lark into a syntax tree, type-checked against the semantic model, then compiled to a SQLGlot expression. They never run in the browser and are never evaluated with Python `eval`.
- **FRM-5** The editor shows autocomplete for columns and functions, inline errors in plain English, and a live preview of the first rows or the aggregated value.

### 7.5 Dashboard builder

- **DSH-1** The dashboard is stored as a declarative JSON document (the Dashboard Spec) with a JSON Schema in `packages/dashboard-spec`. TypeScript types are generated from the schema.
- **DSH-2** Canvas: a responsive grid with free-positioned decorative layers (backgrounds, shapes, images). Breakpoints for desktop, tablet and mobile.
- **DSH-3** MVP widgets: KPI tile, line, bar (grouped and stacked), area, pie and donut, scatter, table, pivot table, text and markdown, image, shape, filter control (dropdown, date range).
- **DSH-4** KPI tile: value from a measure, comparison against a previous period or target, sparkline, conditional colour rules, and custom font, colour, border, radius and icon.
- **DSH-5** Theming: workspace themes and dashboard themes covering colour palette, fonts, spacing and backgrounds. Chart colours come from a validated palette that is accessible in light and dark modes.
- **DSH-6** Cross-filtering: clicking a chart element filters the other widgets on the page.
- **DSH-7** Undo and redo, autosave, and version history with restore.
- **DSH-8** Charts render with Apache ECharts. Each widget's data comes from a semantic query, never from raw SQL.
- **DSH-9** Multiple pages per dashboard, with navigation.

### 7.6 Publishing and sharing

- **PUB-1** Publishing creates a Publication. A Publication has a frozen, pre-aggregated extract containing only what the dashboard's widgets need, plus the measures and dimensions the owner explicitly allows the chat to use.
- **PUB-2** Visibility: `private` (workspace only), `invited` (named viewers by email), or `public` (anyone with the link).
- **PUB-3** A privacy check must pass before publishing:
  - Columns classified `restricted`, or carrying PII, cannot appear in the extract unless masked or aggregated away.
  - Any aggregate based on fewer than k rows (default k = 5, configurable upward only) is suppressed.
  - Row-level table widgets are blocked for public dashboards unless the owner explicitly confirms after seeing a preview of exactly what will be exposed.
- **PUB-4** Public dashboards are served from a lightweight viewer bundle with a CDN cache. Viewer traffic never touches the raw data or the builder API.
- **PUB-5** Refresh: published extracts refresh on republish, or on a schedule the owner sets.
- **PUB-6** Unpublishing removes the extract and invalidates the cache.
- **PUB-7** Optional embedding through an iframe with an allowed-domains list.

### 7.7 Chat assistant

- **CHT-1** The chat is available in the builder (Editor scope: full semantic model, row-level access only if the dataset allows it) and on published dashboards (Viewer and Public scope: the published extract only).
- **CHT-2** A scope check runs before the agent. Off-topic requests get a polite refusal without calling the main model.
- **CHT-3** The agent is our own small tool-calling loop, with no heavy framework. Its tools are fixed:
  - `describe_model`: lists the available measures, dimensions and their descriptions for the current scope
  - `query_metric`: runs a semantic query (measures, dimensions, filters, time grain, sort, limit) and returns aggregated results
  - `search_verified_examples`: retrieves similar verified questions and their certified query templates
  - `compute_formula`: previews a formula the user describes, without saving it
  - `render_chart`: returns a chart spec the UI can display inline
- **CHT-4** Every answer shows its provenance: the measures, filters and time range used, and a badge saying Verified (matched a certified template) or Exploratory.
- **CHT-5** The agent refuses or flags:
  - questions about identifiable individuals
  - results that would fall under the small-group threshold
  - causal "why" claims the data can't support (it can describe correlations and must say so)
  - anything outside its scope
- **CHT-6** Viewers and the public can see but never change the semantic model. Public chat has rate limits per IP and per session, and a per-dashboard monthly token budget set by the owner. When the budget runs out, chat is disabled gracefully.
- **CHT-7** Data inside cells is treated as untrusted text. It's never placed into prompts as instructions, and tool outputs are clearly delimited.

### 7.8 Verified questions

- **VER-1** After a chat answer, the Editor or Steward can mark it Correct, Incorrect or Needs work.
- **VER-2** Verification shows the logic in plain English (for example "sum of Net Sale Price for status Sold, Q1 2026, grouped by community"), not SQL.
- **VER-3** A verified answer is saved as a parameterised query template, linked to the measures it uses.
- **VER-4** Verified templates serve as retrieved examples for the agent and as a golden test set.
- **VER-5** When a measure changes, or the workspace switches LLM provider or model, the golden set is replayed and the results are shown before the change goes live.

### 7.9 LLM providers and gateway

- **LLM-1** All model calls go through a self-hosted LiteLLM proxy (OpenAI-compatible API).
- **LLM-2** Supported providers: OpenAI, Anthropic, Google, OpenRouter, and local models through Ollama or vLLM. Azure OpenAI is added because UAE enterprises use it.
- **LLM-3** Workspaces can bring their own API keys. Keys are encrypted at rest with envelope encryption and never returned to the browser after saving.
- **LLM-4** Routing by data classification:
  - `public` and `internal`: any provider the workspace has approved
  - `confidential`: only providers marked zero-data-retention, or local models
  - `restricted`: local or on-prem models only
- **LLM-5** Prompt and response logs are stored redacted, in-region, encrypted, with a default retention of 30 days that is configurable per workspace.
- **LLM-6** Every call records the provider, model, token counts, cost, latency and workspace, for usage dashboards and billing.

---

## 8. Non-functional requirements

### 8.1 Security

- Target OWASP ASVS Level 2 for the web app and API.
- DuckDB query sessions run with external access disabled, read-only, with memory and time limits per query.
- Only SELECT statements can reach the engine, and they are generated by the semantic compiler, not by users or the LLM.
- Secrets come from environment variables or a secret store. They are never committed. A secret scanner runs in pre-commit and CI.
- Dependency and container scanning in CI (for example pip-audit, npm audit, Trivy).
- TLS everywhere. HSTS, a strict Content Security Policy, and secure cookies.
- A threat model in `docs/threat-model.md`, kept up to date per milestone (STRIDE plus the LLM-specific risks in the OWASP Top 10 for LLM applications).

### 8.2 Privacy and compliance

- Map controls to UAE PDPL (Federal Decree-Law 45 of 2021), plus ADGM and DIFC data protection where relevant.
- Design for ISO 27001 and ISO 42001 readiness and the NIST AI RMF. Add GDPR mapping before selling to EU customers.
- Data residency: SaaS data and logs stay in a UAE cloud region.
- Data subject rights: a workspace can be exported in full and deleted in full. Deletion removes snapshots, extracts, logs and backups within a stated window.
- No customer data is used to train any model. This is stated in the terms and enforced through provider settings.

### 8.3 Responsible AI

- Transparency: every AI answer shows provenance and a verified or exploratory status.
- Human oversight: verification by a Steward, and the ability to disable chat per dashboard.
- Fairness and harm checks: no inferences about individuals, small-group suppression, and no causal claims without support.
- Evaluation: the golden set plus adversarial test prompts (injection, exfiltration, re-identification) run in CI.
- An AI usage notice on every chat panel.

### 8.4 Performance targets (initial)

- Dashboard load for a published dashboard: under 2 seconds at the 95th percentile on a normal broadband connection.
- Widget query on data up to 10 million rows: under 1 second at the 95th percentile.
- Chat answer: under 8 seconds at the 95th percentile for one to three tool calls.
- Ingestion: a 50 MB CSV becomes ready to use in under 60 seconds.

### 8.5 Quality and accessibility

- WCAG 2.2 AA for the viewer and the builder's core flows.
- Backend test coverage of at least 80% on the semantic, formula and agent packages.
- End-to-end tests for each milestone's core flow.

---

## 9. Architecture

### 9.1 Components

```
Browser (Builder SPA, Viewer bundle)
        |
        v
API (FastAPI) ----> PostgreSQL (metadata, users, specs, audit)
   |    |
   |    +--> Semantic compiler (SQLGlot) --> Query engine (DuckDB on Parquet)
   |    |
   |    +--> Agent loop --> LiteLLM gateway --> Providers / local models
   |
   +--> Valkey (queues, rate limits, cache)
            |
            v
        Worker (Arq): ingestion, classification, extract builds, golden-set replays

Object storage: Parquet snapshots, published extracts, uploads
Keycloak: identity (OIDC)
```

### 9.2 Technology stack

| Area | Choice |
|---|---|
| Frontend | React, TypeScript, Vite, Zustand, dnd-kit, react-grid-layout, Apache ECharts, TanStack Query, Tailwind CSS |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async, asyncpg driver), Alembic |
| Data | DuckDB, Parquet, Polars, PyArrow, SQLGlot |
| Formula | Lark |
| PII detection | Rules with validation for tabular columns (ADR 0014); Microsoft Presidio for free text and chat output (M2) |
| Jobs | Valkey (BSD fork of Redis, see ADR 0009) and Arq |
| Metadata DB | PostgreSQL 16 |
| Identity | Keycloak (OIDC) |
| LLM gateway | LiteLLM proxy (MIT core only) |
| Observability | OpenTelemetry, structured JSON logs |
| Packaging | Docker Compose (dev), Helm (private deployments, later) |
| Tooling | uv (Python), pnpm (JS), ruff, mypy, pytest, ESLint, Prettier, Vitest, Playwright, pre-commit, GitHub Actions |

### 9.3 Repository layout

```
storey/
  AGENTS.md         repository guidance for Codex
  README.md
  docs/
    PROJECT_PLAN.md
    adr/
    threat-model.md
  apps/
    web/            React builder and viewer
    api/            FastAPI service
    worker/         Arq background jobs
  packages/
    dashboard-spec/ JSON Schema, generated TS and Python types
    semantic/       semantic model and SQL compiler (Python)
    formula/        grammar, type checker, compiler (Python)
    agent/          agent loop, tools, scope check, prompts (Python)
    privacy/        classification, suppression, publish checks (Python)
  infra/
    docker/         compose files, Dockerfiles
    keycloak/       realm export for dev
    litellm/        gateway config
  tests/
    golden/         verified-question golden sets
    adversarial/    injection and exfiltration prompts
    e2e/            Playwright tests
  samples/
    real-estate/    synthetic sample datasets
```

### 9.4 Core data model (metadata in PostgreSQL)

- `workspace`, `user`, `membership` (role)
- `dataset`, `snapshot` (path, hash, row_count, created_at), `column` (type, classification, pii_type)
- `semantic_model`, `dimension`, `measure` (version, certified), `calculated_field`, `relationship`
- `dashboard`, `dashboard_version` (spec JSON)
- `publication` (visibility, extract_path, k_threshold, chat_enabled, token_budget), `viewer_grant`
- `chat_session`, `chat_message` (provenance JSON, verified flag)
- `verified_question` (template JSON, linked measures, status)
- `llm_provider` (encrypted key reference, zero_retention flag, allowed classifications)
- `audit_event` (append-only)

---

## 10. Milestones

There are no dates. Each milestone ends with its exit criteria met and a short demo recorded.

### M0: Foundations

- Monorepo scaffold with uv and pnpm workspaces, linting, formatting, type checks and pre-commit
- Docker Compose dev stack: Postgres, Valkey, Keycloak, LiteLLM, API, worker, web. It has to fit within 8 GB of Docker memory on a 16 GB MacBook.
- CI on GitHub Actions: lint, type check, unit tests, secret scan, dependency scan
- Keycloak dev realm, login flow and workspace creation
- Audit log table and middleware
- `docs/threat-model.md` v1
- ADRs 001 to 010 moved from the project decision log into `docs/adr/`
- Synthetic real estate sample datasets (transactions, listings, projects, leads) generated with a fixed seed

**Exit:** a fresh clone runs with `make dev`, a user can sign up, create a workspace and see an empty home screen, and CI is green.

### M1: Core loop

- Upload and ingestion pipeline (ING-1 to ING-8) with the schema confirmation UI
- Column classification and the PII review UI
- Semantic model editor: datasets, dimensions, measures, relationships
- Formula engine (FRM-1 to FRM-5)
- Dashboard canvas with KPI tile, bar, line, table, text and filter widgets, plus themes
- Publishing with the privacy check, invited and public visibility, and the viewer bundle
- Session restore: stay signed in across page reloads (silent sign-in, tokens still in memory only) and return to the requested page after sign-in (deferred from M0 review)

**Exit:** a test user uploads the sample Excel file, defines three measures with formulas, builds a two-page dashboard and publishes it publicly. The privacy check blocks a PII column, and the public link loads in under 2 seconds.

**Discovery rule:** talk to 10 potential real estate users before M1 is finished.

**M1 status (2026-11-29):** built and covered by `tests/e2e/m1-exit.spec.ts` (the exit criteria above, with the public link's first value under 2 s). Decisions made on the way: published extracts are precomputed per filter choice, so published dropdowns are single-choice and date ranges become presets (ADR 0016); invited links require a verified email; fonts are self-hosted (ADR 0011). Carried forward: CSP with the first hosted web server, builder rate limits and body caps, email verification in the hosted realm, and the discovery interviews.

### M2: Chat on dashboards

- LiteLLM gateway integration with provider settings and BYO keys
- Agent loop and the five tools
- Scope check, refusal paths and provenance display
- Viewer and public chat limited to the extract, with rate limits and token budgets
- Classification-based routing
- Adversarial test suite in CI

**Exit:** public chat answers 20 scripted questions about the sample dashboard correctly, refuses the 20 adversarial prompts, and never returns data outside the extract.

**M2 status (2026-11-29, in progress):** the public and invited vertical slice is built. It includes
the bounded five-tool agent loop, deterministic pre-model refusals, LiteLLM with the local Ollama
route, frozen-widget-series tools (ADR 0017), output PII blocking, provenance, audit hashes, public
IP/session limits, atomic monthly token budgets, owner controls and the viewer panel. The 20-prompt
adversarial suite runs in pytest. Remaining before the M2 exit: builder chat, provider/BYO-key
settings with classification routing, verified Presidio-based free-text filtering, and the 20-question
model-backed golden exit suite.

### M3: Verified questions and trust

- Verify, mark incorrect and needs-work flows, with plain-English logic
- Query templates and retrieval of verified examples
- Golden-set replay when measures or models change
- Certified measures and impact analysis

**Exit:** switching the model provider triggers a golden-set replay, and the report shows pass and fail per question before the change can be applied.

### Later (not scheduled)

More widgets (maps, funnels, Sankey, heatmaps), scheduled refresh, embedding, warehouse adapters (Databricks, Snowflake, BigQuery, Postgres), private deployment with Helm, SSO and SCIM, billing, and AI-assisted dashboard generation from a prompt.

---

## 11. Development environment

- Machine: MacBook Pro, 16 GB RAM.
- Run the frontend natively with pnpm and Vite. Run the backend natively with uv during active development, and use Docker for Postgres, Valkey, Keycloak and LiteLLM.
- Docker Desktop memory limit: 6 to 8 GB.
- Use cloud LLM APIs only with synthetic or public data. Use a small local model through Ollama to test the on-prem routing path.
- Never use employer data, code, accounts or hardware.

---

## 12. How we work

- Every feature starts with a short written plan (what, why, files touched, tests) before code.
- Small commits referencing requirement IDs, for example `feat(formula): FRM-2 measure vs column detection`.
- No feature is done without tests. Semantic, formula, privacy and agent code needs unit tests plus at least one integration test.
- Every new dependency gets a licence check and a one-line note in the PR. AGPL and other copyleft licences are not allowed in distributed code. `make licences` checks shipped dependencies; CI fails on a violation.
- Significant or hard-to-reverse decisions get an ADR in `docs/adr/`.
- Update the threat model at the end of each milestone.

---

## 13. Open questions

- Pricing model (per editor seat, per published dashboard, chat usage, or a mix)
- Which cloud provider and UAE region for SaaS hosting
- Trademark clearance for "Storey"
- Employment contract review before public launch
- Whether row-level table widgets should be allowed on public dashboards at all
