# 0015. Classification rules that publishing relies on

- Status: Accepted
- Date: 2026-11-29
- Requirements: ING-5, PUB-3, AUTH-3, AUTH-5

## Context
PUB-3 (M1.5) blocks restricted and PII columns from published extracts. That check is only as good as the classification data behind it. Review of M1.2 found ways to weaken it silently: clearing a detected PII type without a reason, overrides hiding PII that appears in a later version, and pinned snapshots whose columns had no classification.

## Decision
1. **Justified downgrades.** A change needs an audited reason (5–500 characters) when:
   - the level goes below `detected_classification`;
   - a detected PII type is cleared or changed; or
   - the level goes below the minimum for the chosen PII type (restricted for national ID, passport, IBAN and card; confidential for the others).
2. **Restricted is owner territory.** Only a workspace Owner can move a column out of `restricted`, whether it was set by a user or detected.
3. **New evidence reopens review.** When a new version's detection is more sensitive than a user's override, or finds a new PII type, the user's choice stays but `reviewed` becomes false, so the dataset shows "needs review" again.
4. **Classifications describe the live snapshot.** Building a version that doesn't become current (the dataset is pinned) leaves classifications untouched. When pinning or unpinning, any live column without a classification gets one at `restricted`, unreviewed (fail closed).
5. **For PUB-3 (M1.5):**
   - a column with no classification row is treated as restricted;
   - a column with a PII type, user-set or detected, needs an explicit, audited downgrade before it can be exposed unaggregated;
   - columns whose review is pending (`reviewed = false`) block publishing until reviewed.

## Consequences
- Every weakening of protection has a named person and a reason in the audit log.
- Users see more review prompts, which is intended.
- **Known gap:** a user's manual raise on an undetected column is lost if the column is renamed or left out of a version and later comes back. Detection starts again from scratch, and the column is unreviewed only if PII is detected. Planned fix: key overrides on the original header as well as the final name.
