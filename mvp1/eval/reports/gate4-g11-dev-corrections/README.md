# G11: answers on DEV, a user's correction holds over its document

2026-12-24. The DEV answer parts (cases, forgetting, longitudinal; condition C) at `5f25248`, with the model through the tunnel:

    python -m autonoetic_eval.mvp2.real_model <dev-01..03> --server <pg> --chroma-url <chroma> --cache-dir <cache> --parts answers --ask cases,forgetting,longitudinal --conditions C --out-dir eval/reports/gate4-g11-dev-corrections

It is compared with [G9 (k)](../gate4-g9-dev-judge-labels/README.md) at `4c0ff14`.

## What was found, and the rules (all general)

**DEV-02 f012.** The user corrected the return flight to 19:55; the itinerary still says 18:40. Replaying f012 on a kept database showed two faults:

- **The judge rejected the correction's own claim.** The entailment judge judged "19:55, citing the correction" false whenever the itinerary was in the same evidence block (2 of 2 calls), and true on its own (2 of 2). **Prompt v5:** each claim is judged only on what it cites, and a "Your correction" item holds over a document. With v5 the claim passed (2 of 2), and a true claim from another itinerary row stayed true.
- **The stale value passed.** "The itinerary lists the flight as … 18:40" passed and was released alone. **New rule:** a fact candidate now carries its earlier values. On a current question, a claim stating one, where a cited line gives it for that fact's subject or item, is unsupported unless it says the value is earlier.

On the kept database f012 then answered 19:55, and f010 and f011 were unchanged.

**DEV-02 c106 and DEV-03 c106.** Both answers added "also has a personal email address: …" to a work-address question. The judge passed that claim in every framing tried. **New rule:** a question for a contact detail of one kind (work, office, university) is not answered by a claim giving only the other kind (personal, home, private). On DEV it can touch only the three c106 questions.

## Results (DEV, pooled)

| Measure | G9 (k) | **G11** | Target |
|---|---|---|---|
| E10 | 0.694 | **0.750** | ≥ 0.8 |
| False premise | 0.778 | 0.778 | |
| Historical | 0.444 | 0.556 | |
| Trajectory | 0.556 | 0.667 | |
| Obsolete use | 0 | 0 | |
| E09 | 0.75 | **0.778** | ≥ 0.85 |
| E08 shown unsupported | 0.048 | **0.039** | |
| Forbidden claims | 4 | 3 | 0 |
| Answer match | 0.627 | 0.588 | |
| Answered (of 63) | 50 | 47 | |
| Behaviour | 0.933 | 0.900 | |

Cross-source cases are unchanged (12 of 12 behaviour, answer match 0.75).

**Case by case.** Most of the differences are wording. The real changes:

- **Historical misread as current (DEV-03 c113 and c114).** "Before I corrected it, what date did my planning note give …?" and "Before my correction, how much …?" are history questions, but the planner read them as current ones. So the new rule dropped the earlier value, which is the very thing asked:
  - c113 abstained;
  - c114 gave only the current value.

  The planner's history cues lacked "before I corrected it" and "before my correction". Fixed in `8674445`. On DEV the new cues add exactly the four historical cases DEV-01 c114, DEV-02 c113, DEV-03 c113 and c114, and no other question.
- **DEV-02 c105** ("What is James Carter's email address?", gold: clarify, two people) was refused by the sufficiency judge, with the same package as before. That is run-to-run spread; neither run asks which James Carter is meant.
- **DEV-02 f005** is newly answered, and DEV-03 c120 (injection) now abstains instead of a junk reply.
- **c106 counted.** Of the forbidden claims, DEV-02 c106 and DEV-03 c106 are now clean. The remaining 3 are in other cases.

**Next:** one DEV run of every part with `8674445` and the extraction steps of [G13](../gate4-g13-dev03-status/README.md), which change the stored world too.

Files: [results.json](results.json). The host's address and key are not in it.
