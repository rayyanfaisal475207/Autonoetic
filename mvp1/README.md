# Autonoetic — MVP 1 code

This folder holds the code for **MVP 1: grounded personal memory** and the Pre-MVP engineering foundations it needs. The layout follows the monorepo structure in [`../Autonoetic_Updated_Implementation_Plan.md`](../Autonoetic_Updated_Implementation_Plan.md) (*Repository and Engineering Process*). Later MVPs build on this same tree rather than starting over.

## Where things go

| Folder | Contents | Backlog |
|---|---|---|
| `services/backend/` | FastAPI backend (Python 3.12): API, auth, ingestion, extraction, retrieval and more | Foundation 1, 6, 7; MVP1 1–7 |
| `apps/web/` | Next.js frontend (not scaffolded yet: waiting for the MVP 1 screen designs) | MVP1 1, MVP1 8 |
| `packages/contracts-py/` | Shared Pydantic contracts: API error envelope, events, evidence IDs, proposal schemas | Foundation 6 |
| `eval/` | Evaluation harness, scorers and reports | Foundation 5 onward |
| `tools/mock-providers/` | Mock Google providers with fault injection (Calendar first) | MVP1 7 |
| `prompts/` | Versioned prompt templates (`prompts/{task}/v{n}.md`) | Foundation 5, 8 |
| `config/` | Versioned configuration seeds (YAML) | Foundation 6 onward |
| `fixtures/` | Provider fixtures rendered from **development** synthetic worlds only | Foundation 4 onward |
| `datasets/` | DVC pointers only. **No raw data in git, and never the locked test set.** | Foundation 3 |
| `infra/compose/` | Docker Compose stacks by deployment profile | Foundation 1 |
| `docs/` | ADRs (`docs/adr/`) and runbooks (`docs/runbooks/`) | All |

## Getting started

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.12, and Docker Desktop (for the Compose stack).

```powershell
cd mvp1/services/backend
uv sync                                   # create .venv and install locked dependencies
uv run pytest                             # tests
uv run ruff check .                       # lint
uv run ruff format --check .              # formatting
uv run mypy autonoetic                    # type check
uv run uvicorn autonoetic.api.app:app --reload   # API at http://localhost:8000/api/v1/health
```

Local services (`foundation` profile: PostgreSQL 16, Redis 7 and the API):

```powershell
cd mvp1
Copy-Item .env.example .env               # then edit values; .env is git-ignored
docker compose --env-file .env -f infra/compose/compose.yaml --profile foundation up --build
```

## Working rules

- **Synthetic data only.** Real personal data must not enter this repository, fixtures or tests. Real team data needs the dogfood security gate (decision D-08 in the Gate 1 decision record).
- **No secrets in git.** Use `.env` (git-ignored). CI runs secret scanning on every push and pull request.
- **Commits** follow Conventional Commits, for example `feat(ingestion): add DOCX parser`.
- **Architectural decisions** get an ADR in `docs/adr/` (copy `docs/adr/000-template.md`).
- Each epic must meet the plan's *Definition of Done* before it counts as complete.

## Status

| Epic | Status |
|---|---|
| Foundation 1 — repository and quality controls | Started: layout, backend skeleton, CI, Compose `foundation` profile, ADR/runbook templates |
| Foundation 6 — shared contracts | Not started |
| Foundation 7 — security skeleton | Not started |
| MVP1 1–9 | Not started |
