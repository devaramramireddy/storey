# Storey

*Your data, beautifully told. Just ask.*

No-code builder for website-quality dashboards with a governed, data-only chat assistant. First vertical: real estate.

- What we are building and why: [`docs/PROJECT_PLAN.md`](docs/PROJECT_PLAN.md)
- Architecture decisions: [`docs/adr/`](docs/adr/README.md)
- Threat model: [`docs/threat-model.md`](docs/threat-model.md)

## Quickstart

Prerequisites: [uv](https://docs.astral.sh/uv/), Node 22+ with pnpm 10, and Docker (OrbStack or Docker Desktop with 6–8 GB of memory).

```bash
make install   # creates .env from .env.example, installs Python + JS deps and git hooks
make dev       # starts Postgres, Valkey, Keycloak, LiteLLM in Docker, migrates, runs api + worker + web
```

Then open http://localhost:5173, choose **Create an account**, and create your first workspace.

Published dashboard chat uses the local model configured through LiteLLM. For local development,
start Ollama and install the configured model once:

```bash
ollama serve
ollama pull llama3.2:3b
```

`local-small` is the default and makes no paid API calls. To compare answer quality with the
optional low-cost OpenAI route, create a restricted project key, put it only in your untracked
`.env`, and change the model:

```dotenv
OPENAI_API_KEY=your-new-key
STOREY_CHAT_MODEL=openai-test-small
```

Restart `make dev` after switching. Never commit or paste a real API key into source or chat.

| Service | URL |
|---|---|
| Web app | http://localhost:5173 |
| API (OpenAPI docs at `/docs`) | http://localhost:8000 |
| Keycloak admin (user `admin`, password from `.env`) | http://localhost:8080 |
| LiteLLM gateway | http://localhost:4000 |

## Everyday commands

| Command | What it does |
|---|---|
| `make lint` | ruff, ESLint and Prettier checks |
| `make typecheck` | mypy (strict) and tsc |
| `make test` | pytest (needs `make infra-up`) and Vitest |
| `make e2e` | Playwright end-to-end tests, including the M1 exit flow (needs `make infra-up && make migrate`) |
| `make infra-up` / `make infra-down` / `make infra-check` | manage the Docker dev stack |
| `make migrate` | apply Alembic migrations |
| `make samples` | regenerate the synthetic real estate datasets |

## Try it with sample data

Synthetic files (no real people or companies) are in `samples/real-estate/data/`:

| File | What it shows |
|---|---|
| `storey-showcase.xlsx` / `showcase-deals.csv` | **Start here.** 6,000 deals with 43 columns: every column type, geography and property hierarchies, true/false flags, money, empty cells, quasi-identifiers and synthetic personal data, plus Communities and Agents lookups for relationships |
| `storey-sample.xlsx` | One sheet per table: Projects, Listings, Transactions, Leads |
| `transactions.csv` | 20,000 sales (price, unit type, bedrooms, date) |
| `listings.csv`, `projects.csv` | More tables to relate in the model |
| `leads.csv` | Synthetic personal data (names, `@example.com` emails, `+971 50 000` phones) to see PII detection |
| `storey-edge-cases.xlsx` | Merged headers, several tables per sheet, totals rows, Excel serial dates |

1. **Upload data** → choose `storey-sample.xlsx` → pick the Transactions sheet → **Create dataset**. Repeat for Leads.
2. Open Leads: personal data is flagged. Check the columns and choose **Mark all as reviewed**.
3. **Model** → add measures, for example `SUM([price_aed])`, `COUNT([txn_id])`, `DIVIDE([Total Sales], [Deals])`.
4. **New dashboard** → add a KPI, bar chart, filter and a second page. Changes save automatically.

## Publishing

In the editor choose **Publish**:

- **Who can see it:** workspace members, invited people (by email), or public (anyone with the link).
- **Minimum group size:** groups with fewer rows than this (at least 5) are hidden.
- **Check privacy** blocks restricted, personal or unreviewed columns that would be shown, and asks you to confirm tables that list individual rows.

Publishing precomputes every chart for every filter choice (ADR 0016), so viewers never query your data. Public links are `/p/<slug>`; invited and private links are `/v/<slug>` and need sign-in. **Unpublish** removes the published data at once.

Owners can enable dashboard chat and set its monthly token budget from the publish dialog. Published
chat can use only the aggregate widget series frozen into that publication. It cannot open source
files, create new groupings or query fields that are absent from the published dashboard (ADR 0017).

## Layout

```
apps/api       FastAPI service          apps/worker   Arq background jobs
apps/web       React builder/viewer     infra/        Docker, Keycloak realm, LiteLLM config
samples/       synthetic datasets       tests/e2e     Playwright tests
docs/          plan, ADRs, threat model
```

## Notes

- Google sign-in is configured but disabled in dev. To enable it, add a Google OAuth client in the Keycloak admin console (realm `storey` → Identity providers → google).
- Never commit secrets or real customer data. gitleaks runs in pre-commit and CI.
- Only permissive licences (MIT, Apache 2.0, BSD). See ADR 0009 for why we use Valkey and asyncpg.
