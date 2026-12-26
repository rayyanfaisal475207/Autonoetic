# M3-24 — PERF-03 on the model PC

Rayyan and Zarsham decided on 2026-12-26 that the backend runs on the model PC, next to the model, to re-measure PERF-03 and PERF-04 (WORK_PLAN M3-24). This page holds the steps for the Claude session on that PC. Give it the whole page.

**Why there:** through the tunnel, first-token p95 is 5.3–6.2 s against the 3 s target, and the tunnel alone costs about 1.4 s per answer (G9). With the backend on the same PC as Ollama, the model time is all that is left.

## Rules

- Commit as rayyanfaisal475207, Conventional Commits ending `Refs: MVP3 M3-24`, with no AI or Claude attribution and no Co-Authored-By line.
- Synthetic data only (ADR 004). Use DEV-01, DEV-02 and DEV-03 only: never VAL, never TEST.
- The model stays Qwen3.5-4B (`qwen3.5:4b`, already pulled on this PC) with the same embedder as the eval (`bge-m3`).
- Keep the tunnel's address and key out of git, reports and the PR.
- When done, remove the containers and the built worlds this run made.

## Steps

1. **Get the code.** Clone `rayyanfaisal475207/Autonoetic` (or `git pull` an existing clone) and check out `main`. Install `uv` and Docker Desktop if they are missing.
2. **Start PostgreSQL and Chroma** as the eval does: `postgres:16-alpine` on port 15432 and `chromadb/chroma:1.5.9` on port 18100, both bound to 127.0.0.1.
3. **Build the three DEV worlds** with the world generator (`mvp1/tools/world-generator`, commands `build` and `build-google`, then `verify` and `verify-google`) into a folder outside git.
4. **Write an env file outside git** like the eval's 4B profile, but pointing at this PC: `AUTONOETIC_LLM_OLLAMA_BASE_URL=http://127.0.0.1:11434` with no API key, and the embedder on this PC. Keep the other settings of the 4B profile (routes, timeout, embed model version and dimension, email section, brief prompt version, answer past filter). Ask Rayyan for that profile's non-secret values.
5. **Run the answers and briefs live**, with an empty cache folder so every call reaches the model:
   ```
   uv run --env-file <env> --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model <dev-01> <dev-02> <dev-03> --server postgresql+psycopg://postgres:<pw>@127.0.0.1:15432/postgres --chroma-url http://127.0.0.1:18100 --cache-dir <empty folder> --parts answers,briefs --conditions C --out-dir <out>
   ```
   Run nothing else on the GPU meanwhile.
6. **Report** under `mvp1/eval/reports/m3-24-perf03-colocated/`: first-token p95 (PERF-03) and full-answer and brief p95 (PERF-04) per world and pooled, next to G9's tunnel numbers, plus the GPU, driver and Ollama version. Copy `results.json` only after checking that it holds no local paths or addresses.
7. **Open a PR** against `main` with `gh`, wait for its checks, and report the link and the numbers. Don't merge it.

**Done when:** the report gives first-token and brief p95 on this PC, and says whether PERF-03 (< 3 s) is met, so target #4 is closed or re-accepted.
