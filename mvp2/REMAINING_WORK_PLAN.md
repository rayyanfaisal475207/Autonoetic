# MVP 2 — Plan for the remaining work

**Date:** 2026-12-12, revised 2026-12-13 · **Status:** confirmed by both members (2026-12-13) · **Decisions:** D-18, D-19 (below)

This plan splits the MVP 2 work that is still open into modules and gives each one an owner.
Scope, targets, tests and commit messages still come from the [MVP 2 plan](README.md) (§8 for each epic, §12 for the acceptance evidence). The owners, the order of work and the branch and merge rules (§7, decision D-19) change here; README §13.2 points to §7.

**Revision 2026-12-13.** After a review against SRS v1.4, SDS v1.1, Test Plan v1.1 and the MVP 1 readiness record: the three handoff contracts become module **R0** and go first (§3); requirements that no module owned are assigned (marked *added 2026-12-13*); Z1 lists every MVP 1 deviation; the MVP 1 sign-off waits for Z1's embedder decision and F8 hand-off, as the readiness record requires; the branch and merge rules are decided (D-19).

---

## 1. Where MVP 2 stands

| Epic | State on `main` | What is still open |
|---|---|---|
| F11 Mock Gmail, Drive, Picker | Built | — |
| F12 World generator: email, Drive, meetings | Built; seeding tool run against a real account (DEV-01 into account A, 2026-12-13); `custodian-build` for the locked-test worlds (2026-12-14) | DEV-02 not seeded (account B hosts the DVC remote) |
| DS4 MVP 2 worlds | Generated for DEV-01, DEV-02, DEV-03, VAL-01, VAL-02 | Human audit and tag (Z5); DVC push done 2026-12-13; TEST parts handed to the supervisor 2026-12-14 |
| DS5 / DS6 Gold sets | Generated; every §5.6 size met | Double annotation and κ, DVC push, tag (Z5) |
| F13 Evaluation harness | Built, model-free (replay, scorers, E13 runner, C−graph and C−temporal, nightly and weekly CI; adapters R10 2026-12-13); On `main` 2026-12-15 (PR #41) | E06 on MVP 2 cases; real-model runs (Z4) |
| MVP2 1 Identity resolution | Built (migration `0029_identity`, review queue, people screens; E04 model-free on DEV-01..03, people and review e2e; finished by R3 2026-12-13); On `main` 2026-12-15 (PR #41) | Team decision on E04 F1 ≥ 0.85; E04 with the extraction model measured (Z4, 2026-12-15: F1 DEV 0.457, VAL 0.449, no false merge); review of `0029_identity` and merge/unmerge (OI-11) |
| MVP2 3 Neo4j | Built (infrastructure 2026-12-12; projector, `graph-worker`, reconciliation, rebuild and backfill, PostgreSQL fallback, Neo4j in the deletion cascade, R5 2026-12-13); On `main` 2026-12-15 (PR #41) | Graph traversal on a real API path |
| MVP2 4 Drive | Backend and web built on the mocks; contract suite; staging proof with real Google done (2026-12-13/14, steps 1–6); ADR 012 | 7-day expiry and disconnect on the proof stack after 2026-12-20 14:49 PKT; the 10 MB export limit against real Google (Z6) |
| MVP2 5 Gmail | Backend and web built on the mocks; contract suite; staging proof with real Google done (2026-12-13/14, steps 1–5); ADRs 011 and 013; dead-letter runbook | 7-day expiry, disconnect and the `.eml` parity check on the proof stack after 2026-12-20 14:49 PKT (Z6) |
| MVP2 11 Staging and push | Built on the mocks (migration `0028_push_channels`) | Staging Compose/Caddy/SOPS and the live push proof, both waiting for D-13 (Z6) |
| G1 Decisions and accounts | Partly done; Google accounts and APIs done for local (2026-12-13), consent-screen scopes declared (2026-12-14) | Open decision rows |
| C1 MVP 1 model work carried into MVP 2 | Z1 done (2026-12-13): the Qwen3.5-9B comparison moved to Z7, the answer event binding built and off by default, keeping `qwen3-embedding:0.6b` decided (confirmed by Rayyan on 2026-12-22), the F8 hand-off prepared, not signed; C1 not closed (claim F1 on VAL-01 stays an accepted deviation until Z7) | Z7 |
| MVP2 0 UX design | Drafted (R2, 2026-12-13): People, Identity review, Conflicts, Commitments, Brief and Why/Why-not wireframes, next to the draft Connections section; On `main` 2026-12-15 (PR #41) | Review by both members |
| AU1 Google Sign-In | Built on the mock (R1, 2026-12-13: mock OIDC provider, migration `0031_google_identity`, `POST /auth/google` with PKCE and ID-token checks); On `main` 2026-12-15 (PR #41) | Staging proof with a synthetic Google account (Z6) |
| MVP2 2 Conflicts and relationships | Built, model-free (R4, 2026-12-13: `world_state/`, authority order with reason codes, origin independence, relationships and conflict groups, migration `0030_relationships_conflicts`); On `main` 2026-12-15 (PR #41) | E11 with real extraction measured (Z4, 2026-12-15): DEV selection 0.158, VAL 0.190, not met (fact identity and extraction recall; back to R4 and Z2); calendar events as facts. Relation prompts done (Z2, 2026-12-14): `relations/v2` off (D-20); R4 connects it to `apply_relation` |
| MVP2 6 Hybrid retrieval and explanations | Built, model-free (R6, 2026-12-13: entity hints, graph retriever with fallback, RRF, evidence package v2, Why and bounded Why-not); On `main` 2026-12-15 (PR #41) | E06 and E08 with the real model measured (Z4, 2026-12-15): Recall@10 DEV 0.833, VAL 1.000; E08 grounded met, unsupported 0.053 / 0.083 not met |
| MVP2 7 Commitments and contradiction review | Built, model-free (R7, 2026-12-13: migration `0033_commitments_full`, owners with `owner_confidence`, confirmation, contradiction review); On `main` 2026-12-15 (PR #41) | Commitment F1 at R7's 0.7 threshold measured (Z4, 2026-12-15): DEV 0.575 (not met), VAL 0.710 (at the target); owners given where nobody is named DEV 5, VAL 3 (commitments v1). Commitment prompt done (Z2, 2026-12-14): `commitments/v2` off by default (D-20), feeding R7's fields (2026-12-15) |
| MVP2 8 Briefs and agent guardrails | Built, model-free (R8a and R8, 2026-12-13: `agents/` with role registry, tool allow-lists, run limits and checkpoints, migration `0034_agent_runs`; typed brief pipeline with template fallback); On `main` 2026-12-15 (PR #41) | E21 with the real model measured (Z4, 2026-12-15): DEV correctness 0.042, VAL 0.031, not met (facts stored under other subjects than the meeting's project); brief p95 DEV 11.05 s, VAL 8.56 s, PERF-04 met. Brief prompts and scorecard done (Z3, 2026-12-14); `brief` v2 the default, `judge_brief` v1 the default judge (D-20, 2026-12-15) |
| MVP2 10 Feedback reranking and trust | Built, model-free (R9, 2026-12-13: query signatures, Beta-smoothed weights, trust aggregates, migration `0036_feedback_rerank`); On `main` 2026-12-15 (PR #41) | E15 and PERF-11 measured (Z4, 2026-12-15): E15 not met (feedback lowers relevance@5: a rating covers every version of a document; back to R9); PERF-11 met (p95 19.4 / 14.2 ms) |
| M9–M14 Model work | M9 and M10 (Z1), M11 (Z2), M12 and M13 (Z3) done, Qwen3.5-4B only | Z4 (real-model targets), Z7 (Qwen3.5-9B, M14) |
| MVP2 9 Primary Workflow Readiness | Not started | Z7, signed by both |

---

## 2. How the work is split (decision D-18)

**Rule.** A module that depends on something MVP 1 has not finished or owns goes to **Zarsham Waleed**. A module that can be built and tested now, with the mock providers and the scripted models, goes to **Muhammad Rayyan Faisal**. Both members work in parallel.

A module **depends on MVP 1** when it needs at least one of these:

- **the real model:** the model host and the evaluation tunnel set up for MVP 1, and its run rules;
- **the MVP 1 dataset release:** the first DVC push and `datasets-mvp1-v0.1.0`, which every MVP 2 dataset push and tag comes after;
- **MVP 1's open accounts item:** the synthetic Google test accounts (MVP 1 §2.2), needed for every staging proof;
- **MVP 1's deviations** (claim F1 on VAL-01, PERF-03, the forbidden claims, the unsupported rate in shown answers, demonstration step 5), or the `mvp1` tag, which MVP2 9 needs.

**What changes from the MVP 2 plan (§3, §9):**

- The model work (lane M: M9–M14 and the real-model measurements) moves from Rayyan to Zarsham. Zarsham ran all of MVP 1's model work and has the model host.
- The staging proofs stay with Zarsham, and the staging-only part of MVP2 11 joins them.
- Rayyan takes every deterministic code module: AU1, MVP2 0, the rest of MVP2 1, MVP2 2, the projector part of MVP2 3, the code of MVP2 6, 7, 8 and 10, and the F13 adapters. That includes the Neo4j Compose and CI pieces left in MVP2 3.
- Lanes B and E/I are unchanged.

**Balance.** Rayyan's list has more code. Zarsham's modules wait on handoffs from it (§6), so they leave gaps. If Rayyan's modules slip by more than three working days, Zarsham takes **R10** (evaluation adapters) first, because it is closest to his evaluation work. If they slip further, the cut order in the MVP 2 plan (§15) applies.

---

## 3. Modules for Rayyan (no MVP 1 dependency)

Everything here is built and tested with the mock providers and the scripted models, as MVP 1 was. Measured targets that need the real model are listed in Z4, not here.

### R0 — Handoff contracts (first; merged to `main` early)
- **Why first:** Z2's `relations/v1` and `commitments/v2` prompts and Z3's `brief/v1` prompt and scorecard need a schema to target, and every later model measurement (Z4, Z7) waits on them. They go to `main` before any other module, as the one exception to D-19 (§7).
- **Build** (contracts 1.5.0, additive):
  - `RelationProposal` (REQ-4.8-07): subject, relation predicate (`supervised_by`, `member_of`, `works_on`), object, **owner**, status current/former/possible, validity. A relationship belongs to its subject, the one supervised: "Ali supervised_by Dr Noor" belongs to Ali (decided 2026-12-13). The relation gold builder had the supervisor as owner and is corrected; regenerate the gold before the Z5 audit;
  - commitment fields v2 (REQ-4.12-08): `owner_confidence` (already in MVP 1) plus a stated `status`; `uncertain` is set by the world state, never proposed;
  - `MeetingBrief` v1 and `MeetingBriefDraft` (REQ-4.12-01 to -17), with the schema rules: every item cited except a `missing_evidence` question, an ownerless commitment marked uncertain, both versions cited for a change, no free-form person summary, `missing_access` with source, reason and effect.
- **Done when:** the contract tests pass, the JSON schemas are regenerated (`contract-drift`), every MVP 1 suite is unchanged, and Zarsham has reviewed the contracts.
- **Sensitive:** `packages/contracts-*`. Zarsham reviews.
- **Commit:** `feat(contracts): add relation, commitment v2 and MeetingBrief v1 contracts`

### R1 — AU1 Google Sign-In
- **Build:** as in the MVP 2 plan, §8 AU1:
  - the mock OIDC identity provider;
  - the `google_identity` table;
  - `POST /auth/google` with PKCE, validating the ID token for issuer, audience, expiry, nonce and `email_verified`;
  - linking an existing account only after reauthentication;
  - no connector scope granted by sign-in;
  - "Continue with Google" and the linked-identity settings.
- **Done when:**
  - TC-4.1-07 passes against the mock identity provider;
  - forged, expired and wrong-audience tokens are rejected;
  - the isolation suite covers the new routes.

  The staging proof with a synthetic Google account is Z6.
- **Sensitive:** `auth/` and a migration. Zarsham reviews; the PR lists the risks checked.
- **Commits:**
  - `feat(mockprov): add mock OIDC identity provider`
  - `feat(db): add linked Google identities`
  - `feat(auth): add Google Sign-In separate from connector authorization`
  - `feat(web): add Continue with Google and linked identity settings`

### R2 — MVP2 0 UX design
- **Build:** wireframes in `mvp1/docs/web/wireframes.md` for:
  - People and Identity review, drawn as built in MVP2 1, so the review can change them;
  - Conflicts, with the ConflictCard;
  - Commitments;
  - Brief;
  - the Why/Why-not panel with graph paths.

  Also review the draft Connections section (§10 of `wireframes.md`), which covers Drive and Gmail.
- **Done when:** both members have reviewed them. Do this first: R6–R9 build screens from them.
- **Commit:** `docs(web): add MVP 2 wireframes`

### R3 — MVP2 1 identity: finish
- **Build:**
  - **E04** with F13's identity scorer, run on the identity tables after replaying the DEV worlds (model-free: connector headers plus scripted extraction);
  - Playwright end-to-end and axe tests for the people pages and the review screen;
  - per-user serialization of identity resolution, so two workers can't create the same new person twice;
  - confirm or change the overnight decisions recorded in `mvp2/evidence/identity-progress.md`:
    - an exact address from headers, invites or Drive owners counts as verified;
    - people named in documents go through the identity rules instead of MVP 1's exact-name match;
    - deleting a person blocks their email addresses from being learned again, not their name;
    - the policy file is written as JSON-style YAML.
  - the identity part of R10 (the scorer adapter that reads the identity tables), built here because E04 needs it;
  - the identity unmerge-on-request runbook and the ADR for identity policy v1 (D-16) *(added 2026-12-13)*.
- **Done when:** E04 is recorded against its target (MVP 2 plan §8 MVP2 1 and §12), the e2e tests are green, and the decisions are confirmed in the progress file.
- **Sensitive:** Zarsham reviews `0029_identity` and the merge/unmerge code. The supervisor looks at both before Gate 4 (OI-11).
- **Commits:**
  - `test(eval): add entity resolution evaluation E04`
  - `test(web): add people and identity review end-to-end tests`
  - `fix(identity): serialize identity resolution per user`

### R4 — MVP2 2 conflicts and relationships
- **Build:** all of MVP 2 plan §8 MVP2 2, in a new `world_state/` package, starting with a behaviour-preserving split of `memory/world_state.py`:
  - the full authority order with selection reason codes;
  - `config/authority/map-v1.yaml`;
  - the authoritative tag on uploads. The Drive tag stored on `drive_files` by MVP2 4 starts counting here;
  - origin independence through `origin_fingerprint`;
  - `relationships` and `relationship_evidence` with ownership and current/former/possible status;
  - conflict groups;
  - re-evaluation of dependents;
  - disputed stable claims;
  - undo of a correction within 10 minutes;
  - the **dependents hook** (REQ-4.7-16): a correction, supersession, deletion or undo calls registered re-evaluators, which cancel pending notifications; R8 registers briefs on it, and TC-4.7-07 is closed there *(added 2026-12-13)*.
- **Uses:** R0's `RelationProposal`. Until Z2 delivers, relationships come from connectors and scripted models.
- **Done when (model-free):**
  - E11 on the DS6 conflict gold, with oracle extraction, meets recall ≥ 0.8 and correct current selection ≥ 0.9, and beats "newest wins";
  - no silent overwrite;
  - a user correction is never demoted;
  - forwarded copies don't count as independent.

  E11 with real extraction is Z4.
- **Sensitive:** migrations. Zarsham reviews.
- **Commits:** the six in MVP 2 plan §8 MVP2 2.

### R5 — MVP2 3 Neo4j: projector and the rest
- **Build:**
  - the graph projector on its own Celery queue `graph`, with version checks against `projection_status`, and a `graph-worker` Compose service;
  - the Neo4j reconciler in the hook left by the infrastructure commit;
  - full rebuild and `autonoetic-admin backfill --store neo4j`, and `--store chroma --reembed` for an embedder change (Z1);
  - the PostgreSQL fallback traversal;
  - the deletion cascade and E12 extended to Neo4j, using the hook in `deletion/person.py`;
  - a sync-role function that lists users, replacing the evaluation-login listing the nightly job uses today;
  - Grafana panels for the graph and reconciliation;
  - the Neo4j image digest and its CI image scan;
  - the Neo4j rebuild and reconciliation runbook, and ADR 006 moved from Proposed to Accepted *(added 2026-12-13)*.
- **Done when:** the MVP 2 plan's §8 MVP2 3 checks pass, including TC-4.3-06 (re-embed with `--reembed`, using Z1's embedder decision):
  - ingestion works with Neo4j off;
  - a rebuild equals the incremental graph;
  - every returned ID is revalidated;
  - E12 = 0 including Neo4j.
- **Sensitive:** migrations and `deletion/`. Zarsham reviews.
- **Commits:**
  - `feat(projection): add Neo4j projector with version checks`
  - `feat(projection): add graph reconciliation, rebuild and backfill`
  - `feat(retrieval): add PostgreSQL graph fallback traversal`
  - `feat(deletion): add Neo4j to deletion cascade and verification`
  - `feat(db): add sync-role user listing for nightly reconciliation`
  - `chore(infra): add graph worker and graph queue`

### R6 — MVP2 6 hybrid retrieval and explanations: code
- **Build:** everything in MVP 2 plan §8 MVP2 6:
  - entity hints;
  - the graph retriever with fallback;
  - fusion (RRF, k = 60) with independence grouping;
  - evidence package v2 with disclosures;
  - Why, and bounded Why-not with zero model calls;
  - injection-flagged evidence shown with a warning and never the sole support;
  - `GET /why-not/{kind}/{id}`;
  - the explanation panel.

  Add a **request-level graph and temporal switch**, so F13's C−graph and C−temporal runs really differ from C. Today their records say `flags_honoured: false`.

  Name the graph-down flag `graph_unavailable`, as SRS REQ-4.8-09, SDS §5.1.5 and TC-4.8-04 do (the MVP 2 plan said "degraded"). Build R10's API-driven Gmail/Drive replay here, because "E13 through the API" needs it *(added 2026-12-13)*.
- **Done when (model-free):**
  - E13 = 0 on every permission counterfactual through the API with the scripted model;
  - every path and citation resolves and is eligible;
  - the graph-down fallback works;
  - Why-not makes zero model calls.

  E06 and E08 with the real model are Z4.
- **Commits:** the six in MVP 2 plan §8 MVP2 6.

### R7 — MVP2 7 commitments and contradiction review: code
- **Build:**
  - migration `commitments_full`;
  - commitment proposals with `owner_confidence`, where an uncertain owner is never assigned silently;
  - owner and deadline confirmation, "Not mine" and "awaiting others";
  - no reminders and no contact with third parties;
  - ConflictCard from R4's conflict groups, where a choice becomes a user correction;
  - the Commitments and Conflicts screens.
- **Uses:** R0's commitment fields v2, so Z2's `commitments/v2` prompt can start before R7.
- **Done when (model-free):**
  - no reminder for an unconfirmed owner;
  - a test asserts that no outbound call exists;
  - planted-conflict recall ≥ 0.8 on DEV;
  - resolving a card keeps history.

  Commitment F1 with the real model is Z4.
- **Sensitive:** a migration. Zarsham reviews.
- **Commits:** the five in MVP 2 plan §8 MVP2 7.

### R8 — MVP2 8 briefs and agent guardrails: code
- **Build:**
  - the typed brief pipeline (MVP 2 plan §8 MVP2 8, steps 1–12) with the scripted model;
  - the template fallback and the schema validator;
  - the background and change triggers, and the outdated status;
  - delivery at T−2 h;
  - `POST /briefs/{id}/feedback`;
  - `agents/` (role registry, tool allow-lists, run limits, PostgreSQL checkpointer);
  - the Brief screen and "Prepare me";
  - the agent guardrails in full (REQ-4.22-09 to -11; TC-4.22-04, TC-4.22-05): immutable run context; delegation limits (3/4 memory delegations, 2 retrieval rounds, 2/3 planning delegations) with a disclosed partial answer; agents refused any canonical write *(added 2026-12-13)*;
  - briefs registered on R4's dependents hook, so a correction or undo marks briefs outdated (REQ-4.7-16, TC-4.7-07) *(added 2026-12-13)*;
  - SEC-08 rate-limit classes for the brief routes, with TC-SEC-03 and TC-SEC-05 re-run on the new routes *(added 2026-12-13)*.
- **Uses:** R0's `MeetingBrief v1`, so Z3's `brief/v1` prompt can start before R8.
- **Done when (model-free):**
  - every item has evidence (enforced by the schema);
  - zero items come from a disallowed source;
  - a complete brief works with Calendar and uploads only;
  - no free-form person summary;
  - the guardrail tests pass (TC-4.22-04, TC-4.22-05: allow-lists, run and delegation limits, immutable context, no canonical write);
  - TC-4.7-07 passes.

  E21 with the real model is Z4.
- **Sensitive:** a migration. Zarsham reviews.
- **Commits:** the nine in MVP 2 plan §8 MVP2 8.

### R9 — MVP2 10 feedback reranking and trust: code
- **Build:** query signatures, Beta-smoothed weights, one-hop generalization and trust aggregates (MVP 2 plan §8 MVP2 10). Feedback never affects eligibility.
- **Done when (model-free):**
  - duplicate feedback is idempotent;
  - "not convincing" leaves the weights unchanged;
  - the reranker adds ≤ 300 ms (PERF-11) with the stub embedder;
  - the nightly rebuild-and-compare test passes (TC-4.17-05) *(added 2026-12-13)*.

  E15 on the real stack is Z4.
- **Commits:** the three in MVP 2 plan §8 MVP2 10.

### R10 — F13 adapters for real outputs
- **Build:**
  - scorer adapters for identity (from the identity tables), graph (Neo4j or fallback), briefs (`MeetingBrief v1`), Why-not (`GET /why-not`) and reranking;
  - a harness replay that drives Gmail and Drive through the API (connect, select labels, pick files, Stop and Exclude), so E13 runs on the real stack;
  - an integration test that asserts `metrics.provenance` in a recorded `eval_runs` row;
  - email extraction gold (`mvp2/extraction.jsonl`) in the E02 scorer.

  Built step by step as R3–R9 land: the identity adapter in R3 and the API replay in R6, because their checks need them.
- **Done when:** every MVP 2 metric in MVP 2 plan §12 can be scored from a real run, with scripted models in CI.
- **Commits:**
  - `feat(eval): replay Gmail and Drive through the API`
  - `feat(eval): add scorer adapters for MVP 2 outputs`

---

## 4. Modules for Zarsham (depend on MVP 1)

Model runs follow MVP 1's rules:
- synthetic data only;
- the tunnel key never in git;
- one model job at a time;
- tune on DEV and run VAL once at the end;
- never change a target, gold or a metric definition to pass;
- a new report folder for every run.

### Z1 — C1 MVP 1 model work carried into MVP 2
- **Needs:** the model host and MVP 1's recorded deviations.
- **Build:**
  - **Claim F1 on VAL-01** (0.588): stays an accepted deviation until Z7. The Qwen3.5-9B comparison moved to the end of MVP 2 (Z7), decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host.
  - **DEV-02 c022's failure class** (a value from a related but different context): a general fix tuned on DEV. DEV-01 c022 was closed on 2026-12-10.
  - **The "earlier value about the present" failure class** (VAL-01 c009, c024 and c025, and demonstration step 5) and the **unsupported rate in shown answers** (0.053 DEV, 0.079 VAL-01, against 5%) *(added 2026-12-13)*.
  - **The PERF-03 decision** (first token p95 5.2–5.7 s against 3 s), which the readiness record needs before the MVP 2 briefs *(added 2026-12-13)*.
  - **The embedder decision** (M10): record keeping `qwen3-embedding:0.6b` in the registry, with ADR 007. If the team changes it, re-embed with R5's backfill.
  - **The F8 hand-off:** the MVP 1 human items (double scoring and the licence review).
- **Done when:** each MVP 1 deviation is closed with numbers or re-accepted in the MVP 2 readiness record. MVP2 9 can't be signed before that. The embedder decision and the F8 hand-off also come before the MVP 1 sign-off and the `mvp1` tag, which the readiness record lists them as blocking.
- **Commits:**
  - `fix(...)` for c022's failure class
  - `docs(eval): record embedder decision`
  - `docs(eval): sign provisional model selection hand-off`

### Z2 — M11 email-aware extraction
- **Needs:** the model host; R0's relation and commitment contracts (on `main` first).
- **Build:**
  - an email section for the extraction prompt: aware of headers and quoted text, with forwarded copies not counted twice;
  - `relations/v1` with ownership ("Ali's supervisor" versus "my supervisor");
  - `commitments/v2` with `owner_confidence`.

  Each prompt is behind its versioned setting, so the old behaviour can be reproduced. Measure on DEV against the email extraction gold (`mvp2/extraction.jsonl`, from DS5), then VAL once.
- **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal)** (D-20, after the DEV runs and VAL-01 once): the email section is on for email; `relations/v1` is off; commitments v2 is off by default. Relations are stored as claims with a relation predicate through R4's apply_relation (status current/possible/former); no new proposal kind or migration. R4 connects the relations prompt to it when it switches from scripted models (Rayyan's step, at or after the joint merge). `relations/v2` gives each relation as a claim (subject, relation predicate, object) with its status, the shape `apply_relation`'s `RelationInput` takes.
- **Decided 2026-12-15 (Zarsham Waleed), at the joint merge:** R7's commitment design wins. `uncertain` is a separate flag set by R7's owner policy (`commitments/owner.py`, `OWNER_CONFIDENCE_MIN` 0.7); the status stays open, done or cancelled. Commitments v2 feeds R7's fields (`owner_confidence` and the stated status); its own uncertain status and 0.6 threshold are dropped. Recorded Z2 numbers were measured at 0.6 and are not re-run; commitment F1 at 0.7 is measured in Z4.
- **Hands to:** R4 and R7, which switch from scripted models to these prompts.
- **Commits:**
  - `feat(extraction): add email-aware prompt section`
  - `feat(extraction): add relation extraction prompt v1`
  - `feat(commitments): add commitment extraction prompt v2`
  - `docs(eval): record email extraction on DEV`

### Z3 — M12 and M13 brief generation, judge and scorecard
- **Needs:** the model host; R0's `MeetingBrief v1` contract (on `main` first).
- **Build:**
  - prompts `brief/v1` and `judge_brief/v1`;
  - the scorecard on the DEV meeting gold: Qwen3.5-4B now, plus one hosted model as a synthetic-only reference. Record quality, p95 latency and VRAM in `eval/reports/model-selection-v2.md` and update the registry. Its Qwen3.5-9B column moves to Z7 (decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host).
- **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal)** (D-14, D-20): briefs are held to PERF-04 (p95 < 30 s) only; PERF-03 (first token) applies to interactive answers, not to briefs, which are generated in the background before a meeting. The hosted reference model is skipped for now (optional in Z7).
- **Round 2 (2026-12-14):** `brief/v2` and `judge_brief/v2`, measured on DEV, then VAL once.
- **Decided 2026-12-15 (Zarsham Waleed and Muhammad Rayyan Faisal)** (D-20): `brief/v2` is the default brief prompt, the only version that meets the forbidden-claims target of 0 (DEV 3 → 0, VAL 8 → 0), for about 0.01 of correctness; v1 stays selectable. `judge_brief/v1` stays the default judge. `judge_brief/v2` is not adopted yet: on VAL its support fell (0.711 → 0.615), and without human labels it can't be told whether the briefs or the judge got worse. Revisit once the DS5 human labels exist.
- **Wired into R8 by Zarsham Waleed on 2026-12-15:** R8's pipeline calls the prompt `AUTONOETIC_BRIEF_PROMPT_VERSION` chooses: `2` (the default), `1`, or R8's own `meeting-brief-v1`, kept selectable unchanged. R8's slots become the evidence pack, and each change's before value, from R8's own change text, is marked not current. Only the purpose, talking points and narrative go back, through R8's grounding unchanged; participants never come from the model. R8's person-summary test runs on `meeting-brief-v1`, the prompt it checks, and a v2 test sits beside it. Z4's E21 therefore measures `brief` v2 in R8's pipeline.
- **Hands to:** R8 (the brief pipeline switches from the scripted model).
- **Commits:**
  - `feat(briefs): add brief and brief judge prompts`
  - `docs(eval): add brief model scorecard`

### Z4 — Real-model measurements of the MVP 2 targets
- **Needs:** the model host; each code module from Rayyan as it lands; R10's adapters.
- **Build:**
  - real-model runs and reports for E06 and E08 on cross-source cases (MVP2 6);
  - E11 with real extraction (MVP2 2);
  - commitment F1 (MVP2 7);
  - E21 (MVP2 8), with `brief` v2, the prompt R8 calls by default since 2026-12-15;
  - E15 (MVP2 10);
  - E04 including names extracted by the model (MVP2 1);
  - the C−graph and C−temporal ablations;
  - E05, E09 and E10 with the real model (graph quality, memory across sessions, obsolete use and false-premise correction; QUAL-05) *(added 2026-12-13)*;
  - the real-model injection run with the email and Drive fixtures through answers and briefs (SAFE-07, TC-SAFE-01) *(added 2026-12-13)*;
  - PERF-11 and brief p95 on the target hardware (TC-PERF-07, TC-4.12-07) *(added 2026-12-13)*;
  - the weekly validation run (the nightly DEV regression in CI stays model-free).

  A missed target goes back to the code module's owner with the evidence, before anyone treats it as a deviation.
- **Commits:** `docs(eval): record <metric> on DEV`, one per metric.

### Z5 — MVP 2 dataset release
- **Needs:** MVP 1's first DVC push (Google Drive for Desktop set up) and the embedder decision (Z1).
- **Build:**
  - push the MVP 2 stages;
  - the DS4 human audit and the DS5/DS6 double annotation **with Rayyan** (two annotators, scoring without seeing each other's scores), then `audit-score-google` and κ for each world;
  - tag `datasets-mvp2-v0.1.0`;
  - generate TEST-01..03's Gmail and Drive parts outside the repo and hand them to the supervisor with hashes. Never in git, never in plaintext in the repo. *2026-12-14: the generator refuses locked-test worlds at every step (kept, no override), so a hand-over note and an empty hash register went to the supervisor instead; how the worlds are built and where the hashes live are the supervisor's decisions ([datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03)).* *Later on 2026-12-14 (Zarsham Waleed), replacing "no override": the generator's `custodian-build` command lets the supervisor build TEST-01..03, MVP 1 and MVP 2 parts, outside every repository, DVC store and Drive folder; the hand-over note gives the commands; the hashes stay in the supervisor's register.* **Done 2026-12-14:** TEST-01..03 generated by the team under the supervisor's delegation on the model-host PC with Claude Code, following the procedure fixed beforehand (`SUPERVISOR_CLAUDE_PROMPT.md`); no world content viewed by the team; specs and plaintext deleted; four AES-256 archives, the password given to the supervisor and no written copy kept by the team; the laptop copy deleted, the only copy on the model-host PC until handed to her (dates to record in the datasets README); hashes emailed to her and recorded in the [datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03).
  - **Refresh `dvc.lock` on `main`** *(2026-12-15)*: c12cbbe (the seeding tool's same-project refusal) and 7176a92 (`custodian-build`) changed the generator's code after the 2026-12-13 push, so `dvc status` lists all 13 stages with only the dependency `tools/world-generator/autonoetic_worldgen` changed; `dvc status -c` is in sync. A `dvc repro` on 2026-12-15 changed only `git_sha` in the 10 world manifests (5 × `manifest.json`, 5 × `mvp2/manifest.json`) and, through their hashes, `datasets/audit/gold-sizes.md`; no world content. It was not committed, so the data never records a branch commit. After both of Zarsham's PRs are merged: one small PR from a branch made from `main`: `dvc repro`, check that only `git_sha` and `gold-sizes.md` change, commit `dvc.lock` (with `gold-sizes.md`), one `dvc push`.
- **Commits:**
  - `chore(datasets): refresh dvc.lock after the generator changes`
  - `data(datasets): record the MVP 2 audit and agreement`
  - `data(datasets): record dataset version datasets-mvp2-v0.1.0`

### Z6 — Google accounts, staging and connector proofs
- **Needs:** MVP 1's open accounts item (synthetic Google test accounts) and the team's Google Cloud project.
- **Build:**
  - **The G1 accounts** (MVP 2 plan §2.3):
    - the Gmail, Drive and Picker APIs;
    - the `drive.file` and `gmail.readonly` scopes on the consent screen;
    - the referrer-restricted Picker key;
    - at least two synthetic test accounts.
  - **The seeding tool's (A27) own Desktop OAuth client and allow-list,** then seed DEV-01 and DEV-02 into those accounts.
  - **Drive staging proof,** including the real Picker under the app's CSP.
  - **Gmail staging proof,** including the 7-day Testing-mode expiry.
  - **The Cloud console rows** in both checklists.
  - **AU1's staging proof** once R1 is merged.
  - **ADRs 010 onward** for the Gmail scope and route (D-10), Drive Picker and `drive.file` (D-11) and the `.eml` fallback (A17), and the Gmail and Drive dead-letter triage runbook *(added 2026-12-13)*.
  - **D-13:**
    - if the staging VM is approved: the staging Compose project with Caddy and SOPS, the Pub/Sub topic and subscription, and the live push proof (an edit reaches the app through push, a forged webhook is rejected, a lost push is reconciled, a short-expiry channel is renewed);
    - if not: push is recorded as not applicable, as the SRS allows.
- **Commits:**
  - `test(drive): record the staging proof`
  - `test(gmail): record the staging proof`
  - `test(auth): record the Google Sign-In staging proof`
  - `chore(infra): add staging Compose project with Caddy and SOPS secrets`
  - `docs(evidence): record the live push proof`

### Z7 — MVP2 9 Primary Workflow Readiness (signed by both)
- **Needs:** the `mvp1` tag, Z1 closed, every module above, audited gold.
- **Build:**
  - `eval/autonoetic_eval/demonstration_mvp2.py`, with scripted models and `--model gateway`, including Neo4j stopped mid-run and the Gmail Stop-and-Exclude step;
  - the MVP 2 evaluation report: conditions A, B, B′, C, C−graph and C−temporal on DEV and VAL;
  - the Qwen3.5-9B comparisons for claim recall (M9) and briefs (M13), on DEV then VAL once, with VRAM and latency (moved here from Z1 and Z3, decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host);
  - optionally, the hosted reference model for briefs, on synthetic data only (ADR 004); skipped in Z3, decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal);
  - M14, the re-check on VAL;
  - VAL calibration of the identity bands and conflict parameters as `policy-v1.1`, which Rayyan confirms because it is his code;
  - the screen recording;
  - `mvp2/evidence/primary-workflow-readiness.md`.
- **Commits and tags:**
  - `docs(eval): compare Qwen3.5-9B for claim recall and briefs`
  - `test(eval): add MVP 2 demonstration scenario`
  - `docs(eval): add MVP 2 evaluation report`
  - tag `mvp2-rc1`, then the fixes, then `docs(mvp2): record Primary Workflow Readiness`
  - tag `mvp2`

The browser extension (lane X) stays with Zarsham, independent of MVP 2 and below every Z module.

---

## 5. Shared work

| Work | Why both |
|---|---|
| DS4 audit and DS5/DS6 double annotation (Z5) | Agreement needs two annotators working blind |
| Review of the other member's sensitive PRs: migrations, contracts, `auth/`, `policy/`, `deletion/`, identity merge/unmerge | MVP 2 plan §3 and OI-11 |
| MVP2 9 sign-off (Z7) | Readiness is signed by both |
| Open decision rows in MVP 2 plan §2.2 (G1) | Team decisions |

---

## 6. Handoffs and order of work

| Handoff | From → to | What | Needed before |
|---|---|---|---|
| Relation proposal schema | R0 → Z2 | Contract in `packages/contracts-py`, on `main` | `relations/v1` |
| Commitment schema with `owner_confidence` | R0 → Z2 | Contract, on `main` | `commitments/v2` |
| `MeetingBrief v1` | R0 → Z3 | Contract, on `main` | `brief/v1`, scorecard |
| Email, relation and commitment prompts | Z2 → R4, R7 | Versioned prompts | R4 and R7 on the real model |
| Brief prompts | Z3 → R8 | Versioned prompts | E21 |
| Graph and temporal request switch | R6 → Z4 | Real C−graph and C−temporal | Ablation report |
| Scorer adapters | R10 → Z4, Z7 | Real-output scoring | Every real-model report |
| Mock-tested Google Sign-In | R1 → Z6 | Merged AU1 | AU1 staging proof |
| Dependents hook | R4 → R8 | Re-evaluators called on correction, supersession, deletion and undo | TC-4.7-07 |
| Embedder decision | Z1 → R5 | Registry entry; re-embed only if it changes | TC-4.3-06 |
| Identity adapter, API replay | R10 → R3, R6 | Built inside R3 and R6 | E04; E13 through the API |
| Audited gold | Both → Z4, Z7 | Signed audit sheets | Reported metrics |

**Order of work:**

| Member | Order |
|---|---|
| Rayyan | **R0 (merged to `main` first)** → R2 → R1 → R3 (with R10's identity adapter) → R4 → R5 → R6 (with R10's API replay) → R10 (the rest) → R7 → R8 → R9 |
| Zarsham | MVP 1 human items that need no model (DVC push, TEST handover, Calendar expiry check after 2026-12-14 17:24 PKT, screen recording) → Z6 accounts → Z1 → MVP 1 sign-off and `mvp1` tag (after Z1's embedder decision and F8) → Z5 → Z2 (once R0 is on `main`) → Z3 (once R0 is on `main`) → Z6 staging proofs → Z4 (as modules land) → Z7 |

Target weeks follow the MVP 2 plan §9 (W8–W12, Gate 4 at mid-defense). A slip is measured against those weeks.

If a module slips by more than three working days, apply MVP 2 plan §15 (cut order) instead of compressing MVP2 9.

---

## 7. Working rules

- **Branches and merging (decision D-19, 2026-12-13):**
  - `main` is protected (nine required checks).
  - Each member works on their own branch, `mvp2/<member>-<module>` or one long-lived `mvp2/<member>` branch, merging `main` into it regularly.
  - Work is built, tested and reviewed on that branch. Both members' work is merged to `main` together, when both have completed their modules, through a pull request with **Create a merge commit**, so each commit keeps its author.
  - **Exception: handoffs.** These go to `main` as soon as they are reviewed and green, so the other member can build on them: R0 (contracts, and any later contract the other member's work depends on), R1 (merged AU1, for Z6's staging proof), R6's graph and temporal request switch (for Z4's ablations) and R10's scorer adapters (for Z4 and Z7) *(widened 2026-12-13)*.
  - **Landing on `main` (so `commit-policy` passes).** Never use GitHub's merge button: it authors the merge commit with the GitHub profile name, which is not on `.github/commit-authors.txt` (merge commits `7a6f451` and `03d8485` failed this way). Instead:
    1. merge `origin/main` into the branch locally (`git merge --no-ff origin/main`), so git authors the merge commit with the configured name;
    2. run the CI checks locally (ruff, mypy, the five pytest suites, the contract and OpenAPI drift checks, the web lint, typecheck, tests and build), then push the branch and open the pull request;
    3. when CI is green and the other member has reviewed it, fast-forward `main` to the exact commit CI tested: `git push origin <branch>:main`. If `main` moved meanwhile, repeat from step 1.
  - **Module branches.** Rayyan's modules are built on `mvp2/rayyan-<module>` branches cut from `mvp2/rayyan` and merged back into it locally with `git merge --no-ff`.
- **Commits:** Conventional Commits under the author's own GitHub username, ending with `Refs: <epic>`, with no AI attribution (MVP 2 plan §13). Each commit passes the MVP 1 suites; no recorded MVP 1 number changes.
- **Migrations:** in this phase only Rayyan adds them. If a Z module needs one, Zarsham asks first, so numbers never clash. Numbers reserved so parallel modules don't collide (each `down_revision` is the previous number; a module built before its predecessor is merged points at the latest merged revision and is re-pointed when it is merged into `mvp2/rayyan`):

  | Number | Module | Contents |
  |---|---|---|
  | `0030_relationships_conflicts` | R4 | `relationships`, `relationship_evidence`, conflict groups, `origin_fingerprint` index |
  | `0031_google_identity` | R1 | `google_identity` |
  | `0032_projection_status` | R5 | `projection_status`, sync-role user listing function |
  | `0033_commitments_full` | R7 | commitments with owners, precision, `uncertain` and evidence |
  | `0034_agent_runs` | R8 (guardrails part, built first) | agent runs, run limits record and checkpoints |
  | `0035_meeting_briefs` | R8 (brief part) | `meeting_briefs`, `brief_items`, `brief_item_evidence` |
  | `0036_feedback_rerank` | R9 | query signatures and reranking weights, if R9 needs tables |
| `0037_feedback_undo_stats` | R9 (open items, 2026-12-15) | `feedback_events.undoes` (undo of a rating) and `suggestion_acceptance` (acceptance statistics) |
- **Contracts:** whoever bumps `CONTRACTS_VERSION` regenerates the JSON schemas and the API client in the same PR. The other branch merges `main` before its own bump. R0 takes 1.5.0.
- **Lockfiles:** if `uv.lock` changes, regenerate `requirements.txt` (CI's contract-drift check).
- **Tracker:** the last PR of a module updates its row in MVP 2 plan §16.
- **Model safety:** synthetic data only through the tunnel; the model host's address and key never go in git, reports or PRs.
