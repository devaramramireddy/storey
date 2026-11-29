# M1.2 Column Classification and PII Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Approval:** Covered by the user's "go ahead until all M1 finish" (2026-11-29).

**Goal:** Every column is classified on upload as `public`, `internal`, `confidential` or `restricted`, with any detected PII type. An Owner, Editor or Steward reviews and overrides it on a dataset page.

**Architecture:** A new pure package, `packages/privacy`, detects PII from column names and sample values, using rules with validation such as checksums. Detection runs while the worker builds the schema proposal, so the confirm screen can already show "Sensitive" badges. When a snapshot is built, the results land in a `dataset_column` table: classification belongs to the dataset, not the snapshot, so user overrides survive new versions. A dataset page lists the columns with editable classification. Lowering a level below what was detected requires a reason, and both the change and the reason are audited.

**Tech Stack:** Python with `phonenumbers` (Apache-2.0) for phone validation; React.

**Spec:** `docs/PROJECT_PLAN.md` §7.2 ING-5, §7.6 PUB-3 (consumer in M1.5), §8.2, AUTH-3, AUTH-5.

## Global Constraints

- **Levels:** `public < internal < confidential < restricted`. A column with no detected PII defaults to `internal`; `public` is always an explicit user choice.
- **PII types and default levels:**
  - restricted: `national_id`, `passport`, `iban`, `credit_card`
  - confidential: `name`, `email`, `phone`, `address`, `date_of_birth`, `ip_address`
  - `quasi_identifier: true`, level stays `internal`: nationality, gender, age
- **Detection threshold:** a value-based detector fires when at least 80% of non-empty sampled values match. A header-only match (for example `full_name`) fires with confidence `medium`; header plus values fires with `high`.
- Detection never sends data anywhere; it runs locally in the worker.
- Lowering a column below its detected level requires a `reason` of 5–500 characters. Every change is audited as `column.classify` with old and new values and the reason.
- Classification belongs to the dataset. A new version keeps user-set values for columns with the same name; new columns get detection.
- Only permissive licences are allowed, and `make licences` must pass.

## Review Focus

1. **Detector false positives.** Prices, row IDs, phone-like numeric codes and dates must not be flagged as `national_id`, `credit_card` or `phone`. Checksums or validation are required. Test in Task 1.
2. **Arabic headers.** Columns named in Arabic (`الاسم` for name, `البريد الإلكتروني` for email, `رقم الهاتف` for phone) must be recognised. Test in Task 1.
3. **Silent downgrades.** Marking a detected email column `public` without a reason must get a 422, and with a reason it must be audited. Test in Task 3.
4. **Override survival.** A user's override must survive a new upload to the same dataset, while a column that disappears and comes back is re-detected. Test in Task 2.
5. **Viewer access.** A Viewer must not see column classifications or the dataset page at all. Test in Task 3.

---

### Task 1: `packages/privacy` detectors (ING-5)

**Files:** `packages/privacy/pyproject.toml`, `src/storey_privacy/{__init__,levels,detect}.py`, `tests/test_detect.py`; `docs/adr/0014-pii-detection-rules.md`; `docs/PROJECT_PLAN.md` §9.2 (PII detection row)

**Interfaces:**
- `Level = Literal["public","internal","confidential","restricted"]`, `LEVELS` ordered, `level_rank(level) -> int`
- `PiiType = Literal["name","email","phone","national_id","passport","iban","credit_card","address","date_of_birth","ip_address"]`
- `@dataclass Detection(level: Level, pii_type: PiiType | None, quasi_identifier: bool, confidence: Literal["high","medium","none"], reasons: list[str])`
- `detect_column(name: str, values: Sequence[str | None]) -> Detection`
- Value detectors:
  - email: RFC-lite regex
  - phone: `phonenumbers.is_valid_number`, defaulting to region AE
  - Emirates ID: `784-YYYY-NNNNNNN-C`, with or without dashes, Luhn-valid
  - IBAN: ISO 13616 mod-97 check
  - credit card: 13–19 digits, Luhn-valid, known prefixes
  - IPv4 and IPv6 addresses
- Header detectors, English and Arabic, case and punctuation insensitive: name/full name/first/last/customer/buyer/owner name, email, phone/mobile/tel, address/street, dob/date of birth/birth date, passport, emirates id/national id, iban, card; quasi-identifiers: nationality/gender/sex/age.

ADR 0014: rules with validation for tabular PII, behind the `detect_column` interface. Presidio (MIT) is deferred to free-text columns and the chat output filter in M2, because it needs a spaCy model and suits prose. PROJECT_PLAN §9.2 is updated to match.

- [ ] Tests:
  - each detector, positive and negative
  - Luhn and mod-97 failures are not flagged
  - a `price_aed` integer column, a `txn_id` column and an ISO date column are `internal`, with no PII
  - sample `leads.csv`: full_name → name/confidential, email → email/confidential (high), phone → phone/confidential (high), lead_id → internal
  - `transactions.buyer_nationality` → internal with quasi_identifier
  - Arabic headers
  - an empty column is internal
  - a 79% email match does not fire, 80% does
- [ ] Commit `feat(privacy): ING-5 PII detectors and classification levels`

### Task 2: Detection in proposals, `dataset_column` table, worker wiring (ING-5)

**Files:** `packages/ingest/src/storey_ingest/{schema,propose,excel}.py` (ColumnProposal gains `classification`, `pii_type`, `quasi_identifier`), `apps/api/alembic/versions/0003_dataset_columns.py`, `apps/api/src/storey_api/models.py`, `apps/worker/src/storey_worker/jobs.py`

**Interfaces:**
- `ColumnProposal.classification: str = "internal"`, `pii_type: str | None = None`, `quasi_identifier: bool = False`, filled by `detect_column(original_name or name, sample_values)` over the full inference sample, not just the 5 shown samples.
- Model `DatasetColumn(dataset_id, name, type, classification, pii_type, quasi_identifier, detected_classification, detected_pii_type, source: "detected"|"user", reviewed: bool, updated_by null, updated_at)`, primary key `(dataset_id, lower(name))`.
- `build_snapshot`: for each included column, upsert `DatasetColumn`. If a row exists with `source == "user"`, keep the user's classification and update only `detected_*` and `type`. Otherwise write the detection with `reviewed = (pii_type is None)`. Rows for columns not in the new snapshot are deleted, so they are re-detected if they come back.
- [ ] Tests:
  - the leads proposal carries classifications
  - building creates `dataset_column` rows with detected values; PII columns get `reviewed = false`
  - a user override survives a second upload while `detected_*` refreshes
  - a removed and re-added column is re-detected
- [ ] Commit `feat(worker): ING-5 classify columns on upload and keep overrides across versions`

### Task 3: Classification API (ING-5, AUTH-3, AUTH-5)

**Interfaces:**
- `GET /workspaces/{ws}/datasets/{id}` (Owner/Editor/Steward) → `DatasetDetail {id, name, pinned, current_snapshot, columns: [{name, type, classification, pii_type, quasi_identifier, detected_classification, detected_pii_type, source, reviewed}], needs_review: int}`
- `PATCH /workspaces/{ws}/datasets/{id}/columns/{name}` (Owner/Editor/Steward), body `{classification: Level, pii_type: PiiType | null, reason?: str}`:
  - 422 if `rank(new) < rank(detected)` and the reason is missing or shorter than 5 characters, with the message "Explain why this column is less sensitive than detected";
  - 404 for an unknown column;
  - on success sets `source = "user"` and `reviewed = true`, and audits `column.classify` with details `{column, from, to, pii_from, pii_to, reason}`.
- `POST /workspaces/{ws}/datasets/{id}/columns/review` marks every remaining column as reviewed without changes (Owner/Editor/Steward); audit `dataset.review`.
- `DatasetOut` in the list gains `needs_review: int`.
- [ ] Tests:
  - detail shows classifications
  - a downgrade without a reason gets 422; with a reason it gets 200 plus an audit row containing the reason
  - an upgrade needs no reason
  - an unknown column gets 404
  - a Viewer gets 403 on detail and patch
  - another workspace gets 404
  - review-all clears `needs_review`
  - an invalid level gets 422
- [ ] Commit `feat(api): ING-5 column classification review and overrides`

### Task 4: Web: sensitivity badges, dataset page, review flow

**UI:**
- Confirm screen: a badge next to each column with a detected PII type, for example "Personal data: email" or "Restricted: Emirates ID".
- Home dataset row: a link to the dataset page, plus "N columns to review" when `needs_review > 0`.
- `/w/:id/datasets/:datasetId`:
  - a banner when review is needed: "We found personal data in this dataset. Check each highlighted column.";
  - a table of columns: name, type, a classification select (four levels with plain descriptions), a PII type select (including "None"), and a "detected" hint when the value differs from detection;
  - when a select would lower a column below its detected level, a dialog asks "Why is this column less sensitive?" and needs at least 5 characters before saving;
  - a "Mark all as reviewed" button.
- Labels: `public` "Public: fine to show anyone", `internal` "Internal: your workspace only", `confidential` "Confidential: personal or sensitive", `restricted` "Restricted: never published".
- [ ] Vitest + MSW tests:
  - badges on the confirm screen
  - Home shows review count and link
  - the dataset page lists columns
  - an upgrade saves directly
  - a downgrade opens the dialog, and saving with a short reason shows an error
  - mark all reviewed
  - axe passes
- [ ] Playwright: upload `leads.csv`, open the dataset page, see `email` marked Confidential, change `lead_id` to Public, mark all reviewed, and the banner disappears.
- [ ] Commit `feat(web): ING-5 sensitivity badges and column review page`

### Exit check
- [ ] `make lint typecheck test licences` and `make e2e` pass; CI is green; push to `dev`.
