# 0014. Rule-based PII detection for tabular columns

- Status: Accepted
- Date: 2026-11-29
- Requirements: ING-5, PUB-3, §8.2

## Context
The plan named Microsoft Presidio for PII detection. Presidio is excellent for free text, but it needs a spaCy language model (tens to hundreds of MB) and named-entity recognition that is slow and noisy on short spreadsheet cells. Our M1 input is tabular: a column has a header and many similar values, which is a stronger signal than any single cell.

## Decision
- `packages/privacy` exposes `detect_column(name, values) -> Detection(level, pii_type, quasi_identifier, confidence, reasons)`.
- **Value rules with validation** fire when at least 80% of non-empty sampled values match:
  - Emirates ID (784 prefix, Luhn), credit cards (prefix and Luhn), IBAN (mod-97), email, IP addresses;
  - phone numbers via `phonenumbers` (Apache-2.0), defaulting to region AE.
  - Validation keeps prices, IDs and dates from being flagged.
- **Header rules** in English and Arabic cover name, email, phone, address, date of birth, passport, national ID, IBAN and card, plus quasi-identifiers (nationality, gender, age).
- **Confidence:** header plus values is `high`; header only is `medium`.
- **Default levels:**
  - restricted: national ID, passport, IBAN, card;
  - confidential: name, email, phone, address, date of birth, IP;
  - everything else is `internal`, and `public` is only ever chosen by a user.
- Presidio (MIT) remains the plan for free text: long text columns and the chat output filter in M2. It plugs in behind the same interface.

## Consequences
- No language model download, and detection takes milliseconds per column.
- Personal names in unlabelled columns (header "Col3", values "Aisha Rahman") are not detected. Users review every column, and PII columns start as "needs review".
- New PII types need a rule and tests.
