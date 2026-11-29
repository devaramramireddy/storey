# 0016. Published extracts are precomputed widget results per filter choice

- Status: Accepted
- Date: 2026-11-29
- Requirements: PUB-1..4, PUB-6, §6 principle 4, ADR 0005, ADR 0015

## Context
Public and invited viewers must never reach raw data (PUB-4). Every aggregate they see must be based on at least k rows (PUB-3). Public links must load in under 2 seconds (§8.4). A cube of aggregates that is re-aggregated at view time would need non-additive measures (averages, medians, distinct counts, ratios) to be decomposed, and groups that pass k at the cube grain can combine into results that are hard to reason about.

## Decision
- At publish time the worker computes **every widget's result for every published filter choice**, using the same planner the builder uses (`plan_widget`), and stores them as one JSON extract per publication.
  - Dropdown filters are published as single-choice ("All" plus each value).
  - Date filters become presets relative to the latest date in the data: All time, This year, Last year, Last 12 months, Last 3 months.
- Each query carries a hidden row count. Result rows based on fewer than k rows are removed (k ≥ 5); a single-value KPI below k becomes "Hidden for privacy". Viewers are told that groups were hidden, not how many.
- **Secondary suppression** (added after the M1.5 review): if the hidden groups of a result add up to fewer than k rows, the smallest shown groups are hidden too, until the hidden rows reach k. Otherwise "total minus what is shown" would reveal a small group. The same rule applies to dropdown choices: values under k rows are never listed, and the rule holds back extra values so the "All" result minus the listed choices can't isolate a small one.
- MIN, MAX and MEDIAN return one row's actual value, so a column used inside them (directly or through other measures) counts as shown, and personal or restricted columns are blocked there.
- The privacy check runs again in the worker on the exact model the extract is built from. A build goes live only if it belongs to the latest publish (`build_id`); an unpublish or a newer publish discards it and deletes its file.
- The privacy check runs before anything is computed:
  - **exposed** fields (dimensions, table rows, filters) may not be restricted, carry a PII type, be unclassified or be unreviewed;
  - **aggregated** fields may be confidential or restricted but must be reviewed.
  - Calculated columns and measures are followed back to physical columns.
- Viewer endpoints accept only a slug and return the stored extract (all filter choices at once; the browser picks the result). No query is ever built from viewer input.
- Limits: 2,000 filter combinations per dashboard and a 20 MB extract.

## Consequences
- Viewers get exact numbers with no SQL at view time, cacheable at a CDN. Raw data is unreachable from viewer traffic.
- Published filters are less flexible than the builder's (single choice, date presets).
- Chat on published dashboards (M2) needs a queryable extract. It will be designed then, with the same privacy check and k rule.

### Known limits (accepted for M1)
- Differencing between **different** widgets or overlapping date presets is not fully prevented. For example, "Last 12 months" minus "Last 3 months" gives months 4–12, and two widgets grouped by different columns can be combined. Every number shown still comes from at least k rows, and small hidden groups can't be recovered from a single widget's total.
- k counts rows, not people: one agent with 5 sales passes k = 5. Entity-level k needs a "person" column in the model (later).
- A republish takes the link offline (404) until the new extract is ready. We never serve data under settings it wasn't checked for (for example, an old extract under a new, wider visibility).
