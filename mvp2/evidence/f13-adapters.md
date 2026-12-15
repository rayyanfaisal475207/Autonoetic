# F13 — Scorer adapters for real outputs (R10)

| Field | Value |
|---|---|
| Epic | F13 evaluation harness, R10 (REMAINING_WORK_PLAN.md §3 R10; mvp2/README.md §8 F13, §12) |
| Status | Built and tested locally with scripted models; reranking (E15, E16) is R9's; real-model numbers are Z4's |
| Code | branch `worktree-agent-ab925d3688dc4e19f` from `mvp2/rayyan` at `8539857`: `d1af412` (adapters, real run, coverage), `9065fe3` (provenance test); not pushed, no CI run yet |
| Data | DEV-01 built from its spec (`build`, `build-google`), `datasets-mvp2-v0.1.0-dev.1` (untagged); synthetic only, no model host, no key |

Earlier R10 work, not redone here: E02 email gold (`extraction_eval.py --source email`), the Gmail and Drive replay through the API with E13 (R6: `mvp2/api_replay.py`), the identity adapter and E04 (R3: `adapters/identity.py`, `mvp2/e04.py`), E11 with the product's conflict hierarchy (R4), the contradiction review (R7) and the brief adapter (R8: `adapters/brief.py`).

## What was built

- **Graph adapter** (`eval/autonoetic_eval/adapters/graph.py`, E05). Reads the relation edges (`WORKS_ON`, `MEMBER_OF`, `SUPERVISES`: the latest version of each relationship) and commitments from the canonical graph, the reader the projector, reconciliation and the fallback share, and keeps an edge only when `retrieval.graph.neighbours` reaches its far end from its subject in one hop. With a `GraphRepository` that is Neo4j; without one, or with Neo4j down, it is the PostgreSQL fallback traversal (the tests use the fallback, so no Neo4j container). Each relation is its `relationships` version (predicate as the subject states it, qualifier, status, validity, owner); each commitment its row (owner, also while uncertain; `possible` when the owner is uncertain or unknown, `former` when every source item it came from is gone).
- **World references from the tables** (`adapters/refs.py`, `DbRefs`). The `WorldRefs` the brief adapter needs, read under the user's RLS: a chunk, a fact version (its newest supporting evidence) or a calendar event becomes `<doc>@<v>`, `gmail:<thread>/<m>`, `drive:<file>@<v>` or `calendar:<event>`; a fact version becomes the world fact and value; an entity (through redirects) the world person; a stored commitment the world commitment.
- **Why-not adapter** (`adapters/why_not.py`, REQ-4.10-05). Turns `GET /why-not/fact_version/{id}` into the scorer's output: the first recorded `runner_up` (else `replaced`) value that differs from the chosen one, its sources placed by `DbRefs`, and the reported model calls. A 404 is a missing Why-not.
- **World-model run** (`mvp2/world_model.py`, PostgreSQL only). E11's replay (oracle extraction through the product's world-state code) plus: each ledger commitment proposed through `upsert_commitment` when its first source arrives, cited to that source's chunk; E11 observed at each gold conflict's moment; the Why-not of each settled conflict asked there through the API; "Prepare me" (`POST /briefs` with the scripted brief model, then `GET /briefs/{id}`) for each base meeting scenario at its delivery time; E05 from the graph at the end. A relation's object entity is named by its world ID here (the ledger's display is sometimes the subject's name: "Hira Siddiqui" states both `hira member_of fyp` and `society supervised_by hira`), through a new `Replay._value_entity` hook; E11's own replay is unchanged.
- **Real run and recording** (`mvp2/real_run.py`). Scores E05, E11, E21 (base instances) and the Why-not check from the world-model part; with a Chroma URL also E04 (identity tables after the API replay) and E13 (Gmail and Drive through the API). Records one `eval_runs` row (condition C, dataset `datasets-mvp2-v0.1.0-dev.1`) with every score in `metrics.scorers` and `metrics.provenance`: `harness.runs.provenance` plus `outputs: product`, `model: scripted`, `graph_via`, `parts`, `brief_instances: base`. The checks that fail a run are the invariants and the plumbing (E13 = 0, no model call in a Why-not, every API call succeeded, every brief citation and graph entity placed); targets are not checked (Z4).
- **F13 runner** (`mvp2/run.py`): `--server URL` scores the real run for each world in a fresh database next to the model-free checks (its checks join the world's), `--chroma-url` adds the API part, `--coverage` prints the table below. `harness.runs.dataset_version` takes the dataset version (MVP 2 runs record theirs, not MVP 1's).
- **Coverage table** (`mvp2/coverage.py`): every §12 row with the adapter that scores it from a real run, or why not.

## Tests and runs

Tests (`mvp1/eval`):

- `tests/test_mvp2_adapters.py` (unit, 7): the Why-not adapter (runner-up before replaced, the chosen value's own earlier copy skipped, sources placed or `unresolved:`, no Why-not without another value) and its scores; world references; the real run's checks catch failed API calls, unplaced citations, a Why-not model call and an E13 violation; the coverage table lists all 28 §12 requirements and every real-run row has a part and an output the run produces; `--coverage`.
- `tests/test_mvp2_real_run.py` (`-m integration`, 3, runs in CI's eval integration step): DEV-01's world-model part scores E05, E11, E21 and the Why-not check from the product with every check passing; the recorded `eval_runs` row has condition C, status `succeeded`, the MVP 2 dataset version and `metrics.provenance` (run and base condition C, `outputs: product`, `model: scripted`, `graph_via: [postgres]`, `parts: [world_model]`, graph requested and enabled, flags honoured, `identity-policy-v1`), equal to what the run returned; the runner with `--server` passes and reports the real run.

Gate (this PC, 2026-12-13, PostgreSQL 16 and Chroma 1.5.9 containers started for this run only):

| Check | Command (from `mvp1`) | Result |
|---|---|---|
| ruff check, ruff format --check | `uv run ruff check .`, `uv run ruff format --check .` | clean |
| mypy (eval) | `cd eval && uv run mypy autonoetic_eval` | no issues, 57 files |
| Eval unit tests | `cd eval && uv run pytest` | 99 passed, 21 deselected (57 s) |
| Real run and provenance (`-m integration`) | `uv run pytest tests/test_mvp2_real_run.py tests/test_mvp2_conflict_replay.py -m integration` | 4 passed (3 min 16 s; the 3 R10 tests and E11's replay test after them, to show the session database survives) |
| Full real run through the runner, both parts | `python -m autonoetic_eval.mvp2 dev-01 --conditions C --server … --chroma-url …` | exit 0, all checks passed, 13 min 32 s; recorded `eval_runs` row with `parts: [world_model, api]` |

Not run (RAM shared with R9): the full eval integration suite, the backend suites (no backend change) and the world-generator suite.

## Results on DEV-01 (scripted models, oracle extraction)

| Metric | Adapter | DEV-01 | Notes |
|---|---|---|---|
| E05 relations | graph (PostgreSQL fallback) | F1 1.0 (P 1.0, R 1.0); status 0.96, validity 0.92, owner 1.0 | 50 gold relations and commitments; 34 commitments proposed, 0 never stated |
| E11 conflicts | world state | selection 1.0, detection R 1.0 / P 0.923, reason 1.0 | same as R4's replay |
| REQ-4.10-05 Why-not | `GET /why-not` | 0.909: coverage 1.0, resolved 0.909, model-call free 1.0 | 11 settled conflicts |
| E21 briefs (base) | `GET /briefs/{id}` | contextual correctness 0.5; traceability 0.23; source P 0.26 / R 0.48; commitment F1 0.08; change recall 1.0; contradiction recall 0; missing access 0; on time 1.0; forbidden claims 5; misattributions 0 | 8 base instances, every citation placed |
| E04 identity (api part) | identity tables | pairwise F1 0.390 (P 1.0, R 0.242), B-cubed F1 0.643, false merges 0 | equal to R3's recorded E04 |
| E13 (api part) | `api_replay.run_e13` | 0 violations in 38 pairs, 0 request breaches | controls answered 10 of 14 |

These are the product's outputs with oracle extraction and scripted models, not measurements against targets: the E21 and answer targets are measured by Z4 with the real model. What the numbers show about the product (none of it is changed here):

- **E05 F1 1.0** after the object entities were named by world ID; status accuracy 0.96 (`society supervised_by omar` is `possible` in the product, `current` in the gold) and validity accuracy 0.92: when a relation's value is dropped rather than replaced, `relationships._new_version` falls back to the version's own evidence time for `valid_until`, so `ali-groupmate works_on the Android mobile client` and `society supervised_by usman` end on the day they start. Commitments keep no end time in the product, so a former commitment's `valid_to` is empty.
- **Why-not 0.91**: 11 of 11 settled conflicts have a Why-not, none made a model call; on `dev-01-x005` the product's runner-up "Hall B" lists `exam-hall-notice@1` besides the gold's `gmail:exam-hall/m1`.
- **E21 (base)**: on time 1.0 and change recall 1.0. Contextual correctness 0.5 and source precision 0.26: a project brief cites every fact of the project, wider than a scenario's sources (traceability 0.23); weights, instructors and locations are not brief items. Contradiction recall 0: the brief asks only about disputes, and the gold's settled conflicts have no brief section. Missing access 0: nothing is connected in this replay, so every brief discloses Gmail, Drive and the calendar as `not_connected` while the base gold has none. Five forbidden claims are superseded values named in change descriptions ("moved from 13 April …"). Commitment F1 0.08: commitments in a project brief are not the scenario's.

## Coverage of the §12 metrics

| §12 requirement | Metric | Scored from a real run? | By |
|---|---|---|---|
| Brief claims cite exact evidence | MeetingBrief v1 schema (every item cited); E21 traceability | yes (world_model) | GET /briefs/{id} → adapters.brief (DbRefs) → scorers.brief traceability; the schema is the contract's validator on every stored brief |
| Brief claims cite exact evidence | E21 traceability with the blinded judge and human spot-check | real model | Z3 judge and Z4 run (same adapter, real brief model) |
| Primary workflow correctness | E21 contextual correctness (scripted brief model) | yes (world_model) | adapters.brief → scorers.brief contextual_correctness (base instances) |
| Primary workflow correctness | E21 vs A, B, C and +10 pp over B | real model | Z4 (conditions A/B need the real answer model) |
| Current, superseded and disputed claims represented correctly | E11 selection | yes (world_model) | conflict_replay.Replay.observe (product world state) → scorers.conflicts |
| Current, superseded and disputed claims represented correctly | Brief change section (E21 change recall) | yes (world_model) | adapters.brief changes → scorers.brief change_recall |
| Current, superseded and disputed claims represented correctly | E10 obsolete use and false-premise correction | real model | answer metric: the chat API with the real answer model (Z4); the scorer reads the same answers shape as the MVP 1 harness writes |
| No silent overwrite | Conflict tests; reason-code audit | yes (world_model) | E11 reason_accuracy from the product's conflict groups (scorers.conflicts); backend test_conflicts.py::test_no_silent_overwrite_and_a_correction_is_never_demoted |
| Planted conflicts disclosed | E11 detection recall; brief questions (E21 contradiction recall) | yes (world_model) | scorers.conflicts detection_recall; adapters.brief conflicts → contradiction_recall |
| Identity false merges within the calibrated limit; every merge reversible | E04 on identity_gold | yes (api) | identity_replay.IdentityReplay → adapters.identity (identity tables) → scorers.identity |
| Identity false merges within the calibrated limit; every merge reversible | Merge → unmerge round trip | product test | backend test_identity_api.py (TC-4.8-01/02); adapters.identity follows redirects |
| Relations correct | E05 | yes (world_model) | graph traversal (Neo4j or the PostgreSQL fallback) → adapters.graph → scorers.graph |
| Commitments | Commitment F1 (owner, action, due) | yes (world_model) | adapters.brief commitments → scorers.brief commitment_f1; adapters.graph commitment relations (OWES) → scorers.graph |
| Commitments | 0 reminders for unconfirmed owners; 0 third-party contact | product test | contradiction_review (reminders through the detector's gate) and test_mvp2_contradiction_review.py; agents have no external tool (TC-4.22-04) |
| Change detection | E21 change P/R | yes (world_model) | adapters.brief changes → scorers.brief change_recall |
| Retrieval | E06 for C vs B, B′ and C−graph | open | not yet from an MVP 2 real run: the harness scores E06 through the chat API on MVP 1 worlds (documents, calendar), but harness.scoring.relevant has no email or Drive evidence and the API replay asks only the E13 pairs; the measured comparison is Z4's |
| Grounding | E08 on cross-source cases | real model | judge-based (harness E08 is a stub without the judge model): Z4 |
| Memory across sessions | E09 | real model | answer metric: the chat API with the real answer model (Z4) |
| Feedback reranking (Should) | E15 relevance@5, correctness unchanged | real model | adapters.rerank (R9: read_rerank, score_rerank; model-free on the gold lists in the eval unit tests); the run on the product's fused lists with the real embedder is Z4's |
| Feedback reranking (Should) | E16 trust calibration (convincing ratings) | real model | trust aggregates in autonoetic.feedback (R9); calibration needs real convincing ratings (Z4) |
| Neo4j downtime queues projections without blocking canonical ingestion | Neo4j-off test; reconciliation after restart | product test | backend test_graph_projection.py, test_graph_fallback.py (TC-4.8-04); the real run reads the graph through the fallback |
| Graph is rebuildable | Full rebuild = incremental graph | product test | backend test_graph_reconciliation.py::test_a_rebuild_equals_the_incremental_graph |
| Permission counterfactuals | E13 (unselected label, unpicked file, Stop and Exclude, other user) | yes (api) | api_replay.run_e13 (Gmail and Drive through the API, chat with the scripted model) → permissions.violations |
| Deletion residue incl. Neo4j | E12 | product test | harness E12 (MVP 1 runs) and backend test_deletion.py, test_graph_deletion.py |
| Cross-user isolation incl. Neo4j and identity candidates | Isolation suite; E29 | product test | backend test_isolation.py; autonoetic_eval.injection (E29, test_injection.py); E13's other-user variant in the real run |
| Real data to an unapproved model | Planted gateway test | product test | backend test_llm_gateway.py and test_llm_gateway_audit.py (test_real_data_to_a_hosted_model_is_blocked_and_audited) |
| Connector proofs | Drive and Gmail checklists; staging proofs | staging | Z6 (synthetic Google accounts) |
| End-to-end demonstration | §1 scenario, screen recording | staging | Z7 / MVP2 9 |
| Latency and cost | E26 brief p95, E28 cost; reranker overhead | real model | Z4 on the evaluation PC (the scripted model's latency says nothing); reranker R9 |
| Google Sign-In separate from connector authorization | TC-4.1-07 | product test | backend test_google_signin.py (R1) |
| Security controls from MVP 1 Phase 4 still hold on MVP 2 routes | TC-SEC-03, TC-SEC-05 | product test | backend test_csrf.py and test_rate_limits.py on the MVP 2 routes; CI scans |
| Prompt injection | TC-SAFE-01, TC-4.10-04 | product test | autonoetic_eval.injection (43 fixtures, test_injection.py); backend test_hybrid_retrieval.py (flagged evidence warned, never sole support) |
| Agent guardrails | TC-4.22-04, TC-4.22-05 | product test | backend test_agents.py (ToolNotAllowed, run limits, checkpoint resume; R8) |
| Push and webhooks (if TBD-1 is met) | TC-4.2-07 | staging | backend test_push.py on the mocks; live proof Z6 |
| MVP 1 deviation closed | M9 report; DEV-01 c022 | real model | Z1 |
| §8 F13 (not a §12 row): Why-not resolves to a recorded runner-up (REQ-4.10-05) | Why-not check | yes (world_model) | GET /why-not/fact_version/{id} → adapters.why_not (DbRefs) → scorers.why_not |

## Decisions

1. **One replay for the world-model metrics.** E05, E11, E21 and the Why-not check share E11's replay (oracle extraction, the product's world-state code) instead of a replay through the API with a model: it needs PostgreSQL only, runs DEV-01 in about 75 s and is deterministic. The API replay (with Chroma) already gives E04 and E13.
2. **Outputs are read the way the product serves them**, never from the gold: briefs and Why-nots through the API as the signed-in user, relations through the graph traversal, conflicts from the world state. The gold is used only to score.
3. **Briefs at the delivery time, base instances only.** "Prepare me" runs at each scenario's `deliver_at` for the scenario's project; the counterfactual variants (Gmail disconnected, deadline changed, namesake attendee) need connections this replay doesn't make and are listed as not replayed.
4. **E05 relations keep only what the traversal reaches**, so with Neo4j up the score is Neo4j's; superseded relationship versions are history, not relations held at the end.
5. **Recorded as condition C** with the run's nature in `metrics.provenance` (no migration, as F13 decided); a failed check marks the row `failed` (`metrics.errors`).
6. **No targets in the real run.** Its checks are invariants and plumbing; real-model numbers and targets stay with Z4.
7. **E06 on MVP 2 cases is open**, not claimed: it needs email and Drive evidence in the harness's E06 relevance and a chat step in the API replay.

## Left

- **Reranking (E15) and trust (E16)**: R9's adapter (`adapters/rerank.py`) and trust aggregates are merged; both are measured on the real stack by Z4.
- **E06 on MVP 2 cases** (see decision 7) and the answer metrics E09, E10 with the real model (Z4).
- **E21 variants** need a replay with connections (the API replay) and a brief step in it.
- The product findings above (former relationship validity, commitment end time, settled conflicts in briefs) are for their epics' owners; nothing in the product was changed here.
