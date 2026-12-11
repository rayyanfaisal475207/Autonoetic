# Where claim F1 is lost on DEV (`dev.3`, prompt v2): a breakdown without a model

2026-12-11. `python -m autonoetic_eval.extraction_breakdown` on the saved predictions of the [claim F1 run](../mvp1-extraction-qwen-dev3/README.md) (DEV-01 and DEV-02, Qwen3.5-4B `qwen3.5:4b` `d8b0f5e9760c`, prompt `memory-extraction` v2, temperature 0, seed 42, `num_ctx` 16384, thinking off; the advisor's PC through an ngrok tunnel). No model call: it reads the reports and the worlds' gold and transcripts (`datasets-mvp1-v0.1.0-dev.3`). DEV only; VAL-01 was not looked at. Full tables: [breakdown.md](breakdown.md). Handover §3.1 part B, step 1 of the M9 work.

Predictions are matched exactly as `extraction_eval` scores them (same kind, IoU ≥ 0.5, one-to-one). Pooled: claim tp 84, fp 49, fn 79 (P 0.632, R 0.515, F1 0.568).

## Missed claims (79)

| Predicate | Gold | Found | Recall | Why missed |
|---|---|---|---|---|
| `supervised_by` | 35 | 13 | 0.37 | **entity only 20**: the person was extracted as an entity, with no claim; not extracted 2 |
| `topic_of` | 35 | 5 | 0.14 | **not extracted 25**; span boundary 4; entity only 1 |
| `works_on` | 20 | 10 | 0.50 | **entity only 10** |
| `event_location` | 18 | 13 | 0.72 | entity only 5 (itinerary and table rows: airports, hotels, a client site, a meeting room) |
| `assessment_weight` | 14 | 10 | 0.71 | not extracted 4 (later syllabus versions) |
| `project_status` | 9 | 5 | 0.56 | span boundary 4 (one word of the status phrase: "amber" for "amber: design freeze at risk") |
| `project_title` | 2 | 0 | 0.00 | span boundary 1, entity only 1 |
| `email_of` | 19 | 18 | 0.95 | not extracted 1 |
| `milestone_status` | 1 | 0 | 0.00 | not extracted 1 |
| `member_of`, `event_time` | 10 | 10 | 1.00 | |

By reason: **entity only 37, not extracted 33, span boundary 9**. By document kind the most are in syllabi (18), project plans (9), requirements (7), assignment briefs (6), contracts and itineraries (5 each).

- **Roles are the largest loss.** The DS2 rule ([ds2-coverage.md](../../../docs/evidence/ds2-coverage.md), "Roles") makes a person named with a role word a claim: instructor, supervisor, sponsor, organiser, approver, owner, "reviewed by", "submit … to" (`supervised_by`); teaching assistant, contact, account manager, "assigned to", "with" (`works_on`). The model lists the person but rarely writes the claim, because prompt v2 defines `supervised_by` only as "supervises, leads, examines or approves".
- **`topic_of` is the catch-all** ("another stated fact about the subject"): what a course covers, what to submit, penalties ("10% per day"), fees and budgets, team sizes, prizes, nights, sites, codes. v2 names a few of these; the model extracts 5 of 35.
- **`works_on` cannot be fixed by the prompt alone.** The DS2 rule puts the `works_on` span on the **person's name**, with the person as subject and the project as value. The scorer compares the claim's value span, so a correct `works_on` claim (subject the person, value the project) is scored on the project's words and never matches. Inverting the predicate in the prompt would make the stored fact wrong. This is 10 of 79 misses (and part of the false positives): **a convention question for the team** (gold span or scorer), not something to tune.

## False positives (49)

| Reason | Count | Examples |
|---|---|---|
| span boundary | 18 | status words instead of the status phrase ("amber", "complete", "in progress"); "10%" where the gold span is "10% per day"; "Leith" for "three clinics in Leith" |
| not in gold | 22 | policy wording ("Academic integrity rules apply to all assessed work"), change descriptions ("UAT moved one week …"), names that only refer, fragments ("faster", "moves", "could slip") |
| wrong kind | 9 | a claim on a commitment's or entity's span (a person, a room, "before 27 February") |

The "not in gold" items are mostly what the DS2 rules exclude on purpose (item 5: policy wording, change descriptions, names that only refer). Span-boundary errors cost twice (a false positive and a miss).

## Dates and commitments

- Date F1 0.919 (met). 9 missed dates (two Roman Urdu: "Jumeraat 12 March, shaam 4 baje", "Jumma 20 March, shaam 5 baje"; one relative: "one week before the event"; due dates inside commitments), 1 false positive with the right day but no time.
- 11 missed commitments: Roman Urdu future forms ("slides banayegi", "backend ka demo dega"), to-do lines in personal notes, "The group will rehearse …".

## What prompt v3 changes (from this breakdown)

1. `supervised_by` defined by its cue words (the DS2 role list), with the person as the object; every person with a role word gets a claim.
2. `topic_of` spelled out (course content, deliverables, penalties, fees and budgets, limits, sizes and counts, prizes, teams, codes), value copied whole.
3. Whole values: the full status phrase, "10% per day", "£2,400 a month".
4. One claim per percentage and per statement, including table and itinerary rows (`event_location` for airports, hotels, sites).
5. What is not a claim (the DS2 exclusions), to cut the "not in gold" false positives.
6. A second made-up example (roles, scope, a penalty, a weight), no text from any world.

Not addressed by the prompt: the `works_on` span convention (above), Roman Urdu dates and commitments (MVP 2's Roman Urdu set).
