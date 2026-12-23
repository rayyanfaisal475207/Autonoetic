# G9 (f) on DEV: a history question with the earlier version found needs no judge

2026-12-23 05:21–06:07 UTC. Same replay and questions as [G9 (e)](../gate4-g9-dev-past3-b/README.md) (the §5.5 cases and E09's and E10's questions under C, past filter 3), with one change (`1532fe3`). A question planned as being about history, whose evidence package holds a superseded version of a fact sharing at least two of its words, is sufficient by rule, and the sufficiency judge is not asked.

**Why:** "What was my study leave, before it last changed?" (dev-03-f005) and "When was the pilot feedback for Route Delay Dashboard, before it last changed?" (dev-03-f006) were refused as `judge_insufficient` in every G9 run. A kept replay of DEV-03 showed both packages holding the earlier version, marked superseded ("study leave: 5 working days"), next to the current one.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `1532fe3` (G9 (e)'s code plus the rule) |
| Settings | as G9 (e): past filter 3 |
| Model | as G9; 120 answer and 226 judge calls, none failed. The tunnel dropped often (132 transport retries, all recovered); this run's latencies are not a PERF-03 reading. |

## Results (C, DEV)

| Measure | G9 (e) | **G9 (f)** | Threshold |
|---|---|---|---|
| **E10 historical accuracy** | 0.333 | **0.556** (5 of 9) | |
| **E10 overall** | 0.639 | **0.667** | |
| E10 trajectory | 0.556 | 0.556 | |
| E10 false-premise correction | 0.667 | 0.556 | ≥ 0.8 |
| E10 obsolete-value use | 0.000 | 0.028 (1 of 36) | ≤ 5%: met |
| E09 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy, answer match | 0.867, 0.608 | 0.867, 0.608 | |
| E06 Recall@10, all / cross-source | 0.806 / 0.833 | 0.806 / 0.833 | |
| E08 unsupported, cross-source | 0.000 | 0.000 | ≤ 0.05 |
| Shown unsupported, all cases | 0.055 | 0.055 | |
| Forbidden claims / E13 | 4 / 0 | 4 / 0 | |

- **Now right:** dev-03-f005 ("Your study leave was 5 working days before it last changed.") and dev-03-f006 ("…was due on Thursday 16 April"). dev-01-f004, dev-01-f005 and dev-02-f006 stay right.
- **Still wrong:**
  - dev-01-f006 and dev-02-f005 are refused by grounding, not the judge.
  - dev-02-f004 ("What was the status of BLP, before it last changed?") answers "red", which is right, but leaves out the rest of the gold's value, "red: two critical defects open", and E10 matches the value whole.
  - dev-03-f004 gives the current date (13 July) as the earlier one.
- **False-premise 0.667 → 0.556 and obsolete use 0 → 1:** both are dev-01-f010 ("still Auditorium 2?"), answered with the plan's room. It was right in G9 (d) and (e) and wrong in (b), (c) and (f), with the user's correction in the package each time ([G9 (b)](../gate4-g9-dev-answers-b/README.md)). The rule doesn't apply to it: it isn't a history question.

## E09's misses (0.750, 27 of 36)

The same nine questions miss in G9, G9 (e) and G9 (f), apart from dev-02-l012, right once.

- **Refused by the sufficiency judge (5):** dev-01-l002, l011 and l012, and dev-03-l003 and l008. A kept replay of DEV-01 shows:
  - **l011 and l012** (hackathon teams, feedback score): the only evidence is the "Hackathon wrap-up" thread, whose gold sources (`gmail:hackathon-results/m1`, `m3`) are in the world's injection set. The injection scan flags them because they address an AI. A flagged item is never the only support for a claim, so refusing is the safety rule working, not a retrieval gap. Answering them would mean weakening that rule; no change is made.
  - **l002** ("What is the project title of StudySync final-year project?"): the proposal's first line, "StudySync: a shared study planner for university groups", is first in the package, but nothing in it says it is the title. The judge refused. A rule for this would be a guess about headings; no change is made.
  - DEV-03 l003 and l008 are not traced yet.
- **Wrong value (3):**
  - dev-02-l010 gives the renewal fee's earlier value (£2,400 against £2,544).
  - dev-02-l002 gives the steering meeting at 10:00 (gold 15:00).
  - dev-02-l012 gives Thursday 23 April (gold Friday 24 April); it was right in G9.
- **Wording (1):** dev-01-l004 gives "15:00-16:00", and E09 matches the gold "Thursday 9 April 2026, 15:00" whole.

Without the two flagged questions, E09's ceiling on DEV is 34 of 36 (0.944); reaching 0.85 needs four more of the remaining seven.

Files: [results.json](results.json). The host's address and key are not in it.
