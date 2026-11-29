# M1.5 Publishing, Privacy Check and Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Approval:** Covered by the user's "go ahead until all M1 finish" / "continue for all M1" (2026-11-29).

**Goal:** An Editor publishes a dashboard as private, invited or public. A privacy check blocks personal data and small groups. Viewers see a frozen, pre-aggregated extract served by a lightweight viewer that never touches raw data or the builder API. Builders stay signed in across reloads.

**Architecture (ADR 0016):**
- **Publishing:** `POST /dashboards/{id}/publish` runs the privacy check (metadata only, synchronous). If the check passes, a worker job builds the extract and writes it to storage.
- **The extract:** the widget results for every published filter choice, precomputed with the same `plan_widget` planner. Each result row includes its underlying row count, and rows below k are removed before writing.
  - Published dropdown filters become single-choice ("All" plus each value).
  - Date filters become presets relative to the latest date in the data: All time, This year, Last year, Last 12 months, Last 3 months.
  - The viewer looks up results by filter choice, so view time involves no SQL and no DuckDB.
- **Serving:** public viewers use `/public/p/{slug}` with cache headers and an ETag. Invited and private viewers use an authenticated `/viewer/p/{slug}`. Both read only the extract file.
- **Viewer code:** a separate lazily loaded chunk (`viewer/`) that imports the renderer, not builder code.

**Tech Stack:** existing (FastAPI, Arq worker, semantic layer, React).

**Spec:** `docs/PROJECT_PLAN.md` §7.6 PUB-1..4, PUB-6 (PUB-5 scheduled refresh and PUB-7 embedding are later), ADR 0015 (classification rules), §10 M1 exit, and session restore deferred from M0.

## Global Constraints

- **Privacy check (PUB-3, ADR 0015).** A field is **exposed** if it is used as a widget dimension, table row or filter field; its values appear in the output. A field is **aggregated** if it is used only inside measure aggregates.
  - An exposed column is blocked when it is `restricted`, has a PII type (user-set or detected), has no classification row (fail closed), or is unreviewed.
  - An aggregated column is allowed even if confidential.
  - An unreviewed column blocks publishing either way, with the message "Review the sensitivity of [col] first".
- **k-anonymity:** default k = 5. The owner can raise k but never lower it below 5. Any result row whose underlying count is below k is removed. A KPI whose single value is based on fewer than k rows shows "Hidden for privacy". The viewer notes "Some small groups are hidden to protect privacy" when anything was removed.
- **Row-level tables:** a table widget with no measures is a row listing. A public publish needs `confirm_row_level: true`, given after the owner sees a preview of exactly what would be exposed.
- **Size limits:** at most 2,000 filter combinations per dashboard, and an extract of at most 20 MB. Beyond these the publish fails with a plain message.
- **Visibility (PUB-2):**
  - `private`: any workspace member, including the Viewer role.
  - `invited`: signed-in users whose verified token email is on the grant list (lower-case match).
  - `public`: anyone with the link.
- **Slugs:** 22 URL-safe random characters from `secrets`, unguessable. A republish keeps the slug.
- **Unpublish (PUB-6):** deletes the extract and sets status `unpublished`. Public and viewer endpoints then return 404 with `Cache-Control: no-store`.
- **Caching:** live public responses send `Cache-Control: public, max-age=60` plus an ETag (the extract's SHA-256).
- Only Owner and Editor can publish or unpublish. Audit `publication.publish|unpublish|grants`.
- Public endpoints get a per-IP rate limit (60/min, Valkey) and never use builder dependencies.

## Review Focus

1. **Exposure through calculated columns.** A calculated column that concatenates `[email]`, used as a bar dimension, must be blocked just like `[email]`. The check follows references recursively.
2. **Small groups through filters.** A filter choice that narrows a bar to groups of 1–4 rows must not reveal those groups. The suppression applies to every combination, not just "All".
3. **Viewer isolation.** Public and invited endpoints must never accept a dataset, measure or query from the client, only the slug plus a filter-choice key. Unknown keys get 404, never a computed result.
4. **Invited access.** A signed-in user not on the grant list gets 404 (not 403), and so does an unpublished or stale slug.
5. **Session restore loops.** If Keycloak has no session, the silent check happens once per tab and lands on the landing page, never a redirect loop. Deep links return to the requested page after sign-in.

---

### Task 1: ADR, publication model, privacy check (PUB-1, PUB-2, PUB-3)

**Files:** `docs/adr/0016-published-extracts.md`; `packages/privacy/src/storey_privacy/publish.py` + tests; `apps/api/alembic/versions/0007_publications.py`; `models.py` (`Publication`, `PublicationGrant`); `apps/api/src/storey_api/publishing.py` (check endpoint); tests

**Interfaces:**
- `storey_privacy.publish`:
  - `@dataclass FieldUse(dataset_id, column, exposed: bool, widget_id)`
  - `@dataclass ColumnPolicy(classification, pii_type, detected_pii_type, reviewed)`
  - `@dataclass Issue(widget_id, column, message, blocking=True)`
  - `check(uses: list[FieldUse], policies: dict[(dataset_id, lower(column)), ColumnPolicy]) -> list[Issue]`
- `storey_api.publishing.field_uses(spec, model) -> (uses, row_level_tables)`: walks each widget (dimensions, table rows, filter fields as exposed; measures resolved to their columns as aggregated) and resolves calculated columns recursively to physical columns, keeping the exposed flag.
- `publication(id, workspace_id, dashboard_id unique, slug unique, visibility, status building|live|failed|unpublished, k_threshold ≥5, spec jsonb, extract_path, extract_sha256, suppressed_rows int, error, published_by, published_at, updated_at)`
- `publication_grant(publication_id, email)` with primary key `(publication_id, lower(email))`
- `POST /workspaces/{ws}/dashboards/{id}/publish/check {visibility, k}` → `{issues: [...], row_level_tables: [{widget_id, title, columns, sample_rows: first 5 after suppression}], combinations}`
- [ ] Tests:
  - an email column as a bar dimension blocks
  - an email column counted inside COUNT is allowed
  - a calculated column built from email, used as a dimension, blocks
  - a missing classification row blocks
  - unreviewed blocks
  - a restricted column, aggregated, is allowed; exposed, it blocks
  - a confidential column with no PII, exposed, is allowed
  - k below 5 gets 422
  - the combination count is reported
  - the check endpoint's roles
- [ ] Commit `feat(privacy): PUB-1 PUB-3 publication model and privacy check`

### Task 2: Extract builder, publish, unpublish, grants (PUB-1, PUB-2, PUB-6)

**Files:** `apps/api/src/storey_api/extract.py` (pure planning of combinations and keys), `apps/worker/src/storey_worker/jobs.py` (`build_publication`), `publishing.py` endpoints, `storage.py` (`extract_path`), tests

**Interfaces:**
- `filter_choices(spec, model, date_bounds) -> dict[filter_widget_id, list[Choice(key, label, FilterValue | None)]]`; `combination_key(page_id, {filter_id: choice_key}) -> str`. Filters apply only on their own page, as in M1.4.
- **Extract JSON:**
  ```
  {version: 1, published_at, k,
   pages: {page_id: {filters: {fid: [{key, label}]},
                     results: {combo_key: {widget_id: {columns, rows} | {error} | {hidden: true}}}}},
   suppressed: n}
  ```
  Each widget query adds a hidden `__rows` count measure (COUNT(*) as SQL through a reserved compiler option, never a user formula). Rows with `__rows < k` are dropped and `__rows` is removed before storing.
- `build_publication(ctx, publication_id)`:
  - status `building`, then for each page and combination, plan each widget, compile and run (through the executor gate);
  - write the JSON atomically, then status `live` with the SHA-256 and suppressed count; on errors, `failed` with a message.
- **Endpoints:**
  - `POST /dashboards/{id}/publish {visibility, k, emails?, confirm_row_level?}`: re-runs the check (422 with issues), snapshots the dashboard spec, upserts the publication (same slug on republish), replaces grants, enqueues the job → 202 `{slug, status, visibility, url}`
  - `GET /dashboards/{id}/publication`
  - `DELETE /dashboards/{id}/publication` (unpublish: delete the file, status `unpublished`)
- [ ] Tests:
  - the extract contains a result per combination
  - a bar group with fewer than k rows is gone in every combination, and the suppressed count reported
  - a KPI under k becomes `hidden`
  - a row-level table without confirm on public gets 422; with confirm it passes
  - republish keeps the slug and replaces the extract
  - unpublish deletes the file
  - grants are replaced and lower-cased
  - more than 2,000 combinations fails clearly
  - audit
- [ ] Commit `feat(worker): PUB-1 PUB-6 published extracts with k-anonymity, publish and unpublish`

### Task 3: Viewer endpoints (PUB-2, PUB-4)

**Files:** `apps/api/src/storey_api/viewer.py`, `main.py` (public router mounted without builder dependencies), tests

**Interfaces:**
- `GET /public/p/{slug}` → `{title, spec (pages, widgets, layout, theme only; no dataset ids), filters, results}` for live public publications; `Cache-Control: public, max-age=60`; `ETag`; `If-None-Match` → 304; rate limited per IP (60/min) → 429.
- `GET /viewer/p/{slug}`: same payload. Bearer auth. Allowed if the visibility is `private` and the user is a workspace member, `invited` and the user is a member or their token email is in the grants, or `public`. Otherwise 404.
- The spec sent to viewers strips `dataset_id`, measure and field names other than titles. Widgets carry only `{id, type, title, style}` plus column labels inside the results.
- [ ] Tests:
  - public live gives 200 with cache headers; a matching ETag gives 304
  - unpublished or building gives 404 with no-store
  - invited: granted email 200, other email 404, anonymous 401
  - private: workspace member 200, outsider 404
  - the payload contains no dataset ids or formulas
  - the rate limit gives 429
- [ ] Commit `feat(api): PUB-2 PUB-4 public and invited viewer endpoints`

### Task 4: Web: publish dialog and lightweight viewer (PUB-1..4, PUB-6)

**Files:** `apps/web/src/pages/DashboardEditor.tsx` (Publish button), `src/publish/PublishDialog.tsx`, `src/viewer/{ViewerApp.tsx, PublishedDashboard.tsx}` (lazy chunk), `App.tsx` routes `/p/:slug` (no auth) and `/v/:slug` (auth), tests

**UI:**
- **Publish dialog:**
  - visibility (radio), k (number ≥5);
  - an invite list (emails, one per line) for `invited`;
  - "Check privacy" shows blocking issues (column, widget, plain message with a link to the dataset page) and the row-level table previews (rows shown, plus a checkbox "I have checked exactly what will be shown");
  - Publish is disabled while blocking issues remain.
  - After publishing it shows status (building, live), a copy-link button and Unpublish (confirm).
- **Viewer (`/p/:slug`, `/v/:slug`):**
  - loads the payload and renders it with the M1.4 `Renderer` using local results;
  - filters become selects of the published choices;
  - the privacy note when rows were suppressed;
  - "Hidden for privacy" in KPIs;
  - a 404 message "This dashboard isn't available".
  - Loaded via `React.lazy`, so the public route never loads builder modules.
- [ ] Vitest:
  - the dialog blocks on issues and enables after they're fixed
  - row-level confirmation
  - a copyable link after publishing
  - unpublish
  - the viewer renders results and switches results when a filter changes
  - the 404 view
  - the privacy note
  - axe passes
- [ ] Commit `feat(web): PUB-1 PUB-2 PUB-6 publish dialog and lightweight published viewer`

### Task 5: Session restore and deep-link return

**Files:** `apps/web/src/auth.ts`, `session.tsx`, `pages/Callback.tsx`, tests

**Interfaces:**
- `AuthClient.restore(returnTo)`: when there is no in-memory user and no `storey.silentTried` in sessionStorage within 5 minutes, it sets the flag and calls `signinRedirect({prompt: "none", state: {returnTo}})`. `signIn` and `signUp` also carry `state.returnTo`.
- Callback: on success, navigate to `state.returnTo` (same-origin paths only, otherwise `/`). On `login_required` or `interaction_required`, navigate to `returnTo` signed out.
- Public `/p/:slug` never calls `restore`.
- [ ] Tests:
  - no user leads to one restore call, then the landing page if Keycloak says login is required
  - no second restore within the window (no loop)
  - a deep link round-trips to `/w/x/dashboards/y`
  - an external `returnTo` is ignored
  - the public route never redirects
- [ ] Playwright: sign up, reload the page, and you are still signed in on the same page. Switch `dashboard.spec.ts` to `page.reload()`.
- [ ] Commit `feat(web): AUTH-1 restore sessions on reload and return to deep links`

### Task 6: M1 exit check

- [ ] Playwright `m1-exit.spec.ts`:
  1. Upload the sample Excel file (`storey-sample.xlsx`) and pick the Transactions sheet, then upload Leads.
  2. Define three measures with formulas.
  3. Build a two-page dashboard.
  4. Add a table widget showing leads' email: the privacy check blocks it. Remove it.
  5. Publish publicly.
  6. Open the public link in a fresh, signed-out browser context: it loads in under 2 s (time to the first widget value), and choosing a filter changes the values.
- [ ] Update `docs/threat-model.md` (M1 controls Done; residual risks), the `README` (how to publish), and the `PROJECT_PLAN` milestone notes.
- [ ] `make lint typecheck test licences`, `make e2e` and CI are green; push to `dev`.
