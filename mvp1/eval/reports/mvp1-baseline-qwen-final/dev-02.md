# Evaluation — dev-02

- Git SHA: `8fb678c0071dbb2d72b52738cce185e0ab331cc2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:01dc61319b540a6dfbb0abcb2d09006dc9011cb8829a23451cfe8d0a74183b43`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.533 | 0.591 | 0.867 | 0.478 | 2 | 20 | 0.897 | 0.103 | 0.588 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.733 | 0.261 | 2 | 16 | 0.800 | 0.200 | 0.611 | 0 | 0 |
| C | 30 | 0.917 | 0.660 | 0.725 | 0.867 | 0.478 | 0 | 22 | 0.909 | 0.091 | 0.667 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 1001.566 | 1147.136 | 3.106 | 1013.571 | 176.903 | 30 | 22016 | 0.000 |
| B | 4358.195 | 5472.485 | 744.037 | 5304.501 | 176.903 | 68 | 78518 | 0.000 |
| B_prime | 3617.116 | 4627.196 | 117.454 | 4428.640 | 176.903 | 61 | 70661 | 0.000 |
| C | 4588.638 | 5561.315 | 825.399 | 5413.378 | 176.903 | 73 | 80183 | 0.000 |

Replay (extraction and embeddings): 64 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.
