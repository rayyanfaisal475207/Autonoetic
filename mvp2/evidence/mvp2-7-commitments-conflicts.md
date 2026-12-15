# MVP2 7 — Commitments and contradiction review

| Field | Value |
|---|---|
| Epic | MVP2 7 (mvp2/README.md §8; REMAINING_WORK_PLAN.md §3 R7) |
| Status | Built and tested without a model. Planted-conflict recall and the commitment gates are met with oracle extraction. Real-model commitment scoring is Z4's. |
| Code | `cc571c9`, `5582440`, `c888ea7`, `a5bc06a`, `15807b5` on `claude/rayyan-r7-commitments-ea0293` (local, not pushed; no CI run yet) |
| Migration | `0033_commitments_full`, `down_revision = "0034_agent_runs"` (new head). Zarsham reviews it before main. |
| Data | DS6 conflict gold (`mvp2/gold/conflicts.jsonl`) and the commitment ledgers of DEV-01..03 and VAL-01..02, built locally from their specs. VAL was run once, after DEV was final. |

Requirements: REQ-4.11-07, REQ-4.12-08, REQ-4.19-03, REQ-4.19-04, REQ-4.19-05.
Test Plan cases: TC-4.11-05, TC-4.12-03.

## What was shown

- **Commitments are complete records.** Migration `0033_commitments_full` adds these
  columns to `commitments`:
  - `uncertain`;
  - `responsibility` (`mine`, `awaiting_others` or `not_mine`);
  - `owner_confirmed_at` and `due_confirmed_at`;
  - `status_set_by` (`extraction` or `user`) and `status_changed_at`.

  Three checks keep the data honest:
  - a commitment with no owner is always uncertain;
  - the MVP 1 status `uncertain` only exists together with the flag;
  - a confirmed owner is never uncertain.

  MVP 1 rows that have no owner, or the `uncertain` status, become `open` and uncertain.
  `commitment_evidence.role` separates evidence that supports a commitment from evidence
  that only updates its status. The new table `conflict_resolutions` is append-only and
  protected by RLS. It records each answer on a conflict card.
- **An uncertain owner is never assigned silently** (REQ-4.12-08). Extraction proposes an
  owner together with `owner_confidence`.
  - Below 0.7 (`commitments/owner.py`), or with no owner, the commitment is `uncertain`.
  - When a later source names a different owner, the first owner is kept and the
    commitment becomes uncertain.
  - The Commitments screen shows "Owner unclear" and asks "Who owns this?".
  - `POST /commitments/{id}/confirm` returns 409 `owner_required` until the user names an
    owner (`owner_entity_id` or `owner_is_me`).
- **"Not mine" and "awaiting others" are the user's own view** (REQ-4.19-05).
  - `POST /commitments/{id}/not-mine` records `not_mine` when no one else is named. When
    someone else is named, it records `awaiting_others` against that person.
  - Both states settle the commitment's pending proposals in the confirmation queue.
  - The screen says that nobody is contacted and that no reminder is sent.
- **Status from the text, and from the user** (REQ-4.19-04). A source that says a
  commitment is done or called off updates an open commitment, with that evidence marked
  `status_update`, unless the user set the status. `PATCH /commitments/{id}` sets the status
  as the user's.
- **Reminders only for the user's own confirmed commitments.** The suggestion detector's
  `commitment_due` rule reads one gate, `commitments/views.REMINDER_SQL`. It passes only
  when all of these hold: the commitment is confirmed, it is not uncertain, its owner is the
  user, and its responsibility is `mine`. As a result there is no reminder for an
  unconfirmed or uncertain owner, nor for someone else's commitment, even a confirmed one.
  This changes MVP 1's behaviour, and CHANGELOG-API describes it.
- **No contact with third parties.** No outbound call path exists from the commitment or
  conflict code. `tests/unit/test_no_outbound.py` walks the transitive imports of
  `autonoetic.commitments`, `autonoetic.conflicts` and `autonoetic.memory.commitments` and
  finds:
  - no network library;
  - no connector, mail, push, model-gateway or worker module.

  An integration test also blocks every socket, httpx transport and SMTP client while the
  user does four things: confirms someone else's commitment, says Not mine naming that
  person, marks the commitment done and reopens it. It finds no connection attempt, and the
  outbox, notifications and delivery receipts unchanged.
- **Conflict cards** (REQ-4.11-07, wireframes §12) are built from R4's conflict groups, one
  per fact: its open group, else its latest. Each value on a card shows:
  - its sources, with forwarded copies of one origin counted together;
  - its authority, time and quote.

  The card states why the current value is current, as a reason code in words, or why there
  is none. A value that an earlier episode involved stays on the card while a current source
  still states it, so a three-way conflict found in two steps shows all three values. The
  replay below found this gap, and it was fixed in `conflicts/cards.py`. A value stated
  only by a replaced document version is left off.
- **Choosing a value becomes a user correction; history is kept** (REQ-4.19-03).
  - **Keep current**, **Choose X** and **Both are wrong…** (right value and note) all go
    through R4's `apply_correction`.
  - A user-confirmed version becomes current. Every other version keeps its row and value
    as superseded.
  - The group closes as `user_correction`, `conflict_resolutions` records the answer, and
    the audit log has `conflict.resolved`.
  - The card stays under Resolved with its earlier episodes and answers, and offers Undo
    for 10 minutes. An undo reopens a new card (`CORRECTION_UNDONE`) that keeps the
    history.
  - Only a fact's latest card can be answered, and If-Match refuses a stale card.
- **API**:
  - `GET /api/v1/commitments?view=&status=`;
  - `POST /api/v1/commitments/{id}/confirm`, `POST /api/v1/commitments/{id}/not-mine`,
    `PATCH /api/v1/commitments/{id}`;
  - `GET /api/v1/conflicts`, `GET /api/v1/conflicts/{id}`,
    `POST /api/v1/conflicts/{id}/resolve`.

  Writes need If-Match and are in the feedback rate-limit class. OpenAPI and
  `packages/api-client` were regenerated; the schema change is additive only. Two entries
  were added to CHANGELOG-API.
- **Screens.** `/commitments` (wireframes §13) and `/conflicts` (wireframes §12) are in the
  app navigation.

## Tests and runs

Backend unit tests:
- `tests/unit/test_commitments.py`: owner threshold, merging owners, states, reminder gate;
- `tests/unit/test_conflict_cards.py`: one offer per value;
- `tests/unit/test_no_outbound.py`.

Backend integration tests (`-m integration`):
- `test_commitments_migration.py`: MVP 1 rows upgraded; checks and RLS.
- `test_commitments.py`:
  - TC-4.12-03;
  - the owner is never assigned silently (409, 412, 422, audit);
  - no reminder for an unconfirmed owner or someone else's commitment;
  - Not mine and awaiting others;
  - a status the user set is kept;
  - no outbound call.
- `test_conflict_cards.py`:
  - TC-4.11-05: a planted conflict between a signed SOW and meeting notes, then choose
    other, then both wrong, with the history and audit kept, and a stale card refused;
  - a disputed card that is resolved, undone and reopened with its history.
- `test_isolation.py`: `conflict_resolutions` was added to the tenant tables, and the 404
  checks now cover the new routes with another user's commitment and conflict.
- `test_suggestions.py`: the commitment-silence test was updated for the new gate.

Web:
- vitest: `components/commitments/commitments.test.tsx` and
  `components/conflicts/conflicts.test.tsx`, with axe;
- Playwright with axe on the production build: `e2e/commitments.spec.ts` and
  `e2e/conflicts.spec.ts`. They cover keyboard use, a phone-sized screen, If-Match on every
  write, Undo, and "Both are wrong".

Eval: `tests/test_mvp2_contradiction_review.py` (DEV-01, `-m integration`) and the
`autonoetic_eval.mvp2.contradiction_review` command.

Gate run on the final tree (local, 2026-12-13):
- **Static checks:** ruff check and ruff format --check clean; mypy clean on
  `autonoetic` (262 files) and `autonoetic_eval` (49 files).
- **Backend unit tests:** 596 passed.
- **Backend integration tests, run one suite at a time:**
  - `test_commitments` 6, `test_suggestions` 15, `test_commitments_migration` with
    `test_agent_runs_migration` 2, `test_isolation` 112;
  - `test_memory`, `test_identity_merge`, `test_identity_api` and `test_conflicts`
    together 44;
  - `test_conflict_cards` with `test_conflicts` 9, after the card fix.

  All passed.
- **Eval, `-m integration`:** `test_mvp2_contradiction_review` with
  `test_mvp2_conflict_replay` passed (E11 is unchanged by the card fix).
- **Web:**
  - `npm run lint` and `npm run typecheck` clean;
  - vitest 145 passed (23 files);
  - `npm run build`, then the two new Playwright specs: 4 passed.
- **Not run here:** the full backend integration suite, the full eval suite, the world
  generator suite and the other Playwright specs. The coordinator runs those on the merged
  tree.

## Metrics against targets

`autonoetic_eval/mvp2/contradiction_review.py` replays each world into a fresh PostgreSQL
database. It uses E11's replay: the world's sources, statements and corrections in time
order, with **oracle extraction** and **no model**. It then reads what the two screens would
show. For commitments, the oracle supplies the owner confidence: 0.4 when the ledger marks
the owner uncertain, 0.9 otherwise.

Command (owner URL of a throwaway PostgreSQL server):
```
uv run --package autonoetic-eval python -m autonoetic_eval.mvp2.contradiction_review \
    --server <owner URL> DEV-01 DEV-02 DEV-03 --out results.json
```

| World | Planted conflicts | With a card | **Card recall (≥ 0.8)** | Extra cards | Open cards answered / history kept |
|---|---|---|---|---|---|
| DEV-01 | 12 | 12 | **1.0** | 1 | 2 / 2 |
| DEV-02 | 14 | 14 | **1.0** | 0 | 1 / 1 |
| DEV-03 | 12 | 12 | **1.0** | 0 | 1 / 1 |
| **Pooled** | 38 | 38 | **1.0** | 1 | 4 / 4 |

A planted conflict counts as recalled when its fact has a card at the gold moment and the
card lists every gold value. Before the card fix, DEV-01 scored **0.833** (10/12): the two
misses were the three-way midterm conflict (`dev-01-x003`, `-x004`), whose card showed only
the latest episode's two values. DEV-01's one extra card matches E11's one false detection
on that world: R4's evidence describes it as two co-organisers of one event recorded under
`supervised_by`.

| World | Commitments | Mine / awaiting / unclear | State accuracy | Silent assignments (0) | Reminders before confirmation (0) | Reminders after the user confirms their own | For someone else or unclear (0) |
|---|---|---|---|---|---|---|---|
| DEV-01 | 34 | 13 / 16 / 5 | 1.0 | 0 | 0 | 13 (= mine) | 0 |
| DEV-02 | 29 | 8 / 17 / 4 | 1.0 | 0 | 0 | 8 (= mine) | 0 |
| DEV-03 | 45 | 21 / 21 / 3 | 1.0 | 0 | 0 | 21 (= mine) | 0 |

Reminders are counted through the detector's own SQL gate. These numbers show what the
product does with a correct extraction: the gates and states. They are not commitment
extraction F1. That needs the real model, and it is Z4's.

### VAL, run once

VAL-01 and VAL-02 were run once on 2026-12-15, after the DEV numbers were final, on
`mvp2/rayyan` at `455a75b`. Nothing was tuned before or after the run. The worlds were built
from their specs into a scratch directory (`autonoetic-worldgen build`, then `build-google`:
VAL-01 manifests `32a9946d8d99` / `123c96b95029`, VAL-02 `e4c69b086536` / `bc7413691d2a`).
The database was a throwaway `postgres:16-alpine` container, removed afterwards.

```
uv run --package autonoetic-eval python -m autonoetic_eval.mvp2.contradiction_review \
    --server postgresql+psycopg://postgres:<pw>@localhost:15434/postgres \
    <scratch>/val-01 <scratch>/val-02 --out results.json
```

| World | Planted conflicts | With a card | **Card recall (≥ 0.8)** | Extra cards | Open cards answered / history kept |
|---|---|---|---|---|---|
| VAL-01 | 10 | 10 | **1.0** | 0 | 1 / 1 |
| VAL-02 | 11 | 11 | **1.0** | 0 | 1 / 1 |
| **Pooled** | 21 | 21 | **1.0** | 0 | 2 / 2 |

| World | Commitments | Mine / awaiting / unclear | State accuracy | Silent assignments (0) | Reminders before confirmation (0) | Reminders after the user confirms their own | For someone else or unclear (0) |
|---|---|---|---|---|---|---|---|
| VAL-01 | 28 | 12 / 13 / 3 | 1.0 | 0 | 0 | 12 (= mine) | 0 |
| VAL-02 | 48 | 21 / 24 / 3 | 1.0 | 0 | 0 | 21 (= mine) | 0 |

Every target is met on VAL: card recall 1.0 on both worlds, no silent assignment and no
reminder before confirmation. No card was missed, no open card was left unanswerable, and
no answer lost history. The extra-card count is 0, which matches E11's detection precision
of 1.0 on VAL in R4's evidence. The same caveat applies as on DEV: extraction is the oracle.

## Decisions

- **Owner threshold 0.7**, the same value as `UNCERTAIN_BELOW` on the Memory screen. It is
  in code (`OWNER_CONFIDENCE_MIN`), not configuration. The contracts were not bumped.
- **Reminders are for the user's own confirmed commitments only.** Awaiting-others and
  not-mine commitments get none. "Not mine" also confirms the commitment, so it leaves the
  queue.
- **All three card answers are a user correction.** Keep current writes a user-confirmed
  copy of the current value. That keeps the "nothing changes silently" rule and the undo
  uniform.
- **Only a fact's latest card can be answered.** An older card returns 409, and the screen
  reloads it.
- **TC-4.12-03:** the card shows the budget conflict. Rendering a brief's question about the
  budget belongs to R8 (briefs), and the "Ali Khan" shared name belongs to identity (R3).

## Real-model measurement: commitment F1 (Z4, 2026-12-15)

Z4 replays each world through the product with the **real extraction model** (Qwen3.5-4B, the decided settings: email section 1, commitments 1, relations off; D-20) and reads every stored commitment: R7's `uncertain` flag at `OWNER_CONFIDENCE_MIN` 0.7, the owner as a world person, the due date, and the world commitment its evidence states. Commitment F1 matches E21's key (owner or an uncertain owner, action, due) on DS5b's commitment rows the app can read (`autonoetic_eval.scorers.commitments`; runner `autonoetic_eval.mvp2.real_model`).

| DEV | Gold | Stored | **F1** (target ≥ 0.7) | Action F1 | Named-owner accuracy | Owners given where nobody is named (0) |
|---|---|---|---|---|---|---|
| DEV-01 | 34 | 30 | 0.531 | 0.813 | 0.773 | 2 |
| DEV-02 | 29 | 41 | 0.372 | 0.771 | 0.792 | 3 |
| DEV-03 | 45 | 47 | 0.761 | 0.848 | 0.917 | 0 |
| **Pooled** | 108 | 118 | **0.575** | 0.814 | 0.842 | **5** |

**Not met on DEV.** The commitments themselves are mostly found (action F1 0.814); F1 falls on owners (20 wrong or left uncertain), 26 stored commitments that stand for no gold commitment, and 7 due dates. The 5 owners given where the text names nobody ("Someone should book…", "We'll update the README…") come from commitments v1 naming an owner with owner confidence 0.75–0.9, above 0.7, so R7's policy cannot flag them; no reminder goes out before the user confirms (gates above). Commitments v2 (off by default, D-20) gave none in Z2. A re-run moved F1 by about 0.05 per world. Report: [Z4 (a) on DEV](../../mvp1/eval/reports/mvp2-z4-a-dev/README.md).

**VAL, run once (2026-12-15):** VAL-01 0.621, VAL-02 0.763, **pooled 0.710**: at the provisional target (by 0.01, inside the run-to-run variation seen on DEV); action F1 0.865, named-owner accuracy 0.873, **3 owners given where nobody is named**. Report: [Z4 (a) on VAL](../../mvp1/eval/reports/mvp2-z4-a-val/README.md).

## Open items

- **Real-model commitment extraction.** Measured in Z4 (2026-12-15, above): commitment F1
  0.575 on DEV (not met), 0.710 on VAL (at the target), and 5 owners given where the text names nobody (commitments v1's
  owner confidence). Goes back to R7 and Z2's prompts with the evidence; commitments v2 is the
  team's option (D-20).
- **Zarsham reviews migration `0033_commitments_full`** before main.
- **Migration chain.** R5's `0032` runs in parallel. Whichever lands second must point its
  `down_revision` at the other's head. Today `0033` sits on `0034_agent_runs`.
- **Merge overlaps** with other modules:
  - `tests/integration/test_isolation.py`: the tenant list and `_foreign_ids`;
  - `api/app.py` and `api/rate_limits.py`: router and class entries;
  - `CHANGELOG-API.md` and the regenerated `openapi.json` / `schema.d.ts`: regenerate after
    the merge rather than hand-merging;
  - `apps/web/src/lib/sections.ts`.
