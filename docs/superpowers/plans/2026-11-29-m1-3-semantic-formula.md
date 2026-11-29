# M1.3 Semantic Layer and Formula Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Approval:** Covered by the user's "go ahead until all M1 finish" (2026-11-29).

**Goal:** An Editor defines calculated columns, measures and relationships with Excel-like formulas. Every number is computed by one semantic compiler running on sandboxed DuckDB over the dataset's Parquet snapshot.

**Architecture:**
- `packages/formula` parses with Lark into a typed AST, checks it against a schema, decides calculated column vs measure (FRM-2), and compiles to a SQLGlot expression (FRM-4). It never uses `eval`.
- `packages/semantic` holds the model (datasets, columns, calculated columns, measures, relationships) and compiles a structured `SemanticQuery` to DuckDB SQL through SQLGlot (SEM-4). It refuses joins that would fan out measures (SEM-3).
- `packages/semantic`'s executor runs the SQL in a read-only, sandboxed DuckDB session with memory, thread and time limits (§8.1).
- The API stores definitions and exposes check, preview and query endpoints.
- The web app gets a model editor with formula autocomplete, inline plain-English errors and live preview (FRM-5).

**Tech Stack:** Lark (MIT), SQLGlot (MIT), DuckDB (MIT); FastAPI; React.

**Spec:** `docs/PROJECT_PLAN.md` §7.3 SEM-1..4, §7.4 FRM-1..5, §8.1, §8.4 (widget query under 1 s on up to 10M rows). SEM-5 (versioning with impact) and SEM-6 (certification) are M3 per §10. M1.3 adds only a `version` counter and a `certified=false` field, ready for M3.

## Global Constraints

- The semantic compiler is the only producer of SQL (ADR 0002). Identifiers and literals always go through SQLGlot nodes, never string formatting. Only `SELECT` reaches DuckDB.
- **DuckDB sessions:**
  - in-memory, with `enable_external_access=false`;
  - `allowed_directories` set to the workspace's snapshot directory only;
  - `lock_configuration=true`, `memory_limit='1GB'`, `threads=2`;
  - a 10 s statement timeout, enforced with `interrupt()`.
  - Views over snapshots are created by our code before the configuration is locked.
- **Formula grammar (FRM-1):**
  - optional leading `=`;
  - `[Column or Measure]` references (`]]` escapes `]`);
  - numbers, `"strings"` (`""` escapes `"`), `TRUE`/`FALSE`;
  - `+ - * /`, comparisons `= <> < <= > >=`, unary minus, and function calls.
- **Functions (FRM-3):**
  - Math: `ROUND ABS DIVIDE MIN MAX` (MIN and MAX with 2+ arguments are scalar);
  - Logic: `IF IFS AND OR NOT ISBLANK`;
  - Aggregates: `SUM AVERAGE COUNT COUNTDISTINCT MIN MAX MEDIAN` (MIN and MAX with 1 argument are aggregates);
  - Text: `CONCAT LEFT RIGHT UPPER LOWER TRIM LEN`;
  - Date: `YEAR QUARTER MONTH DAY DATEDIFF TODAY`.
- **FRM-2:**
  - A formula with an aggregate is a measure; one without is a calculated column.
  - In a measure, a bare column outside an aggregate is an error: `[Price] is a column; in a measure wrap it in an aggregate such as SUM([Price])`.
  - Nested aggregates are errors.
  - A measure may reference other measures, but not inside an aggregate.
  - Reference cycles are errors.
- `DIVIDE(a, b)` returns blank (NULL) when `b` is 0 or blank.
- Errors are plain English with a character span (`start`, `end`) for inline highlighting.
- **Roles:** Owner and Editor can create, update and delete definitions; Steward can read. A formula preview runs in Editor scope (row values allowed for Editors; ING-5 classifications are shown, not enforced, at this stage; publishing enforces them in M1.5).
- Audit: `model.measure.create|update|delete`, `model.calculated.create|update|delete`, `model.relationship.create|delete`.

## Review Focus

1. **Injection through names and strings.** Column names containing `"`, `]`, `;`, `--` or Arabic, and string literals containing `'` or `"`, must compile to correctly quoted SQL and run. Formula text like `[a]) ; DROP TABLE x --` must be a parse error. Test in Tasks 1 and 3.
2. **Sandbox escape.** Inside an executor session, `read_csv('/etc/passwd')`, `ATTACH`, `INSTALL`, `COPY ... TO` and `SET enable_external_access=true` must all fail. Test in Task 4.
3. **Runaway queries.** A cross join or huge `generate_series` must be stopped by the timeout or memory limit with a plain-English error, not hang the API. Test in Task 4.
4. **Fan-out.** A measure on a fact table grouped by a dimension reached through a one-to-many path must be refused with a clear message, and a many-to-one lookup must work. Test in Task 4.
5. **Blanks and zero.** `DIVIDE` by zero is blank; `SUM` over all-blank is blank, not 0; `IF` with a blank condition takes the else branch; `COUNT` ignores blanks. Each is tested against DuckDB in Task 3.

---

### Task 1: Formula grammar and parser (FRM-1, FRM-4)

**Files:** `packages/formula/{pyproject.toml, src/storey_formula/{__init__,grammar.lark,ast.py,parser.py,errors.py}}`, `tests/test_parser.py`

**Interfaces:**
- `class FormulaError(Exception)`: `message: str`, `start: int`, `end: int`
- AST (frozen dataclasses, each with `start: int, end: int`): `Number(value: Decimal)`, `String(value: str)`, `Bool(value: bool)`, `Ref(name: str)`, `Call(name: str /*upper-case*/, args: tuple[Node, ...])`, `BinOp(op: str, left: Node, right: Node)`, `Neg(operand: Node)`
- `parse(text: str) -> Node`: Lark LALR, max length 2,000 characters, max depth 50. Errors become plain English, for example "Unexpected ')' at position 12", "This formula is not finished", "Unknown character '$' at position 3".
- [ ] Tests:
  - precedence: `1+2*3` and `-[a]*2`
  - comparison
  - nested calls
  - escaped `]]` and `""`
  - a leading `=` is optional
  - case-insensitive function names and `TRUE`
  - error positions for `SUM([a]`, `[a] +`, `$`
  - `[a]) ; DROP TABLE x --` is a parse error
  - a 2,001-character formula is rejected
  - depth 51 is rejected
- [ ] Commit `feat(formula): FRM-1 FRM-4 Lark grammar and parser`

### Task 2: Type checker and kind detection (FRM-2, FRM-3)

**Files:** `src/storey_formula/{functions.py,check.py}`, `tests/test_check.py`

**Interfaces:**
- `FType = Literal["number","string","boolean","date","datetime"]` (integer and decimal map to `number`; `datetime` is accepted where `date` is)
- `@dataclass Field(name: str, kind: Literal["column","measure"], type: FType)`
- `Schema = Callable[[str], Field | None]`, case-insensitive lookup
- `@dataclass Checked(kind: Literal["column","measure"], type: FType, columns: set[str], measures: set[str])`
- `check(node: Node, schema: Schema) -> Checked`, raising `FormulaError` with a span
- `functions.py`: a registry of `Fn(name, min_args, max_args, aggregate: bool, check: Callable[[list[FType]], FType])`
- [ ] Tests:
  - `=[Net Revenue] / [Units Sold]` with two measures is a number measure
  - `=IF([Status]="Sold", [Price], 0)` is a number column
  - `SUM([Price])` is a measure
  - `[Price] + SUM([Price])` gives the bare-column error spanning `[Price]`
  - `SUM(SUM([Price]))` is a nested error
  - `SUM([Revenue measure])` gives the measure-inside-aggregate error
  - an unknown column gives "There is no column or measure called [X]"
  - an unknown function gives "UNKNOWN is not a function. Did you mean ..." (closest match)
  - wrong argument count
  - type errors: `"a" + 1`, `IF(1, ...)`, `YEAR([City])`
  - `MIN([a])` is an aggregate while `MIN([a],[b])` is scalar
  - `IFS` needs pairs
  - `TODAY()` is a date
  - `DATEDIFF` units are `"day"|"month"|"year"`
- [ ] Commit `feat(formula): FRM-2 FRM-3 type checking and column-vs-measure detection`

### Task 3: Compile to SQLGlot (FRM-4)

**Files:** `src/storey_formula/compile.py`, `tests/test_compile.py`

**Interfaces:**
- `Resolver = Callable[[str], sqlglot.exp.Expression]` maps a reference to its expression (a column, an inlined calculated column, or an inlined measure)
- `to_sql_expr(node: Node, resolve: Resolver) -> exp.Expression`
- Mappings:
  - `DIVIDE` → `CASE WHEN b = 0 OR b IS NULL THEN NULL ELSE a / b END`
  - scalar `MIN`/`MAX` → `LEAST`/`GREATEST`
  - `COUNTDISTINCT` → `COUNT(DISTINCT x)`
  - `ISBLANK` → `x IS NULL`
  - `DATEDIFF(s, e, u)` → `DATE_DIFF(u, s, e)`
  - `TODAY()` → `CURRENT_DATE`
  - `LEN` → `LENGTH`
  - `IFS` → `CASE`
- [ ] Tests: each function is executed on an in-memory DuckDB table, so behaviour is tested, not text. Review Focus #5 blank semantics, and #1 hostile names and literals.
- [ ] Commit `feat(formula): FRM-4 compile formulas to SQLGlot`

### Task 4: Semantic model, query compiler and sandboxed executor (SEM-1..4, §8.1)

**Files:** `packages/semantic/{pyproject.toml, src/storey_semantic/{model.py,query.py,compiler.py,executor.py}}`, `tests/`

**Interfaces:**
- `model.py`:
  - `Column(name, type)`
  - `CalculatedColumn(name, formula)`
  - `Measure(name, formula, format: Literal["number","currency","percent"]="number", decimals: int=0, currency: str|None=None, description: str="")`
  - `Dataset(id: str, name: str, parquet_path: str, columns, calculated, measures)`
  - `Relationship(from_dataset, from_column, to_dataset, to_column, cardinality: Literal["many_to_one","one_to_one"])`
  - `SemanticModel(datasets, relationships)`
  - `SemanticModel.validate() -> list[ModelError]`: checks formulas, cycles and duplicate names.
- `query.py`:
  - `TimeGrain = Literal["day","week","month","quarter","year"]`
  - `DimensionRef(field: str /*"Dataset.column" or "column"*/, grain: TimeGrain|None)`
  - `Filter(field, op: Literal["eq","neq","in","not_in","gt","gte","lt","lte","between","is_null","not_null","contains"], values: list[str|float|bool])`
  - `SemanticQuery(dataset: str, measures: list[str], dimensions: list[DimensionRef], filters: list[Filter], sort: list[tuple[str,"asc"|"desc"]], limit: int ≤ 10000 = 1000)`
- `compiler.py`:
  - `compile_query(model, query) -> CompiledQuery(sql: str, columns: list[str])`;
  - base FROM is the dataset's view `ds_<id>`;
  - joins only along `many_to_one` or `one_to_one` from the base;
  - a dimension reachable only through a one-to-many path raises `QueryError("[x] is on the 'many' side of [rel]; grouping by it would double-count measures")`;
  - time grain via `DATE_TRUNC`;
  - filters on row-level fields go in WHERE, filters on measures in HAVING;
  - `preview_rows(model, dataset, formula, limit=10)` and `preview_value(model, dataset, formula)` for FRM-5.
- `executor.py`:
  - `Executor(views: dict[str, Path], allowed_dir: Path).run(sql, timeout_s=10) -> Result(columns, rows)`;
  - sets up views, then applies the sandbox settings and locks;
  - errors map to `QueryError` with plain messages ("This query took too long", "This query needed too much memory");
  - results are capped at 10,000 rows.
- [ ] Tests:
  - group by dimension with time grain on the sample transactions gives correct totals (checked with Polars)
  - many-to-one join from transactions to projects by community works
  - a one-to-many path is refused
  - WHERE and HAVING
  - sort and limit
  - preview row and value
  - sandbox escapes all fail (Review Focus #2)
  - timeout and memory errors (Review Focus #3)
  - 10M-row synthetic Parquet: a grouped measure query takes under 1 s (marked `slow`)
- [ ] Commit `feat(semantic): SEM-1..4 semantic model, query compiler and sandboxed DuckDB executor`

### Task 5: Persistence and API (SEM-1, SEM-2, FRM-5)

**Files:** `apps/api/alembic/versions/0004_semantic_model.py`, `models.py` (`CalculatedField`, `Measure`, `Relationship`), `apps/api/src/storey_api/{semantic.py (router), model_loader.py}`, tests

**Interfaces:**
- **Tables:**
  - `calculated_field(id, dataset_id, name(63), formula(2000), type, created_by, updated_at)`
  - `measure(id, workspace_id, dataset_id, name(63), description(500), formula(2000), format, decimals, currency, version int, certified bool=false, created_by, updated_at)`
  - `relationship(id, workspace_id, from_dataset_id, from_column, to_dataset_id, to_column, cardinality)`
  - Names are unique case-insensitively per dataset across columns, calculated fields and measures.
- `model_loader.load_model(session, workspace_id) -> SemanticModel` builds the model from datasets' current snapshots plus definitions.
- **Endpoints**, all under `/workspaces/{ws}`:
  - `GET /model` returns datasets with columns (incl. classification), calculated fields, measures and relationships, plus the function list for autocomplete.
  - `POST /formulas/check {dataset_id, formula}` returns 200 `{ok, kind, type, error: {message,start,end}|null}`.
  - `POST /formulas/preview {dataset_id, formula}` returns `{kind, columns, rows}`: 10 rows for a column formula (referenced columns plus result), 1 row for a measure.
  - `POST|PATCH|DELETE /datasets/{id}/calculated-fields[/{fid}]`
  - `POST|PATCH|DELETE /measures[/{mid}]`: rejects a formula whose kind is wrong (a column formula as a measure) with 422 and the explanation; `version` goes up on a formula change.
  - `POST|DELETE /relationships[/{rid}]`: validates columns exist and types match; for `many_to_one`, checks in DuckDB that the target column is unique, else 422 "Each [x] must appear only once in Projects for this to be many-to-one".
  - `POST /query` with a `SemanticQuery` returns `{columns, rows}` (used by M1.4 widgets).
  - Deleting a column, calculated field or measure that others depend on gets 409, listing the dependants.
- [ ] Tests:
  - CRUD happy paths
  - kind mismatch
  - duplicate names
  - dependency 409
  - relationship uniqueness check
  - check endpoint error spans
  - preview for a column and for a measure
  - query endpoint
  - Viewer 403, other workspace 404
  - audit rows
- [ ] Commit `feat(api): SEM-1 SEM-2 FRM-5 semantic model API with formula check and preview`

### Task 6: Web model editor with formula autocomplete, inline errors and preview (FRM-5)

**UI:**
- Home: a "Model" link for Owner, Editor and Steward.
- `/w/:id/model` lists each dataset with columns (type and sensitivity), calculated columns and measures, with "New measure", "New calculated column" and "New relationship" actions.
- Formula editor component:
  - an input with a suggestion list (`role="listbox"`) that opens on `[`, showing columns and measures, or on letters, showing functions; arrow keys plus Enter insert a suggestion;
  - debounced (300 ms) `/formulas/check`, showing the error message under the input and highlighting the error span (`aria-invalid`, error text linked with `aria-describedby`);
  - a "Preview" table from `/formulas/preview`, refreshed after a valid check.
- Measure form: name, description, formula, format (Number, Currency (AED), Percent), decimals. The form is blocked if the formula is not a measure, with the checker's message.
- Relationship form: from dataset/column, to dataset/column, cardinality.
- [ ] Vitest + MSW tests:
  - suggestions open on `[` and insert `[price_aed]`
  - function suggestions
  - an inline error is shown with a span
  - preview renders
  - saving a measure
  - a kind-mismatch message
  - deleting with dependants shows the 409 message
  - axe passes
- [ ] Playwright (the M1 exit needs three measures): upload transactions.csv, then define:
  - `Total Sales = SUM([price_aed])`
  - `Deals = COUNT([txn_id])`
  - `Avg Price = DIVIDE([Total Sales], [Deals])`

  and see each preview value.
- [ ] Commit `feat(web): FRM-5 model editor with formula autocomplete, inline errors and preview`

### Exit check
- [ ] `make lint typecheck test licences` and `make e2e` pass; slow tests pass; CI is green; push to `dev`.
