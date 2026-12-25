# Gate 4 round 9: gold and scoring that marked right answers wrong

2026-12-25, on `mvp2/rayyan-gate4` after `d0de60b` (round 8). The model is Qwen3.5-4B on DEV, as round 8 decided. Data is synthetic only (ADR 004).

Round 9 looked for places where the gold or the scorers, rather than the system, made a result wrong. It found one gold defect and four scoring defects, and fixed each with a rule that is the same for every world. It then reran 4B on DEV and rescored every saved run, the VAL runs included.

The VAL worlds were not run again and nothing was tuned on them. Their saved outputs from G9 were rescored with the fixed scorers. Only the resulting numbers were read; no VAL answer was opened.

## What was wrong, and the fix

| # | Where | What was wrong | Fix | Commit |
|---|---|---|---|---|
| 1 | World generator | A ledger stated a calendar event's time only at its final value, so a question asked before the event moved had the later time as gold. In DEV-02 l002 the steering meeting was at 10:00 until it moved to 15:00 at timeline step 15, and the system's 10:00 was scored wrong | A calendar statement of an event's time or place holds only while the event, with the timeline's calendar changes applied, shows it. A new spec check wants a statement for every value an event shows. DEV-02 gets the calendar's 10:00. Rerank pairs decided only by the calendar are skipped, since ranked items leave the calendar out | `504ec67` |
| 2 | E09, E10 answer matching | The gold display had to appear word for word. "Friday 27 March 2026 at 17:00" for "Friday 27 March 2026, 17:00", a paraphrased status, or a history told newest first counted as wrong | `scorers/values.py`: a date or time is matched as a date, with the time in the same sentence. Any other value is matched by its content words close together. A history needs every value oldest first, or the current one first and the earlier ones marked as past ("originally", "previously"). A different date, a time in another sentence, or a reversed history still fail | `184fb8c` |
| 3 | E21, E11 value matching | Brief items, changes and conflict selections were compared word for word | The same value matching. A selection must say nothing the gold doesn't, so a list of every candidate is still not a selection | `184fb8c` |
| 4 | E05 relation matching | A relation matched only with the same free-text qualifier ("studysync fyp group", "co-supervisor"), and a commitment only with the exact action text | A relation matches on subject, predicate and object, one to one. The qualifier only tells apart two gold relations with the same triple. A commitment's action, and an object gold names in words ("the web client"), match when one side's content words are all in the other's | `184fb8c`, `3e1cc87` |
| 5 | Fact mapping in the real-model run | A stored fact was mapped to the world fact its evidence line states most often. On a line with several facts ("Midterm (25%), Saturday 14 March"), every fact became the same one, the first alphabetically | The vote counts only the line's facts whose statement agrees with the stored value | `184fb8c` |

The rebuilt worlds' gold differs only in DEV-02:

- l002 now expects 10:00.
- The steering meeting's time now changes over the timeline, so it became a candidate for the seeded selection of forgetting cases, and DEV-02's twelve E10 questions were reselected. Those rows were answered fresh in the rerun.

DEV-01, DEV-03, VAL-01 and VAL-02 build byte-identical gold.

Two brief changes were also measured and reverted, because they changed nothing on DEV (round 2's rule):

- an abbreviation in a meeting title matched to a project's initials ("FYP" for "final-year project");
- an event's weight and place added to the project state.

The four DEV-01 FYP meetings still resolve no project. Their attendee Ali Khan is placed as the world's other Ali Khan, so only one participant shares the project, not the two D4 needs. That is an identity question, E04 and D7.

## 4B on DEV after round 9

`results-4b.json` is the full rerun (answers, briefs, commitments, E11, graph). `results-4b-briefs-graph.json` reruns the briefs and graph with the E05 naming fix in place. `rescored.json` holds every rescored number.

| # | Target | Threshold | Round 8 (old scoring) | Round 9 | State |
|---|---|---|---|---|---|
| 1 | Commitment F1 | ≥ 0.7 | 0.753 | 0.753 | **met** |
| 2 | E08 unsupported, cross-source | ≤ 0.05 | 0 | 0 | **met** |
| 5 | E06 recall@10, cross-source | ≥ 0.85 | 0.833 | 0.833 | one case under |
| 6 | Shown unsupported claims | ≤ 0.05 | 0.023 | 0.023 | **met** |
| 7 | E10 false-premise correction | ≥ 0.8 | 0.889 | 0.889 | **met** |
| 8 | E10 obsolete use | ≤ 5% | 0 | 0 | **met** |
| 9 | Claim F1, new persona (DEV-03) | ≥ 0.75 | 0.756 | 0.756 | **met** on DEV-03 |
| 10 | Answer forbidden claims | 0 | 2 | 2 | not met |
| 11 | E09 recall across sessions | ≥ 0.85 | 0.778 | **0.861** | **met** on DEV |
| 12 | E05 relation precision | ≥ 0.8 | 0.63 / 0.63 / 0.778 | 0.696 / 0.696 / 0.778 | not met |
| 13 | E11 conflicts | ≥ 0.9 | 0.421 | 0.421 | not met |
| 14 | E21 brief correctness | ≥ 0.8 | 0.344 | 0.406 | not met |
| 15 | E21 traceability | ≥ 0.9 | 0.334 | 0.337 | not met |

E10 accuracy over all its cases rose from 0.694 to 0.833. Brief p95 is 10.5 s.

E09 0.861 is 31 of 36. 4B moves by about one case between identical runs, so E09 is met with no margin.

## The VAL worlds, rescored

| Target | VAL-01 G9 | VAL-01 rescored | VAL-02 G9 | VAL-02 rescored |
|---|---|---|---|---|
| E09 | 0.500 | 0.583 | 0.417 | 0.500 |
| E05 precision | 0.605 | 0.632 | 0.750 | **0.821** |
| E10 false premise | 0.333 | 0.333 | 0.667 | 0.667 |
| E21 correctness | 0.188 | 0.188 | 0.042 | 0.042 |
| E11 | 0.400 | 0.400 | 0.091 | 0.091 |

E05 precision on VAL-02 now meets its target. The rest stays where G9 left it.

## 4B or 9B, with the fixed scoring

Round 8's runs, rescored against the gold they were asked on:

| | 4B frozen | 4B repeat | 9B | 9B extraction, 4B answers | 9B tuned |
|---|---|---|---|---|---|
| E10 | 0.778 | 0.833 | 0.611 | 0.750 | 0.694 |
| E10 false premise | 0.889 | 0.889 | 0.556 | 0.889 | 0.778 |
| E09 | 0.806 | 0.833 | 0.639 | 0.861 | 0.722 |
| E21 correctness | 0.365 | 0.365 | 0.306 | 0.306 | — |
| E05 precision | 0.70 / 0.70 / 0.78 | — | 0.56 / 0.48 / 0.71 | 0.56 / 0.48 / 0.71 | — |
| E11 | 0.421 | — | 0.368 | 0.368 | — |

4B stays ahead. The mixed setup's E09 lead over the 4B repeat is one case, inside 4B's own run-to-run spread. It loses on claims, commitments (round 8: 0.672 against 0.753), E21, E05 and E11, and the 9B extraction is about twice as slow.

## What is left, and why

- **E11:** in most misses the system shows the right value but never stored the other value on the same fact, so no conflict was opened. That is extraction recall of the second side, on 4B.
- **E21:** 42 required items are still missing:
  - 15 in briefs whose meeting resolved no project: four DEV-01 meetings are an identity question (above), and DEV-02 m06 has no attendees to go by;
  - 13 stored under another subject;
  - 9 never extracted;
  - 5 on the project but outside the brief.

  Contradiction recall in briefs is 0 by construction, because a `MeetingBrief` v1 has no field for "chose this value over that one". That needs a contract change, for MVP 3.
- **E05:** the remaining false positives are mostly extraction errors (a commitment with the wrong owner, a `supervised_by` from a list of names) and Roman Urdu commitments whose gold action is not in English.
- **Forbidden claims, E04, E15:** unchanged from §5.3. E04 and E15 are D7 and D8.

These carry over as MVP 3 modules M3-21, M3-22 and M3-23 (`mvp3/WORK_PLAN.md`).

## Checks

- World generator: 268 passed, mypy clean.
- Eval: 156 passed plus the new value and scorer tests, mypy clean.
- Backend unit tests: 757 passed.
- Brief integration tests: 20 passed.
- ruff clean.
- `ngrok`, `DevCache` and local paths occur in no file of this report.
