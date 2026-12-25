# Setting up MVP 1 on a new machine

This guide gets a team member from a fresh clone to a running stack with passing tests. Every command runs from the `mvp1/` folder unless a step says otherwise.

## 1. Install the tools

| Tool | Version | Needed for |
|---|---|---|
| Git | any recent | cloning, commit hooks |
| Python | **3.12** (3.13 is not supported yet) | backend, contracts, mock providers, tests |
| Node.js | **22.12 or newer 22.x** (CI uses the latest 22) | web app and API client |
| Docker Desktop | recent, running | Compose stack and integration tests (testcontainers) |
| uv | 0.11.24 (optional, recommended) | the locked Python workspace (`uv.lock`) |
| DVC | 3.67 or newer (`uv tool install dvc`) | fetching the generated datasets; only for dataset work ([set-up](datasets/README.md#versioning-and-dvc)) |

## 2. Clone and configure

```powershell
git clone https://github.com/rayyanfaisal475207/Autonoetic.git
cd Autonoetic/mvp1
Copy-Item .env.example .env
```

Then edit `.env`:
- replace every `change-me-*` password;
- put a generated key in `AUTONOETIC_TOKEN_KEYS`, as `k1:<key>`. Generate the key after step 3:

  ```powershell
  python -c "from autonoetic.connectors.sdk.crypto import new_key; print(new_key())"
  ```

**Never commit `.env`.** It is git-ignored.

## 3. Python dependencies: pick one route

Both routes install the **same pinned versions**. `requirements.txt` is generated from `uv.lock`, and CI fails if the two differ.

**Route A: uv (recommended).** It creates `.venv` with the exact locked versions:

```powershell
uv sync --all-packages
```

Run tools with `uv run …`, for example `uv run pytest`.

**Route B: plain pip and `requirements.txt`:**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

- On macOS or Linux, use `python3.12 -m venv .venv` and `source .venv/bin/activate`.
- `requirements.txt` installs every third-party package at its locked version, plus the three project packages in editable mode: backend, contracts and mock providers.
- With this route, run tools directly once the venv is active: `pytest`, `ruff`, `mypy`.

## 4. Node dependencies

```powershell
npm ci
```

- This installs the web app and the generated API client, both pinned by `package-lock.json`.
- `.npmrc` turns off npm's automatic peer installs on purpose; see the comment in that file.
- For the end-to-end browser tests only, add `npx playwright install chromium`.

## 5. Run the stack

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml --profile foundation up --build
```

| Profile | What it starts |
|---|---|
| `foundation` | PostgreSQL, Redis, migrations, API (`:8000`), web app (`:3000`) |
| `memory` | `foundation` + Chroma, Celery worker, outbox relay, calendar scheduler |
| `world-model` | `memory` + Neo4j 5 Community (MVP2 3); the graph is used only with `AUTONOETIC_GRAPH_ENABLED=true` |
| `proactivity` | `world-model` + the maintenance worker (MVP3 M3-01): durable per-user scheduled jobs, run from Celery queue `maintenance`; see [scheduled jobs](docs/operations/scheduled-jobs.md) |

Open <http://localhost:3000> and create a synthetic account. The browser only talks to `:3000`, which proxies `/api` to the API.

Host ports (change them in `.env` if they clash): PostgreSQL `55432`, Redis `56379`, API `8000`, web `3000`, Chroma `58000`, Neo4j `57474` (browser) and `57687` (Bolt).

### World-model profile (MVP 2)

Neo4j is a derived store, rebuilt from PostgreSQL; nothing is lost if its volume is removed. It needs about 2 GB of memory, so developers who don't work on the graph keep using `memory`.

1. Set `NEO4J_PASSWORD` in `.env` (8 characters or more). Neo4j keeps the password it first starts with; to change it later, remove the `neo4jdata` volume.
2. Start the stack with the profile:

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model up --build
```

3. Set `AUTONOETIC_GRAPH_ENABLED=true` in `.env` and run the `up` command above again to use the graph: it recreates the API, worker, relay, scheduler and `graph-worker` with the new value (`docker compose restart` keeps the old environment). The `graph-worker` service (Celery queue `graph`) projects changes into Neo4j; with the flag off, or with Neo4j stopped, uploads, syncs and answers keep working, the graph is reported as degraded, and the backlog is drained once Neo4j is back.
4. To fill the graph from data already in PostgreSQL (or to rebuild it), run the backfill; `--user <id>` limits it to one user:

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model run --rm graph-worker /app/.venv/bin/autonoetic-admin backfill --store neo4j
```

   `autonoetic-admin backfill --store chroma --reembed` re-embeds every chunk after an embedding model change. Runbook: `docs/runbooks/neo4j-rebuild-and-reconciliation.md`.

### Proactivity profile (MVP 3)

Everything `world-model` needs (including `NEO4J_PASSWORD`), plus nothing new in `.env`:

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity up --build
```

The scheduler claims each user's due scheduled jobs every 60 seconds and sends them to the `maintenance` queue, which the `maintenance-worker` service runs (the main worker runs it too). `GET http://localhost:8000/readyz` reports the database, Redis and the scheduler; `docker compose ps` shows the API and scheduler health checks. Schedules and what each job does: [docs/operations/scheduled-jobs.md](docs/operations/scheduled-jobs.md).

On Windows, check that `57474` and `57687` are outside the reserved ranges (`netsh interface ipv4 show excludedportrange protocol=tcp`); if not, set `NEO4J_HTTP_HOST_PORT` and `NEO4J_BOLT_HOST_PORT` in `.env`.

## 6. Run the checks

### Backend

Run from `services/backend`, prefixing each command with `uv run` on Route A:

```powershell
pytest
```

```powershell
pytest -m integration
```

(Docker must be running; testcontainers starts PostgreSQL and Chroma.)

```powershell
ruff check . ; ruff format --check . ; mypy autonoetic
```

### Web

Run from `mvp1/`:

```powershell
npm run lint ; npm run typecheck ; npm test ; npm run build
```

```powershell
npm run e2e --workspace @autonoetic/web
```

(The end-to-end tests run after `npm run build` and mock the API in the browser.)

The same checks run in GitHub Actions (`.github/workflows/mvp1-ci.yml`) on every push.

## 7. Changing dependencies

- **Python.** Add or upgrade with uv, then regenerate `requirements.txt` and commit both files together:

  ```powershell
  cd services/backend ; uv add <package>==<version> ; cd ../..
  ```

  ```powershell
  uv export --frozen --all-packages --no-hashes --format requirements-txt -o requirements.txt
  ```

  Without uv, ask someone who has it to update `uv.lock`: `requirements.txt` alone is not the source of truth.
- **Node.** `npm install --workspace @autonoetic/web <package>@<exact version>` updates `package-lock.json`. Versions are pinned exactly (`save-exact`).
- **Release age.** Pin releases that are at least two weeks old. The reasons for the few held-back versions are in `docs/evidence/mvp1-0.md`.
- **API changes.** After changing the API, regenerate the typed client:

  ```powershell
  cd services/backend ; uv run python -m autonoetic.api.openapi_export ../../packages/api-client/openapi.json ; cd ../.. ; npm run generate:api
  ```

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `port is already allocated` | Change the `*_HOST_PORT` values in `.env` |
| `pip` refuses Python 3.13 | Create the venv with Python 3.12 (`py -3.12`) |
| Vitest fails to start, mentioning `undici` or zlib | Node is older than 22.12; upgrade Node 22 |
| Integration tests can't start containers | Start Docker Desktop and wait until it reports running |
| Little space on C: | Point the caches at another drive: `UV_CACHE_DIR`, `PIP_CACHE_DIR`, `npm_config_cache`, `PLAYWRIGHT_BROWSERS_PATH` (user environment variables) |

**Rules:**
- synthetic data only, and never personal Google accounts;
- no secrets in git;
- commits follow mvp1/README.md §10.
