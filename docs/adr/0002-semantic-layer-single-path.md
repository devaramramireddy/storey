# 0002. The semantic layer is the only path to data

- Status: Accepted
- Date: 2026-11-29
- Requirements: SEM-1..6, DSH-8, CHT-3, §6 principle 2

## Context
The canvas, formulas and chat assistant must never disagree about a number, and the LLM must never be able to run arbitrary SQL.

## Decision
`packages/semantic` owns the semantic model (datasets, dimensions, measures, calculated fields, relationships) and is the only component that produces SQL. Widgets, formulas and agent tools submit structured semantic queries; the compiler emits SELECT statements through SQLGlot. No other module may build SQL strings for the query engine.

## Consequences
- One certified definition per metric; provenance can always be shown.
- Fan-out protection and access rules live in one place.
- Features that need new query shapes must extend the compiler first, which slows some work down on purpose.
- A lint/test guard will reject SQL construction outside `packages/semantic`.
