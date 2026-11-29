# M1.4 Dashboard Canvas and Themes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Approval:** Covered by the user's "go ahead until all M1 finish" (2026-11-29).

**Goal:** An Editor builds a multi-page dashboard on a responsive grid with KPI tile, bar, line, table, text and filter widgets, styles it with a theme, and gets autosave, undo/redo and version history. Every number comes from the semantic layer.

**Architecture:**
- **Dashboard Spec (DSH-1):** a declarative JSON document defined by a JSON Schema in `packages/dashboard-spec`. TypeScript types are generated from the schema, and the API validates against the same schema.
- **Server-side query planning:** the API turns each widget plus the current filter values into a `SemanticQuery` (`storey_api.widgets`). The web app never builds queries itself, and M1.5 reuses the same planner to build the published extract.
- **Rendering:** the editor and viewer share one React renderer. Charts use Apache ECharts and the grid uses react-grid-layout.

**Tech Stack:** jsonschema (MIT); React, react-grid-layout (MIT), echarts (Apache-2.0) with zrender (BSD-3); json-schema-to-typescript (MIT, dev).

**Spec:** `docs/PROJECT_PLAN.md` §7.5 DSH-1..5, DSH-7..9, §8.5 (WCAG 2.2 AA).

## Global Constraints

- **The spec is data only.** It contains no HTML or scripts. Text widgets hold a small Markdown subset (headings, paragraphs, `-` lists, `**bold**`, `*italic*`) rendered as React elements, never through `dangerouslySetInnerHTML`.
- **Widget data comes only from `/dashboards/{id}/data`.** The server plans the semantic queries; the client sends only filter values.
- **Breakpoints:** desktop (12 columns, ≥1024 px), tablet (8 columns, ≥640 px), mobile (1 column). Mobile and tablet layouts are generated from desktop until edited.
- **Themes:** palettes come from a fixed, validated set, each checked for 3:1 contrast against light and dark backgrounds per the dataviz guidance. Users choose a palette, font (Inter, IBM Plex Sans, Noto Sans Arabic) and background colour, but cannot type arbitrary chart colours. KPI rule colours come from the palette's semantic colours (good, warning, bad, neutral).
- **Saving:** autosave is debounced at 1 s and uses optimistic concurrency (a `revision` counter; a mismatch gets 409, and the UI shows "This dashboard was changed elsewhere. Reload"). "Save version" stores an immutable `dashboard_version`. Restore copies a version into the draft and records it as a new version.
- Only Owner and Editor can edit; Steward can view in the builder; Viewer has no builder access (publishing is M1.5).
- **Audit:** `dashboard.create|rename|delete`, `dashboard.version.create|restore`. Autosaves are not audited individually.
- **Deferred:** DSH-6 cross-filtering and the decorative image/shape layers of DSH-2 are deferred (M1 scope per §10 lists neither). Page background colour is supported.

## Review Focus

1. **A spec that no longer matches the model.** If a widget references a measure that was deleted or renamed, the dashboard still loads. That widget shows "This widget's measure no longer exists", the other widgets render, and saving still works.
2. **Hostile specs.** A Markdown text widget containing `<script>`, `javascript:` links or 100 KB of text must render as inert text and be size-limited (spec ≤ 1 MB, text ≤ 10,000 characters). Unknown properties get a 422.
3. **Concurrent edits.** Two tabs editing one dashboard: the second save gets 409 and does not overwrite.
4. **Filters with no matches.** A filter whose values match nothing makes widgets show "No data for these filters", not errors or blank charts. A date range with start after end is rejected in the control.
5. **Small screens.** The viewer at 375 px width has no horizontal scroll and widgets stack in one column.

---

### Task 1: Dashboard Spec package (DSH-1)

**Files:** `packages/dashboard-spec/{package.json, schema/dashboard.schema.json, scripts/generate.mjs, src/index.ts (generated types + defaults), pyproject.toml, src/storey_dashboard_spec/{__init__.py, validate.py}}`, tests in both languages

**Interfaces:**
- **Schema (draft 2020-12, `additionalProperties: false` everywhere):**
  - `Dashboard {version: 1, title, theme: Theme, pages: Page[1..20]}`
  - `Theme {palette: "storey"|"ocean"|"desert"|"mono", font: "inter"|"plex"|"noto-arabic", background: hex}`
  - `Page {id, title, background?: hex, widgets: Widget[0..50], layout: {desktop: Item[], tablet?: Item[], mobile?: Item[]}}`
  - `Item {i: widgetId, x, y, w, h}`
  - `Widget = oneOf` the following, each with `{id, title?}`:
    - `KpiWidget {type:"kpi", dataset_id, measure, time_field?, grain?, comparison?: {kind:"previous_period"} | {kind:"target", value: number}, sparkline: bool, rules: [{op:"gt"|"lt"|"gte"|"lte", value, tone:"good"|"warning"|"bad"|"neutral"}], style: {icon?: enum, align?: "left"|"center", emphasis?: "normal"|"large"}}`
    - `BarWidget {type:"bar", dataset_id, measures[1..5], dimension, grain?, stacked: bool, sort?, limit ≤ 50, orientation: "vertical"|"horizontal"}`
    - `LineWidget {type:"line", dataset_id, measures[1..5], time_field, grain}`
    - `TableWidget {type:"table", dataset_id, measures[0..10], dimensions[0..5], sort?, limit ≤ 500}`
    - `TextWidget {type:"text", markdown ≤ 10000}`
    - `FilterWidget {type:"filter", dataset_id, field, control:"dropdown"|"date_range", multiple: bool}`
- `storey_dashboard_spec.validate(spec: dict) -> list[str]`: JSON Schema errors as plain English plus cross-checks (unique widget ids, layout ids exist, at most 1 MB serialised).
- `src/index.ts`:
  - generated `Dashboard` and friends (via `json-schema-to-typescript`);
  - `emptyDashboard(title)`, `newWidget(type, datasetId?)`;
  - `PALETTES` with values validated by the dataviz validator script.
- [ ] Tests:
  - Python: a valid spec passes; unknown property, duplicate widget id, a layout item without a widget, 101 pages, a 1 MB+ spec and bad hex each give a readable error.
  - TS: `npm run generate` output matches the committed file (drift check), and `emptyDashboard` validates.
- [ ] Commit `feat(dashboard-spec): DSH-1 dashboard JSON Schema with generated TypeScript types`

### Task 2: Dashboards API, versions and concurrency (DSH-7, DSH-9)

**Files:** `apps/api/alembic/versions/0005_dashboards.py`, `models.py` (`Dashboard`, `DashboardVersion`), `apps/api/src/storey_api/dashboards.py`, tests

**Interfaces:**
- `dashboard(id, workspace_id, name(120), spec jsonb, revision int, created_by, created_at, updated_at)`
- `dashboard_version(id, dashboard_id, number int, spec jsonb, note(200), created_by, created_at)`, unique `(dashboard_id, number)`, immutable via a trigger
- **Endpoints:**
  - `POST /workspaces/{ws}/dashboards {name}` → 201 with `emptyDashboard`, revision 1
  - `GET /dashboards` (list) and `GET /dashboards/{id}` (`{id, name, spec, revision, updated_at}`)
  - `PATCH /dashboards/{id} {name}` and `DELETE /dashboards/{id}`
  - `PUT /dashboards/{id}/spec {spec, revision}`: validates the schema (422 with messages), writes on revision match and returns the new revision, or 409 `{detail, revision}` on mismatch. Widgets whose query no longer compiles are allowed (Review Focus #1).
  - `POST /dashboards/{id}/versions {note?}` → 201; `GET /dashboards/{id}/versions` (newest first, no spec); `POST /dashboards/{id}/versions/{n}/restore` → the draft becomes version n plus a new version "Restored from version n".
- [ ] Tests:
  - CRUD
  - schema 422
  - revision 409 (two saves with the same revision)
  - version create, list and restore
  - version rows can't be updated (trigger)
  - Viewer 403, Steward read-only, other workspace 404
  - audit rows
- [ ] Commit `feat(api): DSH-7 DSH-9 dashboards with autosave revisions and version history`

### Task 3: Widget query planner and data endpoint (DSH-8)

**Files:** `apps/api/src/storey_api/widgets.py`, `dashboards.py` (data and filter-options endpoints), tests

**Interfaces:**
- `plan_widget(widget: dict, filters: list[FilterValue]) -> SemanticQuery | None` (None for text and filter widgets). The time window for a KPI is the last 12 periods.
  - **KPI:** with `time_field` and `grain`, the measure grouped by the truncated time field, sorted descending, limit 12 (the client takes the current period, previous period and sparkline from it); without them, the plain measure.
  - **Bar:** measures by the dimension (plus grain), sort, limit.
  - **Line:** measures by the time field at the grain, ascending.
  - **Table:** dimensions and measures, sort, limit.
- `FilterValue {widget_id, field, dataset_id, values | range}` applies to widgets on the same page **and the same dataset** (M1 rule; cross-dataset filtering through relationships is later).
- `POST /workspaces/{ws}/dashboards/{id}/data {page_id, filters: {filter_widget_id: {values?: [...], from?: date, to?: date}}}` → `{widgets: {widget_id: {columns, rows} | {error: str}}}`. One widget's error never fails the others. Queries run concurrently, capped at 4 at a time.
- `POST /dashboards/{id}/filters/{widget_id}/options` → up to 500 distinct values sorted, or `{min, max}` for date fields.
- [ ] Tests:
  - planner output for each widget type
  - a filter limits only same-dataset widgets on the page
  - a missing measure gives a per-widget error while the others succeed
  - an empty result gives `rows: []`
  - options endpoint
  - a date range applied as `between`
  - roles
- [ ] Commit `feat(api): DSH-8 widget query planner and dashboard data endpoint`

### Task 4: Renderer: widgets, ECharts, themes (DSH-3, DSH-4, DSH-5, DSH-8)

Load `dataviz` before writing chart code.

**Files:** `apps/web/src/dashboard/{Renderer.tsx, widgets/{Kpi,Bar,Line,Table,Text,Filter}.tsx, Chart.tsx (ECharts wrapper), theme.ts, markdown.tsx, format.ts}`, tests

**UI:**
- **`Renderer`:** spec + page + data → a responsive grid (react-grid-layout `Responsive`, static in the viewer). Each widget card shows a title, plus a loading skeleton, "No data for these filters" or the per-widget error.
- **KPI:**
  - value formatted from the measure's format (currency AED, percent, decimals);
  - comparison shown as an arrow, absolute and percent change, labelled "vs previous month" or "vs target";
  - sparkline as an inline SVG;
  - tone colour from the first matching rule, with text as well as colour (for example "Above target");
  - icon from a fixed set.
- **Bar/Line:** an ECharts canvas plus a visually hidden data table for screen readers. Colours come from the theme palette. Grouped and stacked bars; horizontal option.
- **Table:** a semantic `<table>` with formatted numbers, sticky header and up to 500 rows.
- **Text:** the safe Markdown subset.
- **Filter:** a dropdown (single or multiple) or a date range (two date inputs; start must not be after end).
- **Themes:** CSS variables per theme; the font loads from Google Fonts per theme.
- [ ] Vitest:
  - each widget renders from fixture data
  - KPI comparison, tone and format
  - the Markdown subset renders `<script>` as text
  - an empty state
  - a per-widget error doesn't break the page
  - the date-range validation
  - axe passes on a full dashboard
- [ ] Commit `feat(web): DSH-3 DSH-4 DSH-5 DSH-8 dashboard renderer with ECharts widgets and themes`

### Task 5: Editor: canvas, properties, pages, undo/redo, autosave, versions (DSH-2, DSH-7, DSH-9)

**Files:** `apps/web/src/dashboard/{Editor.tsx, Palette.tsx, Properties.tsx, Pages.tsx, ThemePanel.tsx, Versions.tsx, history.ts}`, `pages/Dashboards.tsx`, Home section, routes, tests

**UI:**
- **Home:** a Dashboards section listing dashboards, plus "New dashboard" (name prompt).
- **`/w/:id/dashboards/:did/edit`:**
  - toolbar: Undo, Redo, Save version, Versions, Preview;
  - left: widget palette;
  - centre: canvas with drag and resize (react-grid-layout) and breakpoint tabs (Desktop/Tablet/Mobile) to tune each layout;
  - right: properties of the selected widget, built from the model (dataset, measure, dimension or time field, grain, sort, limit, KPI options, filter field and control, text editor).
  - Page tabs: add, rename, delete (with confirm), reorder.
- **Keyboard:** Ctrl/Cmd+Z undo, Shift+Ctrl/Cmd+Z redo, Delete removes the selected widget. Keyboard users can move and resize a widget with arrow keys after "Move" or "Resize" (WCAG 2.2 dragging alternatives).
- **`history.ts`:** an undo/redo stack of specs (cap 100) that coalesces rapid edits within 500 ms.
- **Autosave:** debounced 1 s after the last change, with "Saving…", "Saved" and "Couldn't save, retrying" states. A 409 shows the reload banner.
- **Versions:** a panel listing versions, with Restore (confirm) and an optional note on Save version.
- **`/w/:id/dashboards/:did`:** the read-only viewer (internal preview).
- [ ] Vitest:
  - add a widget from the palette and configure it from the model
  - undo and redo
  - autosave sends spec and revision
  - a 409 banner
  - add and rename a page
  - restore a version
  - keyboard move
  - axe passes
- [ ] Playwright (M1 exit): upload transactions, define measures, then create "Sales overview" with:
  - page 1: a KPI (Total Sales vs previous month), a bar (Deals by unit_type), a line (Total Sales by month) and a filter (unit_type dropdown);
  - page 2: a table (top communities) and a text widget.

  Choosing "Villa" in the filter changes the KPI value. Reload: the dashboard is intact. Save a version and restore it.
- [ ] Commit `feat(web): DSH-2 DSH-7 DSH-9 dashboard editor with pages, undo/redo, autosave and versions`

### Exit check
- [ ] `make lint typecheck test licences` and `make e2e` pass; CI is green; push to `dev`.
