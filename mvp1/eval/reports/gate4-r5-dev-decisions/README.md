# Round 5: the eight decisions on DEV

2026-12-25. One DEV run of every part with decisions D2 to D5 built (close-out plan §5.2):

    python -m autonoetic_eval.mvp2.real_model <dev-01..03> --server <pg> --chroma-url <chroma> --cache-dir <cache> --parts e11,commitments,briefs,answers,graph --ask cases,forgetting,longitudinal --conditions C --out-dir eval/reports/gate4-r5-dev-decisions

That run was at `864d773`. The graph and brief parts were run again at the next commit, after the per-person dispute fix described below: [results-graph-briefs-fix.json](results-graph-briefs-fix.json).

The model is Qwen3.5-4B through the tunnel. Extraction drafts come from the cache, and the steps after the model are the current ones. Data is synthetic only (ADR 004). Nothing in this run touches VAL.

## What was built

- **D2 (E06):** an email header is gold for identity questions. It counts as found when the answer retrieves either of these, holding the header's address:
  - a chunk of that message (an email's text keeps its From, To and Cc lines);
  - a fact version supported by evidence in that message.
- **D3 (E21 adapter):** each brief fact item cites only its own fact version.
- **D4 (briefs):** two attendees who are members of a project, or who work on it, name the meeting's project (0.85). The implementation plan and the MVP 2 README say so. The SRS's REQ-4.12-04 still says `WORKS_ON` only; changing it waits for approval.
- **D5 (graph):** a `works_on` or `member_of` fact stated from a thing to a person is stored as the person's relationship. Only the two entities' types decide this. Claims and facts stay as extracted, so claim F1 is unchanged.
  - Such a fact holds one value per person ("StudySync member_of Hira", "… Zara"). The world state reads that as a dispute.
  - Turned round, each person has a separate relationship, so the relationship is `current`, not `possible`.

## Results (DEV pooled)

| Target | Round 2/3 | Round 5 | Target | State |
|---|---|---|---|---|
| E06 recall@10, all cases | 0.806 | **0.870** | ≥ 0.85 | **met** (D2) |
| E06 cross-source recall | 0.833 | 0.833 | ≥ 0.85 | not met |
| E21 traceability | 0.210 | **0.337** | ≥ 0.9 | not met (D3) |
| E21 correctness | 0.344 | 0.344 | ≥ 0.8 | not met |
| E21 forbidden claims | 0 | 0 | 0 | met |
| E10 | 0.694 | 0.694 (false premise 0.889) | ≥ 0.8 | not met; false premise met |
| E09 | 0.806 | 0.806 | ≥ 0.85 | not met |
| E08 shown unsupported | 0.024 | 0.024 | — | as before |
| Answer forbidden claims | 2 | 2 | 0 | not met |
| E11 | 0.421 | 0.421 | ≥ 0.9 | not met |
| E05 precision (per world) | 0.574 / 0.551 / 0.737 | the same | ≥ 0.8 | not met; DEV-01 status accuracy 0.52 → 0.54 |
| Commitment F1 | 0.753 | 0.753 | | met |

## Why D4 and D5 do not move E21 or E05

**E21.** The six DEV meetings with no project still have none. In DEV-01 the relationships are now person first, and current:
- Hira Siddiqui, Zara Hussain and Ali Khan are each `member_of` StudySync.

But only Hira is the same entity as an attendee of the FYP meetings. The Zara and Ali that the documents name are separate entities from the Zara and Ali on the calendar invitations, so at most one participant shares the project.

Joining them is E04's identity rule (REQ-4.8-03: a name extracted by the model never merges without an exact address), left for the team as D7.

**E05.** The relations now match the gold's direction ("hira member_of fyp"). The gold also gives each membership a qualifier ("StudySync FYP group") that the extractor does not write, so they still don't match. That qualifier is how the gold is written and is left as it is.

## Checks

- Unit tests: 754 pass. Backend integration tests for relationships, briefs and the graph: 89 pass. Eval tests: 155 pass, and 21 eval integration tests pass.
- `ngrok` and `DevCache` occur in neither results file.
