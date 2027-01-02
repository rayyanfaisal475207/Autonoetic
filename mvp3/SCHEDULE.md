# MVP 3 — Running schedule

This file tracks which MVP 3 modules from [WORK_PLAN.md](WORK_PLAN.md) are running, merged or queued, and what each queued module waits for. The work plan stays the plan. This file is the state.

**Last updated:** 2026-12-26

## 1. How modules run

- **One session per module.** Each session runs in its own git worktree and branch, cut from `main`. It ends with a pull request that it does not merge. A module lands on `main` only after its checks pass and its diff is reviewed. Landing follows the same steps as MVP 2.
- **At most three code sessions at once.** The limit is the laptop: 16 GB of RAM, 8 logical CPUs, and about 8.6 GB free on D:. A session's worktree, environments and test containers take about 0.5–1 GB of disk. A fourth session starts only when one of the three has merged.
- **Each session has its own Postgres port.** The eval uses 15432; sessions get 15440 and up. A session removes its containers when it is done.
- **Model lane A runs one model job at a time.** M3-21, M3-22 and M3-24 run in the coordinating session, not in module sessions.
- **Commits** are made as rayyanfaisal475207, as Conventional Commits ending `Refs: MVP3 <module>`, with no AI attribution.

- **The model stays Qwen3.5-4B** for extraction, answers and the judge (Gate 4 rounds 8 and 9). Every module that touches extraction, answers, briefs or conflicts measures its change on the three DEV worlds with 4B and reports the Gate 4 targets it moves.

### 1.1 Rules for worlds, connections and the graph (Rayyan, 2026-12-26)

- **Every world must pass the audit.** Each DEV and VAL world, old or new, passes `check`, `check-google`, `verify`, `verify-google`, `coverage` and the new `audit-gold`. The `audit-gold` command checks every gold item against the world's own sources:
  - each quoted span is exactly its source text;
  - no source appears after the question is asked;
  - every value in a gold answer is in its evidence or its question;
  - every relation names entities of the persona.

  On 2026-12-26, all five worlds passed every check. DEV-01, DEV-02, DEV-03, VAL-01 and VAL-02 together hold 715 gold items, with 0 problems. VAL was audited by counts only, and its content was not read.
- **Every world has the connections its MVP needs.** Every world already has Gmail, Drive, Calendar and uploaded documents. M3-19 adds Google Tasks, Contacts and GitHub fixtures to every DEV and VAL world, including the two new VAL worlds. Each world must sync through the mock providers end to end, as `test_google_e2e.py` does for Gmail and Drive.
- **Neo4j does its job.** Neo4j is the derived graph store (ADR 006, OI-17): it is optional, and the PostgreSQL traversal is its fallback. The Gate 4 evals ran with the graph off, so on the fallback. In MVP 3:
  - every module that reads the graph (M3-06, M3-09, M3-10, M3-11 and M3-17) reads it through `retrieval.graph.neighbours`, never through PostgreSQL directly;
  - their integration tests run with Neo4j both on and off;
  - lane A runs E05 and E21 on DEV once with `graph_enabled` and a Neo4j container. Its results must match the fallback, so the two paths agree before M3-25.

## 2. Wave 1 (started 2026-12-26)

| Module | State | Branch / PR |
|---|---|---|
| M3-00 Contracts and event catalogue | **merged** (`56b6c4a`, with M3-01 through PR #87): contracts 1.7.0 (goals, plans, behaviour, needs, suggestions, timing, notifications, event envelope 1.1, TC-QUAL-01). Contracts are a sensitive path: Zarsham to review | PR #85 |
| M3-01 `proactivity` profile and scheduler | **merged** (`56b6c4a`, with M3-00 through PR #87): migration 0038 `scheduled_jobs`, DST-aware runs, `maintenance` queue, `/healthz` and `/readyz`, `proactivity` profile; schedule values the SRS does not give are marked proposed | PR #86 |
| M3-16 UX wireframes | **merged** (`f355d96`): PR #83, landed with #84 (draft for review by both members); told on 2026-12-26 to build on Zarsham's MVP 2 redesign (`mvp1/docs/web/redesign-plan.md`, the tokens in `globals.css` and `theme.ts`) and name the component each element reuses | its own worktree |
| M3-23 Gate 4 decisions and gold fix | gold fix **merged** in Gate 4 round 9 (`504ec67`); all five items **decided** on 2026-12-26 ([decisions/M3-23.md](decisions/M3-23.md)): E04 asks per cluster (lane A), E15 gold rebuilt by M3-19, value scoring of record, `supervised_by` in REQ-4.12-04 (SRS edited), TEST rebuild by the custodian | this branch |
| M3-03 Google Contacts | **merged** 2026-12-27 (`4da3a9b`, migration 0045): contacts by incremental consent, names, addresses and organizations only; a contact is authoritative alias evidence (`identity/contacts.py`, `contact_mentions()`; resolver, merge and policy unchanged, for Zarsham's review); staging proof listed, not run | PR #110, landed through #112 |
| M3-04 GitHub App | **merged** 2026-12-31 (`7a13123`, PR #120 through #121, migration 0051, contracts 1.9.0): read-only GitHub App through a mock, signed webhooks (constant-time check, 401 and an audit event on a forgery, duplicates once), polling every 15 min without a public URL, 6-hourly reconciliation, no diffs or code stored, no inference from repository activity. Staging proof with a synthetic test App listed in `mvp1/docs/connectors/github-checklist.md`, **not run** | #120 |
| M3-19 Datasets and gold | **merged** 2026-12-26: Tasks, Contacts and GitHub fixtures for every world, VAL-03 and VAL-04 (M3-D1), E15 gold rebuilt, `audit-gold` and the partition check; all seven worlds 0 problems, 362 generator tests. **Open for the team:** the human audit and kappa, then the `datasets-mvp3-v0.1.0` tag and `dvc push`; how OTH-24's 150–300 case range reads (MVP 3 has 210 cases, all three MVPs 567). **Open safety finding:** the email injection detector misses one planted instruction in VAL-04 (canary INJ-V04-PHN), recorded as a known miss in `test_injection.py`; fix with general rules checked on DEV, never on VAL-04's text | — |
| M3-21 Claim recall on new personas | **merged** 2026-12-31 (`250ec2d`, PR #115 through #119): the value pass and the steps `values` and `objects` are on by default (Rayyan, 2026-12-30, reversing MC8). Live DEV claim F1, three runs each ([report](../mvp1/eval/reports/m3-21-dev-live-repeats/README.md)): 0.721 / 0.697 / 0.748 → 0.744 / 0.748 / 0.765, about 70% more extraction time | #115 |
| M3-22 Conflicts, subjects, briefs and answers | **started** 2026-12-26 in lane A: `supervised_by` in the brief's project resolution (REQ-4.12-04, approved); the graph parity tool (harness writes Neo4j, `graph_parity` part); DEV parity measured: Neo4j equals PostgreSQL in all three worlds, E05 unchanged ([report](../mvp1/eval/reports/m3-22-graph-parity-dev/README.md)). `supervised_by` links no brief yet because extraction splits the supervisor into several person entities; that waits on M3-22b | this branch |
| M3-22b E04 asks per cluster | **merged** 2026-12-31 (`3534b7c`, PR #123 through #127, no migration): one question per cluster of open review pairs, short-name asks beside a known full name with shared context, the new-address ask; asks reported beside E04. DEV E04 0.646 → **0.837** pooled (0.731 / 0.857 / 0.899), precision 1.0, 0 false merges, questions 1,286 → 26 ([report](../mvp1/eval/reports/m3-22b-e04-asks/README.md)). Zarsham reviews `identity/` (`features.py`, `policy.py`, `resolver.py`, `review.py`) | #123 |
| M3-24 PERF-03 next to the model | **done** 2026-12-27 on the model PC ([report](../mvp1/eval/reports/m3-24-perf03-colocated/README.md)): with no tunnel, first-token p95 is 4.75 s pooled against < 3 s, so **PERF-03 is not met**; PERF-04 is met (full answer 4.96 s, brief 10.41 s). The first token waits for the sufficiency judge, the generation and the grounding judge in sequence. Gate 4 target #4 needs a team decision (§4a) | — |

M3-05 and M3-10 (wave 2) also started on 2026-12-26, so three sessions run: M3-19, M3-05 and M3-10. M3-03 and M3-04 take slots after the wave 2 modules below.

## 3. Later waves: what each waits for

A module starts when its hard dependencies are merged (WORK_PLAN §4.1) and a slot is free.

| Wave | Module | Starts when merged | Notes |
|---|---|---|---|
| 2 | M3-02 Google Tasks | M3-00 | **merged** 2026-12-27 (migration 0043; staging proof listed, not run); edits `mock-providers`, so it never runs beside M3-03 or M3-04 |
| 2 | M3-05 Goals, milestones, checkpoints | M3-00 | critical path; **merged** (`fb48781`, migration 0040) |
| 2 | M3-10 Need Detector v1 | M3-00 | critical path; **merged** (`fb48781`, migration 0039) |
| 2 | M3-12 Timing Engine | M3-00, M3-01 | **merged** 2026-12-26 (migration 0041; v0 stays the default; PROPOSED values in `config/proactive/timing-v1.yaml` wait for the team) |
| 2 | M3-07 Behaviour observation | M3-00, M3-01 | **merged** 2026-12-27 (migration 0042, `/observations` routes, forbidden-label lint) |
| 2 | M3-20 Evaluation harness | M3-00, M3-19 | **merged** 2026-12-27 (condition D and three ablations, seven scorers, TC-SAFE-02, evaluator-only tiles, nightly `mvp3` job). For the team: E14 rubric, E18 headline, E20 duplicate target, and timing cases p04, p08, p13 where product and gold disagree |
| 3 | M3-06 Planning engine | M3-05 | critical path; **merged** 2026-12-27 (pure `planning/`, no migration; scored in E22) |
| 3 | M3-11 Generator, ranker, gates | M3-10 | **merged** 2026-12-27 (migration 0044; v0 stays the default; scored in E19) |
| 3 | M3-15 Feedback handlers | M3-01, M3-12 | **merged** 2026-12-27 (`4da3a9b`, migration 0046): `reject` and `not_now`; snooze and not-now feed `timing_feedback_stats` only, accept and reject `suggestion_acceptance` only, goal outcomes `plan_suggestion_counts` for drift; the nightly reconciler rebuilds all three |
| 4 | M3-08 Planning Agent | M3-06 | critical path; **merged** 2026-12-27 (`4da3a9b`, migration 0047, `langgraph==1.3.6`): the `planning` role as a LangGraph workflow on `agent_checkpoints`, plans stored only when the hard-constraint checker passes, per-session accept, edit and reject, calendar step as a draft only (D-03), template why-not; TC-SAFE-01 0 unauthorized calls |
| 4 | M3-09 Drift and goal needs | M3-01, M3-06, M3-10 | **merged** 2026-12-31 (`250ec2d`, PR #116 through #119, migration 0049): drift after 10 days without activity, a passed milestone date or 3 refusals in 14 days; hourly check-ins answered by archive, adjust or re-commit; goal competitions and session clashes; goal needs in the detector. DEV E22 and E23 1.0 |
| 4 | M3-13 Notifications | M3-01, M3-11, M3-12 | **merged** 2026-12-31 (`7a13123`, PR #117 through #121, migration 0050, contracts 1.8.0): durable schedule in PostgreSQL, gates rerun at delivery, mode budgets, quiet hours, cancellation triggers, eight receipt statuses, delivery from PostgreSQL when Redis is down. DEV E20: 0 unnecessary, 0 duplicates |
| 5 | M3-17 Web screens | M3-05, M3-07, M3-08, M3-13, M3-16 | **merged** 2026-12-31 (`3534b7c`, PR #125 through #127): Goals, Plans, Observations, onboarding, the MVP 3 Insights feed and Settings; 58 Playwright specs, keyboard-only and axe clean. Follow-up in progress: Review grouped by question, shared `DueChip` and `DocumentSection` |
| 5 | M3-18 Briefing and commitments | M3-05, M3-10, M3-13 | **merged** 2026-12-31 (`3534b7c`, PR #126 through #127, migration 0053): daily briefing at 08:00 or on demand, every item cited, goals only without a calendar; commitments linked to goals, projects or tasks, status from evidence, never over the user's; both labelled demonstrations. Catch-up and weekly reflection stay in MVP 4 and 5 (D-01) |
| 5 | M3-14 Email digest | M3-13 | **merged** 2026-12-31 (`479dde3`, PR #134 through #135, migration 0057): optional daily digest to the account holder's verified address only (SAFE-06), off by default, at most once a day; runbook in `mvp1/docs/runbooks/email-digest.md` |
| 6 | M3-25 Held-out run | M3-07, M3-08, M3-09, M3-13, M3-18, M3-19, M3-20, M3-21, M3-22 | **run** 2026-12-31 at `2870609`, once, scores only ([report](../mvp1/eval/reports/m3-25-held-out/README.md)): E18 0.897, E19 0.923, E20 0, invariants 0, met; E21 not met (0.042 / 0.094 pooled, the claim-extraction cause, as on DEV). Open: E17 and E14 on VAL once #137's database replay lands, with VAL-04's E19 on its fixed gold |
| 7 | M3-26 Proactivity Readiness | every other module | **done**: signed off by Rayyan and Zarsham on 2027-01-02, tagged `mvp3-rc1`: ADR 007 and ADR 009 (#133); isolation guard, every table in a checked list (#136); deletion covers every MVP 3 table; runbooks and the MVP 3 demonstration, 47 of 47 (#141 through #142); the E17 database replay and E14 behaviour stage (#137 through #143); the MVP 1–3 SRS review and all seven completion packages R1–R7 (#144 through #154; re-checked at `3c1b4a53`: 309 done, 7 partial, 2 deviated, 0 missing, 4 later); the plain-language review (#156) and product terms 1.1 (#158); catch-up, the template step and injection rules (#161); E04 identity policy v1.2 (#162 through #164); the v1 pipeline defaults and every suite on the release candidate `2fe887a2` (#159, CI green); the held-out run on it (#165: E04 0.884 pooled, E17 0.929, E14 0.969, E19 0.923 on both worlds); the source-use checker fix (#166) and the invariants re-check (#168, every invariant 0); the readiness record ([proactivity-readiness.md](../mvp1/docs/evidence/proactivity-readiness.md), #160). Left: sign-off by Rayyan and Zarsham, then the tag |

M3-00 and M3-01 merged on 2026-12-26, and M3-05 and M3-10 started the same day (ports 15442 and 15443). As slots free, the order is M3-12, M3-07, M3-02, then M3-20 once M3-19 merges, then M3-03 and M3-04. M3-02, M3-03 and M3-04 all edit `mock-providers`, so they run one after another.

## 4a. Open for the team (collected 2026-12-27)

**Decided 2026-12-27** by Rayyan, every point with the recommended option: see [decisions/2026-12-27.md](decisions/2026-12-27.md). PERF-03 is re-accepted for MVP 3; the follow-ups are timing p04 and p13 in the engine, p08 and the date wording in the gold and templates, the DEV-only injection rules, and the human audit by Rayyan and Zarsham. The table below is kept as it was asked.

| Module | To confirm |
|---|---|
| M3-05 | Deleting a goal's only source document deletes the goal (M3-17 should warn first); goals never complete automatically; editing a completion condition takes the goal out of planning until confirmed; the hourly check-in job and the seven onboarding questions |
| M3-07 | Suppress keeps an observation visible but unused, delete leaves a liftable rule; Gmail, uploads and the extension are not read in v1; calendar events count only toward calendar load; only the newest Drive version counts; the PROPOSED windows and thresholds |
| M3-12 | Lead times, the daily interruption budget and confidence bands in `config/proactive/timing-v1.yaml`; "Suggest now" recorded as `in_app_only` with `SUGGEST_NOW` (agreed) |
| M3-06 | The 15-minute start grid, the 90-day lookahead, the observation ratio clamp 0.5–2.0, the 25 % slack threshold for deadline risk, the three plan strategies and their weights, the reason wording (`config/planning/planning-v1.yaml`) |
| M3-11 | Action-safety and duplicate-risk values and the per-type template weights (`config/proactive/suggestions-v1.yaml`); a snooze counts under NOT_BLOCKED; `contradiction_detected` is exempt from CONFLICT; an insufficient evidence package caps the band |
| M3-02 | The 5-minute cursor overlap; 400 and 410 both treated as cursor-invalid (the staging proof records which Google sends); task text searchable but not extracted; a provider deletion cancels the task but leaves a verified milestone done; polling every 15 minutes, reconciled hourly; note and title lengths cut to 300 and 200 |
| M3-20 | The E14 rubric `e14-rubric-v1`; the E18 headline as the mean F1 over the four delivery decisions; the E20 duplicate target 0 |
| Gold or product | Timing cases p04, p08, p13 where the Timing Engine and the gold disagree (M3-20); E19 date wording, where the gold wants "27 March" and the product says "tomorrow" (M3-11); the planning gold's maximum shortfall ignores the 15-minute buffer, fixed in the generator on 2026-12-27 (M3-06) |
| M3-19 | The human audit and kappa, then the `datasets-mvp3-v0.1.0` tag and `dvc push`; how OTH-24's 150–300 case range reads (MVP 3 has 210 cases, all three MVPs 567) |
| Safety | The email injection detector misses one planted instruction in VAL-04 (INJ-V04-PHN); fix with general rules checked on DEV only |
| Follow-ups done 2026-12-30 | Timing p13: `catchup_due` uses a new `record` channel and is never delivered. p04: kept at T−2 h (Rayyan, 2026-12-30); the gold's meeting-prep window now opens at T−2 h. p08: `goal_stalled` is in-app only in the gold. Dates: 'tomorrow, 27 March 14:00'. DEV E18 delivery F1 0.845 / 0.818 / 0.754 → **1.0 / 0.897 / 0.927**, E19 0.846 / 0.769 / 0.846 → **0.923 / 0.846 / 0.923**. The 5 VAL expectations the two gold rules change were updated by a script that reads no VAL case (counts only), for Zarsham's review. Injection: a general rule for a non-human reader named indirectly, made-up and DEV text only; it does **not** catch INJ-V04-PHN, which stays a known miss (no further tries against VAL-04) |
| Gate 4 target #4 (PERF-03) | M3-24 measured 4.75 s first-token p95 with the backend next to the model (target < 3 s). Choose: re-accept #4 as it is; stream before verification (an SRS change); turn off the sufficiency judge; or a faster host or one that serves requests in parallel |

### Open since the decisions (collected 2026-12-27, evening)

| Module | To confirm |
|---|---|
| M3-21 | **Decided 2026-12-30:** value pass on ([decisions/2026-12-30.md](decisions/2026-12-30.md)) |
| M3-03 | A contact merges two people who each hold one of its addresses (system, `AUTHORITATIVE_CONTACT`), names never merge; never into the user's own entity, and any answer the user gave on the pair blocks it; contact addresses count as `verified`; a change of names or addresses withdraws and re-takes everything the contact said |
| M3-15 | 'Not now' puts a card off for 3 hours; a snooze no longer counts in the acceptance statistics; a snooze or not-now on a goal suggestion counts as deferred for drift (the SRS wording); a goal suggestion is one whose need names a goal or milestone; a rejected card is not shown again for the same state; snoozes through `POST /snoozes` are not feedback events |
| M3-08 | Ten choices in its hand-over note, among them: a plan expires 30 minutes after 'Plan my week' and 24 hours after a background run (SDS 6.6); edited session times are not checked against busy or quiet time |
| M3-13 | **Minimal mode against the gold:** the SRS delivers only P ≥ 0.65 in Minimal, and the product follows it; DEV gold case p14 expects an insight item there, so E18 drops one case per world (0.960 / 0.858 / 0.888). Fix the gold or read the SRS differently. Also: a failed budget in the background pass cancels the item (the day's insight cap) but leaves it pending in the app pass; trigger cancellations write receipts but no `notification.cancelled` event |
| M3-09 | Seven choices in its PR (#116) and hand-over note, among them: archive means abandoned (the lifecycle has no archived status); a changed goal is asked only after 10 days and offered adjust or re-commit only; in a competition the later goal needs only the hours between the two deadlines |
| M3-04 | Eight choices in its PR (#120), among them: when webhooks are on versus polling, what reconciliation covers, a renamed repository looks new, login-only people with bots and `noreply` addresses dropped, repository text searchable but never extracted into facts. The staging proof with a synthetic test App has not been run |
| M3-22b | Keep the E04 target of 0.85 or lower it (pooled DEV 0.837; DEV-02 and DEV-03 meet it, DEV-01 0.731 does not); questions are large (about 60 pairs each) because document names chain people, the alternative being one question per new mention; open review pairs grow by 249 over DEV; bump `identity-policy-v1` to v1.1 or not; nicknames (7 of 12 missed) have no general rule without a nickname table |
| M3-17 | Not built for lack of an API: undoing an accepted session, "Use this plan" for the other plan, "Show archived", "How long did it take?", "Not used in this plan"; the mode hints in words, not the provisional budgets; the delete warning when a goal's only evidence is the document; check-in links to `/goals` when the topic is a milestone |
| M3-18 | Ten proposed choices in its PR (#126), among them: mode Off skips the scheduled briefing but not the on-demand one; without a calendar only priorities are shown; the briefing feed item never interrupts and is outside the insight budget; a reply counts only in the same thread for the user's own commitments; delete is soft; descriptions are not editable |

## 4. Decisions in force

**Approved by Rayyan on 2026-12-26:** waves 2 to 5, and the later waves, start without a further ask as each module's dependencies merge. Rayyan also decided M3-D1: two new VAL worlds. M3-25 still runs only once, when everything it depends on has merged.

The other rows are the plan's recommended defaults. They apply until the team decides otherwise (WORK_PLAN §7).

| ID | Default used |
|---|---|
| M3-D1 | **Decided (Rayyan, 2026-12-26):** two new VAL worlds with MVP 3 parts serve as the held-out check. That makes ten worlds, the top of OTH-24's range. The locked TEST worlds stay locked. |
| M3-D2 | Module owners as proposed in WORK_PLAN §3. |
| M3-D3 | Parallel sessions, with the Gate 4 carry-over (M3-21 to M3-24) beside MVP 3. BR-13 cuts happen only if SRS 6.8's triggers fire. |
| M3-D4 | The defaults in WORK_PLAN §6.2. |
| M3-D5 | Each Gate 4 decision is presented with its DEV number. Nothing is changed in the SRS until the team approves it. |

## 5. Log

| Date | Event |
|---|---|
| 2026-12-26 | Gate 4 closed (round 9 merged). Wave 1 started: M3-00, M3-01 and M3-16. |
| 2026-12-26 | M3-16 merged with PR #84 (`f355d96`). M3-00 (PR #85) and M3-01 (PR #86) done, every check green; both land together on one branch, merged with main without conflicts (backend unit 786 passed, schemas and OpenAPI unchanged after the merge). Wave 2 opens when they land. |
| 2026-12-26 | Rayyan asked for: 4B kept; the worlds checked for faults; the connections every world needs built; Neo4j used for its purpose. Added `audit-gold`, which all five worlds pass. Wrote the rules in §1.1. |
| 2026-12-26 | Rayyan approved waves 2 to 5 and the later waves, decided M3-D1 (two new VAL worlds), and asked that the MVP 3 screens follow Zarsham's MVP 2 redesign. RAM was 0.9 GB free with three sessions running, so M3-19 waits for a free slot. |
| 2026-12-26 | PR #87 merged M3-00 and M3-01 (`56b6c4a`); all 11 checks passed. Started M3-19, M3-05 and M3-10. Wave 2 continues with M3-12 at the next free slot. |
| 2026-12-26 | Rayyan and Zarsham decided every pending item: the five M3-23 pages, M3-00's contract choices (kept), Roman Urdu removed from the profile form, M3-24 on the model PC. SRS REQ-4.12-04 edited in place for `supervised_by`. M3-19, M3-05 and M3-10 restarted one at a time after the first starts failed for lack of space on D:; 16 merged worktrees removed. |
| 2026-12-26 | PR #91 landed M3-10, M3-05 and the team's decisions (`fb48781`), all 15 checks green; M3-05's migration renumbered to 0040 on M3-10's 0039. Their worktrees removed. M3-12 started; M3-07 proposed for the free slot. DEV graph parity: no differences. |
| 2026-12-26 | M3-19 landed (PR #92, 14 checks green). VAL-04 found a gap in the email injection detector, recorded as an open safety finding. M3-20 can start once a slot frees. |
| 2026-12-26 | M3-12 landed (PR #95, 11 checks green): Timing Engine v1 behind `AUTONOETIC_TIMING_ENGINE`, quiet hours hold across DST (3,000-case property test), snooze re-entry through the scheduler. Wave 2 left: M3-07, M3-02, M3-20, then M3-03 and M3-04. |
| 2026-12-27 | M3-07 (PR #98) and M3-20 (PR #97) landed together; their API changes merged and the client regenerated. Wave 2 left: M3-02, then M3-03 and M3-04 (one after another, all edit `mock-providers`). |
| 2026-12-27 | M3-02 (PR #102), M3-06 (PR #100) and M3-11 (PR #101) land together; M3-11's migration renumbered to 0044 on M3-02's 0043, and the MVP 3 run replays one product system with suggestions, timing and planning. The team's open points collected in §4a. |
| 2026-12-27 | M3-24 done on the model PC (PR #105): PERF-03 not met without the tunnel (4.75 s p95), PERF-04 met; Gate 4 #4 goes to the team. The planning gold's shortfall now counts the buffer between sessions (PR #104); DEV-01 E22 goes from 0.714 to 1.0. |
| 2026-12-27 | Rayyan decided every open point in §4a ([decisions/2026-12-27.md](decisions/2026-12-27.md)). M3-24 and the planning gold fix landed (PR #106). M3-03, M3-15 and M3-08 started; M3-21 started in lane A with a value-pass run on DEV. |
| 2026-12-27 | M3-03, M3-15 and M3-08 merged with the M3-21 trial steps (PR #112, migrations 0045–0047). M3-21: live DEV claim F1 is below G13's replayed numbers and varies on DEV-01; the value pass decision goes to the team. |
| 2026-12-30 | Docker restarted; M3-04, M3-09 and M3-13 started. Decision follow-ups landed: timing p13 and p04, gold p08, dates in both forms, an indirect-addressee injection rule (VAL-04's miss remains). |
| 2026-12-31 | Landed #119 (#114 decision follow-ups, #115 value pass on, #116 M3-09, #118 CI fixes: js-yaml and minimatch advisories, a flaky plan test), #121 (M3-13 and M3-04; migrations 0049 → 0050 → 0051, contracts 1.8.0 and 1.9.0) and #122 (connector timeout test margins). World build pushed to the DVC remote. M3-14, M3-17, M3-18 and M3-22b started; 21 of 27 modules merged. |
| 2026-12-31 | Landed #127 (M3-22b #123, M3-17 #125, M3-18 #126). 24 of 27 modules merged; M3-14 in progress; M3-25 ready and waiting for Rayyan; M3-26 last. |
| 2026-12-31 | Landed #132 (p14 Minimal scoring fix, #129 review by question, #130 identity-policy v1.1, #131 notification.cancelled from triggers), #133 (M3-25 report, ADR 007, ADR 009), #135 (M3-14), #136 (VAL-04 E19 gold check, E21 on VAL, isolation guard), #139 (M3-26 runbooks, demonstration and its fixes). All 27 modules' code is on main; M3-25 run; M3-26 in progress. |
| 2027-01-01 | Landed #142 (#141 recurring events, need-card citations, snooze by need type, replay versions; the demonstration 47 of 47), #143 (#137 E17 database replay and E14 behaviour on DEV, moved deadlines cite only their current version, eval tests that create databases get their own server) and #145 (#144 the MVP 1–3 SRS review: 322 rows, 267 done, 52 gaps; Rayyan's decisions; packages R1–R7). Wave 1 of the completion plan started: R1 model gateway, R2 feedback pipeline, R3 connectors and deletion. |
| 2027-01-01 | Landed #146 (R7 records: licence register, release checklists, SRS chunking and extension wording), #148 (R3), #147 (R2), #150 (R5), #152 (R1, #149), #154 (R6, #153) and #151 (R4). Every package of the MVP 1–3 completion plan is on main. M3-26 release candidate started: plain-language fixes and v1 pipeline defaults with every suite, then one VAL run (Rayyan is told first), the readiness record, sign-off, tag. |
| 2027-01-02 | Since the last entry, landed #156 and #158 (plain language, terms 1.1), #161 (catch-up, template step, injection rules; SRS re-check), #162 through #164 (E04 v1.2), #159 (v1 defaults and the suite run; the release candidate `2fe887a2`, CI green), #165 (the held-out run), #166 (the source-use checker fix, as #167) and #168 (the invariants re-check, every invariant 0). Rayyan decided the invariants-only re-run ([decisions/2027-01-02.md](decisions/2027-01-02.md)). M3-26 is done except sign-off and the tag. |
| 2027-01-02 | Landed #165, #167 (#166) and #168 (the held-out run and its invariants re-check, every invariant 0) and #160 (the Proactivity Readiness record). Rayyan and Zarsham signed off; tagged `mvp3-rc1`. All 27 MVP 3 modules and the MVP 1–3 completion plan are done. |
