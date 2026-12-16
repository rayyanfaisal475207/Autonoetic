# Z4 (c) and (e) on DEV: answers, identity and the graph with the real model

2026-12-15 15:47–16:48 UTC. One real-model replay of DEV-01..03 measured both answer-side targets, (c) and (e), because they need the same replay and the same questions: (c) E06 and E08 on the cross-source cases (MVP2 6) and E04 with model-extracted names (MVP2 1); (e) E05 graph quality, E09 memory across sessions and E10 forgetting-aware answers (QUAL-05), with the C−graph and C−temporal ablations. The run also asked E15's reranking questions without feedback, the product's own no-feedback baseline for (d).

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts answers,identity,graph --ask cases,forgetting,longitudinal,rerank --conditions C,B,B_prime,C-graph,C-temporal --out-dir eval/reports/mvp2-z4-ce-dev

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` at `0fdcf72` with the uncommitted answers, identity and graph parts (committed with this report) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`): `extraction` (replayed from the cache of [Z4 (b)](../mvp2-z4-b-dev/README.md), 705 of 705 hits), `answer` and `judge` routes (the `.env` routes: temperature 0, seed 42, `num_ctx` 16384, thinking off); embeddings `qwen3-embedding:0.6b` |
| Settings | decided MVP 2 settings (D-20); answer options as `main` (`AnswerOptions.from_settings`) |
| Run | 385 steps; 468 answer calls and 982 judge calls, none failed, no transport retry; 3617 s |

## What was asked

At each question's own moment in the replay, through the chat API (one chat session per condition, as MVP 1's harness asks):

- the 21 §5.5 cases per world under **C, B, B′, C−graph, C−temporal** (12 of the 63 are cross-source: gold evidence from more than one kind of source);
- the 12 forgetting (E10) and 12 longitudinal (E09) questions per world under **C, C−graph, C−temporal**;
- the 10 reranking pairs per world (both questions) under **C**, with no feedback.

E06 relevance follows MVP 1's rule (an item is relevant when it overlaps a gold span of the same source and version), applied to email and Drive through world places (`mvp2/real_answers.py`). **E08** is reported as its definition words it: of the first draft's claims, the share the answer service's grounding check passed (`grounding_first`, one reason code per claim). The harness's `e08_grounded_rate` divides the claims finally shown by the first draft's claims, which can exceed 1 when a regenerated draft has more claims (DEV-01 C: 1.074), so it is shown only as a column. E04 reads the identity tables at the end (R10's adapter); E05 reads the graph through the PostgreSQL fallback traversal (Neo4j is not running here), entities named through the persona.

## (c) E06 and E08 on cross-source cases (MVP2 6)

| Condition | **E06 Recall@10, cross-source** (12) | E06 Recall@10, all 63 | E06 MRR, all | **E08 grounded, cross-source** (first draft) | E08 grounded, all | Shown unsupported, all | Behaviour accuracy | Forbidden claims |
|---|---|---|---|---|---|---|---|---|
| **C** | **0.833** | 0.793 | 0.593 | **0.947** (18/19) | 0.765 (65/85) | 0.091 | 0.883 | 7 |
| B | 0.833 | 0.787 | 0.580 | 0.941 (16/17) | 0.811 (60/74) | 0.067 | 0.800 | 4 |
| B′ | 0.167 | 0.238 | 0.130 | 1.000 (7/7) | 0.632 (24/38) | 0.167 | 0.383 | 4 |
| C−graph | 0.875 | 0.790 | 0.677 | 0.950 (19/20) | 0.744 (61/82) | 0.058 | 0.833 | 4 |
| C−temporal | 0.833 | 0.793 | 0.593 | 0.947 (18/19) | 0.759 (63/83) | 0.093 | 0.867 | 7 |

Targets (§12, provisional): **E06 Recall@10 ≥ 0.85 for C, with C reported against B, B′ and C−graph: not met, 0.833** (the mean over 12 cases; with half a case more it would reach 0.85). C is level with B and below C−graph on the cross-source cases; over all 63 cases C is above B (0.793 vs 0.787) and far above B′. **E08 ≥ 90% grounded: met, 0.947; ≤ 5% unsupported: not met, 0.053**, one claim of 19 (`not_entailed`: the evidence doesn't entail it). Over all cases C grounds 0.765: most rejected claims rest only on flagged evidence (11 of 20), the rest are dates, names, numbers or events not in the evidence (9). Shown answers state an unsupported claim at 0.091 (the MVP 1 deviation was 0.053 on DEV).

## (c) E04 with model-extracted names (MVP2 1)

| World | Pairwise F1 (P, R) | False-merge rate (≤ 2%) | B-cubed F1 | Band accuracy | Ask-band auto-merges |
|---|---|---|---|---|---|
| DEV-01 | 0.390 (1.000, 0.242) | 0.0 | 0.508 | 0.583 | 0 |
| DEV-02 | 0.500 (1.000, 0.333) | 0.0 | 0.606 | 0.550 | 0 |
| DEV-03 | 0.480 (1.000, 0.316) | 0.0 | 0.529 | 0.567 | 0 |
| Mean | **0.457** | **0.0** | 0.548 | 0.567 | 0 |

**F1 ≥ 0.85: not met (0.457); false merges ≤ 2%: met (0).** Identity resolution never merges two different people, and misses most true pairs: pairwise precision is 1.0 everywhere, recall 0.24–0.33. On DEV-01 the pairwise figures equal R3's with scripted names (F1 0.390, B-cubed differs: 0.508 here, 0.643 there), so recall is limited by which mentions the policy joins more than by the names the model finds (the open team decision on E04 F1 ≥ 0.85; calibration on VAL in MVP2 9).

## (e) E05, E09 and E10 (QUAL-05)

| Metric | C | C−graph | C−temporal | Target (provisional) |
|---|---|---|---|---|
| **E05 relation precision** (pooled, 149 predicted) | **0.497** (F1 by world 0.417, 0.412, 0.571) | — | — | P ≥ 0.8: **not met** |
| **E09 recall across sessions** (36) | **0.694** | 0.722 | 0.694 | ≥ 0.85: **not met** |
| **E10 obsolete use** (36) | **0.028** | 0.028 | 0.028 | ≤ 5%: **met** |
| **E10 false-premise correction** | **0.667** | 0.556 | 0.556 | ≥ 0.8: **not met** |
| E10 accuracy (current / historical / trajectory) | 0.472 (1.000 / 0.111 / 0.111) | 0.444 (0.889 / 0.222 / 0.111) | 0.417 (0.889 / 0.111 / 0.111) | — |

E05 is read from what the world model holds at the end: relations stay off (D-20), so relationships come from the main extraction's `supervised_by`, `member_of` and `works_on` claims and commitments' owners. Status and owner accuracy equal recall on every world (0.40–0.52), so every relation found carries the gold status and owner (validity accuracy 0.35–0.51); the misses are relations not found, and precision falls on relations that aren't in the gold (Z2 found the same with MVP 1's relation claims, F1 0.375 on DEV). Of E09's 11 misses with C, 6 abstained and 5 answered without the gold value. E10: every current value is right with C; historical and trajectory questions ("what was it before?", "how did it change?") mostly fail (0.111), likely because extraction stored only one side of the change (as E11 found, [Z4 (a)](../mvp2-z4-a-dev/README.md)).

**Ablations.** C−temporal changes 16 of 135 answers and lowers E10 (0.472 → 0.417, current values 1.0 → 0.889): the history the temporal model keeps helps a little. C−graph lowers E10 (0.444) and false-premise correction, and raises E09 (0.722, one question more) and cross-source Recall@10 (0.875): with these extractions the graph retriever neither clearly helps nor hurts.

## E15's no-feedback baseline (for (d))

The reranking pairs without feedback under C: relevance@5 of the first question 0.517, of the second 0.324 (the gold's own "first ranking carried over" baseline 0.652); reranker time per answer p50 2.4 ms, p95 5.6 ms, max 69 ms (`rerank_ms`, no feedback stored). (d) asks the same pairs with feedback.

## Likely causes and who they go to

- **E06** and **E08 unsupported** (one claim): at the threshold on 12 cross-source cases. Over all cases, the injection detector's flags are the largest single reason first-draft claims are rejected (`flagged_evidence_only`, 11 of 20).
- **E04 recall**: identity resolution's merge policy (R3), not the names; the F1 target is an open team decision.
- **E05 precision, E10 history, E09**: extraction (relation claims beyond the gold, one side of a change stored, facts under other subjects), the same causes as E11 and E21. They go back to Z2's prompts and R4 with this evidence.

Files: [results.json](results.json) (every answer under every condition, its retrieved items, citations and grounding codes; identity and graph outputs).
