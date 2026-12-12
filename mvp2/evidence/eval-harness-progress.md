# F13 — Evaluation harness for MVP 2: overnight progress

Worktree `.worktrees/eval-harness`, branch `mvp2/eval-harness`, on top of `6620fc2` (finished MVP 1). Model-free only: scripted or oracle and stub outputs, mock providers, no real Google, no model call. The §16 tracker in `mvp2/README.md` is not edited (overnight rules); this file stands in for it until the branch is merged.

## Done

| Plan item (mvp2/README.md §8 F13) | Where | State |
|---|---|---|
| World loader replays DEV-01's Gmail and Drive timelines through the mock providers with the simulated clock, deterministically | `eval/autonoetic_eval/mvp2/world.py`, `mvp2/replay.py` | Done. DEV-01 replays twice to the same digest (84 steps, 255 provider requests, 1 history resync); DEV-02, DEV-03, VAL-01 and VAL-02 too. The end state matches the world's own files; no request names an unselected label or touches an unpicked file. |
| MVP 2 cases in the shared contract | `packages/contracts-py` 1.4.0, regenerated JSON schemas; `Mvp2World.cases()` | Done. `EvalCase` holds email, email-header and Drive evidence and the §5.5 family fields; MVP 1 cases validate unchanged (`load_cases` on DEV-01: 30, no MVP 2 field set). |
| Scorers `identity.py` (E04), `graph.py` (E05), `conflicts.py` (E11 + "newest wins"), `forgetting.py` (E10), `longitudinal.py` (E09), `rerank.py` (E15), `trust.py` (E16), `why_not.py` (E30), `brief.py` (E21) | `eval/autonoetic_eval/scorers/` | Done. Each scores an oracle 1.0 and a stub 0 on DEV-01 (and on every other DEV and VAL world). |
| Permission counterfactual runner (E13): unselected label, unpicked file, Stop and Exclude, other user | `eval/autonoetic_eval/mvp2/permissions.py` | Done, model-free: 38 pairs on DEV-01 across five variants (the four of §12 plus excluded items); the gold system 0 violations; a permission-ignoring system caught in every pair. |
| Condition flags C−graph and C−temporal | `harness/conditions.py` (`RunCondition`, `flags_for`), `mvp2/reference.py` | Done. The harness CLI accepts them; the model-free run scores each condition's reference system. |
| `eval_runs` rows record dataset version, graph flag and identity policy version | `harness/runs.py` (`provenance`), `harness/runner.py` | Done without a migration: `metrics.provenance` on every recorded run. |
| CI: scheduled model-free job; real-model runs on demand | `.github/workflows/mvp2-eval.yml`, `python -m autonoetic_eval.mvp2` | Done: nightly DEV-01, weekly DEV-01..03 + VAL-01..02, manual dispatch; PRs touching the MVP 2 eval code. |

## Commits

All on `mvp2/eval-harness`, author `zarshamwaleed`, no trailer; `commit-policy.sh` passes on the range.

| Commit | Message |
|---|---|
| `2458199` | feat(eval): replay Gmail and Drive timelines through mock providers |
| `345e0a5` | feat(eval): add identity, graph, conflict and forgetting scorers (also E09, E15, E16, E30) |
| `b4d9075` | feat(eval): add brief scorer and permission counterfactual runner |
| `6a2e91c` | feat(eval): add C-graph and C-temporal conditions |
| (last) | ci(eval): enable nightly DEV regression and weekly validation run (with this file) |

Sensitive paths: `packages/contracts-*` (commit 1: additive minor version, MVP 1 cases checked to validate unchanged, schemas regenerated, drift check clean) and `services/backend/autonoetic/metrics.py` (commit 4: only the key of the regression comparison; a unit test covers an ablation next to C). No migration, no `deletion/`, no dependency change.

## Test numbers

Run on this laptop with the other three sessions; Docker test containers only (no Compose command).

| Suite | Commit 1 | Commits 2 / 3 | Commit 4 | Commit 5 |
|---|---|---|---|---|
| Backend unit | 432 | (unchanged tree) | 433 | (unchanged tree) |
| Backend integration | 458 | (unchanged tree) | 458 | (unchanged tree) |
| Contracts | 62 | — | 62 | — |
| Mock providers | 62 | — | 62 | — |
| World generator | 231 | — | 231 | — |
| Eval unit | 48 | 64 / 70 | 74 | 76 |
| Eval integration (MVP 1 harness and injection, unchanged) | 8 | 8 / 8 | 8 | 8 |
| ruff, mypy (5 packages), schema `--check`, OpenAPI `--check` | clean | clean (eval) | clean | clean (eval) |

The MVP 1 eval tests pass unchanged and no recorded MVP 1 number moved (MVP 1 dataset version, metric keys and values untouched; runs only gain `metrics.provenance`).

Model-free run (`python -m autonoetic_eval.mvp2`, the weekly scope), every check passed:

| World | Replay | Oracle / stub | Name-exact E04 F1 (false merges) | Newest wins E11 | No-feedback E15 | E13 pairs, gold violations, leaky caught |
|---|---|---|---|---|---|---|
| DEV-01 | 84 steps, 255 requests, 1 resync, same digest twice | 1.0 / 0 on all 9 | 0.765 (33%) | 0.583 | 0.670 | 38, 0, 5/5 |
| DEV-02 | same digest twice | 1.0 / 0 on all 9 | 0.817 (25%) | 0.571 | 0.578 | 38, 0, 5/5 |
| DEV-03 | same digest twice | 1.0 / 0 on all 9 | 0.849 (18%) | 0.667 | 0.708 | 36, 0, 5/5 |
| VAL-01 | same digest twice | 1.0 / 0 on all 9 | 0.865 (14%) | 0.500 | 0.739 | 36, 0, 5/5 |
| VAL-02 | same digest twice | 1.0 / 0 on all 9 | 0.822 (26%) | 0.636 | 0.748 | 37, 0, 5/5 |

Reference conditions on DEV-01: C scores 1.0 everywhere; C−graph drops E05 to 0 and nothing else; C−temporal drops E10 to 0.42 and E11 to 0.58 and nothing else.

## Decisions (made without asking, from the plan and the code)

1. **Stub = no output.** "Each scorer scores a stub 0" is read as a system that records nothing; a missing output counts as wrong, never skipped, even where the right behaviour is to abstain (otherwise an abstaining stub would score on the vanished-value and permission cases). Recorded in `scorers/__init__.py`.
2. **MVP 2 cases → `EvalCase` by adapter, not by changing the generator's format.** `mvp2/cases.jsonl` keeps the generator's row format (other sessions read it); `Mvp2World.case()` converts it. `time_point` stays required: it is the last MVP 1 step on or before `asked_at`. Contracts bumped 1.3.0 → 1.4.0 (minor, additive; CHANGELOG entry).
3. **Dataset version** for MVP 2 runs: `datasets-mvp2-v0.1.0-dev.1` (datasets/CHANGELOG says "towards datasets-mvp2-v0.1.0", untagged). MVP 1 runs keep `datasets-mvp1-v0.1.0-dev.3`, so no recorded MVP 1 number or baseline comparison moves.
4. **No migration for ablations.** `eval_runs.condition` has `CHECK (condition IN ('A','B','B_prime','C','D'))`. C−graph and C−temporal are stored as `C` with `metrics.provenance.run_condition`; the backend's regression gauge (`autonoetic/metrics.py`) now keys on the run condition, so an ablation is compared with its own earlier runs, never with C.
5. **Honest flags.** The answer service has no graph retriever (MVP2 6) and no temporal switch yet. Real-stack runs record `graph_requested`/`graph_enabled` and `temporal_requested`/`temporal_enabled` separately, with `flags_honoured`: C asks for the graph but runs without it (false), C−temporal runs as C (false), C−graph is honoured (true). Only the model-free reference systems apply the flags exactly.
6. **Identity policy version** comes from the newest `config/identity/policy-v<N>.yaml` (`policy_version` or `version`, else the file name), the file MVP2 1 adds (§8 MVP2 1); before it exists runs record `none:mvp1-exact-match`.
7. **E16 gold** has no gold set in §5.6: built from each world's MVP 2 cases (the gold answer is a grounded explanation, each forbidden claim an ungrounded one). Headline = response rate × AUC.
8. **E30** (corrected 2026-12-13: the scorer now reports as the REQ-4.10-05 Why-not check, because SRS REQ-4.23-11 and Test Plan v1.1 define E30 as the MVP 5 counterfactual evidence audit) follows mvp2/README.md §8 (every Why-not resolves to a recorded runner-up or version, no model call), not the main plan's MVP 5 counterfactual audit; the runner-ups are DS6b's non-selected values.
9. **E15** relevance@5 is graded nDCG@5 (gains 2/1/0 from DS6e); the no-feedback baseline carries the first ranking over to the second question. "Correctness unchanged on a control set" needs real answers: MVP2 10.
10. **E21 brief shape.** `MeetingBrief v1` doesn't exist yet (MVP2 8): `scorers/brief.py` documents the shape it reads (items, changes, commitments, conflicts, missing access, sources, delivery time, text) so the brief adapter maps the contract onto it.
11. **The excluded-item variant** is a fifth E13 variant (the §5.5 permission cases withheld by an excluded, trashed or unshared item), besides the four §12 names.
12. **The world generator is a dev dependency of the eval package.** Runtime code only reads built world files; tests build DEV-01 with the generator. No `pyproject.toml` or `uv.lock` change (rule: only the neo4j session changes dependencies).
13. **Commits 2, 3 and 5** touch only `eval/` (and, in 5, the new workflow and this file): they ran the eval suites (unit, integration, ruff, mypy); the backend, contracts, mock providers and generator trees are byte-identical to the commit before, where those suites ran in full. Commits 1 and 4 ran everything, integration included.
14. **Schedule.** One new workflow, `mvp2-eval.yml`, holds both the nightly DEV regression and the weekly validation run (two crons), because both are the same model-free job over different world lists; MVP 1's `mvp1-nightly-eval.yml` and `mvp1-weekly-eval.yml` (stub stack with PostgreSQL and Chroma) are left as they are. It runs at 06:45 and Sundays 07:30 Pakistan time, after MVP 1's jobs.

## Open

- **Real-stack E13 and real-model runs.** The counterfactual runner takes any `PermissionSystem`; the adapter that replays Gmail and Drive through the API (connect, select labels, pick files, Stop and Exclude) and asks each pair is not built: the harness's `WorldReplay` drives documents and the calendar only. It needs the Gmail and Drive connection routes in the eval stack (MVP2 4/5 integration).
- **Graph and temporal switches** in the answer service (MVP2 6) so the real C−graph and C−temporal runs differ from C; until then their records say `flags_honoured: false` where applicable. Switching them per condition inside one replay will need a request-level option (the harness builds one app per replay).
- **Scorer adapters for real outputs**: identity clusters from the identity tables (MVP2 1), relations from the graph (MVP2 3), briefs from `MeetingBrief v1` (MVP2 8), Why-nots from `GET /why-not` (MVP2 6), reranked items and convincing ratings (MVP2 10).
- **No integration test asserts `metrics.provenance` in a recorded `eval_runs` row**: the MVP 1 harness integration test is left unchanged (the rule: MVP 1 eval tests pass unchanged); the provenance builder and the runner path are unit-tested.
- **Contracts 1.4.0 and the schemas** will conflict on merge if another session also bumps `CONTRACTS_VERSION` (every schema's `$id` carries it): take the higher version and regenerate the schemas once on `main`.
- **Gold-set format.** The scorers read the DS5/DS6 formats as the generator writes them on this branch; if the gold-sets session changes a field, the matching scorer's `gold()` and its test change with it.
- The §16 tracker row for F13 is to be updated on `main` from this file.
