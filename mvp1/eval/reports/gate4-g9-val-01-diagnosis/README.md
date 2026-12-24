# G9 (b): VAL-01's answers about earlier values, read and fixed

2026-12-25. After [VAL-01's single scored run](../gate4-g9-val-01/README.md), Rayyan approved opening its answers to find why E10 (0.333) and E09 (0.500) were far under DEV (0.694 and 0.806). **VAL-01 is spent as a held-out world from here.** VAL-02 is untouched and is the final check.

Every answer set was replayed into a database with a spy on retrieval, the sufficiency judge and grounding. The model is Qwen3.5-4B, with VAL-01's own cache. Data is synthetic only (ADR 004).

## What the 15 wrong answers were

| Group | Cases | Cause found |
|---|---|---|
| A claim with the value dropped | f002, l006 | The grounding rule that every number in a claim must be in its cited evidence counted the question's own names. "The grading hours for **CS-201** are 38 hours" cites the row "Grading hours \| 38 hours", which has no "201", so the claim was dropped and only its neighbour was shown ("The TA office hours are …"). **Fixed.** |
| An answer from a neighbouring fact | f003, f005, f008, l011 | Retrieval found the right item, and the judge named it (for example "Status: 5 of 6 batches done"). The 4B model still wrote about another item. Not fixed; see the trials below. |
| A false premise confirmed | f010, f012 | "Still chapter 4 results, right?" is answered "includes chapter 4 results". For f012 the judge named the older statement ("Mehwish Anjum: Friday 17 April") over the current plan, ranked first ("Monday 20 April"). Not fixed. |
| A refusal | f006, l010, l001 | The judge or grounding rejected the draft. After the fix, f006 answers but with the current value, and l010 still fails as `not_entailed`. |
| Right, but the exact-match scorer rejects it | f009, l002, l012 | "41.2" for "41.2 F1"; a dated instance ("Tuesday 3 February, 11:00-12:00") for a weekly slot; the new value given before the old. The scorer is unchanged. |

## The fix: a number in a name the question uses

A number that is part of a name in the question ("CS-201", "WNLPR 2026", "Lab 3", "CS401") adds no value to a claim, so the claim's evidence doesn't need to state it.

Dates, times, amounts and longer numbers in the question stay checked ("Friday 17 April", "09:00", "PKR 120,000", "Room 2.14"). So a false premise is never let through, and a wrong value ("40 hours" against "38 hours") still fails.

This happens for every user whose course codes, project names or years contain digits. It is a rule about names in questions, not about any document.

| | Before | After | |
|---|---|---|---|
| VAL-01 E10 | 0.333 | **0.417** | f002 right |
| VAL-01 E09 | 0.500 | **0.583** | l006 right |
| VAL-01, every other answer score | | unchanged | |
| DEV E10 / false premise / obsolete use | 0.694 / 0.889 / 0 | 0.694 / 0.889 / 0 | |
| DEV E09 | 0.806 | 0.778 | DEV-03 l003: a judge refusal, before grounding runs, so not this change (run-to-run spread) |
| DEV E06, E08 shown, forbidden claims | 0.870, 0.024, 2 | 0.870, 0.023, 2 | |

Results: [results-val-01.json](results-val-01.json), [results-dev.json](results-dev.json).

## Tried and not kept

- **Naming the judge's items in the answer prompt** ("The items that state the answer: E3"). On VAL-01, E09 rose to 0.583 but E10 fell to 0.250 (f004 lost). Reverted.
- **A claim that only says the evidence is silent fails** ("The annotation batches are not explicitly listed"), and the retry is told which items the judge found. The rule caught f003, but the retry answered with neighbouring facts, so no score moved. Reverted.

## What stays

The remaining misses on VAL-01 are the 4B model's own answering:
- a neighbouring fact chosen when the right one is in the package and the judge named it;
- a false premise left uncorrected.

The plan rules out a larger model ("stay on the 4B model"). These are reported as not met.
