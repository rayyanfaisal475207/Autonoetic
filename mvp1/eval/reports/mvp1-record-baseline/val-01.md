# Evaluation — val-01

- Git SHA: `327bc6ed8c4942d5f5ec257c02359639e70dad80`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:b6e5be8bfcd21b4c9443b9a2473ee8d645f968a9f10cab35458d8293e72a1cc0`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | E08 unsupported shown | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.544 | 0.573 | 0.867 | 0.565 | 3 | 23 | 0.959 | 0.041 | 0.085 | 0.500 | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.667 | 0.304 | 1 | 14 | 1.000 | 0.000 | 0.042 | 0.600 | 0 | 0 |
| C | 30 | 0.875 | 0.661 | 0.701 | 0.900 | 0.652 | 3 | 22 | 1.000 | 0.000 | 0.079 | 0.596 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 968.647 | 1133.999 | 3.682 | 980.301 | 186.378 | 30 | 21977 | 0.000 |
| B | 4761.825 | 5481.532 | 1145.578 | 5354.090 | 186.378 | 74 | 83003 | 0.000 |
| B_prime | 2328.594 | 4275.428 | 119.856 | 4109.936 | 186.378 | 57 | 66040 | 0.000 |
| C | 4741.344 | 5573.689 | 1246.232 | 5396.564 | 186.378 | 74 | 79047 | 0.000 |

Replay (extraction and embeddings): 61 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding, and E08 unsupported the share that did not (first drafts). E08 unsupported shown is the share of claims in the answers shown to the user that the gold shows unsupported (an answer the case says must not be given, or a forbidden claim stated): a lower bound, since every shown claim passed grounding. Citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.
