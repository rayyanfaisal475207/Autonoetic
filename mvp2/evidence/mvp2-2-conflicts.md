# MVP2 2 — Conflicts and relationships

| Field | Value |
|---|---|
| Epic | MVP2 2 (mvp2/README.md §8; REMAINING_WORK_PLAN.md §3 R4) |
| Status | Built, E11 targets met with oracle extraction; real-extraction E11 open. The `conflict.opened` / `conflict.resolved` events were added on 2026-12-15 (contracts 1.6.0) |
| Code | `e42069e`, `13068ff`, `d40034e`, `6cbc12b`, `d998183`, `ab9f110` on `claude/rayyan-r4-conflicts-4d9079` (local, not pushed; no CI run yet) |
| Data | DS6 conflict gold (`mvp2/gold/conflicts.jsonl`), worlds DEV-01..03 and VAL-01..02 as built locally (`datasets-mvp2-v0.1.0-dev.1`, untagged) |

Requirements: REQ-4.7-09, REQ-4.7-11, REQ-4.7-16, REQ-4.7-17, REQ-4.3-17, REQ-4.8-07.
Test Plan cases: TC-4.3-07, TC-4.7-07, TC-4.8-03.

## What was shown

- **One conflict hierarchy** (`world_state/hierarchy.py`): user correction or confirmation;
  newer version of the same document; authority rank from the authority map; an
  authoritative tag at equal rank; newer evidence for time-sensitive claims; independent
  corroboration (two or more origins, more than every rival); otherwise disputed. Every
  decision records its reason code on the version and, when values disagreed, a conflict
  group with its resolution (`authority`, `recency`, `corroboration`, `user_correction`).
- **Authority map v1** (`config/authority/map-v1.yaml`, `world_state/authority.py`):
  ranks, document kinds, provider defaults, calendar organizer/attendee, the authoritative
  tag and user-only predicate classes. v1 keeps MVP 1's values, so MVP 1's configuration
  version and recorded numbers do not move; a later map version enters the extraction
  configuration version.
- **Authoritative tag** (REQ-4.3-17, TC-4.3-07): an upload (form field or
  `PUT /api/v1/documents/{id}/authority`) or a Drive file tagged authoritative speaks as an
  authoritative issuer and wins an equal-rank conflict with `AUTHORITATIVE_TAG`; removing the
  tag puts the dispute back to the user.
- **No silent overwrite; corrections never demoted** (REQ-4.7-09, -11): lower evidence after
  a correction is `BELOW_USER_CONFIRMED` (material fact: an open review group) or
  `BELOW_USER_CONFIRMED_MINOR`; newer evidence from an issuer or system of record is
  `CORRECTION_CHALLENGED_BY_AUTHORITY` and waits for the user. Equal stable claims stay
  `disputed` with an open `value_conflict` group.
- **Undo within 10 minutes** (REQ-4.7-16): `POST /api/v1/memory/corrections/{id}/undo`
  restores the replaced versions, closes the correction's group, reopens a dispute if there
  was one, and re-evaluates dependents; 409 after the window or if the fact changed since.
- **Dependents** (`world_state/dependents.py`): a registry re-evaluated on every change of a
  fact's current value (superseded, corrected, undone, deleted). The built-in re-evaluator
  withdraws shown or snoozed suggestions that cite the fact; a fake dependent in the tests
  shows the hook. Briefs (R8) register later.
- **Origin independence** (REQ-4.7-17): an email's text is split at "Forwarded message"
  markers and each part is fingerprinted by its own text, so a forward or a quoted copy has its
  original's origin and is not independent evidence.
- **Relationships** (REQ-4.8-07, TC-4.8-03): relation facts are projected into versioned
  relationships owned by their subject (database check), current / former / possible,
  append-only, with `relationship.version_created` events; a hedged statement is possible and
  never current alone; `apply_relation` handles a stated former relation.
- Migration `0030_relationships_conflicts`: `relationships`, `relationship_evidence`,
  `conflict_groups`, `fact_corrections`, upload authority tag columns; RLS on every table and
  the isolation suite extended.

## Tests and runs

Backend integration (`services/backend`, `-m integration`):

- `tests/integration/test_conflicts.py`: `test_an_authoritative_upload_wins_an_equal_rank_conflict`
  (TC-4.3-07), `test_a_new_document_version_beats_the_value_repeated_from_its_old_version`,
  `test_tagging_a_document_settles_a_dispute`,
  `test_independent_corroboration_settles_an_equal_rank_dispute`,
  `test_no_silent_overwrite_and_a_correction_is_never_demoted` (TC-4.7-07),
  `test_undo_a_correction_within_ten_minutes` (fake dependent, suggestion withdrawn),
  `test_a_forwarded_copy_is_not_independent_evidence` (two `.eml` uploads, one origin).
- `tests/integration/test_relationships.py`:
  `test_relationship_versions_are_owned_by_their_subject_and_keep_history` (TC-4.8-03).
- `tests/integration/test_isolation.py`: `test_relationship_and_conflict_rows_never_cross_users`,
  `test_relationship_versions_and_corrections_are_append_only`, the new tables in the
  empty-tenant and foreign-ID checks.

Backend unit: `tests/unit/test_authority_map.py` (the map reads the same with PyYAML, MVP 1
values, resolution order, broken maps refused, corroboration rule),
`tests/unit/test_email_origin.py`.

Eval: `tests/test_mvp2_conflict_replay.py` (timeline; DEV-01 against the targets and the
baseline with `-m integration`).

Gate on the final tree (`65a8abc`, local, 2026-12-13):

- ruff check and ruff format --check clean on all five packages; mypy clean on all five.
- Unit tests: backend 506 passed, contracts 102 passed, mock providers 62 passed.
- Contract schema drift, OpenAPI drift, api-client `--check` and the web `tsc --noEmit` clean.
- `-m integration`, the suites for this epic: `test_conflicts`, `test_relationships`,
  `test_isolation` and `test_identity_migration` (migrates through `0030`) **111 passed**;
  eval `test_mvp2_conflict_replay` (E11 on DEV-01) passed.
- Earlier trees of this branch also passed the documents, memory, temporal, suggestions,
  deletion and identity integration suites.
- **Not run by R4:** the full backend integration suite, the full eval suite and the world
  generator suite. The shared machine ran out of disk; the coordinator re-runs every full
  suite once on the merged `mvp2/rayyan` tree.

## Metrics against targets

E11 (`autonoetic_eval/mvp2/conflict_replay.py`, scored by `scorers/conflicts.py`): each world
replayed into a fresh PostgreSQL database through `autonoetic.world_state` with **oracle
extraction** (each ledger statement becomes a claim; the authority comes from the product's
authority map given the document kind extraction would report) and **no model**. DEV first;
VAL run once, after the DEV numbers were final.

| Set | Conflicts | Detection R (≥ 0.8) | Detection P | Selection (≥ 0.9) | Reason accuracy | Disputes | "Newest wins" selection |
|---|---|---|---|---|---|---|---|
| DEV-01 | 12 | 1.0 | 0.923 | 1.0 | 1.0 | 1/1 | 0.583 |
| DEV-02 | 14 | 1.0 | 1.0 | 1.0 | 1.0 | 1/1 | 0.571 |
| DEV-03 | 12 | 1.0 | 1.0 | 1.0 | 1.0 | 1/1 | 0.667 |
| **DEV pooled** | 38 | **1.0** | 0.974 | **1.0** | 1.0 | 3/3 | 0.605 |
| VAL-01 | 10 | 1.0 | 1.0 | 1.0 | 1.0 | 1/1 | 0.500 |
| VAL-02 | 11 | 1.0 | 1.0 | 1.0 | 1.0 | 1/1 | 0.636 |
| **VAL pooled** | 21 | **1.0** | **1.0** | **1.0** | 1.0 | 2/2 | 0.571 |

Targets met on both sets and "newest wins" beaten by 0.39 (DEV) and 0.43 (VAL) in selection.
Without the conflicts that involve a calendar event (one each in DEV-01 and DEV-02, see Open
items) the selection is also 1.0 on every world.

These are upper-bound numbers for the hierarchy: extraction is perfect by construction. They
say the hierarchy, the authority map and origin handling choose what the gold chooses; they
say nothing yet about real extraction's document kinds.

## Found and fixed

- **A new document version lost to the value an email repeated from its old version.** On
  DEV-02 (`nws-migration-due`) the old value was stated by work-order v2 and by an email, so
  the same-source rule didn't apply and v3 won only on recency (`reason_accuracy` 0.93 on
  DEV-02). For a stable predicate the same pattern would have disputed an updated syllabus.
  Now the older versions of the new document stop counting for the incumbent and only its
  other sources are compared (`HIGHER_AUTHORITY`); integration test added.
- **A date and a time on that date were recorded as a conflict** ("Friday 13 March" vs
  "Friday 13 March 2026, 12:00"): two false detections on DEV-02. They now agree
  (`versions.agrees`); the selection is unchanged.
- **The `.eml` upload's subject leaked into its origin fingerprint**: an upload's title is
  its file name, not the subject, so the original and its forward hashed differently. The
  canonical text's first line (the subject heading) is now always left out.

## Conflict events (added 2026-12-15)

Contracts **1.6.0** (minor, additive) adds `conflict.opened` and `conflict.resolved` with
typed payloads that `EventEnvelope` checks (`ConflictOpenedPayload`,
`ConflictResolvedPayload`; schemas `conflict-opened-payload` and `conflict-resolved-payload`).
Every other event type keeps the generic payload, so every MVP 1 event and contract validates
unchanged; the OpenAPI document and the TS client do not change.

- **Payloads** follow the rule every event follows (mvp2/README.md §7.3: IDs and enums only,
  never content): group ID, fact ID, claim key (the SHA-256 the fact is keyed by), predicate,
  group kind, the **version IDs** of the values involved (never their text), and the opening
  reason code with `needs_review` (opened), or the opening reason, the resolution, the
  selection reason code and the selected version ID (resolved).
- **Emitted** by `world_state/conflicts.py` through `add_event`, in the transaction that
  writes the `conflict_groups` row. Aggregate `conflict_group`, version = the group's
  `row_version` (opened at 1; resolved at the version the close wrote), so outbox keys never
  repeat. A group the hierarchy decided at once is written resolved and gets both events.
- **No event on a no-op**: versions added to a group already open, a loser joining the open
  episode, a close with no open group, a repeated tag. Every path that closes a group goes
  through `resolve_open` (hierarchy, re-selection, card resolution, confirmation, correction,
  undo, fact deletion), so each emits exactly one `conflict.resolved`.
- **Consumers**: none yet. The dispatcher and the graph worker skip the new types and the
  publisher sends them to the main queue only (`tests/unit/test_conflict_events.py`);
  the pipeline's outbox drain dispatches them with no error in every integration test.

Tests: contracts `tests/test_conflict_events.py` (catalogue, round trip, the envelope checks
the typed payload, no content fields, limits, MVP 1 payloads unchanged); backend
`tests/integration/test_conflicts.py` now checks the events in
`test_an_authoritative_upload_wins_an_equal_rank_conflict` (opened and resolved at once, then
a new group opened when the tag is removed) and `test_tagging_a_document_settles_a_dispute`
(the full opened payload, one `conflict.resolved` with the selected version, nothing on a
rejected request or a repeated tag).

Gate (local, 2026-12-15, throwaway PostgreSQL 16 and Chroma 1.5.9 containers): ruff check and
format clean; mypy clean on `autonoetic` and `autonoetic_contracts`; contracts 119 passed;
backend unit 661 passed; schema drift `--check` clean (contracts 1.6.0, 17 schemas); OpenAPI
`--check` clean (unchanged, so the api-client was not regenerated). `-m integration`:
`test_conflicts`, `test_answers`, `test_feedback_rerank`, `test_isolation` 153 passed;
`test_conflict_cards`, `test_memory`, `test_memory_controls`, `test_relationships`,
`test_temporal` 28 passed; `test_briefs`, `test_commitments`, `test_deletion`,
`test_foundation` 44 passed.

## Real-model measurement: E11 with real extraction (Z4, 2026-12-15)

Z4 replays each world through the product as a user drives it, with the **real extraction model** (Qwen3.5-4B, the decided settings; D-20): documents and the calendar through the API, Gmail and Drive through the connectors against the mock Google provider, the workers after each step. At each gold conflict's moment it reads the stored fact that stands for the gold fact, placed by where its evidence lies in the world's text, and scores it with the unchanged E11 scorer (`autonoetic_eval.mvp2.real_model`).

| DEV | Conflicts | **Selection** (≥ 0.9) | Detection recall (≥ 0.8) | Detection precision | "Newest wins" |
|---|---|---|---|---|---|
| DEV-01 | 12 | 0.250 | 0.250 | 0.429 | 0.583 |
| DEV-02 | 14 | 0.071 | 0.071 | 0.143 | 0.571 |
| DEV-03 | 12 | 0.167 | 0.167 | 0.250 | 0.667 |
| **Pooled** | 38 | **0.158** | 0.158 | 0.273 | 0.605 |

**Not met on DEV.** With oracle extraction the same code scores 1.0, so the hierarchy is not what fails: extraction does not give it both sides of a conflict. Of the 26 conflicts of DEV-01 and DEV-02, in 14 only one gold value was stored anywhere (the other source's value was not extracted as this fact's value), and in 11 every value was stored but each in a different stored fact (another subject, qualifier or predicate), so no conflict group forms. 5 of the 6 detected conflicts were found through the user's own correction. 16 conflict groups opened on facts the gold has none for, mostly relations with several people under one key. The likely fixes are fact identity across sources (claims grouped by meaning, not by the model's wording of subject and qualifier) and extraction recall, both R4 and Z2's prompts; this goes back to them with the evidence. Report: [Z4 (a) on DEV](../../mvp1/eval/reports/mvp2-z4-a-dev/README.md), with the [re-run](../../mvp1/eval/reports/mvp2-z4-a-dev-rerun/README.md) that records where each value went.

**VAL, run once (2026-12-15):** selection 0.190 (VAL-01 0.300, VAL-02 0.091), detection recall 0.190; "newest wins" 0.571. Of 21 conflicts, 13 had one value stored anywhere and 7 were split across stored facts; the one extraction put together was detected and settled by authority as the gold expects. Report: [Z4 (a) on VAL](../../mvp1/eval/reports/mvp2-z4-a-val/README.md).

## Open items

- **One false detection on DEV-01**: two co-organisers of one event (`supervised_by`, same
  subject and qualifier) are held as one fact with two values, so they show as a dispute. A
  multi-valued relation needs relationship cardinality (with relation proposals from
  extraction, M11).
- **Calendar events are not projected into facts** by the calendar sync. The E11 replay feeds
  them as claims (organizer copy = system of record), as the authority map defines; the
  product pipeline doesn't yet. One conflict per DEV world depends on it.
- **E11 with real extraction**: run in Z4 (2026-12-15, above): selection 0.158 on DEV and
  0.190 on VAL, not met; fact identity across sources and extraction recall go back to R4 and Z2's prompts.
- ~~`conflict.opened` / `conflict.resolved` events~~: **done 2026-12-15** (contracts 1.6.0,
  see "Conflict events" below). No worker consumes them yet.
- Conflict groups are a table, not the view README §8 names, because a decided conflict must
  stay explainable after the losing version is gone from view.
- Extraction does not emit relation proposals yet; `apply_relation` is ready for them.
- The authority map is provisional; calibration on the VAL worlds is MVP2 9.
