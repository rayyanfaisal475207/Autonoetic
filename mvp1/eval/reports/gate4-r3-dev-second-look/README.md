# Round 3 on DEV: a second look when the judge refuses a long package

2026-12-24. The DEV answer parts (cases, forgetting, longitudinal; condition C) at `cede67d`, against [round 2](../gate4-r2-dev-all/README.md) at `ac9d6b2`. One change: the sufficiency judge gets a second look.

    python -m autonoetic_eval.mvp2.real_model <dev-01..03> --server <pg> --chroma-url <chroma> --cache-dir <cache> --parts answers --ask cases,forgetting,longitudinal --conditions C --out-dir eval/reports/gate4-r3-dev-second-look

## What was wrong

DEV-03 f011 asks "The coursework 1 for DS-610 is still Thursday 12 March 2026, 23:59, right?". The assistant abstained (judge_insufficient), although the package's first item, a portal reminder, says "coursework 1 in DS-610 is due Thursday 19 March 2026, 23:59".

The package was replayed at the time the question is asked, on a kept database, and judged again:

| Evidence judged | Verdict |
|---|---|
| All ten items | refused, 4 of 4 tries |
| Leaving out any one of the later items | still refused |
| The first five items | accepted, E1 named |
| E1 alone | accepted |

So no item misleads the judge. The 4B judge finds an item that states the answer among five items and loses it among seven or more. Nothing in this depends on the persona's documents, so a long package can hit any user.

## The change

When the judge refuses a package of more than five items, it is asked once more, with the same prompt, about the top five. Those rank first because the most retrievers found them.

- A second look can only turn a refusal into an answer.
- It accepts only labels among those five.
- The grounding check still checks every claim.
- It costs one more judge call, only on a refusal.
- The trace records `judge_second_look` (true or false). The run's limits record its size.

Before the DEV run, the exact ask-time packages of six DEV-03 refusals were judged whole and in their top five. f011 was accepted in its top five. The three correct abstentions (c117, c119, f003) stayed refused.

## Results (DEV pooled)

| Measure | G11 | Round 2 | **Round 3** | Target |
|---|---|---|---|---|
| E10 | 0.750 | 0.667 | **0.694** | ≥ 0.8 |
| False premise / historical / trajectory | 0.778 / 0.556 / 0.667 | 0.778 / 0.444 / 0.556 | **0.889** / 0.444 / 0.556 | |
| E09 | 0.778 | 0.75 | **0.806** | ≥ 0.85 |
| Answer match, answered (of 63), behaviour | 0.588, 47, 0.900 | 0.647, 48, 0.917 | 0.647, 48, 0.917 | |
| E08 shown unsupported | 0.039 | 0.023 | 0.024 | |
| Forbidden claims | 3 | 2 | 2 | 0 |
| E06 recall / cross-source E06 | 0.806 / 0.833 | 0.806 / 0.833 | 0.806 / 0.833 | ≥ 0.85 |

**Where the second look ran: 15 refusals.**

| Expected | Count | Outcome |
|---|---|---|
| Answer | 2 | **answered, every claim supported** |
| Abstain | 9 | all still refused |
| Clarify | 1 | unchanged (DEV-02 c105) |
| Answer | 3 | still refused |

- **Answered:**
  - DEV-03 f011: Thursday 19 March 2026, 23:59.
  - DEV-02 l001: SMS appointment reminders.
- **Still refused, all nine correct:**
  - DEV-01 c117, c118, c119 and f002;
  - DEV-02 c119 and f001;
  - DEV-03 c117, c119 and f003.
- **Still refused, should be answered:** DEV-01 c115 and l011, and DEV-03 l008. The top five does not state their answers either.

Files: [results.json](results.json). The host's address and key are not in it.
