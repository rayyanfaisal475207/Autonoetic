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

- **E04** (`test(eval): add entity resolution evaluation E04`) is skipped as instructed: the F13
  session builds `eval/identity.py`; run E04 after the morning merge. The identity tables give
  everything it needs (aliases per mention with provenance, decisions, redirects).
- Neo4j: the graph hook in `deletion/person.py` and the `entity.merged/unmerged` events are the
  integration points for MVP2 3.
- Concurrency: two workers resolving the same new person at once can create two entities; the
  review queue will then propose them as a pair. A per-user advisory lock is a possible follow-up.
- Backfill on existing deployments: after `0029_identity`, run
  `python -m autonoetic.identity backfill <user_id> ...` once per user (idempotent) so calendar,
  email and Drive items stored before MVP2 1 are resolved; new items are resolved as they sync.
- Playwright e2e and axe in the browser for the new screens are not added (component tests
  with axe are); `npm run e2e` was not run overnight.
- Two-member review of the migration and the merge/unmerge code (OI-11).
