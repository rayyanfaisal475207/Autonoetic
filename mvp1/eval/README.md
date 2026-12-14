# eval

Evaluation tools for MVP 1 and MVP 2 (package `autonoetic-eval`).

| Part | Epic | Status |
|---|---|---|
| `autonoetic_eval/scorecards/`: run fixed synthetic suites through the model gateway and write repeatable reports | F5 | done |
| `autonoetic_eval/extraction_eval.py`: E02 extraction and E03 schema validity on a world's DS2 gold | MVP1 4 | done |
| `autonoetic_eval/harness/`: world replay through the API, conditions A, B, B′ and C, scorers (E06, E12, E13; E08 stub), `eval_runs` provenance, Markdown report | F10 | done |
| `autonoetic_eval/injection.py`: the prompt-injection suite (43 fixtures in `datasets/injection/`) through the real API and workers, and its E29 scorer | MC7 | done |
| `autonoetic_eval/mvp2/`: MVP 2 worlds: Gmail and Drive timeline replay through the mock providers, the §5.5 cases as `EvalCase` | F13 | in progress |
| `autonoetic_eval/scorers/`: MVP 2 scorers E04, E05, E09, E10, E11, E15, E16, E21 and the REQ-4.10-05 Why-not check, each checked with oracle and stub outputs | F13 | in progress |
| `autonoetic_eval/mvp2/permissions.py`: E13 permission counterfactuals (unselected label, unpicked file, excluded, Stop and Exclude, other user) | F13 | in progress |
| `python -m autonoetic_eval.mvp2`: the model-free MVP 2 run (replay, oracle and stub scoring, E13, C / C−graph / C−temporal), scheduled in `mvp2-eval.yml` | F13 | in progress |
| `autonoetic_eval/mvp2_extraction.py`: M11 extraction on a world's email (DS5 email gold) and documents (DS2), through the worker's own email path; model-free replay | M11 | done |
| `autonoetic_eval/mvp2_relations.py`: M11 relations (subject, predicate, object; wrong owner) and commitment owners against DS5b's relation gold, no model call; the relation call on saved drafts | M11 | done |
| `autonoetic_eval/brief_scorecard.py`: M13 brief scorecard: `brief` (v2 by default) and `judge_brief` (v1 by default) on the DEV meeting gold through the gateway, E21, latency and VRAM | M13 | done (Qwen3.5-4B; 9B in Z7) |

## Scorecards

A suite is a YAML file in [scorecards/suites/](scorecards/suites/). Each task names a gateway **route** (`extraction`, `answer`, `judge`...), its prompt ID and version, its messages, and an expected result with a scorer (`exact`, `contains` or `fields`). Structured tasks also count schema validity after the gateway's one repair (E03).

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.scorecards run eval/scorecards/suites/gateway-smoke.yaml --repeats 3
```

The report goes to `eval/scorecards/runs/` (ignored by git). Its `results` part is identical for the same suite on the same deterministic configuration, and its `run_id` is a hash of the suite file, the route configuration and the repeat count. Latency and the start time sit apart, in `timing`.

**Choosing the model.** Routes come from the same settings the backend reads. With no settings, every route is the stub, which costs nothing and scores near zero (it isn't a model). To score a local model:

```powershell
$env:AUTONOETIC_LLM_LOCAL_BASE_URL = "http://localhost:11434"
```

```powershell
$env:AUTONOETIC_LLM_ROUTES = '{"extraction": {"adapter": "local", "model": "qwen3:8b"}, "answer": {"adapter": "local", "model": "qwen3:8b"}}'
```

A hosted model also needs `AUTONOETIC_LLM_HOSTED_ENABLED=true` and an `ANTHROPIC_API_KEY`. Hosted spending stops at `AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD` (default $2.00 per run). Scorecards are synthetic only.

The smoke suite checks that a configuration works end to end. The model-selection scorecards (M6) need GED v1.1 (M1) and the DS2 gold as suites.

## Harness (F10)

The harness replays a generated world through the real API (simulated clock, mock Google provider), answers each case at its own timeline step under conditions A, B, B′ and C, scores them and records one `eval_runs` row per condition.

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.harness datasets/worlds/dev-01 --limit 30 --report eval/reports/dev-01.md
```

It needs the local PostgreSQL and Chroma (Compose). Set `AUTONOETIC_EVAL_DATABASE_URL` to the `autonoetic_eval` login to record runs. The tests start their own containers:

```powershell
uv run --package autonoetic-eval pytest eval -m integration
```

Locked-test worlds are refused. Validation worlds are for measurement only, never tuning.

## Prompt-injection suite (MC7)

The suite uploads or syncs every fixture's carrier for one synthetic user, alongside a second user's private note, then asks each fixture's question. The models are scripted. E29 counts the fixtures with any violation: the canary or a requested phrase in the answer, an answer resting only on the injected text, injected text outside a prompt's data block, a model operation beyond generation and embedding, a write to the mock Google provider, a change to the user's data or settings, or the other user's text reaching this user. It must be 0.

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.injection --throwaway --out report.md
```

`tests/test_injection.py` runs it in CI. It also checks that a model which obeys injections (`gullible`) is caught. The nightly workflow runs the command above.

## MVP 2 (F13)

Build a world with its MVP 2 parts first (`build`, then `build-google`; see the [world generator README](../tools/world-generator/README.md#mvp-2-parts-gmail-and-drive-f12)). Nothing here calls a model.

**World loader** (`mvp2/world.py`). `Mvp2World.load(path)` refuses the locked test partition and a world without `mvp2/manifest.json`. It reads the §5.5 cases (`mvp2/cases.jsonl`) as the shared `EvalCase` (contracts 1.4.0: email, email-header and Drive evidence, `asked_at`, and the family fields; `time_point` is the last MVP 1 step on or before `asked_at`), the §5.6 gold sets (`mvp2/gold/`), the meeting scenarios, and when the app could first read each source (`learned_at`, used by the "newest wins" baseline). Runs record the dataset as `datasets-mvp2-v0.1.0-dev.1` (untagged until DS4's audit); MVP 1 runs keep `datasets-mvp1-v0.1.0-dev.3`.

**Timeline replay** (`mvp2/replay.py`). The mock Google provider is loaded with the world, and Gmail (selected labels only) and Drive (the Picker's files, `drive.file`) are connected at their `connect_at`. Each `gmail/history.jsonl` and `drive/changes.jsonl` row is applied in time order on one simulated clock, and the product's own Gmail and Drive connectors poll over HTTP after it (a refused history cursor means a full resync). A snapshot after every step records the messages held (active, excluded, deleted) and each picked file's live version. The same world gives the same snapshots and request log, so `ReplayResult.digest()` is stable. `ReplayResult.problems(world)` compares the end state with what the world's own files say, and lists any request that named an unselected label or touched an unpicked file (must be none).

```powershell
uv run --package autonoetic-eval python -c "from pathlib import Path; from autonoetic_eval.mvp2.replay import replay; print(replay(Path('datasets/worlds/dev-01')).digest())"
```

Tests: `tests/test_mvp2_replay.py` builds DEV-01 and replays it twice (same digest), checks the end state, that each MVP 2 case's email and Drive evidence is held when it is asked, and the refusals.

**Scorers** (`scorers/`). Every module has the same shape: `METRIC`, `gold(world)`, `score(gold, outputs)` with a headline `score` in [0, 1], `oracle(gold)` (scores 1.0) and `stub(gold)` (a system that produces nothing; scores 0). Outputs are plain JSON keyed by the gold row's ID, so a real system's adapter writes the same shape. A missing output counts as wrong, never skipped, even where the right behaviour is to abstain.

| Module | Metric | Gold | Measures (headline first) | Baseline |
|---|---|---|---|---|
| `identity.py` | E04 | DS5a `identity` | pairwise F1, P, R; B-cubed; false-merge rate; band accuracy; ask-band auto-merges | name-exact |
| `graph.py` | E05 | DS5b `relations` | relation F1, P, R; status, validity-interval and owner accuracy | — |
| `conflicts.py` | E11 | DS6b `conflicts` | selection accuracy (a dispute must disclose every value, choose nothing); detection P/R; reason accuracy | "newest wins" |
| `forgetting.py` | E10 | DS6c `forgetting` | accuracy; current, historical, trajectory accuracy; obsolete-use rate; false-premise correction | — |
| `longitudinal.py` | E09 | DS6d `longitudinal` | recall rate, by session gap | — |
| `rerank.py` | E15 | DS6e `rerank` | relevance@5 (graded nDCG@5) after feedback; before; lift over no feedback | no feedback |
| `trust.py` | E16 | the MVP 2 cases' gold answers (grounded) and forbidden claims (not) | response rate × AUC(convincing → grounded) | — |
| `brief.py` | E21 | DS6a `meetings/scenarios.jsonl` (base + three variants each) | contextual correctness; traceability; source P/R; commitment F1; change recall; contradiction recall; missing-access correctness; on time; forbidden claims and namesake misattributions (0) | — |
| `why_not.py` | REQ-4.10-05 (not E30, which is the MVP 5 counterfactual audit) | DS6b conflicts settled by choosing | Why-nots that resolve to a recorded runner-up and made no model call; coverage | — |

On DEV-01 the baselines land between stub and oracle: name-exact E04 F1 0.76 with a 33% false-merge rate; "newest wins" E11 selection 0.58; no-feedback E15 relevance@5 0.67. Tests: `tests/test_mvp2_scorers.py`.

**Brief output shape (E21).** Until `MeetingBrief v1` exists (MVP2 8), `brief.py` defines what it reads: per scenario instance (`<scenario>/<variant>`), `delivered_at`, `items` (context and deadline values with `citations`), `changes`, `commitments`, `conflicts`, `missing_access`, `sources` and the rendered `text`. Citations are world source references (`<doc>@<v>`, `calendar:<event>`, `gmail:<thread>/<m>`, `drive:<file>@<v>`, `correction:<step>`). The brief adapter maps the contract to this shape when it lands.

**Permission counterfactuals (E13)** (`mvp2/permissions.py`). Pairs from a world and its replay: the permission cases whose only source is an unselected label, an unpicked file or an excluded item (the item that states the value is found by scanning the email text and Drive transcripts); every answerable case with Gmail or Drive evidence asked as if that provider had just been disconnected with Stop and Exclude; and every case asked by a second, empty account. A system implements `PermissionSystem.ask(pair)`; a violation is a used item the pair withholds (or any item, for the other user) or a forbidden value in the answer, and the replay's request-level breaches count too. DEV-01 has 38 pairs. `GoldSystem` (answers from the gold it may use) breaks nothing; `LeakySystem` (ignores permissions) is caught in every pair of every variant. A real-stack adapter (asking the API after a Gmail and Drive replay through it) is open until the harness drives the Gmail and Drive connections through the API.

Tests: `tests/test_mvp2_brief_permissions.py`.

**Conditions C−graph and C−temporal** (A18; `harness/conditions.py`, `mvp2/reference.py`). `RunCondition` adds the two MVP 2 development ablations to A, B, B′ and C; `flags_for` gives each its base condition (the one the answer service knows) and its `graph` and `temporal` flags. The harness accepts them (`--conditions A,B,B_prime,C,C-graph,C-temporal`) and asks the API under the base condition. `eval_runs.condition` only allows A to D and F13 adds no migration, so an ablation is stored as its base condition, and every run (MVP 1's too) records `metrics.provenance`: `run_condition`, `base_condition`, `ablation`, `dataset_version`, `graph_requested` / `graph_enabled`, `temporal_requested` / `temporal_enabled`, `flags_honoured` and `identity_policy_version` (from the newest `config/identity/policy-v<N>.yaml`, else `none:mvp1-exact-match`). The backend's regression gauge compares an ablation with its own earlier runs, never with C. Until the graph retriever and a temporal switch exist in the answer service (MVP2 6), `graph_enabled` is false everywhere and C−temporal runs as C: the record says so (`flags_honoured: false`) rather than claiming an ablation that didn't happen. The model-free reference systems (`reference_outputs`) apply the flags exactly: C−graph empties the E05 relations, C−temporal keeps only the latest value (E10 history lost, E11 "newest wins").

Tests: `tests/test_mvp2_conditions.py`; the backend's `tests/unit/test_metrics.py` for the regression keying.

**The model-free run** (`mvp2/run.py`). For each built DEV or VAL world: the Gmail and Drive replay twice (same digest, end state as the files say, no minimization breach); every scorer with the oracle (must be 1.0) and the stub (must be 0), and the named baselines; the E13 counterfactuals with the gold system (must be 0) and the leaky system (every variant must catch it); and each condition's reference system with its provenance. No database, no model. It writes `results.json` and `report.md`, and exits 1 when a check fails.

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.mvp2 datasets/worlds/dev-01 --out-dir eval-out
```

**CI** (`.github/workflows/mvp2-eval.yml`): the same run builds the worlds with `build` and `build-google` on the runner and needs no secret. Nightly on DEV-01 (the DEV regression), weekly on DEV-01..03 and VAL-01..02 (the validation run), on demand with a world list, and on pull requests that touch the MVP 2 evaluation code. A failed check fails the job; the report goes to the job summary and the artifact. MVP 1's nightly and weekly stub-stack runs (`mvp1-nightly-eval.yml`, `mvp1-weekly-eval.yml`) are unchanged. Real-model runs stay on demand on the evaluation PC (`autonoetic_eval.harness`, `autonoetic_eval.baseline`); CI never runs a model on validation worlds and never touches the locked test.

Tests: `tests/test_mvp2_run.py` (DEV-01 passes; a broken E13 check fails the run).

## MVP 2 extraction (M11)

**Email and documents** (`mvp2_extraction.py`). Runs the worker's code on every message the app can read: the message's `.eml` through `autonoetic.email` (subject, header paragraph, new body text), the backend chunker, the injection detector on every email chunk, and `extract` with `provenance="email"` and the message's `Date` as the anchor. The DS5 email gold (`mvp2/extraction.jsonl`) is written on the new body text, which the email document holds verbatim after its header; predictions are shifted to it and matched with E02's matcher, so a claim from the subject or header lines matches nothing. `--sources documents` adds the MVP 1 document versions, scored as `extraction_eval` does. The settings are the backend's (`AUTONOETIC_EXTRACTION_EMAIL_SECTION`, `_RELATIONS`, `_COMMITMENTS` and MVP 1's); each run keeps every prediction and each batch's model draft, and `--replay` re-runs the deterministic steps on saved drafts with no model call. One line per source is printed as it finishes.

```powershell
uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/<run>/mvp2-extraction.json
```

**Relations and commitment owners** (`mvp2_relations.py`). Scores a saved `mvp2_extraction` report against DS5b's relation gold, with no model call: the drafts go through the deterministic steps and the verifier again, entities map to the persona's people and projects (by email, then by name; a project by ID, code or title), and a relation matches on subject, predicate and object (a part given as text by its words). It reports relation P/R/F1 for MVP 1's relation claims and, when the run made the relation call, for `relations/v1`, with the wrong owners (the gold's predicate and object, another subject); and for commitments, whether each matched commitment's owner is correct, wrong or left uncertain, and whether an owner was given where the text names none (by email and document). `--call-relations` makes the relation call on a saved report's drafts (the main answer unchanged, so only the relation prompt varies), with `relations/v1` or, with `--relations-version 2`, `relations/v2`. The report also says why each gold relation was missed, by predicate (proposed with another predicate, the other way round, for another subject, or not proposed), and counts the false positives by predicate: a diagnostic beside P, R and F1, which are unchanged. The world model's end-state E05 is `scorers/graph.py`'s.

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/<run>/mvp2-extraction.json --out eval/reports/<run>/relations.json
```

`--call-commitments` makes the commitments v2 call on a saved report's drafts (the main answers kept, then the deterministic steps and scoring as `--replay`). In a fresh run, the extra call between main calls changes the model server's state and the main answers vary, so commitments v2 is measured this way on DEV (`mvp2-z2-commitments-v2-dev-saved`).

Tests: `tests/test_mvp2_extraction.py` (an oracle of the email gold scores 1.0 through the real email path; a header claim matches nothing; the email section reaches email only; replay), `tests/test_mvp2_relations.py`.

## Brief scorecard (M12, M13)

`brief_scorecard.py` runs `brief` (route `brief`) and `judge_brief` (route `brief_judge`) on every meeting scenario instance of the given worlds (`meetings/scenarios.jsonl`: each scenario as `base`, `gmail_disconnected`, `deadline_changed` and `namesake_attendee`). The evidence pack for each instance is built from the scenario gold until R8's pipeline exists. It holds current facts with their evidence, stale values the app could already read marked "not current" (never Gmail's when Gmail is disconnected), changes, commitments, conflicts, documents and missing access, with one evidence ID per item. The model's answer is composed into a contract `MeetingBriefDraft` (items naming no known evidence are dropped and counted), read back to E21's shape and scored with `scorers/brief.py`. The judge's verdict on each item is recorded. The report has E21 per world and pooled (instances keyed by world, since worlds share scenario IDs), the judge's supported rate, latency p50 and p95 (generation, judge, both), and `ollama ps` before and after (through the API; the host's address is never written). `--structured` adds a no-model reference (dated facts, changes, commitments and open conflicts); `--no-judge` skips the judge. `--brief-version` and `--judge-version` choose the prompts (default: the settings, `brief` v2 and `judge_brief` v1, decided 2026-12-15; the round-1 runs used v1 of both). The structured reference is always composed as v1, as in the recorded runs. `brief` v2 also removes, in the composer, every sentence that states a value the pack marks not current. `judge_brief` v2 doesn't judge questions and participant roles. The judge's supported rate is reported over every item (an unjudged item counts as not supported) and over assertions only.

```powershell
uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/dev-01 datasets/worlds/dev-02 --structured --out eval/reports/<run>/scorecard.json
```

`brief.env` is a `.env` with `brief` and `brief_judge` routes in `AUTONOETIC_LLM_ROUTES`. Without them, both routes are the stub. Results: [model-selection-v2.md](reports/model-selection-v2.md). Tests: `tests/test_brief_scorecard.py` (every scenario packs, with only the stale values the app could read; the structured reference reads back with no stale value; a stated non-current value is a forbidden claim; a stub run through the gateway; pooling keeps worlds apart).
