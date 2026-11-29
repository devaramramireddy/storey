# Storey Threat Model

Version 1.1 (M2 in progress), 29 Nov 2026. Review at the end of every milestone (PROJECT_PLAN §12).

Method: STRIDE per component, plus the OWASP Top 10 for LLM Applications (2025). Status values: **Done** (implemented and tested), **M0/M1/M2/M3** (planned in that milestone), **Later**.

## 1. Assets

| Asset | Why it matters |
|---|---|
| Customer source files and Parquet snapshots | Confidential business data, may contain PII |
| Published extracts | Intentionally exposed, but must contain only what the owner approved |
| Semantic model and certified metrics | Integrity: wrong definitions mean wrong numbers everywhere |
| User identities and sessions | Account takeover exposes a workspace |
| BYO LLM provider keys | Direct financial and data-exfiltration risk |
| Audit log | Compliance evidence; must be tamper-resistant |
| Prompt and response logs | May contain aggregated customer data |

## 2. System and trust boundaries

```
[Internet: builder users, invited viewers, public visitors]
        |  TB1: TLS, OIDC tokens, CSP
        v
[Web SPA / Viewer bundle]  (untrusted client)
        |  TB2: API, every request authenticated and workspace-scoped
        v
[FastAPI API] ----TB3----> [PostgreSQL]  metadata, audit
   |   |  \----TB3----> [Valkey]       queues, rate limits
   |   |
   |   +--TB4--> [Semantic compiler] --> [DuckDB, read-only, no external access] --> [Object storage: Parquet]
   |   |
   |   +--TB5--> [Agent loop] --> [LiteLLM gateway] --TB6--> [External LLM providers / local models]
   |
   +--TB3----> [Worker (Arq)]: parsing, classification, extract builds   (TB7: untrusted file contents)

[Keycloak]  identity, TB1 for login pages
```

- **TB1** Internet to our edge. **TB2** Client to API: the client is never trusted for authorization. **TB3** Internal services on a private network. **TB4** Structured queries to SQL: only the compiler crosses it. **TB5/TB6** Our data to LLMs: aggregated data only, routed by classification. **TB7** Uploaded file contents are hostile input.

## 3. STRIDE by component

| Component | Threat | Control | Status |
|---|---|---|---|
| Web SPA | **S** Token theft via XSS | Tokens in memory only (silent sign-in restores sessions on reload), React escaping, markdown rendered as React elements (no raw HTML), strict CSP | M0/M1 done (memory tokens, escaping); CSP with the first hosted web server |
| Web SPA | **T** Client-side role bypass | All authorization enforced in API (AUTH-3) | M0 |
| API | **S** Forged or replayed tokens | RS256 only, issuer/audience/expiry checks, JWKS cache with refetch on unknown `kid`, `alg=none`/HS rejected | M0 |
| API | **E** Cross-workspace access (IDOR) | Every workspace route checks membership; non-members get 404; workspace_id on every owned row | M0 |
| API | **R** User denies a sensitive action | Append-only audit in the same transaction as the action, with request ID, IP and user agent | M0 |
| API | **D** Request flooding | Rate limits in Valkey (public viewer: 60/min per IP), upload size limits, 4 concurrent DuckDB sessions | M1 done (public viewer); builder limits and JSON body caps Later; M2 (public chat) |
| API | **I** Verbose errors leak internals | Generic 500 body, structured logs server-side, security headers | M0 |
| PostgreSQL | **T** Audit tampering | Trigger rejects UPDATE/DELETE on `audit_event`; app role without DDL rights in production | M0 (trigger), Later (role split) |
| PostgreSQL | **I** Database exposed | Private network only; credentials from env/secret store | M0 (dev), Later (prod) |
| Worker | **T/E** Malicious upload (macro, zip bomb, parser exploit) | Parsing in a child process with timeout and memory limit, size limits, no macro execution, scanner hook | M1 done (ING-7, ING-8); malware signatures Later (ADR 0013) |
| Semantic/DuckDB | **T/E** SQL injection | Only compiler-generated SELECT; identifiers quoted by SQLGlot; formulas parsed by Lark, never eval; single-statement check | M1 done |
| Semantic/DuckDB | **I** Reading files outside the snapshot | `allowed_paths` limited to the snapshot, `enable_external_access=false`, `lock_configuration=true`, read-only sessions | M1 done |
| Semantic/DuckDB | **D** Expensive query | Memory limit, 10 s interrupt, at most 4 sessions (20 s queue timeout), fan-out joins refused | M1 done |
| Publication | **I** PII or small groups in a public extract | Privacy check: restricted/PII/unreviewed columns blocked; k ≥ 5 suppression via hidden row counts; row-level confirmation; viewers read only a precomputed extract with no dataset ids or formulas (ADR 0016) | M1 done (PUB-1..4) |
| Publication | **S/I** Someone opens an invited link with another person's address | Grants match only when the IdP says the email is verified; members always allowed; other viewers get 404 | M1 done; production realm must enable email verification |
| Web viewer | **I** Third-party requests reveal viewers' IPs | Fonts self-hosted (ADR 0011); no external scripts or analytics | M1 done |
| Agent / LiteLLM | **I** Confidential data sent to retaining provider | Classification routing in API (LLM-4) | M2 |
| Agent / LiteLLM | **D** Token-budget exhaustion | Per-dashboard monthly budget with atomic reservation, per-IP/session limits | M2 public/invited done; builder pending |
| Keycloak | **S** Credential stuffing | Brute-force detection, password policy; MFA option | M0 (dev defaults); production policy before hosting |
| Secrets | **I** Secrets committed | gitleaks in pre-commit and CI; `.env.example` placeholders only | M0 |
| Supply chain | **T** Malicious dependency | Lockfiles, pip-audit, pnpm audit, actions pinned to SHAs, licence review | M0 |

## 4. OWASP Top 10 for LLM Applications (2025)

| Risk | Control in Storey | Status |
|---|---|---|
| LLM01 Prompt injection | Deterministic pre-check; tool data delimited and marked untrusted; fixed validated read-only tools; 20-prompt adversarial suite | M2 public/invited done; builder pending |
| LLM02 Sensitive information disclosure | Public chat reads only suppressed frozen widget series; output PII guard; audit stores hashes and provenance | M2 public/invited done; Presidio and builder pending |
| LLM03 Supply chain | Pinned LiteLLM image, MIT core only; models chosen per workspace | M0 (pinning) |
| LLM04 Data and model poisoning | No training on customer data; verified examples only from Steward-approved answers | M3 |
| LLM05 Improper output handling | Model output rendered as React text; chart data stays declarative; never executed | M2 public/invited done |
| LLM06 Excessive agency | Five read-only tools; validated arguments; turn and tool-call limits; no write access | M2 public/invited done |
| LLM07 System prompt leakage | No secrets in prompts; prompts versioned and assumed public | M2 |
| LLM08 Vector and embedding weaknesses | Verified-example retrieval scoped per workspace and per publication | M3 |
| LLM09 Misinformation | Provenance on every answer, Verified/Exploratory badge, refusal of unsupported causal claims | M2, M3 |
| LLM10 Unbounded consumption | IP/session rate limits, atomic monthly token reservation, max tokens and timeouts | M2 public/invited done |

## 5. Residual risks (after M1)

| Risk | Owner | Plan |
|---|---|---|
| Dev Keycloak runs `start-dev` over HTTP | Rami | Production config with TLS and hardened realm before any hosted environment |
| Single Postgres role owns schema and data, so it could disable the audit trigger (ADR 0008) | Rami | Split migration (owner) and runtime (`INSERT, SELECT` on `audit_event`) roles before first hosted environment |
| No CSP yet on the web app (there is no production web server in M1; Vite serves dev) | Rami | Add a strict CSP with the first hosted web server, before any public link is shared |
| Audit deletion for data-subject requests undefined | Rami | Design with workspace deletion (§8.2) |
| Built-in upload scanner has no malware signatures (ADR 0013) | Rami | Enable clamd or a cloud scanner before hosted launch |
| Dev realm does not verify emails, so invited links work only for workspace members in dev | Rami | Enable email verification with SMTP in the hosted realm |
| Public rate limit keys on the socket IP | Rami | Trust X-Forwarded-For only from the deployment's proxy |
| Published extracts are plain files on local disk | Rami | Move to encrypted object storage with the hosted environment (ADR 0012) |
| Builder API has no per-user rate limits or JSON body caps | Rami | Add with the hosted environment |
| Differencing across different widgets or overlapping date presets can narrow a hidden value (single-widget totals are protected by secondary suppression; ADR 0016) | Rami | Cell-level disclosure control across widgets, or limit presets to non-overlapping periods, before sensitive public dashboards |
| k counts rows, not people | Rami | Entity-level k once the model can mark a person column |
