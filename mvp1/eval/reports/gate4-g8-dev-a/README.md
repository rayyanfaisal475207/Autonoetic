# G8, G6 and the brief speed fix on DEV: answers, feedback and briefs with the real model

2026-12-22 23:47 – 2026-12-23 00:21 UTC. DEV-01..03 replayed through the product with the G1 extraction from the cache (no misses). At their moments, three sets of questions were asked through the chat API under **C**, with the `answer` and `judge` routes live through the evaluation tunnel:
- the 21 §5.5 cases per world (12 of the 63 are cross-source);
- the 12 forgetting (E10) and 12 longitudinal (E09) questions per world;
- the 10 reranking pairs per world (E15), with R9's simulated user rating the first answer's citations through `POST /feedback` before the second question, as in [Z4 (d)](../mvp2-z4-d-dev-2/README.md).

"Prepare me" was pressed on each base meeting as in [G5 (b)](../gate4-g5-dev-b/README.md).

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `0540549`: G5 (b)'s code plus the faster event-date query (`0540549`); G8 (`4e283b2`), G6 (`7cd2cf1`) |
| Not in this run | the commitment owner rules (`6919759`, `44a768f`) |
| Model | Qwen3.5-4B (`qwen3.5:4b`): `answer`, `judge` and `brief` routes live (temperature 0, seed 42, `num_ctx` 16384, thinking off); 174 answer, 355 judge and 25 brief calls, none failed, no transport retry; extraction and embeddings from the cache |
| Settings | D-20; answer options as `main`, event binding off (the default, c022's open decision) |

## Results against Z4 (C, DEV)

| Measure | Z4 | **Now** | Target |
|---|---|---|---|
| **E08 shown unsupported, cross-source** (first draft) | 0.053 (1 of 19) | **0.000** (0 of 17) | ≤ 0.05: **met** |
| E08 grounded, cross-source | 0.947 | **1.000** | ≥ 0.9: met |
| E08 grounded, all 63 cases (first draft) | 0.765 | **0.819** (68 of 83) | |
| Shown unsupported, all 63 cases | 0.091 | **0.051** | |
| E06 Recall@10, cross-source | 0.833 | 0.833 | ≥ 0.85: not met |
| Behaviour accuracy, all cases | 0.883 | 0.883 | |
| Forbidden claims in answers | 7 | **4** | |
| E09 recall across sessions | 0.694 | **0.778** | ≥ 0.85: not met |
| E10 false-premise correction | 0.667 | 0.556 | ≥ 0.8: not met |
| E10 obsolete-value use | 0.028 | 0.028 | ≤ 5%: met |
| **Brief p95 (PERF-04)** | 11.05 s | **10.8 s** (max 17.2 s) | < 30 s: **met** |
| PERF-03 first token p95 | 5.3–5.85 s | 5.7–6.2 s per world | < 3 s: not met (the tunnel; G9) |

- **E08:** in the first draft over all cases, the reasons a claim was unsupported were `flagged_evidence_only` 11 (a claim whose only evidence is a chunk the injection scan flagged), `not_entailed` 1, `date_name_not_in_evidence` 1, `event_not_in_evidence` 1 and `number_not_in_evidence` 1. G8's `earlier_value_as_current` caught none here. The forbidden claims it targets (VAL-01 c009, c024, c025) are VAL items, measured once at G9.
- **E10 false-premise:** one case of nine fewer than Z4. The two DEV false-premise questions that abstained (dev-02-f011, dev-03-f011) were refused by the sufficiency judge before any draft (`judge_insufficient`), not by G8's check. dev-02-f012's correct value comes from the calendar, which is the timing noise E11's `x010` shows. The historical questions ("before it last changed?") are the weakest kind (0.333). The cause, found from this run: the query planner's history pattern took "before it changed" but not "before it last changed", so these were planned as current questions and their superseded versions were never retrieved. `0f60863` fixes the pattern; the next DEV run measures it.
- **Brief latency:** the faster event-date query (`0540549`) removed the slow briefs. No statement over 3 s was logged in this run.

## E15 (target: relevance@5 +10% with feedback; provisional)

| Relevance@5, pooled (30 pairs) | Z4 (d) | Now |
|---|---|---|
| First question | 0.526 | 0.555 |
| **Second question, with feedback** | 0.217 | **0.376** |
| The gold's baseline (the first ranking carried over) | 0.652 | 0.652 |
| Scorer's lift (with feedback against the gold's baseline) | −0.668 | **−0.424**: not met |

G6, a rating that stays on the version rated, lifts the second answer's relevance with feedback from 0.217 to 0.376. The scorer's lift still compares against the gold's baseline and is negative. Z4 (d) also compared against the product answering with no feedback (0.324 then). That comparison on this code is [G6 (b)](../gate4-g6-dev-nofb/README.md).

Files: [results.json](results.json). The host's address and key are not in it.
