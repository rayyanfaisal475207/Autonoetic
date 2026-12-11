# Evaluation — dev-02

- Git SHA: `327bc6ed8c4942d5f5ec257c02359639e70dad80`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:5b3e62c5eb857addef38c151a1e3842198a0c2bdeb3f3409a8d1ce19693986f1`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | E08 unsupported shown | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.533 | 0.591 | 0.833 | 0.435 | 3 | 21 | 0.875 | 0.125 | 0.114 | 0.667 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.733 | 0.261 | 1 | 16 | 0.844 | 0.156 | 0.037 | 0.600 | 0 | 0 |
| C | 30 | 0.917 | 0.660 | 0.725 | 0.900 | 0.435 | 1 | 23 | 0.930 | 0.070 | 0.050 | 0.769 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 970.956 | 1169.247 | 3.857 | 1002.770 | 190.591 | 30 | 22013 | 0.000 |
| B | 4631.558 | 5454.520 | 1079.232 | 5288.991 | 190.591 | 70 | 80167 | 0.000 |
| B_prime | 3408.133 | 4311.658 | 117.783 | 4171.219 | 190.591 | 61 | 70158 | 0.000 |
| C | 4838.731 | 5380.658 | 1271.408 | 5210.002 | 190.591 | 75 | 81520 | 0.000 |

Replay (extraction and embeddings): 64 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding, and E08 unsupported the share that did not (first drafts). E08 unsupported shown is the share of claims in the answers shown to the user that the gold shows unsupported (an answer the case says must not be given, or a forbidden claim stated): a lower bound, since every shown claim passed grounding. Citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.
