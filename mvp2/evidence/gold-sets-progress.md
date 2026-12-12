# DS5 / DS6 — Gold sets: progress

| Field | Value |
|---|---|
| Epic | DS5 / DS6 (mvp2/README.md §5.6, §5.7, §8) |
| Status | Built and checked; the human annotation (20% double annotation, two meeting reviewers) and its agreement are open |
| Branch | `mvp2/gold-sets` (worktree `D:\Autonoetic\.worktrees\gold-sets`), on `6620fc2`; not pushed, merged or rebased |
| Code | `d4b1e84`, `036682f`, `05febfd`, and the audit-scoring commit that carries this file |
| Data | DEV-01, DEV-02, VAL-01, DEV-03, VAL-02 (never TEST); generator 0.3.0, MVP 2 renderer 0.1.0; `dvc.lock` refreshed in every commit, not pushed, not tagged |

## Commits

| Commit | Message | What |
|---|---|---|
| `d4b1e84` | `data(datasets): add identity and relation gold` | The gold-size report across the worlds (`gold_report.py`, DVC stage `gold-sizes`, `datasets/audit/gold-sizes.md`); DS5a gains initials and nickname pairs (new placeholders `{{@person:initials}}`, `{{@person:nickname=…}}` and an alias check); DS5b sized |
| `036682f` | `data(datasets): add meeting, conflict, forgetting, longitudinal and reranking gold` | DS6a–e in the report; the meetings sheet gets a `reviewers` column (A and B for every high-complexity row) and an agreed final column |
| `05febfd` | `data(datasets): extend extraction gold with email spans` | DS2 extension: `email_gold.py`, `mvp2/extraction.jsonl` and `mvp2/email_transcripts/`; spec additions in DEV-01, VAL-01, DEV-03, VAL-02; the DS2 email double-annotation sheets |
| (last) | `feat(worldgen): add MVP 2 audit scoring` | `audit-score-google` → `mvp2-summary.md`; this file |

## §5.6 sizes (from `datasets/audit/gold-sizes.md`)

| Gold set | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | Total | Target | Met |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity pairs | 60 | 60 | 60 | 60 | 60 | 300 | 300 | yes |
| DS5b relations | 50 | 48 | 46 | 65 | 66 | 275 | 200 | yes |
| DS6a meeting scenarios (+3 variants each) | 8 | 8 | 8 | 8 | 8 | 40 (+120) | ≥ 40 | yes |
| DS6b conflicts | 12 | 14 | 10 | 12 | 11 | 59 | 40 | yes |
| DS6c forgetting cases | 12 | 12 | 12 | 12 | 12 | 60 | 60 | yes |
| DS6d longitudinal cases | 12 | 12 | 12 | 12 | 12 | 60 | 60 | yes |
| DS6e reranking pairs | 10 | 10 | 10 | 10 | 10 | 50 | 50 | yes |
| DS2 extension (email claims, commitments, dates) | 64 | 61 | 63 | 133 | 134 | 455 | 440 (60 / 130 per world) | yes |

Double-annotation samples (rows people fill; agreement recorded by `audit-score-google`): identity 77 of 300 pairs (26%), relations 61 of 275 (22%), every high-complexity meeting row (40 of 160) for two reviewers, DS2 email 112 of 543 spans (21%). The exact per-world counts are in the report.

## Tests (each commit's own tree)

| Suite | `d4b1e84` | `036682f` | `05febfd` | last |
|---|---:|---:|---:|---:|
| World generator | 236 | 237 | 245 | 249 |
| Backend unit / integration | 432 / 458 | 432 / 458 | 432 / 458 | 432 / 458 |
| Contracts | 60 | 60 | 60 | 60 |
| Mock providers | 62 | 62 | 62 | 62 |
| Eval unit / integration | 41 / 8 | 41 / 8 | 41 / 8 | 41 / 8 |
| ruff, mypy, OpenAPI `--check` | clean | clean | clean | clean |

MVP 1 output is unchanged: the five MVP 1 packages rebuilt with each commit's generator are byte-identical apart from the git commit their manifest records, and `dvc.lock` changes no MVP 1 output except that recorded commit.

## Decisions (made without asking, from mvp2/README.md and the code)

1. **§5.6 sizes are totals across the five DEV and VAL worlds**, with each world's share as its minimum (60 identity pairs, 40 relations, 8 scenarios, 8 conflicts, 12 forgetting, 12 longitudinal, 10 rerank pairs per world, as `gold_sets.py` already checked). The report checks both; DVC stage `gold-sizes` fails when one is short. Git keeps the report (`cache: false`); the rendered data stays in DVC.
2. **Nicknames and initials (§5.6 DS5a content):** the pairs had first names but no nicknames or initials, so two MVP 2 placeholders write them as entity spans, two people per world each. They live in `spec/mvp2/email.yaml` only, so the MVP 1 persona and package don't change and the `Person` contract is untouched. Quota 4 + 4 pairs per world, taken from cross-source (22 → 14). VAL-02 has 3 nickname pairs; the shortfall rule (fill from larger groups) covers it.
3. **DS2 extension targets:** read as the task states: claim, commitment and date spans in email bodies, 60 per existing world (DEV-01, DEV-02, VAL-01) and 130 per new world (DEV-03, VAL-02). Entity spans are gold too but don't count. "Fetched" means the message carries a selected label at some moment; newsletters in the unselected label have no gold. A forward's copied statements are gold in the forward (the text states them; MVP 1's rule) with the original's statement.
4. **Where the email gold lives:** `mvp2/extraction.jsonl` (MVP 1's file name and `ExtractionGoldSpan` format, `doc_id` = Gmail message ID, `version` 1) and `mvp2/email_transcripts/<id>.txt`. Not in `mvp2/gold/`, so a reader that lists that folder sees only the six §5.6 sets it knew; not in `gold/`, which the MVP 1 build owns.
5. **Filling the DS2 gap:** email-only facts and commitments stated once in selected-label threads (coordination, role mailbox, third-party), never in a forwarded original or a thread whose label is removed, and never contradicting an MVP 1 fact (three planned facts were dropped for overlapping one). DEV-03 and VAL-02 needed 17 new messages each (72 → 89, inside §5.2's 70–90).
6. **Two reviewers (DS6a):** every high-complexity row (the scenario and its three variants) needs reviewers A and B and an agreed final answer; low and medium rows need reviewer A. Recorded in the sheet's `reviewers` column.
7. **Audit score:** like MVP 1's `audit-score`, per world, into `mvp2-summary.md`; no sheet is filled and no summary is committed (annotation is human work).

## Open items

- **Human annotation** of every world's `mvp2-*.csv` (both members), then `audit-score-google` and the sign-off; κ is recorded there. Until then the DS5/DS6 agreement in §5.6 is open.
- **DVC push** of the refreshed outputs and the tag `datasets-mvp2-v0.1.0` (after the DS4 human audit; mvp2/README.md §5.7).
- The §16 tracker row for DS5/DS6 is not edited (overnight rules); update it from this file when merging.
- The F13 harness reads `mvp2/gold/*.jsonl` unchanged in format; its E02 scorer can add `mvp2/extraction.jsonl` (the same format as `gold/extraction.jsonl`) for email.
