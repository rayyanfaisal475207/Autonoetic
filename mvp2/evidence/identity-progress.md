# MVP2 1 — Backend-owned identity resolution (C14): progress

Worktree `D:\Autonoetic\.worktrees\identity`, branch `mvp2/identity` (overnight session,
2026-12-10 to 2026-12-12). Written instead of editing the §16 tracker (overnight rules).

## Done

All six planned code commits for MVP2 1 are on `mvp2/identity`, each passing the full gate on
its own tree (on top of the finished MVP 1 code, `6620fc2`). The E04 commit is skipped as
instructed (see Open).

| Commit | Message | What it holds |
|---|---|---|
| `528cba2` | feat(db): add entity aliases, identity candidates, decisions and redirects | Migration `0029_identity` (four tables, `entity_canonical_id()`, widened checks on `entities.status`, `notifications.kind/need_type`, `deletion_requests.scope`), the A20 backfill, ORM models, isolation suite, migration test on MVP 1 rows |
| `0e0287e` | feat(identity): add mention intake, blocking and features | `identity/normalize.py` (keys, Jaro-Winkler), `mentions.py` (raw observations only), `features.py` (blocking and pair features) |
| `6f0e3a8` | feat(identity): add scoring and per-source merge policy | `config/identity/policy-v1.yaml`, `identity/policy.py`, `identity/resolver.py`; intake wired into the calendar and Drive sinks, the email observation writer (Gmail and `.eml`) and extraction; feed items for review; document deletion cleans identity rows |
| `64dd3b2` | feat(identity): add merge redirects and reversible unmerge | `identity/merge.py`; reads follow redirects (retrieval, evidence, suggestions, memory routes); the merge → unmerge property test |
| `bf5c8ef` | feat(api): add identity review and entity endpoints | `GET /entities`, `GET/DELETE /entities/{id}`, `POST /entities/{id}/merge`, `/unmerge`, `GET /identity-review`, `POST /identity-review/{id}`; `identity/review.py`; `deletion/person.py`; `identity/backfill.py`; `identity` rate-limit class |
| (last) | feat(web): add people pages and identity review | `/people`, `/people/[entityId]`, `/people/review`, People in the navigation, review items in the insight feed link to the review; this file |

API additions (there is no `CHANGELOG-API.md` in the repository, so they are listed here and
in the commit messages): the six identity routes above; `NotificationOut.kind` and
`need_type` accept `identity_review`.

## Test numbers

Numbers from the last commit's tree (the full gate: ruff, ruff format, mypy for backend,
contracts and mock providers, OpenAPI and schema `--check`, api-client `--check`, eslint, tsc,
every suite):

| Suite | Result |
|---|---|
| Backend unit | 461 passed |
| Backend integration (isolation and connector contract suites included) | 504 passed |
| Contracts | 60 passed |
| Mock providers | 62 passed |
| World generator | 231 passed |
| Eval unit / integration (DEV-01 replay, injection suite) | 41 / 8 passed |
| Web component and client tests (`npm test`) | 121 passed (19 files) |
| Web production build | compiled, `/people`, `/people/[entityId]`, `/people/review` |

Identity tests added over the six commits:

- unit: `test_identity_features.py` (16: Jaro-Winkler reference values, keys, addresses, "I"/"me",
  pair features), `test_identity_policy.py` (13: the score, TC-4.8-01's cases, the hard rules,
  the policy file read identically by PyYAML, refused unsafe edits);
- integration: `test_identity_migration.py` (A20 backfill on MVP 1 rows), `test_identity.py`
  (12: intake, blocking across users and redirects, context, the same address across sources,
  a shared name alone, two addresses on one invite, role mailboxes, extracted names, the user,
  reconciliation, backfill), `test_identity_merge.py` (26: 24 seeded merge → unmerge property
  cases, refusals, reads through redirects), `test_identity_api.py` (the whole flow through
  upload, parse and scripted extraction), isolation suite (new tables, cross-user candidates,
  aliases and redirects, append-only decisions, the new routes' foreign IDs);
- web: `people.test.tsx` (7, axe on the list, person page, unmerge dialog and review),
  `insights.test.tsx` (identity review feed item).

Hard rules, where they are tested: role accounts never auto-merge
(`test_a_role_account_never_merges`, `test_role_accounts_never_merge_but_the_same_mailbox_is_one`);
a display name alone never merges for Gmail/Calendar
(`test_a_display_name_alone_never_merges_for_gmail_calendar_or_drive`,
`test_a_shared_name_alone_never_merges_and_asks_only_with_context`); an extracted name never
auto-merges without an exact email (`test_an_extracted_name_never_auto_merges_without_an_exact_address`,
`test_an_extracted_name_never_merges_without_an_exact_address`, and the API flow); candidates
never cross users (`test_identity_rows_never_cross_users`, `test_blocking_by_address_name_key_and_name_word`,
the isolation suite's route check).

## Decisions made (from mvp2/README.md, the main plan and SRS v1.4; for team review)

1. **Policy file format.** `config/identity/policy-v1.yaml` is YAML written in its
   JSON-compatible flow style with full-line comments. PyYAML is not a backend dependency and
   none may be added, so the backend strips comment lines and parses JSON; a unit test checks
   PyYAML reads the same values. The Dockerfile copies `config/identity` into the image.
2. **Jaro-Winkler implemented in-house.** rapidfuzz is not a dependency; `identity/normalize.py`
   implements Jaro-Winkler (prefix scale 0.1, up to four characters), checked against the
   reference values (MARTHA/MARHTA 0.9611, DWAYNE/DUANE 0.84, DIXON/DICKSONX 0.8133).
3. **No hypothesis.** The merge → unmerge property test runs 24 seeded random worlds and merge
   sequences (`tests/integration/test_identity_merge.py`).
4. **Expand, don't re-key (A20).** Merges never move a reference: facts, commitments, proposals
   and aliases keep their entity ID; a redirect is added and every read follows it
   (`entity_canonical_id()` in SQL; retrieval, evidence, suggestions and memory routes use it).
   Unmerge deletes the redirect, so alias ownership and every reference are restored exactly.
   Claim grouping across a merge (two claim keys for one person) is left to MVP2 2's conflict
   groups.
5. **"Verified" email.** SRS REQ-4.8-03 auto-merges on a "verified non-role email". An exact
   address taken from provider metadata (Gmail/`.eml` headers, Calendar attendees, Drive owners)
   or quoted verbatim in an extracted evidence span counts as the identifier itself and links
   by exact match. The `verified` flag on aliases is kept for stronger verification (the user's
   own account addresses, a user confirmation, an authoritative contact); it drives
   `conflicting_attribute` (a mention's address differing from a *verified* address).
   Consequence: the gold's `personal_address` pairs (same person, a second address) are asked
   about when they share context, not merged.
6. **Shared mailboxes.** A role account never auto-merges with a person and is never paired with
   one; the *same* mailbox address seen again links to the same mailbox entity
   (`ROLE_MAILBOX_SAME_ADDRESS`), matching the gold's `cross_source` pairs for the SE Office.
7. **Same mention.** An extracted name repeated in one source item (several batches, a new
   version of the same document) is one mention, not a merge.
8. **Two addresses on one invite or message are two people** (`CO_OCCURRING_ADDRESSES`): a
   name-only review is not raised for them.
9. **The user's own entity** is never a review candidate; it is reached through the user's
   addresses, "I"/"me"/"myself" in extracted text, and the user's name as extraction finds it.
   It always survives a merge and is never merged away or deleted through the people page.
10. **Context overlap** = within 60 days, the same item, the same Gmail thread or the same
    recurring event, or a shared co-participant other than the user and shared mailboxes
    (including people named in the same document that are not resolved yet).
11. **Policy rows for Drive and `.eml`.** Drive owners and `.eml` headers use the Gmail/Calendar
    row (provider metadata); a person the user enters uses the contacts row.
12. **Non-person entities** (projects, courses, organizations, topics) keep MVP 1's exact-name
    resolution; the identity policy applies to people.
13. **Person deletion** runs in one transaction through the deletion process (scope `entity`,
    like conversation deletion): facts about the person, fact versions naming them, their
    commitments, proposals, aliases, candidates (feed items withdrawn), redirects and decisions;
    answers and cards citing what was deleted are redacted or withdrawn. Their *addresses* are
    tombstoned so a re-sync doesn't learn them again; a *name* alone is not (a later document
    naming someone with that name is new evidence). Source documents stay. A `neo4j` task is
    recorded through the `GraphDeletion` hook (`deletion/person.py`), which removes nothing
    until MVP2 3 passes its graph repository.
14. **Outbox events.** `entity.merged` and `entity.unmerged` are written (IDs only).
    `entity.created` is not written yet: the Neo4j projector (MVP2 3) can reconcile entities
    from PostgreSQL; adding it later needs no migration.
15. **Insight feed.** Each review item (and each re-ask after "Not sure") is a notification of
    kind `identity_review`, text naming nobody, so MVP 3's budgets count it and nothing personal
    stays in the feed if the person is deleted.
16. **Rate limits.** A new `identity` route class covers review answers, merge, unmerge and
    person deletion (SEC-08).

## Open

- **E04**: recorded by R3 (see *R3* below). False merges are within the target on DEV-01..03; pairwise
  F1 misses 0.85.
- Neo4j: the graph hook in `deletion/person.py` and the `entity.merged/unmerged` events are the
  integration points for MVP2 3.
- Concurrency: fixed by R3 (per-user advisory lock, see *R3* below).
- Backfill on existing deployments: after `0029_identity`, run
  `python -m autonoetic.identity backfill <user_id> ...` once per user (idempotent) so calendar,
  email and Drive items stored before MVP2 1 are resolved; new items are resolved as they sync.
- Playwright e2e and axe in the browser: added by R3 (`apps/web/e2e/people.spec.ts`).
- Two-member review of the migration and the merge/unmerge code (OI-11).

## R3 — finishing MVP2 1 (2026-12-13)

Branch `claude/rayyan-r3-identity-abd794` (cut from `mvp2/rayyan` at `0cfc42f`). Written here
instead of README §16 or REMAINING_WORK_PLAN.

| Commit | Message | What it holds |
|---|---|---|
| `1c8e484` | fix(identity): serialize identity resolution per user | `identity/lock.py` (`pg_advisory_xact_lock(class, hashtext(user_id))`), taken first by `resolve_mention`, `intake_item`, `merge_entities`, `unmerge_entity`, review answers and `delete_person`; `tests/integration/test_identity_concurrency.py` |
| `8327d3a` | fix(web): return focus to the button that opened a people dialog | Found by the e2e test: after Escape on the Unmerge or Delete dialog, focus was lost (the dialogs have no Radix trigger). Now it goes back to the button that opened them |
| `6df4a02` | test(web): add people and identity review end-to-end tests | `apps/web/e2e/people.spec.ts` (Playwright with axe) |
| `3d60c6e` | feat(eval): add identity scorer adapter for the identity tables | `eval/autonoetic_eval/adapters/identity.py`, the model-free identity replay `eval/autonoetic_eval/mvp2/identity_replay.py`, `tests/test_mvp2_identity_replay.py` |
| `2ed6d3b` | test(eval): add entity resolution evaluation E04 | `python -m autonoetic_eval.mvp2.e04`, `tests/test_mvp2_identity.py` |
| (docs) | docs(identity): record E04, the identity ADR and the unmerge runbook | `eval/reports/mvp2-e04-model-free/`, ADR 010, runbook, this section |

No migration, no contract change, `CONTRACTS_VERSION` unchanged.

### E04 (model-free)

Run: `cd mvp1/eval && uv run python -m autonoetic_eval.mvp2.e04 <dev-01> <dev-02> <dev-03>
--out-dir reports/mvp2-e04-model-free` on worlds built with `autonoetic-worldgen build` and
`build-google`. Code `2ed6d3b`, dataset `datasets-mvp2-v0.1.0-dev.1`, policy `identity-policy-v1`.
Each world is replayed through the API: uploads and the calendar as in the F13 replay, Gmail
connected and synced from the mock's history, and Drive picked and polled. Connector headers come
from the mock providers. Extraction is scripted from the world's person spans, so no model runs.
The adapter then reads the identity tables (aliases, candidates, redirects through
`entity_canonical_id()`) into the scorer's clusters and bands.

| World | Pairwise P / R / F1 | B-cubed P / R / F1 | False merges | Band accuracy | Name-exact F1 (false merges) | Targets |
|---|---|---|---|---|---|---|
| DEV-01 | 1.000 / 0.242 / 0.390 | 1.000 / 0.474 / 0.643 | 0 (0.0%) | 58.3% | 0.600 (33.3%) | false merges met; F1 missed |
| DEV-02 | 1.000 / 0.444 / 0.615 | 1.000 / 0.593 / 0.744 | 0 (0.0%) | 63.3% | 0.667 (25.0%) | false merges met; F1 missed |
| DEV-03 | 1.000 / 0.421 / 0.593 | 1.000 / 0.533 / 0.696 | 0 (0.0%) | 63.3% | 0.708 (18.2%) | false merges met; F1 missed |

All gold mentions were found in the identity tables (43, 45 and 42), and no replay step was
rejected. The targets and the gold are unchanged.

**Why F1 misses.** Every same-person pair whose two mentions carry the same exact address is
merged (6/6, 12/12, 11/11). Most of the gold's same-person pairs (25 of 33, 22 of 36, 25 of 38)
have one side that is a name in text: a document, an email body, a Drive file or a first name,
with no address. REQ-4.8-03 forbids auto-merging an extracted name without an exact address.
Only 2, 4 and 5 of those pairs merged, through an address in the evidence or the user's own
entity. The other 2 per world are `personal_address` pairs (two addresses for one person; the
gold expects *ask*). At precision 1, F1 ≥ 0.85 needs recall ≥ 0.74. That means auto-merging
most text-only names, which the hard rule forbids. The scorer also counts an *asked* pair as not
merged. Counting asked pairs as reached, the same-person reach is 30%, 50% and 61%. The target
needs a decision (see Open), not tuning.

**Hard rules on the gold.** No `name_collision`, `role_mailbox` or `different_person` pair was
merged in any world. Two DEV-02 namesake pairs were *asked* about, which is safe.

**Review load.** An extracted name links only by address, so one name in several documents
becomes several entities. Each pair of them with context becomes a question: 381, 500 and 392
open review questions at the end of each replay. The insight budget would hide most of them. A
review per name cluster (ask once and apply the answer to the cluster) is the v2 follow-up.

### E04 with names the model extracted (Z4, 2026-12-15)

Z4 replayed DEV-01..03 through the product with the **real extraction model** (R10's replay, Qwen3.5-4B; `autonoetic_eval.mvp2.real_model`, part `identity`) and read E04 from the identity tables with R10's adapter.

| World | Pairwise P / R / F1 | False-merge rate | B-cubed F1 | Band accuracy |
|---|---|---|---|---|
| DEV-01 | 1.000 / 0.242 / 0.390 | 0.0 | 0.508 | 0.583 |
| DEV-02 | 1.000 / 0.333 / 0.500 | 0.0 | 0.606 | 0.550 |
| DEV-03 | 1.000 / 0.316 / 0.480 | 0.0 | 0.529 | 0.567 |

**False merges met (0); F1 not met (0.457 mean, target 0.85, provisional).** DEV-01's pairwise figures equal those above with scripted names (F1 0.390), so recall is limited by which mentions the policy joins more than by the names the model finds; the F1 target stays an open team decision (calibration on VAL in MVP2 9). Report: [Z4 (c) and (e) on DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md). **VAL, run once:** pairwise F1 0.440 and 0.458 (P 1.000), false merges 0 ([report](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md)).

### Tests added by R3

| Test | Command | Result |
|---|---|---|
| Per-user serialization (two concurrent resolutions held and racing, another user not blocked, re-entrant and released at commit) | `cd mvp1/services/backend && uv run pytest tests/integration/test_identity_concurrency.py -m integration` | 4 passed. With the lock disabled, the race creates the same person twice and a unique violation on `entities_self_idx` |
| Identity adapter on the DEV-01 replay to a day after the Drive connection (connections, every stored mention found, hard rules, exact-address pairs, clusters follow merge and unmerge) | `cd mvp1/eval && uv run pytest tests/test_mvp2_identity_replay.py -m integration` | 5 passed (4 min 27 s) |
| E04 helpers (spans, the scripted model, targets) | `cd mvp1/eval && uv run pytest tests/test_mvp2_identity.py` | 4 passed |
| People and review e2e with axe (list, search, review with Same / Different / Not sure by keyboard, merged person page, unmerge with focus return, delete, 375 px) | `cd mvp1/apps/web && npx playwright test e2e/people.spec.ts` | 3 passed |

The full gate results are in the R3 report to the coordinator.

### Overnight decisions: confirmed by Rayyan (2026-12-15)

All four were confirmed as recommended on 2026-12-15 by Muhammad Rayyan Faisal; the code is
unchanged. Each keeps its evidence below.

1. **An exact address counts as verified** (it links by exact match; `verified` stays for
   stronger proof and drives `conflicting_attribute`). *Recommendation: keep.* Evidence: the main
   plan's Gmail/Calendar row auto-merges on "exact email (non-role)". In E04 every system merge
   is an exact-address link, and none of them is false (0 false merges across the 180 gold pairs). If links required
   `verified`, every one of those links (6, 12 and 11 gold pairs, and most of the 362-458
   observed aliases) would become a review question on top of 381-500 open ones. *Status:
   confirmed 2026-12-15.*
2. **People named in documents go through the identity rules** (not MVP 1's exact-name match).
   *Recommendation: keep.* REQ-4.8-03 requires it. Evidence: the name-exact baseline merges 33.3%,
   25.0% and 18.2% of different-person pairs on DEV-01..03, against 0% here and a 2% target.
   Every DEV world has two different people with one name (Ali Khan, James Carter, Ahmed
   Khalil). Cost: the recall and review load above. *Status: confirmed 2026-12-15.*
3. **Deleting a person blocks their addresses, not their name.** *Recommendation: keep.*
   Evidence: namesakes are in every DEV world (9, 6 and 4 `name_collision` pairs), so blocking a
   name would also block a different person with that name. An address identifies one person, so
   blocking it stops a re-sync relearning the deleted person without hurting anyone else. *Status:
   confirmed 2026-12-15.*
4. **The policy file is JSON-style YAML** (flow style, full-line comments, read without a YAML
   library). *Recommendation: keep.* Evidence: no new runtime dependency.
   `test_identity_policy.py` checks that PyYAML reads the same values, so a future switch to a
   YAML library is safe. E04 reads `policy_version` from the same file. *Status: confirmed
   2026-12-15.*

### Also delivered

- ADR `mvp1/docs/adr/010-identity-policy-v1.md` (D-16, status Proposed).
- Runbook `mvp1/docs/runbooks/identity-unmerge-on-request.md` (merge versus link, self-service,
  diagnosis queries, system unmerge, the shared-address case, verification, escalation).

### R3 open items

- **F1 ≥ 0.85 against REQ-4.8-03**: the target can't be met on this gold while extracted names
  never auto-merge without an address and asked pairs count as not merged. A team decision is
  needed (for example: score asked pairs as reached, set the F1 target on header mentions only, or
  accept the recall). MVP2 9 calibrates on VAL. The target and gold were not changed here.
- Review per name cluster (policy v2) to cut 381-500 open questions per world.
- `personal_address` pairs (gold: ask) are not asked about without shared context (0 of 4 per
  world).
- One entity's aliases can't be split when two people share an exact address (runbook case C).
- E04 is model-free. The same run with the extraction model (and its name variants) is for
  MVP2 9.
- The identity replay drives Gmail and Drive through the API. R6 can reuse it
  (`IdentityReplay`, `GoogleStack`) for Stop and Exclude.
- OI-11: two-member review of `0029_identity` and the merge/unmerge code. R3 touched merge,
  unmerge, review and deletion only to take the lock first.
