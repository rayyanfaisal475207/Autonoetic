# Round 8: Qwen3.5-9B against Qwen3.5-4B on DEV, and what 4B can still gain

2026-12-25. Plan §6, steps 4.4 to 4.6.

The comparison has three parts:

- **A frozen 4B baseline.** All of DEV at `338e071`, run first.
- **A full 9B run on the same code.** All of DEV, all parts, with a fresh extraction cache.
- **Two mixed and tuned setups.** Each is measured on the same three worlds.

VAL is not used, because both VAL worlds are spent. The data is synthetic only (ADR 004).

**Model host.** One RTX 2070 with 8 GB of VRAM. qwen3.5:9b is 6.55 GB on disk. At `num_ctx` 16384 it runs at 88% on the GPU, at about 40 tokens/s. At 8192 it fits fully, at 56 tokens/s, but 8192 cuts the longest extraction prompts (6,926 tokens plus 2,048 for the reply). So both models ran at 16384, temperature 0, seed 42, with thinking off.

## 1. The answer: stay on 4B

9B scored below 4B on every target that changed, extraction and answers alike. It is also about twice as slow.

| Target | Threshold | 4B (frozen) | 4B (repeat) | 9B | 9B extraction + 4B answers | 9B tuned |
|---|---|---|---|---|---|---|
| Claim F1, DEV-01 / 02 / 03 | ≥ 0.75 | 0.831 / 0.743 / **0.756** | — | 0.689 / 0.465 / 0.602 | — | — |
| Commitment F1 | ≥ 0.7 | **0.753** | — | 0.672 | 0.672 | — |
| E11 conflicts | ≥ 0.9 | 0.421 | — | 0.368 | 0.368 | — |
| E05 precision, DEV-01 / 02 / 03 | ≥ 0.8 | 0.630 / 0.630 / 0.778 | — | 0.564 / 0.450 / 0.714 | as 9B | — |
| E21 correctness / traceability | ≥ 0.8 / ≥ 0.9 | 0.344 / 0.334 | 0.344 / 0.332 | 0.285 / 0.274 | 0.285 / 0.270 | — |
| E21 forbidden claims | 0 | **0** | **0** | 4 | **0** | — |
| E09 | ≥ 0.85 | 0.778 | 0.806 | 0.556 | 0.778 | 0.639 |
| E10 false-premise correction | ≥ 0.8 | **0.889** | **0.889** | 0.556 | **0.889** | 0.778 |
| E10 obsolete use | ≤ 5% | **0** | **0** | **0** | **0** | **0.028** |
| E06 recall@10, cross-source | ≥ 0.85 | 0.833 | 0.833 | **0.875** | **0.875** | **0.875** |
| E08 unsupported, cross-source | ≤ 0.05 | **0** | **0** | 0.053 | 0.053 | 0.056 |
| Shown unsupported claims | ≤ 0.05 | **0.023** | **0.023** | **0.023** | **0.036** | **0.033** |
| Answer forbidden claims | 0 | 2 | 2 | 1 | 3 | 2 |
| Behaviour accuracy (cases) | — | 0.917 | 0.917 | 0.667 | 0.917 | 0.833 |
| First-token p95 (PERF-03) | 3 s, re-accepted | 13–17 s ¹ | **5.5–6.1 s** | 8.8–11.1 s | 5.1–6.0 s | 9.9–11.7 s |
| Brief p95 (PERF-04) | — | 11.3 s ¹ | **9.6 s** | 29.8 s | 11.9 s | — |

Bold means the target is met. "—" means the part was not run, because it would repeat a column to its left.

¹ The frozen 4B run shared the tunnel with the 9B download, which slowed it. Its repeat ran with the tunnel quiet and is the speed to quote.

**How the 4B columns compare.**
- **Same extraction.** The frozen run and its repeat replay the same cached 4B extraction, so their extraction scores are the same and are given once.
- **Run-to-run noise.** The answer side differs by one case between them (E09 0.778 and 0.806), from the judge model alone. A change smaller than that is noise.

**How claim F1 compares.**
- **9B is live**, with no failures through the tunnel. One DEV-01 document (`fyp-proposal@2`) failed, because 9B's reply did not match the schema.
- **4B is a replay** of the saved MVP 1 and G10 (c) drafts at today's steps, as plan §5.3 measured it. The deterministic steps after the model were tuned on 4B's drafts.
- **Most of the gap is recall:** 0.64 / 0.35 / 0.52 for 9B against 0.78 / 0.65 / 0.68 for 4B.

## 2. Why 9B scored lower

- **It abstains by itself.** 31 of DEV's 135 answers came back as "not stated" (21), "conflicting" (5) or "unclear question" (5). In every case the sufficiency judge had found the evidence sufficient, and most of them named the items that answer. 4B never abstains by itself: its abstentions all come from the sufficiency judge or from grounding.
- **Its judge is stricter.** A right claim was rejected as not entailed. Injection cases cited only the flagged excerpt, so the flagged-excerpt rule (D6) blocked the answer. 4B cited a clean item beside it.
- **Its extraction is weaker on prompts tuned for 4B.** Claim recall, commitments, E11 and E05 all fell with it.

## 3. The mixed setup and the tuned 9B

**9B for extraction, 4B for answers, briefs and judging** (`zmix`). The answers recovered to 4B's level, but every extraction-bound target kept 9B's lower score. Cross-source E08 rose to 0.053, over its limit. This setup is not better than 4B alone.

**9B with two answer changes**, both new in this round:
- **The abstain retry.** When the answer model abstains although the sufficiency judge named the items that answer, the model is asked once more and told which items those are. Grounding checks the new claims like any others. This is `AUTONOETIC_ANSWER_ABSTAIN_RETRY`, on by default.
- **Answer prompt v4.** It states when to abstain: not because sources disagree, not because the question is worded unlike the evidence, and not because the question assumes something the evidence contradicts. This is `AUTONOETIC_ANSWER_PROMPT_VERSION=4`, selectable.

The two changes cut 9B's own abstentions from 31 to 3. Behaviour went from 0.667 to 0.833, and E09 and E10 from 0.556 to 0.639. Many of the answers now given fail 9B's stricter grounding (15 unsupported), and the result is still below 4B everywhere.

## 4. Changes tried on 4B

| Change | Measured on DEV | Kept as |
|---|---|---|
| **Abstain retry** (above) | 4B never abstains by itself, so no answer changed | **default on**; it only acts when a model abstains against the judge |
| **Answer prompt v4** (above) | not run on 4B, for the same reason | selectable |
| **Keyword rank by term rarity** (`AUTONOETIC_RETRIEVAL_KEYWORD_RANK=idf`). A name the question repeats from many chunks drowned the one chunk with the rarer words asked about (DEV-03 l008, "driver survey contact"). | Model-free retrieval check: E06 recall@10 0.870 → 0.864, MRR 0.647 → 0.689, cross-source 0.833 either way. Retrieval for E09 and E10 unchanged. l008's source is still outside the top 10 after fusion. | selectable, off |
| **Entailment judge prompt v6.** It sends the judge the question, which v5's own rules refer to but v5 never sent. It also says how a claim about an earlier value reads. | 4B: E10 0.694 → 0.639, false-premise correction 0.889 → 0.778, E09 0.778. The judge became stricter, not more accurate. | selectable; v5 stays the default |

**The model-free retrieval check.** The answer and judge routes are the stub, and extraction and embeddings replay from the 4B cache. It reproduced the frozen run's E06 exactly, with no model call, in about 20 minutes for all of DEV. A retrieval change can now be measured without the model host.

**The repeat run recorded every answer and judge call.** Read against it:
- **The entailment judge.** It rejected six claims, and four of the six were right:
  - an earlier value beside superseded items (DEV-02 f005);
  - a current value beside superseded items (DEV-03 f006);
  - the user's correction (DEV-02 f012);
  - a calendar time (DEV-01 l004).

  This is the 4B judge's variance. v6, which tried to correct it, lost more than it gained.
- **DEV-02 l002 is a gold defect, not a system error.** The question is asked on 19 February, and the gold expects "Monday 2 March 2026, 15:00". On 19 February the organiser's calendar still said 10:00–11:00. It moved to 15:00 on 2 March (timeline step 15), and the system answered 10:00 from the calendar. The world ledger states the event only at its final time. So the longitudinal gold takes the final value, although the generator meant to take the value current when the question is asked. Corrected, DEV E09 would be one case higher. This is for the team, because the same generator builds MVP 3's locked test worlds.

## 5. Where the 17 targets stand

The model and the default answer behaviour are unchanged, so plan §5.3 stands for 4B, with these updates:
- **Speed:** with the tunnel quiet, 4B's first-token p95 is 5.5–6.1 s and its brief p95 is 9.6 s.
- **E09 noise:** 4B's E09 moves between 0.778 and 0.806 from run to run.
- **What is left:** the open targets (E11, E21, E05, E09, claim F1 on new personas) are bound by 4B's extraction recall and by its judge's variance. A larger model of the same family did not close them on this hardware, and with prompts tuned for 4B.

## Files

- [summary.json](summary.json): every run's pooled scores and speed, and claim F1 for both models.
- [results-4b-frozen.json](results-4b-frozen.json) and [results-9b.json](results-9b.json): the two full runs.
- [extraction-9b-dev-01.json](extraction-9b-dev-01.json), [-dev-02](extraction-9b-dev-02.json) and [-dev-03](extraction-9b-dev-03.json): 9B's live claim extraction.

The recorded prompts stay outside git. None of these files holds the model host's address or key.
