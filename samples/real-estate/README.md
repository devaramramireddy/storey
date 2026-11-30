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
| `data/showcase-deals.csv` | 6,000 | 43 columns covering every column type and dimension kind (see below) |
| `data/showcase-communities.csv` | 11 | community, emirate, tier, developer, base_price_per_sqft, latitude, longitude, established_year, has_metro |
| `data/showcase-agents.csv` | 60 | agent_id, agent_name, agency, licence_year, languages |
| `data/storey-showcase.xlsx` | all three | sheets Deals, Communities, Agents, with real Excel dates, TRUE/FALSE and empty cells |

### Showcase dataset

One wide table built to exercise everything the builder can do:

| Kind | Columns |
|---|---|
| Time | `deal_date` (date, 2022-01 to 2026-10), `closed_at` (date-time, empty unless Closed), `completion_year` |
| Geography (hierarchy) | `emirate` → `community` → `building`, plus `latitude`, `longitude` |
| Property (hierarchy) | `segment` (Residential/Commercial) → `property_type` (8 types), `tier`, `view` |
| Size | `bedrooms`, `bathrooms`, `area_sqft`, `plot_sqft` (empty for apartments), `floor` (empty for villas) |
| Flags (true/false) | `furnished`, `has_parking`, `off_plan` |
| Money and ratios | `listing_price_aed`, `price_aed`, `price_per_sqft`, `discount_pct`, `service_charge_aed`, `commission_pct`, `mortgage_ltv` (empty for cash) |
| Categories | `payment_method`, `buyer_type`, `channel`, `agency`, `status` |
| Quasi-identifiers | `buyer_nationality` (includes groups under 5, to see suppression), `buyer_age_band` |
| Personal data (synthetic) | `buyer_email` (@example.com), `buyer_phone` (+971 50 000 xxxx), `agent_name` |
| Scores | `rating` (1–5), `satisfaction` (5.5–10), `days_on_market` |
| Free text | `notes` (mostly empty; some Arabic and accented text) |
| Keys for relationships | `community` → showcase-communities, `agent_id` → showcase-agents |


Notes for privacy testing:

- `leads` contains synthetic PII (names, `@example.com` emails, `+971 50 000 xxxx` phones). Use it to exercise PII classification (ING-5) and the publish check (PUB-3).
- `buyer_nationality` is a quasi-identifier with some small groups, useful for k-anonymity suppression tests.
- Prices follow a per-community price per sqft with about 8% yearly growth and ±15% noise.

`data/storey-edge-cases.xlsx` holds Excel edge cases (merged headers, several tables per sheet, totals rows, dates stored as numbers).
