# Synthetic real estate samples

Invented data for demos, tests and the M1 exit check. Nothing here describes real
people, companies or properties. Regenerate with `make samples` (fixed seed
`20261129`, byte-for-byte reproducible).

| File | Rows | Columns |
|---|---|---|
| `data/projects.csv` | 40 | project_id, name, developer, community, launch_date, units_total, status |
| `data/listings.csv` | 3,000 | listing_id, project_id, unit_type, bedrooms, area_sqft, asking_price_aed, listed_date, status |
| `data/transactions.csv` | 20,000 | txn_id, project_id, unit_type, bedrooms, area_sqft, price_aed, txn_date (2023-01 to 2026-10), status, buyer_nationality |
| `data/leads.csv` | 5,000 | lead_id, full_name, email, phone, source, project_id, created_at, stage |
| `data/storey-sample.xlsx` | all four | one clean sheet per table |

Notes for privacy testing:

- `leads` contains synthetic PII (names, `@example.com` emails, `+971 50 000 xxxx` phones). Use it to exercise PII classification (ING-5) and the publish check (PUB-3).
- `buyer_nationality` is a quasi-identifier with some small groups, useful for k-anonymity suppression tests.
- Prices follow a per-community price per sqft with about 8% yearly growth and ±15% noise.

M1 will add a second workbook with Excel edge cases (merged headers, several tables per sheet, totals rows, dates stored as numbers).
